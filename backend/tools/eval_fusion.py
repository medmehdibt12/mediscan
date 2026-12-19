"""Mesure de la fusion TrOCR + EasyOCR : les erreurs « silencieuses » (valeur fausse présentée comme fiable) baissent-elles ?

Même principe que eval_extraction : on part du texte vérité terrain, on injecte du bruit OCR (graine fixe), UNE ligne =
UNE zone. Deux moteurs simulés : TrOCR (CER 3,2 % par défaut) et EasyOCR (5,8 %), bruités indépendamment.
`--shared` ajoute une part de bruit COMMUN aux deux (erreurs corrélées : écriture difficile pour les deux), cas plus réaliste.

SIMULATION de la logique de fusion, pas de la qualité de l'OCR. La confiance par ligne n'est pas simulée (valeurs fixes) :
seule la logique d'accord / désaccord est mesurée. À refaire sur lectures réelles (crops du dataset) sur votre machine.

    python -m tools.eval_fusion MANIFEST.csv --splits test test_unseen --cer-trocr 0.032 --cer-easy 0.058 --shared 0 0.5
"""
import argparse
import random
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import extraction as X  # noqa: E402
from app.services.ocr_fusion import fuse  # noqa: E402
from tools.eval_extraction import add_noise  # noqa: E402

FIELDS = ("nom",) + tuple(X.FIELDS)


def zone(tr, ez):
    return {"box": [0, 0, 9, 9], "kind": "texte",
            "trocr": {"text": tr, "conf": 0.9} if tr is not None else None,
            "easyocr": {"text": ez, "conf": 0.8} if ez is not None else None}


def truth(r, f):
    return r.drug if f == "nom" else getattr(r, f)


def run(df, cer_t, cer_e, shared, seed):
    rng = random.Random(seed)
    cat = set(X.NAMES)
    # g[config][statut][champ] -> {"n":, "faux":}
    g = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(int))))
    decoy = defaultdict(int)
    for r in df.itertuples():
        base = add_noise(r.text, shared * min(cer_t, cer_e), rng)
        t_line = add_noise(base, cer_t * (1 - shared) if shared < 1 else 0, rng)
        e_line = add_noise(base, cer_e * (1 - shared) if shared < 1 else 0, rng)
        is_decoy = bool(r.distractor) or pd.isna(r.drug)
        runs = {
            "1 moteur, lecture brute (avant)": ("legacy", e_line),
            "EasyOCR seul + règles de confiance": ("fusion", (None, e_line)),
            "TrOCR + EasyOCR fusionnés": ("fusion", (t_line, e_line)),
        }
        for cfg, (kind, arg) in runs.items():
            if kind == "legacy":
                ex = X.extract_all([arg])
                vals = {}
                if ex:
                    e = ex[0]
                    vals = {"nom": e.get("nom") if e.get("nom") not in X.LEXIQUE_SEUL else None,
                            **{f: (None if X._missing(e.get(f)) else e.get(f)) for f in X.FIELDS}}
                    st = {f: ("ok" if vals.get(f) is not None else "missing") for f in FIELDS}
                else:
                    vals, st = {}, {}
            else:
                items = fuse([zone(*arg)])
                it = items[0] if items else None
                vals = {f: it["fields"][f]["value"] for f in FIELDS} if it else {}
                st = {f: it["fields"][f]["status"] for f in FIELDS} if it else {}
            if is_decoy:
                decoy[cfg] += int(bool(vals.get("nom")))
                continue
            for f in FIELDS:
                gt = truth(r, f)
                if f == "nom" and r.drug not in cat:
                    gt = None                                   # hors catalogue : la bonne réponse est « ne rien présélectionner »
                if f != "nom" and pd.isna(gt):
                    gt = None
                v = vals.get(f)
                s = st.get(f, "missing")
                c = g[cfg][s][f]
                c["n"] += 1
                c["faux"] += int(v is not None and (gt is None or not X.same(v, gt)))
                c["juste"] += int(v is not None and gt is not None and X.same(v, gt))
    return g, decoy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--splits", nargs="+", default=["test", "test_unseen"])
    ap.add_argument("--cer-trocr", type=float, default=0.032)
    ap.add_argument("--cer-easy", type=float, default=0.058)
    ap.add_argument("--shared", nargs="+", type=float, default=[0.0, 0.5])
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    df = pd.read_csv(a.manifest)
    df = df[df.split.isin(a.splits)].reset_index(drop=True)
    print(f"# Fusion — {len(df)} lignes ({', '.join(a.splits)}), CER TrOCR {a.cer_trocr:.1%} / EasyOCR {a.cer_easy:.1%}, graine {a.seed}\n")
    for sh in a.shared:
        g, decoy = run(df, a.cer_trocr, a.cer_easy, sh, a.seed)
        n_dec = int(((df.distractor == 1) | df.drug.isna()).sum())
        print(f"## Bruit commun aux deux moteurs : {sh:.0%}\n")
        print("« Erreur silencieuse » = valeur FAUSSE affichée avec le statut « ok » (rien n'alerte l'utilisateur).\n")
        print("| configuration | champ | ok : part | ok : fausses | incertain : part | incertain : fausses | conflit : part | vide / à choisir |")
        print("|---|---|---|---|---|---|---|---|")
        for cfg, by_status in g.items():
            for f in FIELDS:
                tot = sum(by_status[s][f]["n"] for s in by_status)
                if not tot:
                    continue
                ok, un, cf = by_status["ok"][f], by_status["uncertain"][f], by_status["conflict"][f]
                rest = tot - ok["n"] - un["n"] - cf["n"]
                print(f"| {cfg} | {f} | {100 * ok['n'] / tot:.1f} % | **{100 * ok['faux'] / tot:.2f} %** ({ok['faux']}) | "
                      f"{100 * un['n'] / tot:.1f} % | {100 * un['faux'] / max(un['n'], 1):.1f} % des incertains | "
                      f"{100 * cf['n'] / tot:.1f} % | {100 * rest / tot:.1f} % |")
        n_cat = int((df.drug.isin(set(X.NAMES)) & (df.distractor != 1)).sum())
        print(f"\nNom : parmi les {n_cat} lignes dont le médicament est au catalogue, part PRÉSÉLECTIONNÉE ET JUSTE (ok + incertain) :")
        for cfg, by_status in g.items():
            good = sum(by_status[s]["nom"]["juste"] for s in ("ok", "uncertain"))
            print(f"- {cfg} : {100 * good / n_cat:.1f} %")
        print(f"\nFaux positifs sur {n_dec} lignes leurres (nom présélectionné) : "
              + ", ".join(f"{c} = {n}" for c, n in decoy.items()) + "\n")


if __name__ == "__main__":
    main()
