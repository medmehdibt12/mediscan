
import os
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, Depends, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text, or_
from sqlalchemy.orm import Session

from .consensus import veto
from . import ml, models
from .database import Base, engine, get_db
from .extraction import extract_all
from .fusion import verify
from .imgprep import deskew
from .ocr_eval import to_lines
from .rules import analyze as analyze_rules
from .scheduler import build_schedule, prises_du_jour


Base.metadata.create_all(bind=engine)

app = FastAPI(title="MediScan", version="0.3.0")

MAX_BYTES = 8 * 1024 * 1024  # 8 Mo

DISCLAIMER = (
    "MediScan est une aide à la décision : il ne remplace ni un médecin ni un pharmacien. "
    "En cas de doute, demandez conseil à un professionnel de santé."
)

_reader = None


def get_reader():
    """Charge EasyOCR une seule fois, au premier scan (10 à 30 secondes)."""
    global _reader

    if _reader is None:
        import easyocr
        _reader = easyocr.Reader(["fr"], gpu=False)

    return _reader


# ---------- Routes de base ----------

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/app/")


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
        {
            "id": d.id,
            "brand_name": d.brand_name,
            "dci": d.dci,
            "strength": d.strength
        }
        for d in query.limit(500).all()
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

    return [
        {"severity": r.severity, "message": r.message}
        for r in rows
    ]


# ---------- Ordonnances ----------

@app.post("/prescriptions/scan")
def scan_prescription(
    file: UploadFile = File(...),
    debug: bool = False,
    moteur: str = "auto"
):
    """
    Image -> redressement -> OCR -> médicaments détectés.
    L'image n'est jamais enregistrée.

    moteur=auto : TrOCR affiné si le modèle est présent,
    sinon EasyOCR.

    moteur=easyocr : force l'ancien moteur.
    """

    data = file.file.read(MAX_BYTES + 1)

    if len(data) > MAX_BYTES:
        raise HTTPException(
            413,
            "Image trop volumineuse (8 Mo maximum)."
        )

    img = cv2.imdecode(
        np.frombuffer(data, np.uint8),
        cv2.IMREAD_COLOR
    )

    if img is None:
        raise HTTPException(
            400,
            "Fichier illisible : envoyez une image JPG ou PNG."
        )

    h, w = img.shape[:2]

    if max(h, w) > 2000:
        # Photos de téléphone : on réduit pour aller plus vite
        s = 2000 / max(h, w)
        img = cv2.resize(img, None, fx=s, fy=s)

    # Avant toute lecture : les lignes doivent être horizontales
    img = deskew(img)

    lines_easy = to_lines(get_reader().readtext(img))

    lines_tr, details = None, None

    if moteur != "easyocr":
        try:
            if ml.has_ocr():
                details = ml.read_lines(img, get_reader())
                lines_tr = [
                    d["text"]
                    for d in details
                    if d["text"]
                ]

        except Exception as e:
            # Modèle absent ou erreur : retour à EasyOCR seul
            print("TrOCR indisponible :", e)

    if lines_tr:
        lines = lines_tr
        moteur_utilise = "trocr+easyocr"

        meds = veto(
            extract_all(lines_tr),
            extract_all(lines_easy)
        )

    else:
        lines = lines_easy
        moteur_utilise = "easyocr"

        meds = extract_all(lines_easy)

    if os.getenv("MEDISCAN_FUSION") == "1":
        meds = verify(meds, lines)

    return {
        "avertissement": DISCLAIMER,
        "moteur": moteur_utilise,
        "lignes_ocr": {
            "trocr": details,
            "easyocr": lines_easy
        } if debug else None,
        "medicaments": meds,
        "necessite_confirmation": True,
    }


# ---------- Modèles de données ----------

class MedIn(BaseModel):
    nom: str | None = None
    nom_lu: str | None = None
    dose: str | None = None
    frequence: str | None = None
    duree: str | None = None
    a_confirmer: bool = False
    note: str | None = None


class PatientIn(BaseModel):
    allergies: list[str] = []
    reveil: str = Field(
        "08:00",
        pattern=r"^\d{2}:\d{2}$"
    )
    coucher: str = Field(
        "22:00",
        pattern=r"^\d{2}:\d{2}$"
    )


class AnalyzeIn(BaseModel):
    medicaments: list[MedIn]
    patient: PatientIn = PatientIn()
    debut: date | None = None


# ---------- Analyse des ordonnances ----------

@app.post("/prescriptions/analyze")
def analyze_prescription(payload: AnalyzeIn):
    """
    Médicaments confirmés par le patient
    -> alertes de sécurité + planning de prises.
    """

    meds = [
        m.model_dump()
        for m in payload.medicaments
    ]

    res = analyze_rules(
        meds,
        {"allergies": payload.patient.allergies}
    )

    prises, non_planifies = build_schedule(
        meds,
        start=payload.debut,
        wake=payload.patient.reveil,
        bed=payload.patient.coucher
    )

    return {
        "avertissement": DISCLAIMER,
        "niveau_max": res["niveau_max"],
        "alertes": res["alertes"],
        "planning": prises,
        "aujourdhui": prises_du_jour(
            prises,
            payload.debut
        ),
        "non_planifies": non_planifies,
    }


# ---------- Interface web (doit rester à la fin du fichier) ----------

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app.mount(
    "/app",
    StaticFiles(directory=STATIC_DIR, html=True),
    name="ui"
)
