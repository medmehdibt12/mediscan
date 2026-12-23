from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core.config import get_settings
from ..core.limiteur import connexions
from ..core.security import DUMMY_HASH, create_access_token, hash_password, verify_password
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
def login(body: schemas.LoginIn, request: Request, db: Session = Depends(get_db)):
    s, email = get_settings(), body.email.lower()
    ip = request.client.host if request.client else "?"
    # Compte ET adresse : quelqu'un d'autre ne peut pas bloquer votre compte en se trompant exprès depuis chez lui.
    par_compte, par_ip = f"compte:{email}|{ip}", f"ip:{ip}"
    fenetre = s.login_window_minutes * 60
    attente = connexions.reserver(par_compte, s.login_max_attempts, fenetre) or connexions.reserver(par_ip, s.login_max_attempts_ip, fenetre)
    if attente:
        minutes = -(-attente // 60)
        raise HTTPException(429, f"Trop d'essais de connexion. Réessayez dans {minutes} minute{'s' if minutes > 1 else ''}.",
                            headers={"Retry-After": str(attente)})
    user = db.query(models.User).filter_by(email=email).first()
    # même message ET même durée pour e-mail inconnu et mauvais mot de passe : on ne révèle pas quels comptes existent
    if not verify_password(body.password, user.hashed_password if user else DUMMY_HASH) or user is None:
        raise HTTPException(401, "E-mail ou mot de passe incorrect.")
    connexions.oublier(par_compte)
    connexions.rendre(par_ip)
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
