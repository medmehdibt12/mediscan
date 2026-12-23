"""Mesure du TrOCR sur des LIGNES manuscrites isolées (manifest.csv : image,text,split), avec le même code de lecture que
l'application (`app.ml.recognize`). Sert à comparer le modèle en place et un modèle candidat AVANT/APRÈS entraînement.

    python -m tools.eval_trocr_lignes --data ../data/ecriture_reelle --splits val --out ../results/baseline_trocr
    # modèle candidat (sans toucher au modèle en place) :
    $env:MEDISCAN_TROCR_DIR = "C:\\...\\trocr_candidat" ; python -m tools.eval_trocr_lignes ...

Fonctionne aussi sur un jeu de lignes imprimées/synthétiques (ex. dataset_v2 : --data ../data/dataset_v2 --splits test).
Sorties dans --out : predictions_<split>.csv (une ligne par image) et resume.json (toutes les métriques + empreintes du
manifest et des poids, pour tracer exactement ce qui a été mesuré).

Métriques (calculées par split, et par rédacteur / série quand ces colonnes existent) :
  cer          erreur de caractères stricte (casse et accents comptent) = somme des distances / somme des longueurs
  cer_lache    idem sans casse ni accents
  exact        part de lignes lues exactement
  nombres      part de lignes où TOUS les nombres lus sont exacts (dosages, durées), parmi les lignes qui en contiennent
  unites       idem pour les unités (mg, ml, g, µg, %...)
  noms         erreur sur le NOM de médicament (colonne `nom` de textes.csv) : cer moyen, part exacte, part à CER <= 0,25
Aucune de ces valeurs n'est un seuil : les seuils d'acceptation d'un nouveau modèle sont fixés à part, avant la mesure."""
import argparse
import hashlib
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from rapidfuzz.distance import Levenshtein  # noqa: E402

NOMBRE_RE = re.compile(r"\d+(?:[.,]\d+)?")
UNITE_RE = re.compile(r"(?<![a-zà-ÿ])(mg|µg|mcg|ug|g|ml|ui|%)(?![a-zà-ÿ])", re.I)


def _espaces(t):
    return re.sub(r"\s+", " ", str(t or "")).strip()


def _lache(t):
    t = unicodedata.normalize("NFD", _espaces(t).lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _nombres(t):
    return sorted(x.replace(",", ".") for x in NOMBRE_RE.findall(str(t or "")))


def _unites(t):
    return sorted(x.lower().replace("µ", "u").replace("mcg", "ug") for x in UNITE_RE.findall(str(t or "")))


def cer_nom(lu, nom):
    """CER du nom attendu contre la meilleure fenêtre de mots EN TÊTE de la ligne lue (comme tools.eval_noms)."""
    from tools.eval_noms import cer as cer_eval, _fenetres
    opts = [cer_eval(w, nom) for w in _fenetres(lu, max(1, len(str(nom).split())))]
    opts = [o for o in opts if o is not None]
    return min(opts) if opts else 1.0


def evaluer(df, lire):
    """df : colonnes image (chemin complet), text [, nom, redacteur, serie]. lire(chemin) -> (texte, confiance).
    Renvoie (df avec pred / conf / dist / exact ..., résumé)."""
    lignes = []
    for r in df.itertuples():
        pred, conf = lire(r.image)
        ref = _espaces(r.text)
        lu = _espaces(pred)
        d_str = Levenshtein.distance(lu, ref)
        d_lache = Levenshtein.distance(_lache(lu), _lache(ref))
        a_nombres = bool(_nombres(ref))
        a_unites = bool(_unites(ref))
        nom = str(getattr(r, "nom", "") or "").strip()
        lignes.append({
            "image": r.image, "text": ref, "pred": lu, "conf": round(float(conf), 4),
            "dist": d_str, "dist_lache": d_lache, "len": max(len(ref), 1), "len_lache": max(len(_lache(ref)), 1),
            "exact": int(lu == ref), "avec_nombres": int(a_nombres), "nombres_ok": int(_nombres(lu) == _nombres(ref)) if a_nombres else None,
            "avec_unites": int(a_unites), "unites_ok": int(_unites(lu) == _unites(ref)) if a_unites else None,
            "nom": nom, "cer_nom": round(cer_nom(lu, nom), 4) if nom else None,
            "redacteur": getattr(r, "redacteur", ""), "serie": getattr(r, "serie", ""),
        })
    res = pd.DataFrame(lignes)
    return res, resumer(res)


def _part(serie):
    s = serie.dropna()
    return round(float(s.mean()), 4) if len(s) else None


def resumer(res):
    if res.empty:
        return {"n": 0}
    noms = res[res.cer_nom.notna()]
    out = {
        "n": int(len(res)),
        "cer": round(float(res.dist.sum() / res.len.sum()), 4),
        "cer_lache": round(float(res.dist_lache.sum() / res.len_lache.sum()), 4),
        "cer_median_ligne": round(float(statistics.median((res.dist / res.len).tolist())), 4),
        "exact": _part(res.exact),
        "nombres": _part(res.nombres_ok), "n_nombres": int(res.avec_nombres.sum()),
        "unites": _part(res.unites_ok), "n_unites": int(res.avec_unites.sum()),
        "noms": {"n": int(len(noms)), "cer_moyen": _part(noms.cer_nom), "exacts": _part(noms.cer_nom == 0) if len(noms) else None,
                 "cer_max_0_25": _part(noms.cer_nom <= 0.25) if len(noms) else None},
        "confiance_moyenne": round(float(res.conf.mean()), 4),
    }
    for col in ("redacteur", "serie"):
        if col in res and res[col].astype(str).str.len().gt(0).any():
            out["par_" + col] = {str(k): {"n": int(len(g)), "cer": round(float(g.dist.sum() / g.len.sum()), 4), "exact": _part(g.exact)}
                                 for k, g in res.groupby(col)}
    return out


def _md5(p: Path):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def charger(data: Path, splits):
    man = pd.read_csv(data / "manifest.csv", encoding="utf-8").fillna("")
    man = man[man.split.isin(splits)].copy()
    t = data / "textes.csv"
    if t.exists() and {"serie", "page", "ligne"} <= set(man.columns):
        tx = pd.read_csv(t, encoding="utf-8").fillna("")[["serie", "page", "ligne", "nom"]]
        man = man.merge(tx, on=["serie", "page", "ligne"], how="left").fillna("")
    man["image"] = [str(data / x) for x in man["image"]]
    return man


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", required=True, help="dossier contenant manifest.csv (colonnes image,text,split)")
    ap.add_argument("--splits", default="val", help="ex. val ou val,train")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    import cv2
    from app import ml
    if not ml.has_ocr():
        print("ERREUR : TrOCR indisponible (poids absents de", ml.trocr_dir(), "ou torch/transformers non installés).")
        return 2
    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def lire(chemin):
        img = cv2.imdecode(np.fromfile(chemin, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise FileNotFoundError(chemin)
        return ml.recognize(img)

    poids = next((p for p in (ml.trocr_dir() / "model.safetensors", ml.trocr_dir() / "pytorch_model.bin") if p.exists()), None)
    resume = {"modele": str(ml.trocr_dir()), "poids_md5": _md5(poids) if poids else None,
              "manifest_md5": _md5(data / "manifest.csv"), "splits": {}}
    for sp in [s.strip() for s in a.splits.split(",") if s.strip()]:
        df = charger(data, [sp])
        if df.empty:
            print(f"{sp} : aucune ligne")
            continue
        res, r = evaluer(df, lire)
        res.to_csv(out / f"predictions_{sp}.csv", index=False, encoding="utf-8")
        resume["splits"][sp] = r
        print(f"\n== {sp} : {r['n']} lignes ==")
        print(f"CER strict {r['cer']:.3f} | CER lâche {r['cer_lache']:.3f} | lignes exactes {r['exact']:.1%}")
        if r["nombres"] is not None:
            print(f"nombres exacts {r['nombres']:.1%} ({r['n_nombres']} lignes) | unités exactes "
                  f"{(r['unites'] if r['unites'] is not None else float('nan')):.1%} ({r['n_unites']} lignes)")
        if r["noms"]["n"]:
            nm = r["noms"]
            print(f"noms ({nm['n']}) : CER moyen {nm['cer_moyen']:.3f} | exacts {nm['exacts']:.1%} | CER<=0,25 {nm['cer_max_0_25']:.1%}")
    (out / "resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nRésumé :", out / "resume.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
