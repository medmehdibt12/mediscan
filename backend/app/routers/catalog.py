"""Propositions de catalogue : un médicament absent peut être CHERCHÉ dans une source, jamais ajouté sans validation.

Utilisateur : /catalog/lookup, voir ses propositions, les soumettre.
Relecteur (role reviewer/admin, attribué en local avec `python -m tools.set_role`, jamais par l'API) : valider, rejeter,
consulter le journal."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core.config import get_settings
from ..database import get_db
from ..services import catalog_review as review
from ..services.reference_sources import get_sources
from .deps import current_user

router = APIRouter(prefix="/catalog", tags=["catalogue"])

NOTICE = ("Proposition issue d'une source documentaire, pas une information médicalement vérifiée : "
          "elle n'entre au catalogue qu'après validation par un relecteur habilité.")


def reviewer(user: models.User = Depends(current_user)) -> models.User:
    if not review.is_reviewer(user):
        raise HTTPException(403, "Réservé aux relecteurs habilités.")
    return user


@router.get("/sources")
def sources(_user: models.User = Depends(current_user)):
    return [{"name": s.name, "disponible": s.available(), "version": s.version()} for s in get_sources(get_settings())]


@router.post("/lookup")
def lookup(body: schemas.LookupIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    item, query, ocr_text = None, body.query, None
    if body.scan_item_id is not None:
        item = (db.query(models.ExtractedMedication).join(models.ScanSession)
                .filter(models.ExtractedMedication.id == body.scan_item_id, models.ScanSession.user_id == user.id).first())
        if item is None:
            raise HTTPException(404, "Médicament de scan introuvable.")
        ocr_text = item.nom_lu
        query = query or item.nom_lu
    if not query:
        raise HTTPException(422, "Indiquez un nom à chercher ou un scan_item_id.")
    out = review.lookup(db, user, get_sources(get_settings()), query, item.id if item else None, ocr_text)
    return {**out, "proposals": [schemas.ProposalOut.model_validate(p) for p in out["proposals"]], "avertissement": NOTICE}


@router.get("/proposals", response_model=list[schemas.ProposalOut])
def proposals(status: str | None = None, mine: bool = False, user: models.User = Depends(current_user),
              db: Session = Depends(get_db)):
    if status is not None and status not in review.STATUSES:
        raise HTTPException(422, f"Statut inconnu : {', '.join(review.STATUSES)}.")
    q = db.query(models.CatalogProposal)
    if mine or not review.is_reviewer(user):
        q = q.filter(models.CatalogProposal.created_by == user.id)
    if status:
        q = q.filter(models.CatalogProposal.status == status)
    return q.order_by(models.CatalogProposal.id.desc()).limit(200).all()


@router.get("/proposals/{pid}", response_model=schemas.ProposalOut)
def proposal(pid: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return review.get(db, user, pid)


@router.post("/proposals/{pid}/submit", response_model=schemas.ProposalOut)
def submit(pid: int, body: schemas.SubmitIn | None = None, user: models.User = Depends(current_user),
           db: Session = Depends(get_db)):
    return review.submit(db, user, pid, body.note if body else None)


@router.post("/proposals/{pid}/approve")
def approve(pid: int, body: schemas.ApproveIn, user: models.User = Depends(reviewer), db: Session = Depends(get_db)):
    p, drug, covered = review.approve(db, user, pid, body.model_dump(exclude={"note"}), body.note)
    msg = (f"{covered} interaction(s) documentée(s) pour la DCI « {drug.dci} »." if covered else
           f"Aucune interaction documentée pour « {drug.dci} » : cela ne veut pas dire qu'il n'y a pas de risque, "
           "la base d'interactions ne couvre pas cette substance.")
    return {"proposal": schemas.ProposalOut.model_validate(p),
            "drug": {"id": drug.id, "brand_name": drug.brand_name, "dci": drug.dci, "strength": drug.strength,
                     "form": drug.form},
            "interactions_documentees": covered, "message": msg}


@router.post("/proposals/{pid}/reject", response_model=schemas.ProposalOut)
def reject(pid: int, body: schemas.RejectIn, user: models.User = Depends(reviewer), db: Session = Depends(get_db)):
    return review.reject(db, user, pid, body.note)


@router.get("/audit")
def audit(limit: int = 100, _user: models.User = Depends(reviewer), db: Session = Depends(get_db)):
    rows = db.query(models.CatalogAuditLog).order_by(models.CatalogAuditLog.id.desc()).limit(min(max(limit, 1), 500)).all()
    return [{"id": r.id, "at": r.at, "action": r.action, "actor_id": r.actor_id, "proposal_id": r.proposal_id,
             "drug_id": r.drug_id, "before": r.before, "after": r.after, "note": r.note} for r in rows]
