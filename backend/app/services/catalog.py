"""Recherche dans le catalogue de médicaments (nom commercial, DCI), accents et casse ignorés."""
import unicodedata

from sqlalchemy.orm import Session

from .. import models


def fold(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower().strip())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def get_drug(db: Session, brand_name: str) -> models.Drug | None:
    return db.query(models.Drug).filter(models.Drug.brand_name == brand_name).first()


def search(db: Session, q: str | None, limit: int = 50) -> list[models.Drug]:
    drugs = db.query(models.Drug).order_by(models.Drug.brand_name).all()
    if not q or not q.strip():
        return drugs[:limit]
    needle = fold(q)
    hits = [d for d in drugs if needle in fold(d.brand_name) or needle in fold(d.dci)]
    return hits[:limit]


def reload_matcher(db: Session) -> int:
    """Aligne le moteur de reconnaissance (extraction) sur le catalogue en base. Renvoie le nombre de médicaments."""
    from .. import extraction
    rows = db.query(models.Drug.brand_name, models.Drug.dci).order_by(models.Drug.id).all()
    extraction.set_catalog([(n, d) for n, d in rows])
    return len(rows)
