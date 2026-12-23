"""Persistance des scans, corrections, confirmation et rapport. La confirmation est TOUJOURS explicite."""
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from .. import extraction
from ..extraction import FIELDS
from . import catalog, products

DISCLAIMER = (
    "MediScan est une aide à la décision : il ne remplace ni un médecin ni un pharmacien. "
    "En cas de doute, demandez conseil à un professionnel de santé."
)


def create_scan(db: Session, user: models.User, result: dict) -> models.ScanSession:
    products.annotate_items(db, user, result["items"])          # rapproche des produits personnels de l'utilisateur
    scan = models.ScanSession(
        user_id=user.id, status="needs_review", engine=result["engine"],
        page_count=len(result["quality"]), quality=result["quality"], ocr_lines=result["ocr"])
    for pos, it in enumerate(result["items"]):
        scan.items.append(models.ExtractedMedication(
            position=pos, nom_lu=it["nom_lu"], drug_name=it["nom"], match_score=it["score"],
            a_confirmer=it["a_confirmer"], note=it["note"],
            fields={**it["fields"], "_ocr_text": it["ocr_text"], "_page": it.get("page", 1), "_hints": it.get("hints") or [],
                    "_dosage": it.get("dosage_check")},
            candidates=it["candidates"]))
    for lg in result["logs"]:
        scan.logs.append(models.ProcessingLog(**lg))
    db.add(scan)
    db.commit()
    db.refresh(scan)
    return scan


def effective(item: models.ExtractedMedication) -> dict:
    """Valeurs retenues : la correction de l'utilisateur prime sur la lecture automatique."""
    c = item.corrections or {}
    out = {"drug_name": c.get("drug_name") or item.drug_name, "perso": bool(c.get("perso"))}
    for f in FIELDS:
        out[f] = c[f] if f in c else item.fields.get(f, {}).get("value")
    return out


def serialize_item(item: models.ExtractedMedication) -> dict:
    fields = {k: v for k, v in item.fields.items() if not k.startswith("_")}
    return {
        "id": item.id, "position": item.position, "page": item.fields.get("_page", 1),
        "nom_lu": item.nom_lu, "drug_name": item.drug_name, "match_score": item.match_score,
        "a_confirmer": item.a_confirmer, "note": item.note, "status": item.status,
        "fields": fields, "ocr_text": item.fields.get("_ocr_text"), "hints": item.fields.get("_hints", []),
        "dosage_check": item.fields.get("_dosage"),
        "candidates": item.candidates, "corrections": item.corrections, "effective": effective(item),
    }


def serialize_scan(scan: models.ScanSession, with_ocr: bool = False) -> dict:
    out = {
        "id": scan.id, "status": scan.status, "engine": scan.engine, "page_count": scan.page_count,
        "quality": scan.quality, "created_at": scan.created_at.isoformat(),
        "confirmed_at": scan.confirmed_at.isoformat() if scan.confirmed_at else None,
        "items": [serialize_item(i) for i in scan.items],
        "avertissement": DISCLAIMER, "necessite_confirmation": scan.status != "confirmed",
    }
    out["timings"] = [{"stage": l.stage, "engine": l.engine, "duration_ms": l.duration_ms, "ok": l.ok} for l in scan.logs]
    if with_ocr:
        out["ocr_lines"] = scan.ocr_lines
    return out


def resume_scan(scan: models.ScanSession) -> dict:
    """Une ligne de l'historique. Un nom non confirmé est signalé comme tel : c'est une lecture, pas une information sûre."""
    noms = [{"nom": effective(i)["drug_name"] or i.nom_lu, "confirme": i.status == "confirmed"}
            for i in scan.items if i.status != "rejected" and (effective(i)["drug_name"] or i.nom_lu)]
    n = {s: sum(1 for i in scan.items if i.status == s) for s in ("confirmed", "rejected")}
    return {
        "id": scan.id, "status": scan.status, "created_at": scan.created_at.isoformat(), "items": len(scan.items),
        "confirmed_at": scan.confirmed_at.isoformat() if scan.confirmed_at else None, "page_count": scan.page_count,
        "medicaments": noms, "confirmes": n["confirmed"], "ecartes": n["rejected"],
        "a_verifier": 0 if scan.status == "confirmed" else len(scan.items) - n["confirmed"] - n["rejected"],
    }


def traitement_issu(db: Session, user: models.User, scan: models.ScanSession) -> list[dict]:
    """Médicaments de la liste actuelle de l'utilisateur ajoutés depuis cette ordonnance (il a pu les modifier ou les supprimer ensuite)."""
    meds = db.query(models.UserMedication).filter_by(user_id=user.id, scan_id=scan.id).order_by(models.UserMedication.id).all()
    return [{"id": m.id, "drug_name": m.drug_name, "dose": m.dose, "frequence": m.frequence, "duree": m.duree, "active": m.active}
            for m in meds]


def get_owned_scan(db: Session, user: models.User, scan_id: int) -> models.ScanSession:
    scan = db.get(models.ScanSession, scan_id)
    if scan is None or scan.user_id != user.id:      # 404 aussi pour un scan d'autrui : on ne révèle rien
        raise HTTPException(404, "Scan introuvable.")
    return scan


def _get_item(scan: models.ScanSession, item_id: int) -> models.ExtractedMedication:
    for it in scan.items:
        if it.id == item_id:
            return it
    raise HTTPException(404, "Médicament introuvable dans ce scan.")


def _clean(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if not v or v.startswith("?") else v


def correct_item(db: Session, user: models.User, scan, item_id: int, payload) -> models.ExtractedMedication:
    if scan.status == "confirmed":
        raise HTTPException(409, "Scan déjà confirmé.")
    item = _get_item(scan, item_id)
    if item.status == "confirmed":
        raise HTTPException(409, "Médicament déjà confirmé.")
    changes = payload.model_dump(exclude_unset=True)
    corr = dict(item.corrections or {})
    if changes.get("custom_name"):
        # produit hors catalogue : l'utilisateur le nomme lui-même ; il est enregistré dans SES produits, non vérifié
        if catalog.get_drug(db, changes["custom_name"]) is not None:
            raise HTTPException(422, "Ce nom existe déjà dans la base : choisissez-le dans les propositions.")
        prod = products.create_product(db, user, changes["custom_name"], changes.get("category") or "autre",
                                       changes.get("composition"), source="ordonnance")
        corr["drug_name"], corr["perso"] = prod.name, True
    elif "drug_name" in changes and changes["drug_name"]:
        if catalog.get_drug(db, changes["drug_name"]) is not None:
            corr["drug_name"] = changes["drug_name"]
            corr.pop("perso", None)
        elif products.get_product(db, user, changes["drug_name"]) is not None:
            corr["drug_name"] = products.get_product(db, user, changes["drug_name"]).name
            corr["perso"] = True
        elif changes["drug_name"] in extraction.LEXIQUE_SEUL:
            # marque reconnue mais hors base (proposée parmi les noms proches) : enregistrée comme produit personnel, non vérifié
            prod = products.create_product(db, user, changes["drug_name"], "autre", None, source="ordonnance")
            corr["drug_name"], corr["perso"] = prod.name, True
        else:
            raise HTTPException(422, "Ce médicament n'existe pas dans la base : choisissez un nom proposé, "
                                     "ou enregistrez-le comme produit personnel (custom_name).")
    for f in FIELDS:
        if f in changes:
            corr[f] = _clean(changes[f])
    if changes.get("reject"):
        item.status = "rejected"
    elif corr != (item.corrections or {}):
        item.status = "corrected"
    item.corrections = corr
    db.commit()
    db.refresh(item)
    return item


def confirm_items(db: Session, user: models.User, scan, item_ids: list[int], start: date | None):
    if scan.status == "confirmed":
        raise HTTPException(409, "Scan déjà confirmé.")
    created = []
    for iid in item_ids:
        item = _get_item(scan, iid)
        if item.status in ("confirmed", "rejected"):
            raise HTTPException(409, f"Le médicament {iid} est déjà traité.")
        eff = effective(item)
        drug = catalog.get_drug(db, eff["drug_name"]) if eff["drug_name"] else None
        prod = None if drug is not None or not eff["drug_name"] else products.get_product(db, user, eff["drug_name"])
        if drug is None and prod is None:
            raise HTTPException(422, f"Médicament {iid} : le nom n'est pas reconnu, choisissez-le "
                                     "(ou enregistrez-le comme produit personnel) avant de confirmer.")
        # produit personnel : « dci » = composition saisie si elle existe (jamais inventée), sinon le nom ; aucune donnée d'interaction
        med = models.UserMedication(
            user_id=user.id, scan_id=scan.id,
            drug_name=drug.brand_name if drug else prod.name,
            dci=drug.dci.strip().lower() if drug else (prod.composition or prod.name).strip().lower()[:255],
            catalog_status="catalogue" if drug else "personnel",
            dose=eff["dose"], frequence=eff["frequence"], duree=eff["duree"], start_date=start or date.today())
        db.add(med)
        item.status = "confirmed"
        created.append(med)
    if all(i.status in ("confirmed", "rejected") for i in scan.items):
        scan.status, scan.confirmed_at = "confirmed", datetime.utcnow()
    db.commit()
    for m in created:
        db.refresh(m)
    return created


def build_report(scan: models.ScanSession) -> dict:
    items = [serialize_item(i) for i in scan.items]
    uncertain, missing = [], []
    for it in items:
        for f, info in it["fields"].items():
            if info["status"] in ("conflict", "uncertain", "to_choose"):
                uncertain.append({"item_id": it["id"], "champ": f, "statut": info["status"],
                                  "conflits": info.get("conflicts")})
            elif info["status"] in ("missing", "hors_base"):
                missing.append({"item_id": it["id"], "champ": f})
        if it["drug_name"] is None and not any(m["item_id"] == it["id"] and m["champ"] == "nom" for m in missing) \
                and not any(u["item_id"] == it["id"] and u["champ"] == "nom" for u in uncertain):
            missing.append({"item_id": it["id"], "champ": "nom"})
    verif = {s: sum(1 for i in items if i["status"] == s) for s in ("pending", "corrected", "confirmed", "rejected")}
    ocr = scan.ocr_lines or {}
    engines = (["easyocr"] if ocr.get("easyocr") else []) + (["trocr"] if ocr.get("trocr") else [])
    return {
        "scan_id": scan.id, "statut_document": scan.status, "moteurs_ocr": engines,
        "qualite_image": scan.quality, "entrees_detectees": len(items),
        "informations_extraites": [
            {"id": i["id"], "nom_lu": i["nom_lu"], "nom_base": i["drug_name"], "valeurs": i["effective"]} for i in items],
        "champs_incertains": uncertain, "informations_manquantes": missing,
        "corrections_utilisateur": {i["id"]: i["corrections"] for i in items if i["corrections"]},
        "verification": verif, "avertissement": DISCLAIMER,
    }
