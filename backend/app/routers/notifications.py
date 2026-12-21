from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import notification_service as svc
from .deps import current_user

router = APIRouter(tags=["notifications"])


class ReadIn(BaseModel):
    keys: list[str] | None = Field(None, max_length=100, description="Clés à marquer comme lues ; vide = toutes les notifications actuelles")


@router.get("/notifications")
def list_notifications(now: datetime | None = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Notifications calculées sur les données réelles de l'utilisateur. `now` : heure locale du client (rappels de prise)."""
    items = svc.build(db, user, now)
    return {"items": items, "unread": sum(1 for i in items if not i["read"]),
            "unread_important": sum(1 for i in items if not i["read"] and i["important"])}


@router.post("/notifications/read")
def mark_read(body: ReadIn, now: datetime | None = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    keys = body.keys if body.keys else [i["key"] for i in svc.build(db, user, now)]
    return {"marked": svc.mark_read(db, user, keys)}
