from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core.security import create_access_token, hash_password, verify_password
from ..database import get_db
from ..services import scan_service
from .deps import current_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=schemas.TokenOut, status_code=201)
def register(body: schemas.RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(models.User).filter_by(email=email).first():
        raise HTTPException(409, "Un compte existe déjà avec cet e-mail.")
    user = models.User(email=email, hashed_password=hash_password(body.password), full_name=body.full_name,
                       consent_version=schemas.CONSENT_VERSION, consent_at=datetime.utcnow())
    db.add(user)
    db.commit()
    return schemas.TokenOut(access_token=create_access_token(user.id))


@router.post("/login", response_model=schemas.TokenOut)
def login(body: schemas.LoginIn, db: Session = Depends(get_db)):
    user = db.query(models.User).filter_by(email=body.email.lower()).first()
    # même message pour e-mail inconnu et mauvais mot de passe : on ne révèle pas quels comptes existent
    if user is None or not verify_password(body.password, user.hashed_password):
        raise HTTPException(401, "E-mail ou mot de passe incorrect.")
    return schemas.TokenOut(access_token=create_access_token(user.id))


@router.get("/me", response_model=schemas.UserOut)
def me(user: models.User = Depends(current_user)):
    return user


@router.patch("/me", response_model=schemas.UserOut)
def update_me(body: schemas.SettingsIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(user, k, v)
    db.commit()
    db.refresh(user)
    return user


@router.get("/me/export")
def export_me(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Portabilité des données : tout ce que MediScan conserve sur l'utilisateur."""
    meds = db.query(models.UserMedication).filter_by(user_id=user.id).all()
    scans = db.query(models.ScanSession).filter_by(user_id=user.id).all()
    return {
        "user": schemas.UserOut.model_validate(user).model_dump(),
        "medications": [{"id": m.id, "drug_name": m.drug_name, "dose": m.dose, "frequence": m.frequence,
                         "duree": m.duree, "start_date": m.start_date.isoformat(), "active": m.active} for m in meds],
        "scans": [scan_service.serialize_scan(s, with_ocr=True) for s in scans],
    }


@router.delete("/me", status_code=204)
def delete_me(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Droit à l'effacement : supprime le compte et toutes ses données (cascade)."""
    db.delete(user)
    db.commit()
