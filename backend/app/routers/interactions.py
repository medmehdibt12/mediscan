from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import interaction_service as svc
from .deps import current_user

router = APIRouter(tags=["interactions"])


def _mine(db, user):
    return db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all()


@router.get("/interactions/analysis")
def analysis(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Alertes sur les médicaments confirmés : doublons, interactions documentées, doses maximales, allergies."""
    return svc.analyze_user(user, _mine(db, user))


@router.get("/interactions/graph")
def graph(scope: str = Query("mine", pattern="^(mine|all)$"), severity: list[str] | None = Query(None),
          q: str | None = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    only = {m.dci.strip().lower() for m in _mine(db, user)} if scope == "mine" else None
    return svc.build_graph(db, only, severity, q)
