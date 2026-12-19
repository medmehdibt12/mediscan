"""Banc d'essai de la couche d'extraction (reconnaissance du médicament + dose / fréquence / durée).

Entrée : le manifest du dataset (colonnes text, drug, dose, frequence, duree, split, distractor...).
On part du TEXTE vérité terrain de chaque ligne, puis on y injecte du bruit de type OCR au taux voulu
(substitutions de caractères confondables, suppressions, insertions ; graine fixe). C'est une SIMULATION :
elle mesure la robustesse de la couche d'extraction, pas la qualité de l'OCR (celle-ci se mesure sur images,
dans le notebook Colab). Les taux de bruit à utiliser sont les CER réels mesurés par l'utilisateur.

    python -m tools.eval_extraction MANIFEST.csv --splits test test_unseen --cer 0 0.032 0.058 0.10
    python -m tools.eval_extraction MANIFEST.csv --legacy        # catalogue d'avant (52 noms, sans lexique)
"""
import argparse
import random
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import extraction as X  # noqa: E402

CONFUSIONS = {"o": "0", "0": "o", "l": "1i", "1": "lI", "i": "lj", "s": "5", "5": "s", "e": "c", "c": "e",
              "a": "o", "u": "n", "n": "u", "m": "n", "r": "n", "t": "f", "g": "q", "b": "h", "d": "cl"}
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def add_noise(text: str, rate: float, rng: random.Random) -> str:
    if rate <= 0:
        return text
    out = []
    for ch in text:
        if ch == " " or rng.random() >= rate:
            out.append(ch)
            continue
        op = rng.random()
        if op < 0.6:                                     # substitution
            sub = CONFUSIONS.get(ch.lower())
            out.append(rng.choice(sub) if sub and rng.random() < 0.7 else rng.choice(LETTERS))
        elif op < 0.8:                                   # suppression
            continue
        else:                                            # insertion
            out.extend([ch, rng.choice(LETTERS)])
    return "".join(out)


def use_legacy():
    """Reconstitue l'état d'avant : catalogue sans Losec 20mg / Clamoxyl 500mg, sans lexique, ancienne extraction."""
    drop = {"Losec 20mg", "Clamoxyl 500mg"}
    names = [n for n in X.NAMES if n not in drop]
    k2n = {}
    for n in names:
        k2n.setdefault(X.norm(X.brand_key(n)), []).append(n)
    X.NAMES, X.KEY2NAMES, X.KEYS = names, k2n, list(k2n)
    X.LEX_KEY2NAMES, X.LEX_KEYS, X.LEXIQUE_SEUL = {}, [], set()


def run(df: pd.DataFrame, rate: float, seed: int):
    rng = random.Random(seed)
    cat = set(X.NAMES)
    acc = defaultdict(lambda: defaultdict(int))
    for r in df.itertuples():
        line = add_noise(r.text, rate, rng)
        ex = X.extract_all([line])
        e = ex[0] if ex else None
        if r.distractor or pd.isna(r.drug):
            g = acc["leurre (aucun médicament)"]
            g["n"] += 1
            if e is not None and e.get("nom"):
                g["faux_positif"] += 1
            continue
        group = "dans le catalogue" if r.drug in cat else "hors catalogue (lexique)"
        g = acc[group]
        g["n"] += 1
        nom = e.get("nom") if e else None
        if nom == r.drug:
            g["nom_ok"] += 1
        elif nom is not None:
            g["nom_faux"] += 1          # erreur « silencieuse » si l'utilisateur ne regarde pas
        if e is not None:
            for f in X.FIELDS:
                got, gt = e.get(f), getattr(r, f)
                if got is None or pd.isna(gt) or X._missing(got):
                    continue                      # champ vide ou illisible : signalé à l'utilisateur, pas une erreur silencieuse
                g[f + ("_ok" if X.same(got, gt) else "_faux")] += 1
        g["a_confirmer"] += int(bool(e and e.get("a_confirmer")))
    return acc


def pct(a, n):
    return f"{100 * a / n:5.1f} %" if n else "  -  "


def okfaux(g, f, n):
    """'exact / faux non vide' : une valeur fausse mais remplie est le cas dangereux (l'utilisateur peut ne pas la voir)."""
    return f"{100 * g[f + '_ok'] / n:.1f} / {100 * g[f + '_faux'] / n:.1f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--splits", nargs="+", default=["test", "test_unseen"])
    ap.add_argument("--cer", nargs="+", type=float, default=[0.0, 0.032, 0.058, 0.10])
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--legacy", action="store_true")
    a = ap.parse_args()
    if a.legacy:
        use_legacy()
    df = pd.read_csv(a.manifest)
    df = df[df.split.isin(a.splits)].reset_index(drop=True)
    print(f"# Extraction — {'ANCIEN catalogue' if a.legacy else 'catalogue + lexique'} — "
          f"{len(df)} lignes ({', '.join(a.splits)}), graine {a.seed}\n")
    print("Cellules « a / b » : a = valeur exacte (%), b = valeur remplie mais FAUSSE (%) ; le reste = champ vide, signalé.\n")
    print("| bruit (CER) | groupe | lignes | nom exact | nom FAUX | dose | fréquence | durée | à confirmer | faux positifs |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for rate in a.cer:
        for group, g in sorted(run(df, rate, a.seed).items()):
            n = g["n"]
            if group.startswith("leurre"):
                print(f"| {rate:.1%} | {group} | {n} | - | - | - | - | - | - | {pct(g['faux_positif'], n)} |")
            else:
                print(f"| {rate:.1%} | {group} | {n} | {pct(g['nom_ok'], n)} | {pct(g['nom_faux'], n)} | "
                      f"{okfaux(g, 'dose', n)} | {okfaux(g, 'frequence', n)} | {okfaux(g, 'duree', n)} | "
                      f"{pct(g['a_confirmer'], n)} | - |")


if __name__ == "__main__":
    main()
