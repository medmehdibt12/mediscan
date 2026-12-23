from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session, selectinload

from .. import models, schemas
from ..core.config import get_settings
from ..database import get_db
from ..services import llm_local, scan_pipeline, scan_service, upload
from .deps import current_user

router = APIRouter(prefix="/scans", tags=["scans"])


@router.post("", status_code=201)
def create_scan(file: UploadFile = File(...), moteur: str = "auto",
                user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Analyse une ordonnance (JPG, PNG ou PDF). L'image n'est jamais enregistrée ; rien n'est confirmé."""
    pages = upload.read_upload(file)
    llm_local.liberer(get_settings())                 # mémoire rendue à l'OCR ; le modèle est rechargé ensuite
    try:
        result = scan_pipeline.analyze_pages(pages, moteur)
    finally:
        llm_local.precharger(get_settings())
    return scan_service.serialize_scan(scan_service.create_scan(db, user, result))


@router.get("")
def list_scans(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = (db.query(models.ScanSession).options(selectinload(models.ScanSession.items))
            .filter_by(user_id=user.id).order_by(models.ScanSession.id.desc()).all())
    return [scan_service.resume_scan(s) for s in rows]


@router.get("/{scan_id}")
def get_scan(scan_id: int, with_ocr: bool = False, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    scan = scan_service.get_owned_scan(db, user, scan_id)
    return {**scan_service.serialize_scan(scan, with_ocr), "traitement": scan_service.traitement_issu(db, user, scan)}


@router.get("/{scan_id}/report")
def get_report(scan_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return scan_service.build_report(scan_service.get_owned_scan(db, user, scan_id))


@router.patch("/{scan_id}/items/{item_id}")
def correct_item(scan_id: int, item_id: int, body: schemas.ItemCorrection,
                 user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    scan = scan_service.get_owned_scan(db, user, scan_id)
    return scan_service.serialize_item(scan_service.correct_item(db, user, scan, item_id, body))


@router.post("/{scan_id}/confirm")
def confirm(scan_id: int, body: schemas.ConfirmIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Seul endroit qui ajoute des médicaments à la liste de l'utilisateur, et seulement ceux qu'il désigne."""
    scan = scan_service.get_owned_scan(db, user, scan_id)
    created = scan_service.confirm_items(db, user, scan, body.item_ids, body.start_date)
    return {"scan_status": scan.status, "medications": [
        {"id": m.id, "drug_name": m.drug_name, "dose": m.dose, "frequence": m.frequence, "duree": m.duree,
         "verifie": m.catalog_status == "catalogue"} for m in created]}


@router.delete("/{scan_id}", status_code=204)
def delete_scan(scan_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(scan_service.get_owned_scan(db, user, scan_id))
    db.commit()
