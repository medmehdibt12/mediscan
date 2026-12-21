"""Connaissances pharmaceutiques, profil de santé, allergies et analyse comparative."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import allergy_service, medication_service
from ..services import knowledge_review as review
from ..services import knowledge_service as ks
from .deps import current_user

router = APIRouter(tags=["connaissances"])


# ---------- Connaissances ----------

@router.get("/knowledge/search")
def search(q: str = Query(min_length=2, max_length=80), limit: int = Query(20, ge=1, le=50),
           _user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    k = ks.key(q)
    usable = models.USABLE
    prods = (db.query(models.Product).filter(models.Product.key.contains(k), models.Product.validation_status.in_(usable))
             .order_by(models.Product.name).limit(limit).all())
    subs = (db.query(models.Substance).filter(models.Substance.key.contains(k), models.Substance.validation_status.in_(usable))
            .order_by(models.Substance.name).limit(limit).all())
    alias_ids = {a.substance_id for a in db.query(models.SubstanceAlias).filter(models.SubstanceAlias.alias_key.contains(k)).limit(limit)}
    subs += [s for s in db.query(models.Substance).filter(models.Substance.id.in_(alias_ids)).all() if s not in subs]
    return {"products": [{"id": p.id, "name": p.name, "form": p.form, "strength": p.strength, "country": p.country} for p in prods],
            "substances": [{"id": s.id, "name": s.name, "name_en": s.name_en} for s in subs[:limit]],
            "found": bool(prods or subs),
            "message": None if prods or subs else "Non trouvé dans la base locale."}


@router.get("/knowledge/products/{pid}")
def product(pid: int, _user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(models.Product, pid)
    if p is None or p.validation_status not in models.USABLE:
        raise HTTPException(404, "Médicament introuvable.")
    return ks.product_card(db, p)


@router.get("/knowledge/sources")
def sources(_user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"code": s.code, "name": s.name, "country": s.country, "reliability": s.reliability, "url": s.url, "notes": s.notes}
            for s in db.query(models.RefSource).order_by(models.RefSource.code).all()]


@router.get("/knowledge/stats")
def stats(_user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Effectifs réels de la base : alimente l'AI Laboratory et la page de transparence."""
    def by(col, model):
        from sqlalchemy import func
        return dict(db.query(col, func.count()).group_by(col).all())
    return {"substances": db.query(models.Substance).count(), "products": db.query(models.Product).count(),
            "families": db.query(models.SubstanceFamily).count(), "interaction_records": db.query(models.InteractionRecord).count(),
            "facts": db.query(models.KnowledgeFact).count(),
            "products_by_country": {str(k): v for k, v in by(models.Product.country, models.Product).items()},
            "interactions_by_level": by(models.InteractionRecord.level, models.InteractionRecord),
            "validation": by(models.Product.validation_status, models.Product)}


# ---------- Relecture humaine (rôle reviewer) ----------

@router.get("/knowledge/review")
def pending(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    review.require_reviewer(user)
    return review.pending(db)


class Decision(BaseModel):
    decision: str = Field(pattern="^(validate|reject)$")


@router.post("/knowledge/review/{table}/{rid}")
def decide(table: str, rid: int, body: Decision, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    review.require_reviewer(user)
    try:
        return review.decide(db, user, table, rid, body.decision)
    except LookupError:
        raise HTTPException(404, "Élément introuvable.")


# ---------- Synchronisation des sources (relecteurs / administrateurs) ----------

class EnrichIn(BaseModel):
    limit: int = Field(20, ge=1, le=200)


@router.post("/knowledge/sync/enrich", status_code=202)
def start_enrich(body: EnrichIn, user: models.User = Depends(current_user)):
    """Lance un enrichissement en arrière-plan (non bloquant). 409 si un enrichissement est déjà en cours."""
    review.require_reviewer(user)
    from ..database import SessionLocal
    from ..services import enrichment_service
    if not enrichment_service.start_background(SessionLocal, body.limit):
        raise HTTPException(409, "Un enrichissement est déjà en cours.")
    return {"started": True, "limit": body.limit}


@router.get("/knowledge/sync/status")
def sync_status(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    review.require_reviewer(user)
    from sqlalchemy import func
    from ..services import enrichment_service
    runs = db.query(models.SyncRun).order_by(models.SyncRun.id.desc()).limit(10).all()
    facts = (db.query(models.RefSource.code, models.KnowledgeFact.kind, func.count()).join(models.KnowledgeFact, models.KnowledgeFact.source_id == models.RefSource.id)
             .group_by(models.RefSource.code, models.KnowledgeFact.kind).all())
    return {"running": enrichment_service._LOCK.locked(),
            "runs": [{"id": r.id, "kind": r.kind, "status": r.status, "started_at": r.started_at.isoformat(timespec="seconds"),
                      "finished_at": r.finished_at.isoformat(timespec="seconds") if r.finished_at else None,
                      "counts": (r.report or {}).get("counts")} for r in runs],
            "facts": [{"source": s, "kind": k, "count": n} for s, k, n in facts]}


# ---------- Profil de santé et allergies ----------

class ConsentIn(BaseModel):
    accept: bool
    pregnancy_status: str | None = Field(None, pattern="^(pregnant|breastfeeding|none)$")


class AllergyIn(BaseModel):
    kind: str = Field(pattern="^(substance|family|excipient|reaction_history)$")
    label: str = Field(min_length=2, max_length=160)
    reaction: str | None = Field(None, max_length=255)


def _profile_out(db, user):
    p = allergy_service.get_profile(db, user)
    return {"consent": p is not None, "consent_at": p.consent_at.isoformat(timespec="seconds") if p else None,
            "pregnancy_status": p.pregnancy_status if p else None,
            "allergies": [allergy_service.serialize(a, db) for a in allergy_service.list_allergies(db, user)],
            "legacy_allergies": list(user.allergies or []),
            "notice": "Ces informations sont privées : vous seul(e) y avez accès. Vous pouvez tout supprimer à tout moment.",
            "emergency": allergy_service.EMERGENCY}


@router.get("/health-profile")
def get_profile(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return _profile_out(db, user)


@router.put("/health-profile/consent")
def consent(body: ConsentIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    if not body.accept:
        raise HTTPException(400, "Le consentement doit être explicite pour enregistrer des données de santé.")
    allergy_service.give_consent(db, user, body.pregnancy_status)
    return _profile_out(db, user)


@router.delete("/health-profile")
def delete_profile(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return allergy_service.delete_everything(db, user)


@router.post("/allergies", status_code=201)
def add_allergy(body: AllergyIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        a = allergy_service.declare(db, user, body.kind, body.label, body.reaction)
    except allergy_service.ConsentRequired as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    return allergy_service.serialize(a, db)


@router.delete("/allergies/{aid}", status_code=204)
def delete_allergy(aid: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    if not allergy_service.remove(db, user, aid):
        raise HTTPException(404, "Allergie introuvable.")


# ---------- Analyse comparative ----------

class Item(BaseModel):
    product_id: int | None = None
    name: str | None = Field(None, max_length=160)


class CompareIn(BaseModel):
    items: list[Item] = Field(default_factory=list, max_length=medication_service.MAX_ITEMS)
    include_my_medications: bool = False


@router.post("/analysis/compare")
def compare(body: CompareIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    items = [i.model_dump(exclude_none=True) for i in body.items if i.product_id or (i.name and i.name.strip())]
    try:
        return medication_service.smart_analysis(db, user, items, body.include_my_medications)
    except ValueError as e:
        raise HTTPException(422, str(e))


# ---------- Assistant extractif avec sources ----------

class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=400)


@router.post("/knowledge/ask")
def ask(body: AskIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    from ..services import rag_service
    return rag_service.ask(db, user, body.question)
