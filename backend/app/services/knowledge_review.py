"""Validation humaine des données médicales critiques avant leur publication.

Une donnée créée par un enrichissement automatique arrive en `pending_review` et n'alimente AUCUNE analyse tant qu'un relecteur
(rôle reviewer ou admin, attribué en local avec `python -m tools.set_role`) ne l'a pas validée."""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..models_knowledge import PENDING, REJECTED, VALIDATED
from .catalog_review import is_reviewer

TABLES = {"substances": models.Substance, "products": models.Product, "interactions": models.InteractionRecord,
          "families": models.SubstanceFamily, "facts": models.KnowledgeFact}


def require_reviewer(user: models.User) -> None:
    if not is_reviewer(user):
        raise HTTPException(403, "Réservé aux relecteurs.")


def pending(db: Session) -> dict:
    out = {}
    for name, model in TABLES.items():
        rows = db.query(model).filter_by(validation_status=PENDING).order_by(model.id).limit(100).all()
        out[name] = [{"id": r.id, "label": getattr(r, "name", None) or getattr(r, "description", None) or getattr(r, "text", None),
                      "source_id": r.source_id, "external_id": r.external_id} for r in rows]
    return out


def decide(db: Session, user: models.User, table: str, rid: int, decision: str) -> dict:
    model = TABLES.get(table)
    row = db.get(model, rid) if model else None
    if row is None:
        raise LookupError(table)
    row.validation_status = VALIDATED if decision == "validate" else REJECTED
    row.validated_by, row.validated_at = user.id, datetime.now()
    db.commit()
    return {"table": table, "id": rid, "validation_status": row.validation_status}
