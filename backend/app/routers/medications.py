from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..services import catalog, substances
from .deps import current_user

router = APIRouter(tags=["medications"])


def _out(m: models.UserMedication, db: Session) -> dict:
    # catalogue : base vérifiée ; substance / partiel : interactions contrôlées par substance ; aucun : rien n'a pu être contrôlé
    info = None if m.catalog_status == "catalogue" else substances.du_medicament(db, m)
    return {"id": m.id, "drug_name": m.drug_name, "dci": m.dci, "dose": m.dose, "frequence": m.frequence,
            "duree": m.duree, "start_date": m.start_date.isoformat(), "active": m.active, "scan_id": m.scan_id,
            "verifie": m.catalog_status == "catalogue",
            "controle": "catalogue" if m.catalog_status == "catalogue" else substances.etat(info),
            "substances": (info or {}).get("substances") or []}


def _own(db, user, med_id) -> models.UserMedication:
    m = db.get(models.UserMedication, med_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(404, "Médicament introuvable.")
    return m


@router.get("/medications")
def list_medications(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return [_out(m, db) for m in db.query(models.UserMedication).filter_by(user_id=user.id).order_by(models.UserMedication.id)]


@router.patch("/medications/{med_id}")
def patch_medication(med_id: int, body: schemas.MedicationPatch, user: models.User = Depends(current_user),
                     db: Session = Depends(get_db)):
    m = _own(db, user, med_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    db.commit()
    return _out(m, db)


@router.delete("/medications/{med_id}", status_code=204)
def delete_medication(med_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own(db, user, med_id))
    db.commit()


@router.get("/medications/search/catalog")
def search_catalog(q: str | None = None, db: Session = Depends(get_db)):
    """Recherche par nom commercial ou DCI (accents ignorés), pour choisir un médicament à la correction."""
    return [{"id": d.id, "brand_name": d.brand_name, "dci": d.dci, "strength": d.strength, "form": d.form,
             "therapeutic_class": d.therapeutic_class} for d in catalog.search(db, q)]
