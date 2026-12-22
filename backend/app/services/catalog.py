"""Recherche dans le catalogue de médicaments (nom commercial, DCI), accents et casse ignorés."""
import unicodedata

from sqlalchemy.orm import Session

from .. import models


def fold(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower().strip())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def get_drug(db: Session, brand_name: str) -> models.Drug | None:
    return db.query(models.Drug).filter(models.Drug.brand_name == brand_name).first()


_names: dict = {"key": None, "rows": []}


def _folded_names(db: Session) -> list[tuple[int, str, str]]:
    """(id, nom, DCI) sans accents ni casse, triés par nom commercial ; reconstruit seulement si le catalogue change."""
    from sqlalchemy import func
    key = (id(db.get_bind()),) + tuple(db.query(func.count(models.Drug.id), func.max(models.Drug.id)).one())
    if _names["key"] != key:
        rows = db.query(models.Drug.id, models.Drug.brand_name, models.Drug.dci).order_by(models.Drug.brand_name).all()
        _names["rows"] = [(i, fold(b), fold(d)) for i, b, d in rows]
        _names["key"] = key
    return _names["rows"]


def search(db: Session, q: str | None, limit: int = 50) -> list[models.Drug]:
    rows = _folded_names(db)
    if q and q.strip():
        needle = fold(q)
        rows = [r for r in rows if needle in r[1] or needle in r[2]]
    ids = [r[0] for r in rows[:limit]]
    if not ids:
        return []
    by_id = {d.id: d for d in db.query(models.Drug).filter(models.Drug.id.in_(ids)).all()}
    return [by_id[i] for i in ids if i in by_id]


def reload_matcher(db: Session) -> int:
    """Aligne le moteur de reconnaissance (extraction) sur le catalogue en base. Renvoie le nombre de médicaments."""
    from .. import extraction
    rows = db.query(models.Drug.brand_name, models.Drug.dci).order_by(models.Drug.id).all()
    extraction.set_catalog([(n, d) for n, d in rows])
    _names["key"] = None
    from ..ai.chatbot import rag_service
    rag_service.invalidate()
    return len(rows)
