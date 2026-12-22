"""Mesure de la LECTURE DES NOMS de médicaments, moteur par moteur, sur les ordonnances de test (écriture manuscrite et imprimée).

Pour chaque médicament de la vérité terrain, on cherche la zone dont la lecture s'approche le plus du nom attendu, puis on
mesure l'erreur de chaque moteur sur CETTE zone (CER = distance de Levenshtein / longueur du nom, 0 = lu exactement) et on
vérifie si le bon nom figure parmi les propositions de l'application (`ocr_fusion.neighbors`).

    python -m tools.eval_noms --images ../data/prescriptions/reelles --truth ../data/prescriptions/verite_terrain.csv
    python -m tools.eval_noms ... --manuscrites ordo_01,ordo_05,ordo_06,ordo_08

L'OCR (lent) n'est lancé qu'une fois : les zones et lectures sont enregistrées dans results/zones_reelles.json et réutilisées
avec --zones-json pour mesurer une amélioration de la correction ou de la fusion sans relancer les moteurs.
Limite : le choix de la zone dépend de la lecture (une zone illisible par les deux moteurs peut ne pas être retrouvée) ; c'est
indiqué par `zone` = None et compté comme non lu."""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rapidfuzz import fuzz  # noqa: E402
from rapidfuzz.distance import Levenshtein  # noqa: E402

from app.extraction import brand_key, norm  # noqa: E402

ENGINES = ("trocr", "easyocr")
PROPOSITION_MIN = 85          # un nom proposé compte comme « le bon » s'il ressemble au nom attendu à ce niveau


def _key(text):
    return norm(brand_key(text or ""))


def _fenetres(texte, nb_mots):
    """Débuts de ligne de 1 à nb_mots mots : le nom est en tête de la ligne du médicament."""
    mots = re.sub(r"\s+", " ", texte or "").strip().split(" ")
    mots = [m for m in mots if m]
    return [" ".join(mots[:k]) for k in range(1, min(len(mots), nb_mots) + 1)]


def cer(lu, attendu):
    a, b = _key(lu), _key(attendu)
    if not b:
        return None
    return min(1.0, Levenshtein.distance(a, b) / len(b))


def meilleure_lecture(zones, attendu):
    """(indice de zone, {moteur: CER}, {moteur: texte lu}) de la zone qui approche le mieux le nom attendu."""
    nb_mots = max(1, len(attendu.split()))
    best = None
    for i, z in enumerate(zones):
        if z.get("kind", "texte") != "texte":
            continue
        cers, lus = {}, {}
        for eng in ENGINES:
            r = z.get(eng)
            texte = (r or {}).get("text") or ""
            opts = [(cer(w, attendu), w) for w in _fenetres(texte, nb_mots)]
            opts = [o for o in opts if o[0] is not None]
            if opts:
                c, w = min(opts)
                cers[eng], lus[eng] = c, w
        if cers and (best is None or min(cers.values()) < min(best[1].values())):
            best = (i, cers, lus)
    return best


def propositions(lus, limite=5):
    from app.services import ocr_fusion
    noms = []
    for texte in lus.values():
        for c in ocr_fusion.neighbors(texte, limite):
            if c["name"] not in noms:
                noms.append(c["name"])
    return noms


def mesurer(truth_by_image, zones_by_image, manuscrites=()):
    """Une ligne de résultat par médicament de la vérité terrain."""
    out = []
    for image, rows in truth_by_image.items():
        zones = zones_by_image.get(image, [])
        for t in rows:
            attendu = t["medicament"]
            b = meilleure_lecture(zones, attendu)
            ligne = {"image": image, "medicament": attendu, "ecriture": "manuscrite" if Path(image).stem in manuscrites else "imprimee",
                     "zone": None, "cer_trocr": None, "cer_easyocr": None, "lu_trocr": "", "lu_easyocr": "", "bon_nom_propose": False}
            if b:
                i, cers, lus = b
                ligne.update(zone=i, cer_trocr=cers.get("trocr"), cer_easyocr=cers.get("easyocr"),
                             lu_trocr=lus.get("trocr", ""), lu_easyocr=lus.get("easyocr", ""))
                ligne["bon_nom_propose"] = any(fuzz.ratio(_key(n), _key(attendu)) >= PROPOSITION_MIN for n in propositions(lus))
            out.append(ligne)
    return out


def _moy(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals), 3) if vals else None


def resumer(lignes):
    res = {}
    for groupe in ("manuscrite", "imprimee", "toutes"):
        sel = [l for l in lignes if groupe == "toutes" or l["ecriture"] == groupe]
        if not sel:
            continue
        res[groupe] = {"n": len(sel),
                       "zone_trouvee": sum(l["zone"] is not None for l in sel)}
        for eng in ENGINES:
            c = [l[f"cer_{eng}"] for l in sel]
            res[groupe][eng] = {"cer_moyen": _moy(c), "lu_exactement": sum(1 for v in c if v == 0), "cer_au_plus_0.2": sum(1 for v in c if v is not None and v <= 0.2)}
        best = [min(v for v in (l["cer_trocr"], l["cer_easyocr"]) if v is not None) for l in sel if l["zone"] is not None]
        res[groupe]["meilleur_des_deux"] = {"cer_moyen": _moy(best), "lu_exactement": sum(1 for v in best if v == 0)}
        res[groupe]["bon_nom_propose"] = sum(l["bon_nom_propose"] for l in sel)
    return res


def _truth_by_image(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]
    by = {}
    for r in rows:
        if r.get("image") and r.get("medicament"):
            by.setdefault(r["image"], []).append(r)
    return by


def _zones_pipeline(path):
    import cv2

    from app.ai.vision import enhance
    from app.services import ocr_engines, scan_pipeline
    img = cv2.imread(str(path))
    if img is None:
        raise SystemExit(f"Image illisible : {path}")
    img, _ = scan_pipeline.prepare(img)
    img, _ = enhance.enhance(img)
    return [{k: z.get(k) for k in ("box", "kind", "trocr", "easyocr", "colonnes")} for z in ocr_engines.run_zones(img, "auto")]


def _json_default(o):
    return o.item() if hasattr(o, "item") else str(o)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--images", help="dossier des ordonnances (inutile avec --zones-json)")
    ap.add_argument("--truth", required=True)
    ap.add_argument("--manuscrites", default="ordo_01,ordo_05,ordo_06,ordo_08", help="noms des images (sans extension) en écriture manuscrite")
    ap.add_argument("--zones-json", help="zones déjà lues (évite de relancer l'OCR)")
    ap.add_argument("--out", default="../results/eval_noms")
    a = ap.parse_args()
    truth = _truth_by_image(a.truth)
    manus = {m.strip() for m in a.manuscrites.split(",") if m.strip()}
    if a.zones_json:
        zones = json.loads(Path(a.zones_json).read_text(encoding="utf-8"))
    else:
        if not a.images:
            sys.exit("Donnez --images ou --zones-json.")
        from app.services import catalog
        catalog.reload_matcher_from_db()
        zones = {img: _zones_pipeline(Path(a.images) / img) for img in truth}
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        cache = Path(a.out).with_name("zones_reelles.json")
        cache.write_text(json.dumps(zones, ensure_ascii=False, indent=1, default=_json_default), encoding="utf-8")
        print("Zones enregistrées :", cache)
    if a.zones_json:
        from app.services import catalog
        catalog.reload_matcher_from_db()
    lignes = mesurer(truth, zones, manus)
    print(json.dumps(resumer(lignes), ensure_ascii=False, indent=2))
    out = Path(a.out).with_suffix(".csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)
    print("Détail :", out)
    for l in lignes:
        if l["ecriture"] == "manuscrite" or (l["cer_trocr"] or 0) > 0 and (l["cer_easyocr"] or 0) > 0:
            print(f"{l['image']} | {l['medicament']:<22} | TrOCR {l['lu_trocr']!r} ({l['cer_trocr']}) | EasyOCR {l['lu_easyocr']!r} ({l['cer_easyocr']}) | proposé : {l['bon_nom_propose']}")


if __name__ == "__main__":
    main()
