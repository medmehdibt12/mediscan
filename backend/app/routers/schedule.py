from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import schedule_service as svc
from .deps import current_user

router = APIRouter(tags=["scheduler"])


def _active(db, user):
    return db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all()


@router.get("/schedule")
def schedule(view: str = Query("day", pattern="^(day|week|month)$"), day: date | None = None,
             user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return svc.get_schedule(user, _active(db, user), view, day or date.today())


@router.get("/schedule/timeline")
def timeline(day: date | None = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return svc.timeline(db.query(models.UserMedication).filter_by(user_id=user.id).all(), day or date.today())


@router.get("/notifications/upcoming")
def upcoming(now: datetime | None = None, hours: int = Query(24, ge=1, le=72),
             user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Rappels à venir (heure locale du client si `now` est fourni). Les apps mobiles s'en servent pour
    programmer leurs notifications locales."""
    return {"enabled": user.notify_enabled, "reminders": svc.upcoming_reminders(user, _active(db, user), now or datetime.now(), hours)}
