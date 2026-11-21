from fastapi import FastAPI, Depends
from sqlalchemy import text, or_
from sqlalchemy.orm import Session

from .database import engine, Base, get_db
from . import models

Base.metadata.create_all(bind=engine)

app = FastAPI(title="MediScan", version="0.1.0")


@app.get("/")
def root():
    return {"message": "MediScan API est en ligne"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/db-check")
def db_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"database": "connectée"}


@app.get("/drugs")
def list_drugs(q: str | None = None, db: Session = Depends(get_db)):
    query = db.query(models.Drug)
    if q:
        query = query.filter(models.Drug.brand_name.ilike(f"%{q}%"))
    return [
        {"id": d.id, "brand_name": d.brand_name, "dci": d.dci, "strength": d.strength}
        for d in query.limit(50).all()
    ]


@app.get("/interactions/check")
def check_interaction(a: str, b: str, db: Session = Depends(get_db)):
    a, b = a.strip().lower(), b.strip().lower()
    rows = db.query(models.Interaction).filter(
        or_(
            (models.Interaction.dci_a == a) & (models.Interaction.dci_b == b),
            (models.Interaction.dci_a == b) & (models.Interaction.dci_b == a),
        )
    ).all()
    return [{"severity": r.severity, "message": r.message} for r in rows]