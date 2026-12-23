from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core.config import get_settings
from ..core.limiteur_durable import LimiteurDurable
from ..core.security import DUMMY_HASH, create_access_token, hash_password, verify_password
from ..database import SessionLocal, get_db
from ..services import scan_service
from .deps import current_user

router = APIRouter(prefix="/auth", tags=["auth"])
connexions = LimiteurDurable(SessionLocal, models.LoginAttempt)

# Même phrase quelle que soit la raison du refus. Sans envoi d'e-mail de confirmation, un refus d'inscription laisse encore deviner qu'une
# adresse est déjà utilisée : la limite par adresse réseau empêche d'en tester une longue liste, elle ne cache pas une réponse isolée.
INSCRIPTION_REFUSEE = "Nous n'avons pas pu créer ce compte. Si vous en avez déjà un avec cette adresse, connectez-vous."


def _minutes(attente: int) -> str:
    m = -(-attente // 60)
    return f"{m} minute{'s' if m > 1 else ''}"


def _adresse(request: Request) -> str:
    return request.client.host if request.client else "?"


@router.post("/register", response_model=schemas.TokenOut, status_code=201)
def register(body: schemas.RegisterIn, request: Request, db: Session = Depends(get_db)):
    s, email = get_settings(), body.email.lower()
    attente = connexions.reserver(f"inscription:{_adresse(request)}", s.register_max_attempts_ip, s.register_window_minutes * 60)
    if attente:
        raise HTTPException(429, f"Trop de demandes de création de compte. Réessayez dans {_minutes(attente)}.",
                            headers={"Retry-After": str(attente)})
    if db.query(models.User).filter_by(email=email).first():
        raise HTTPException(409, INSCRIPTION_REFUSEE)
    user = models.User(email=email, hashed_password=hash_password(body.password), full_name=body.full_name,
                       consent_version=schemas.CONSENT_VERSION, consent_at=datetime.utcnow())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:                  # deux demandes au même instant pour la même adresse
        db.rollback()
        raise HTTPException(409, INSCRIPTION_REFUSEE)
    return schemas.TokenOut(access_token=create_access_token(user.id))


@router.post("/login", response_model=schemas.TokenOut)
def login(body: schemas.LoginIn, request: Request, db: Session = Depends(get_db)):
    s, email = get_settings(), body.email.lower()
    ip = _adresse(request)
    # Compte ET adresse : quelqu'un d'autre ne peut pas bloquer votre compte en se trompant exprès depuis chez lui.
    par_compte, par_ip = f"compte:{email}|{ip}", f"ip:{ip}"
    fenetre = s.login_window_minutes * 60
    attente = connexions.reserver(par_compte, s.login_max_attempts, fenetre) or connexions.reserver(par_ip, s.login_max_attempts_ip, fenetre)
    if attente:
        raise HTTPException(429, f"Trop d'essais de connexion. Réessayez dans {_minutes(attente)}.",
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
