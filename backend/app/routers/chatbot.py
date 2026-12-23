from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core.config import get_settings
from ..database import get_db
from ..services import chat_service, scan_service
from .deps import current_user

router = APIRouter(prefix="/chat", tags=["chatbot"])


def _own(db, user, cid) -> models.ChatConversation:
    c = db.get(models.ChatConversation, cid)
    if c is None or c.user_id != user.id:
        raise HTTPException(404, "Conversation introuvable.")
    return c


def _msg(m: models.ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "sources": m.sources, "meta": m.meta,
            "created_at": m.created_at.isoformat()}


@router.post("/conversations", response_model=schemas.ConversationOut, status_code=201)
def new_conversation(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    c = models.ChatConversation(user_id=user.id)
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


@router.get("/conversations", response_model=list[schemas.ConversationOut])
def list_conversations(q: str | None = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    query = db.query(models.ChatConversation).filter_by(user_id=user.id)
    if q:
        like = f"%{q}%"
        ids = db.query(models.ChatMessage.conversation_id).filter(models.ChatMessage.content.ilike(like))
        query = query.filter(or_(models.ChatConversation.title.ilike(like), models.ChatConversation.id.in_(ids)))
    return query.order_by(models.ChatConversation.updated_at.desc()).all()


@router.get("/conversations/{cid}")
def get_conversation(cid: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    c = _own(db, user, cid)
    return {"id": c.id, "title": c.title, "messages": [_msg(m) for m in c.messages]}


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own(db, user, cid))
    db.commit()


@router.post("/conversations/{cid}/messages")
def send_message(cid: int, body: schemas.ChatIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    c = _own(db, user, cid)
    if body.scan_id is not None:
        scan_service.get_owned_scan(db, user, body.scan_id)    # 404 si ce n'est pas son scan
    return _msg(chat_service.respond(db, user, c, body.content, get_settings(), body.scan_id, langue=body.langue, maintenant=body.heure_locale))
