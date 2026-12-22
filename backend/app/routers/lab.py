"""Laboratoire IA : état réel des jeux de données et des modèles. Tout vient des rapports écrits par `python -m medml.train_all`
et de comptages de la base ; rien n'est saisi à la main. Un modèle jamais mesuré est affiché « non mesuré »."""
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import ml_service
from .deps import current_user

router = APIRouter(tags=["laboratoire"])
RUN_ID = re.compile(r"^\d{8}-\d{6}$")


def _runs_dir():
    from medml import RUNS
    return RUNS


def _index() -> list[dict]:
    p = _runs_dir() / "index.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@router.get("/lab/overview")
def overview(_user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    by_country = dict(db.query(models.Product.country, func.count()).filter(models.Product.validation_status.in_(models.USABLE)).group_by(models.Product.country).all())
    by_status = dict(db.query(models.Product.validation_status, func.count()).group_by(models.Product.validation_status).all())
    facts = dict(db.query(models.KnowledgeFact.kind, func.count()).group_by(models.KnowledgeFact.kind).all())
    runs = _index()
    last = runs[-1] if runs else None
    return {
        "knowledge": {"products_by_country": by_country, "products_by_status": by_status,
                      "substances": db.query(models.Substance).count(), "interaction_records": db.query(models.InteractionRecord).count(),
                      "facts_by_kind": facts,
                      "note": "Comptages en direct de la base. Les rubriques à 0 n'ont pas encore de source importée."},
        "ml": ml_service.status(), "last_run": last, "runs_count": len(runs),
        "not_measured": [
            {"name": "OCR TrOCR", "status": "non mesuré ici", "detail": "Poids absents de l'environnement d'entraînement ; voir docs/EVALUATION.md (CER mesuré sur 300 lignes synthétiques)."},
            {"name": "EasyOCR / CamemBERT", "status": "non mesuré ici", "detail": "Dépendances lourdes non exécutées dans cette session."}],
        "honesty": ["Les jeux de questions (intentions, noms bruités) sont synthétiques : générés par gabarits à partir de VRAIS noms de médicaments.",
                    "Les scores sont mesurés sur des gabarits tenus à l'écart et sur 144 phrases écrites à la main ; ce ne sont pas des performances en conditions réelles.",
                    "Les interactions viennent de sources, jamais d'un modèle d'apprentissage."]}


@router.get("/lab/runs")
def runs(_user: models.User = Depends(current_user)):
    return list(reversed(_index()))


@router.get("/lab/runs/{run_id}")
def run(run_id: str, _user: models.User = Depends(current_user)):
    if not RUN_ID.match(run_id):
        raise HTTPException(404, "Exécution introuvable.")
    p = _runs_dir() / run_id / "report.json"
    if not p.exists():
        raise HTTPException(404, "Exécution introuvable.")
    return json.loads(p.read_text(encoding="utf-8"))
