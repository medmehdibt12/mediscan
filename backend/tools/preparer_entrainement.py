"""Prépare le jeu d'entraînement de l'affinage TrOCR (phase 2) : lignes manuscrites RÉELLES + lignes synthétiques « de rejeu »,
avec contrôles anti-fuite automatiques. Aucun entraînement ici : l'outil copie des images et écrit un manifest.

    python -m tools.preparer_entrainement preparer --reel ../data/ecriture_reelle --synth ../data/dataset_v2 \
        --sortie ../data/melange_trocr_v1
    python -m tools.preparer_entrainement verifier --sortie ../data/melange_trocr_v1      # re-contrôle un mélange existant

Contenu du mélange (manifest.csv : image,text,split,origin,serie,redacteur,repeat,source_id) :
  train      lignes réelles des séries A et B (origin=reel, repeat=--repetitions) + échantillon fixe de `dataset_v2`
             (split=train, origin=synth, repeat=1) = le « rejeu » qui protège contre l'oubli des dosages et des imprimés
  val_reel   lignes réelles de la série C (jamais entraînées) : sert à choisir le meilleur point
  val_synth  échantillon fixe de `dataset_v2` (split=val) : garde contre la dégradation du synthétique
JAMAIS dans le mélange : série T (test), `dataset_v2` test et test_unseen, ordonnances entières de validation (ordo_*), photos.

Contrôles (tout échec arrête l'outil AVANT toute écriture ; les sources ne sont jamais modifiées, rien n'est supprimé) :
  1. contrôles de `collecte_ecriture verifier` (jeux cohérents avec les séries, même rédacteur jamais en test et en train/val,
     même texte ou même nom de médicament jamais dans deux jeux) ;
  2. les lignes réelles d'entraînement viennent UNIQUEMENT des séries déclarées « train » (A, B) ;
  3. aucun texte d'entraînement (réel ou rejeu) ne figure dans les textes réels de val/test (les lignes de rejeu en
     collision sont retirées et comptées) ; aucun texte de val_synth ne figure dans le rejeu ;
  4. aucune image du rejeu n'a le même contenu (md5) qu'une image de `dataset_v2` test/test_unseen ou de val/test réels ;
  5. aucune image d'entraînement n'a le même contenu qu'une image de validation ;
  6. aucune source ne vient d'une ordonnance entière (chemin ou nom contenant « ordo_ » ou « prescriptions »)."""
import argparse
import hashlib
import json
import re
import shutil
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from tools.collecte_ecriture import SPLIT_DE_SERIE, verifier as verifier_reel  # noqa: E402

COLS_MELANGE = ["image", "text", "split", "origin", "serie", "redacteur", "repeat", "source_id"]
SPLITS_VAL = ("val_reel", "val_synth")
INTERDIT_SOURCE = re.compile(r"ordo_|prescriptions", re.I)


class ControleEchoue(Exception):
    def __init__(self, violations):
        self.violations = list(violations)
        super().__init__("; ".join(self.violations))


def norm(t) -> str:
    t = unicodedata.normalize("NFD", re.sub(r"\s+", " ", str(t or "")).strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def echantillon_stratifie(df: pd.DataFrame, n: int, col: str, seed: int) -> pd.DataFrame:
    """n lignes tirées au hasard (graine fixe), réparties proportionnellement entre les valeurs de `col` (plus grand reste)."""
    if n >= len(df):
        return df.sample(frac=1, random_state=seed)
    if col not in df.columns or df[col].nunique() <= 1:
        return df.sample(n=n, random_state=seed)
    groupes = {k: g for k, g in df.groupby(col, sort=True)}
    exact = {k: n * len(g) / len(df) for k, g in groupes.items()}
    quota = {k: int(v) for k, v in exact.items()}
    reste = n - sum(quota.values())
    for k in sorted(exact, key=lambda k: (-(exact[k] - quota[k]), str(k)))[:reste]:
        quota[k] += 1
    parts = [groupes[k].sample(n=min(q, len(groupes[k])), random_state=seed) for k, q in quota.items() if q > 0]
    return pd.concat(parts).sample(frac=1, random_state=seed)


def _lire_manifest(dossier: Path, cols: list[str], nom: str) -> pd.DataFrame:
    p = dossier / "manifest.csv"
    if not p.exists():
        raise ControleEchoue([f"{nom} : {p} introuvable"])
    df = pd.read_csv(p, encoding="utf-8").fillna("")
    manque = [c for c in cols if c not in df.columns]
    if manque:
        raise ControleEchoue([f"{nom} : colonnes absentes de {p} : {', '.join(manque)}"])
    return df


def preparer(reel: Path, synth: Path, sortie: Path, rejeu: int = 2000, rejeu_val: int = 200, repetitions: int = 15,
             seed: int = 7) -> dict:
    reel, synth, sortie = Path(reel), Path(synth), Path(sortie)
    if (sortie / "manifest.csv").exists():
        raise ControleEchoue([f"{sortie / 'manifest.csv'} existe déjà : rien n'est écrasé, choisissez un autre --sortie"])
    controles, avert = [], []

    def noter(nom, ok, detail=""):
        controles.append({"controle": nom, "ok": bool(ok), "detail": detail})

    # 1. contrôles de la collecte
    rv = verifier_reel(reel)
    if rv["violations"]:
        raise ControleEchoue([f"collecte : {v}" for v in rv["violations"]])
    noter("collecte_ecriture verifier", True, f"{len(rv['avertissements'])} avertissement(s) : " + " | ".join(rv["avertissements"]))
    avert += rv["avertissements"]

    man_r = _lire_manifest(reel, ["image", "text", "split", "serie", "redacteur"], "écriture réelle")
    man_s = _lire_manifest(synth, ["image", "text", "split"], "dataset synthétique")
    if "id" not in man_s.columns:
        man_s["id"] = [Path(x).stem for x in man_s.image]
    train_r, val_r = man_r[man_r.split == "train"].copy(), man_r[man_r.split == "val"].copy()
    ref_r = man_r[man_r.split.isin(["val", "test"])]
    viol = []
    if len(train_r) == 0:
        viol.append("aucune ligne réelle d'entraînement (séries A et B) dans manifest.csv")
    if len(val_r) == 0:
        viol.append("aucune ligne réelle de validation (série C) dans manifest.csv")

    # 2. séries d'entraînement
    series_train = {s for s, sp in SPLIT_DE_SERIE.items() if sp == "train"}
    hors = sorted(set(train_r.serie) - series_train)
    if hors:
        viol.append(f"lignes d'entraînement venant de séries non déclarées « train » : {hors}")
    noter("lignes réelles d'entraînement = séries train uniquement", not hors, f"séries : {sorted(set(train_r.serie))}")

    # 6. ordonnances entières
    suspectes = [str(x) for df in (man_r, man_s) for col in ("image", "photo", "source") if col in df.columns for x in df[col] if INTERDIT_SOURCE.search(str(x))]
    if suspectes:
        viol.append(f"sources venant d'ordonnances entières : {sorted(set(suspectes))[:5]}")
    noter("aucune ordonnance entière (ordo_*, prescriptions)", not suspectes)

    # 3. textes
    textes_ref = {norm(t) for t in ref_r.text}
    commun = sorted({norm(t) for t in train_r.text} & textes_ref)
    if commun:
        viol.append(f"texte réel d'entraînement identique à un texte de val/test : {commun[:3]}")
    noter("textes réels train ∩ (val+test) = ∅", not commun)
    if viol:
        raise ControleEchoue(viol)

    pool_train = man_s[man_s.split == "train"].copy()
    pool_val = man_s[man_s.split == "val"].copy()
    pools_test = man_s[man_s.split.isin(["test", "test_unseen"])]
    if len(pool_train) == 0 or len(pool_val) == 0:
        raise ControleEchoue([f"dataset synthétique : il faut des lignes train et val ({len(pool_train)} / {len(pool_val)})"])
    exclu = {"texte_reel_val_test": 0, "image_identique_test": 0, "val_synth_texte_dans_rejeu": 0}

    pool_train["_n"] = pool_train.text.map(norm)
    coll = pool_train._n.isin(textes_ref)
    exclu["texte_reel_val_test"] = int(coll.sum())
    pool_train = pool_train[~coll]
    style = "style" if "style" in pool_train.columns else ""
    echant = echantillon_stratifie(pool_train, rejeu, style, seed)

    # 4. images identiques aux jeux de test / val réels
    interdites = {}
    for racine, df in ((synth, pools_test), (reel, ref_r)):
        for r in df.itertuples():
            p = racine / r.image
            if p.exists():
                interdites[md5(p)] = str(r.image)
    garde_rows, manque = [], []
    for r in echant.itertuples():
        p = synth / r.image
        if not p.exists():
            manque.append(str(r.image))
            continue
        if md5(p) in interdites:
            exclu["image_identique_test"] += 1
            continue
        garde_rows.append(r.Index)
    if manque:
        raise ControleEchoue([f"images du rejeu absentes de {synth} : {manque[:3]} ({len(manque)} au total)"])
    echant = echant.loc[garde_rows]

    pool_val["_n"] = pool_val.text.map(norm)
    en_rejeu = pool_val._n.isin(set(echant.text.map(norm)))
    exclu["val_synth_texte_dans_rejeu"] = int(en_rejeu.sum())
    pool_val = pool_val[~en_rejeu & ~pool_val._n.isin(textes_ref)]
    ech_val = echantillon_stratifie(pool_val, rejeu_val, style if style in pool_val.columns else "", seed)
    manque = [str(r.image) for r in ech_val.itertuples() if not (synth / r.image).exists()]
    if manque:
        raise ControleEchoue([f"images de val synthétique absentes de {synth} : {manque[:3]} ({len(manque)} au total)"])
    if len(echant) < rejeu:
        avert.append(f"rejeu : {len(echant)} lignes au lieu de {rejeu} demandées (lignes retirées par les contrôles ou réservoir trop petit)")
    if len(ech_val) < rejeu_val:
        avert.append(f"val synthétique : {len(ech_val)} lignes au lieu de {rejeu_val} demandées")
    noter("rejeu : aucun texte de val/test réel, aucune image identique à un test", True,
          f"retirées : {exclu['texte_reel_val_test']} (texte), {exclu['image_identique_test']} (image identique)")
    noter("val_synth : aucun texte du rejeu ni de val/test réel", True, f"retirées : {exclu['val_synth_texte_dans_rejeu']}")

    # écriture (copies ; les sources ne sont pas touchées)
    lignes = []

    def copier(racine, df, sous, split, origin, repeat, serie_col="", red_col=""):
        for r in df.itertuples():
            src = racine / r.image
            rel = f"images/{sous}/{Path(r.image).name}"
            dst = sortie / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            lignes.append({"image": rel, "text": r.text, "split": split, "origin": origin,
                           "serie": getattr(r, serie_col, "") if serie_col else "",
                           "redacteur": getattr(r, red_col, "") if red_col else "",
                           "repeat": repeat, "source_id": getattr(r, "id", Path(r.image).stem)})

    sortie.mkdir(parents=True, exist_ok=True)
    copier(reel, train_r, "reel", "train", "reel", repetitions, "serie", "redacteur")
    copier(reel, val_r, "reel", "val_reel", "reel", 1, "serie", "redacteur")
    copier(synth, echant, "synth", "train", "synth", 1)
    copier(synth, ech_val, "synth", "val_synth", "synth", 1)
    man = pd.DataFrame(lignes, columns=COLS_MELANGE)
    man.to_csv(sortie / "manifest.csv", index=False, encoding="utf-8")

    # re-contrôle du résultat écrit (pas seulement des entrées)
    rep = auditer_melange(sortie)
    if rep["violations"]:
        raise ControleEchoue([f"re-contrôle du mélange écrit : {v}" for v in rep["violations"]])
    noter("re-contrôle du mélange écrit (verifier)", True)

    resume = {"date": datetime.now().isoformat(timespec="seconds"),
              "params": {"rejeu": rejeu, "rejeu_val": rejeu_val, "repetitions": repetitions, "seed": seed},
              "sources": {"reel": str(reel), "reel_manifest_md5": md5(reel / "manifest.csv"),
                          "synth": str(synth), "synth_manifest_md5": md5(synth / "manifest.csv")},
              "lignes_uniques": man.groupby(["split", "origin"]).size().rename("n").reset_index().to_dict("records"),
              "lignes_train_par_epoque": int(man[man.split == "train"].repeat.sum()),
              "reel": {"train_series": sorted(set(train_r.serie)), "train_redacteurs": sorted(set(train_r.redacteur)),
                       "val_series": sorted(set(val_r.serie)), "val_redacteurs": sorted(set(val_r.redacteur))},
              "rejeu_par_style": echant[style].value_counts().to_dict() if style else None,
              "retirees": exclu, "controles": controles, "avertissements": avert}
    (sortie / "resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2), encoding="utf-8")
    return resume


def auditer_melange(sortie: Path) -> dict:
    """Re-contrôle un mélange déjà écrit, à partir de son seul manifest.csv et de ses images."""
    sortie = Path(sortie)
    viol = []
    p = sortie / "manifest.csv"
    if not p.exists():
        return {"violations": [f"{p} introuvable"]}
    man = pd.read_csv(p, encoding="utf-8").fillna("")
    manque = [c for c in COLS_MELANGE if c not in man.columns]
    if manque:
        return {"violations": [f"colonnes absentes : {manque}"]}
    inconnus = sorted(set(man.split) - {"train", *SPLITS_VAL})
    if inconnus:
        viol.append(f"jeux inconnus : {inconnus}")
    for r in man.itertuples():
        if not (sortie / r.image).exists():
            viol.append(f"image absente : {r.image}")
    series_train = {s for s, sp in SPLIT_DE_SERIE.items() if sp == "train"}
    reel_train = man[(man.split == "train") & (man.origin == "reel")]
    hors = sorted(set(reel_train.serie) - series_train)
    if hors:
        viol.append(f"lignes réelles d'entraînement hors des séries train : {hors}")
    series_val = {s for s, sp in SPLIT_DE_SERIE.items() if sp == "val"}
    hors_val = sorted(set(man[man.split == "val_reel"].serie) - series_val)
    if hors_val:
        viol.append(f"val_reel contient des séries non déclarées « val » : {hors_val}")
    # Un même rédacteur en entraînement et en val_reel est voulu dans ce pilote (série C = même écriture, textes inédits) :
    # la série C mesure donc l'apprentissage de CETTE écriture, pas la généralisation à d'autres (voir le guide).
    textes_val = {norm(t) for t in man[man.split.isin(SPLITS_VAL)].text}
    commun = sorted({norm(t) for t in man[man.split == "train"].text} & textes_val)
    if commun:
        viol.append(f"texte présent à la fois en entraînement et en validation : {commun[:3]}")
    suspectes = sorted({x for x in man.image if INTERDIT_SOURCE.search(str(x))})
    if suspectes:
        viol.append(f"images venant d'ordonnances entières : {suspectes[:3]}")
    h_train = {md5(sortie / r.image): r.image for r in man[man.split == "train"].itertuples() if (sortie / r.image).exists()}
    for r in man[man.split.isin(SPLITS_VAL)].itertuples():
        if (sortie / r.image).exists() and md5(sortie / r.image) in h_train:
            viol.append(f"image identique en entraînement et en validation : {h_train[md5(sortie / r.image)]} / {r.image}")
    return {"violations": viol}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preparer", help="assemble le mélange d'entraînement (copie les images, écrit manifest.csv et resume.json)")
    p.add_argument("--reel", required=True, help="dossier de la collecte (manifest.csv, textes.csv, lignes/)")
    p.add_argument("--synth", required=True, help="dossier de dataset_v2 (manifest.csv, images)")
    p.add_argument("--sortie", required=True, help="nouveau dossier (ne doit pas contenir de manifest.csv)")
    p.add_argument("--rejeu", type=int, default=2000)
    p.add_argument("--rejeu-val", type=int, default=200)
    p.add_argument("--repetitions", type=int, default=15)
    p.add_argument("--seed", type=int, default=7)
    v = sub.add_parser("verifier", help="re-contrôle un mélange existant")
    v.add_argument("--sortie", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "verifier":
            rep = auditer_melange(Path(a.sortie))
            for x in rep["violations"]:
                print("VIOLATION :", x)
            print("Contrôle OK" if not rep["violations"] else f"{len(rep['violations'])} violation(s)")
            return 1 if rep["violations"] else 0
        r = preparer(Path(a.reel), Path(a.synth), Path(a.sortie), a.rejeu, a.rejeu_val, a.repetitions, a.seed)
    except ControleEchoue as e:
        for x in e.violations:
            print("REFUSÉ :", x)
        print("Rien n'a été écrit." if not (Path(a.sortie) / "manifest.csv").exists() else "")
        return 1
    for c in r["controles"]:
        print(("OK      " if c["ok"] else "ÉCHEC   ") + c["controle"] + (f" ({c['detail']})" if c["detail"] else ""))
    for x in r["lignes_uniques"]:
        print(f"{x['split']:10s} {x['origin']:6s} {x['n']:5d} lignes uniques")
    print(f"Lignes d'entraînement par époque : {r['lignes_train_par_epoque']}")
    for x in r["avertissements"]:
        print("ATTENTION :", x)
    print(f"Mélange écrit dans {a.sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
