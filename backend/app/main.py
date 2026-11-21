from fastapi import FastAPI, Depends
from sqlalchemy import text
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