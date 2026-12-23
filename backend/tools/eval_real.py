"""Mesure du pipeline sur des ORDONNANCES RÉELLES, contre une vérité terrain saisie à la main.

C'est la seule mesure qui compte pour la performance réelle : les jeux synthétiques (dataset v2) surestiment les résultats.
Les images restent sur votre machine (dossier `data/prescriptions/`, ignoré par Git) ; rien n'est envoyé en ligne.

1) Placez les photos dans data/prescriptions/reelles/ (anonymisées : masquez nom, âge, adresse, numéros).
2) Copiez docs/modeles/verite_terrain_modele.csv en data/prescriptions/verite_terrain.csv et saisissez, pour chaque médicament
   réellement écrit : image, medicament, dosage, posologie, frequence, duree (laissez vide ce qui n'est pas écrit).
3) python -m tools.eval_real --images ../data/prescriptions/reelles --truth ../data/prescriptions/verite_terrain.csv

Sortie : résultats par image et par champ (CSV), taux de médicaments retrouvés, exactitude de chaque champ, et surtout les
ERREURS SILENCIEUSES (valeur fausse présentée comme sûre) par opposition aux erreurs signalées « à confirmer »."""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rapidfuzz import fuzz  # noqa: E402

from app import dosage_check  # noqa: E402
from app.extraction import brand_key, norm, same  # noqa: E402

FIELDS = ("dosage", "posologie", "frequence", "duree")
NAME_MIN = 85


def _truth_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]
    return [r for r in rows if r.get("image") and r.get("medicament")]


def _item_values(it):
    f = it["fields"]
    text = " ".join(t for t in (it.get("ocr_text") or {}).values() if t) if isinstance(it.get("ocr_text"), dict) else str(it.get("ocr_text") or "")
    strengths = dosage_check.parse_strengths(text) or dosage_check.parse_strengths(it.get("nom") or "")
    return {"dosage": dosage_check._fmt(strengths[0]) if strengths else "",
            "posologie": f["dose"]["value"] or "", "frequence": f["frequence"]["value"] or "", "duree": f["duree"]["value"] or ""}


def _field_status(it, field):
    if field == "dosage":
        dc = (it.get("dosage_check") or {}).get("status")
        return "ok" if dc in (None, dosage_check.COHERENTE) else "uncertain"
    return it["fields"]["dose" if field == "posologie" else field]["status"]


def _equal(field, truth, read):
    if not truth:
        return not read or str(read).startswith("?")
    if field == "dosage":
        a, b = dosage_check.parse_strengths(truth), dosage_check.parse_strengths(read)
        return bool(a) and a == b[:1]
    return same(truth, read)


def compare(truth, items, detail=None):
    """truth : lignes de vérité terrain d'UNE image ; items : sortie du pipeline pour cette image.
    Renvoie (lignes de résultat par médicament et par champ, médicaments en trop)."""
    rows, used = [], set()
    for t in truth:
        best, score = None, 0
        for i, it in enumerate(items):
            if i in used:
                continue
            names = [it.get("nom") or "", it.get("nom_lu") or ""]
            s = max(fuzz.ratio(norm(brand_key(t["medicament"])), norm(brand_key(n))) for n in names)
            if s > score:
                best, score = i, s
        if best is None or score < NAME_MIN:
            rows.append({"image": t["image"], "medicament": t["medicament"], "trouve": False, "champ": "", "ok": False,
                         "silencieuse": False, "verite": "", "lu": "", "statut": ""})
            continue
        used.add(best)
        it, vals = items[best], _item_values(items[best])
        for fld in FIELDS:
            ok = _equal(fld, t.get(fld, ""), vals[fld])
            status = _field_status(it, fld)
            rows.append({"image": t["image"], "medicament": t["medicament"], "trouve": True, "champ": fld, "ok": ok,
                         "silencieuse": (not ok) and status == "ok" and not it.get("a_confirmer"),
                         "verite": t.get(fld, ""), "lu": vals[fld], "statut": status})
    extras = [items[i].get("nom") or items[i].get("nom_lu") for i in range(len(items)) if i not in used]
    if detail is not None:      # de quoi analyser chaque élément en trop : ce que l'OCR a lu et le statut du nom
        for i in range(len(items)):
            if i not in used:
                it = items[i]
                detail.append({"image": truth[0]["image"] if truth else "", "nom": it.get("nom") or "", "nom_lu": it.get("nom_lu") or "",
                               "statut_nom": ((it.get("fields") or {}).get("nom") or {}).get("status", ""),
                               "texte_trocr": (it.get("ocr_text") or {}).get("trocr") or "",
                               "texte_easyocr": (it.get("ocr_text") or {}).get("easyocr") or ""})
    return rows, extras


def summarize(rows, extras_total, n_images):
    meds = {(r["image"], r["medicament"]) for r in rows}
    found = {(r["image"], r["medicament"]) for r in rows if r["trouve"]}
    out = {"images": n_images, "medicaments_attendus": len(meds), "medicaments_retrouves": len(found),
           "taux_retrouves": round(len(found) / len(meds), 4) if meds else None, "medicaments_en_trop": extras_total, "champs": {}}
    for fld in FIELDS:
        sel = [r for r in rows if r["champ"] == fld]
        if sel:
            bad = [r for r in sel if not r["ok"]]
            out["champs"][fld] = {"n": len(sel), "exact": round(sum(r["ok"] for r in sel) / len(sel), 4),
                                  "erreurs": len(bad), "erreurs_signalees": sum(not r["silencieuse"] for r in bad),
                                  "erreurs_silencieuses": sum(r["silencieuse"] for r in bad)}
    out["erreurs_silencieuses_total"] = sum(c["erreurs_silencieuses"] for c in out["champs"].values())
    return out


_MATCHER = {"ok": False}


def run_pipeline(path):
    import cv2

    from app.services import catalog, scan_pipeline
    if not _MATCHER["ok"]:
        _MATCHER["ok"] = bool(catalog.reload_matcher_from_db())   # reconnaissance identique à l'application (produits ANMPS/BDPM inclus)
    img = cv2.imread(str(path))
    if img is None:
        raise SystemExit(f"Image illisible : {path}")
    return scan_pipeline.analyze_page(img)["items"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--images", required=True)
    ap.add_argument("--truth", required=True)
    ap.add_argument("--out", default="../results/eval_reelles")
    ap.add_argument("--items-json", help="sortie déjà calculée du pipeline {image: [items]} (évite de relancer l'OCR)")
    a = ap.parse_args()
    truth = _truth_rows(a.truth)
    by_img = {}
    for r in truth:
        by_img.setdefault(r["image"], []).append(r)
    cached = json.loads(Path(a.items_json).read_text(encoding="utf-8")) if a.items_json else {}
    rows, extras, extras_detail = [], [], []
    for img, tr in sorted(by_img.items()):
        items = cached[img] if img in cached else run_pipeline(Path(a.images) / img)
        r, e = compare(tr, items, extras_detail)
        rows += r
        extras += e
        print(f"{img}: {sum(x['trouve'] for x in r if x['champ'] == 'dosage')}/{len(tr)} médicaments retrouvés")
    summ = summarize(rows, len(extras), len(by_img))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(str(out) + "_detail.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["image"])
        w.writeheader()
        w.writerows(rows)
    with open(str(out) + "_en_trop.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["image", "nom", "nom_lu", "statut_nom", "texte_trocr", "texte_easyocr"])
        w.writeheader()
        w.writerows(extras_detail)
    Path(str(out) + "_resume.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=2))
    print("Détail :", str(out) + "_detail.csv")
    for d in extras_detail:
        print(f"En trop : {d['image']} | nom={d['nom'] or '-'} | lu={d['nom_lu'] or '-'} | statut={d['statut_nom']} | TrOCR={d['texte_trocr'][:50]!r} | EasyOCR={d['texte_easyocr'][:50]!r}")


if __name__ == "__main__":
    main()
