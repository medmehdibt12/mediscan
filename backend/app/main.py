import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import or_, text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import models
from .core import entetes
from .core.config import get_settings
from .database import get_db
from .routers import auth, catalog, chatbot, interactions, knowledge, lab, medications, notifications, products, scans, schedule, vision
from .rules import analyze as analyze_rules
from .scheduler import build_schedule, prises_du_jour
from .services import scan_pipeline, upload
from .services.ocr_engines import OcrIndisponible
from .services.scan_service import DISCLAIMER

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from . import seed
    # create_all seulement en dev / démo ; sinon le schéma vient d'Alembic (`alembic upgrade head`).
    # L'import du catalogue est idempotent : il ne fait rien si les tables sont déjà remplies.
    seed.run(create_tables=settings.auto_create_tables)
    if settings.warmup_models:
        import threading
        from .services import ocr_engines
        ocr_engines.warmup["state"] = "loading"
        threading.Thread(target=ocr_engines.warm_up, name="warmup", daemon=True).start()
    from .services import llm_local
    llm_local.precharger(settings)
    if settings.enrich_interval_hours > 0:
        import threading
        from .database import SessionLocal
        from .services import enrichment_service

        def periodic():
            import time
            while True:
                time.sleep(settings.enrich_interval_hours * 3600)
                enrichment_service.start_background(SessionLocal, settings.enrich_batch)
        threading.Thread(target=periodic, name="enrichissement-periodique", daemon=True).start()
    yield


app = FastAPI(title="MediScan AI", version="0.4.0", lifespan=lifespan,
              description="Scanner d'ordonnances, sécurité médicamenteuse, planning et assistant MediSense AI.")

if settings.cors_origins.strip():
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                       allow_methods=["*"], allow_headers=["*"])

for r in (auth, scans, medications, interactions, schedule, notifications, knowledge, lab, chatbot, vision, catalog, products):
    app.include_router(r.router)


@app.exception_handler(OcrIndisponible)
def ocr_indisponible(_request, _exc):
    """Sans moteur OCR, le scan répondait « 201, aucun médicament » : on croyait l'ordonnance lue. On le dit, et rien n'est enregistré."""
    return JSONResponse(status_code=503, headers={"Retry-After": "60"}, content={
        "detail": "La lecture automatique est momentanément indisponible. Votre ordonnance n'a pas été lue : réessayez dans quelques minutes."})


# ---------- Routes de base (historiques, conservées telles quelles) ----------

WEB_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"     # `npm run build` dans frontend/


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
CSP = entetes.politique(entetes.empreintes_scripts(STATIC_DIR / "index.html"))     # la démo /app/ a un script dans la page


@app.get("/", include_in_schema=False)
def root():
    # application web complète si elle est construite, sinon la page de démonstration historique
    return RedirectResponse("/web/" if (WEB_DIR / "index.html").is_file() else "/app/")


@app.middleware("http")
async def process_time(request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time-Ms"] = str(int((time.perf_counter() - t0) * 1000))
    entetes.ajouter(response, request.url.path, CSP, "authorization" in request.headers,
                    https=settings.env == "production" and request.url.scheme == "https")
    return response


@app.get("/health")
def health():
    from .services import ocr_engines
    return {"status": "ok", "models": ocr_engines.warmup}


@app.get("/db-check")
def db_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"database": "connectée"}


@app.get("/drugs")
def list_drugs(q: str | None = None, db: Session = Depends(get_db)):
    query = db.query(models.Drug)
    if q:
        query = query.filter(models.Drug.brand_name.ilike(f"%{q}%"))
    return [{"id": d.id, "brand_name": d.brand_name, "dci": d.dci, "strength": d.strength} for d in query.limit(500).all()]


@app.get("/interactions/check")
def check_interaction(a: str, b: str, db: Session = Depends(get_db)):
    a, b = a.strip().lower(), b.strip().lower()
    rows = db.query(models.Interaction).filter(or_(
        (models.Interaction.dci_a == a) & (models.Interaction.dci_b == b),
        (models.Interaction.dci_a == b) & (models.Interaction.dci_b == a),
    )).all()
    return [{"severity": r.severity, "message": r.message} for r in rows]


# ---------- Ordonnances : mode sans compte (démo /app/). Rien n'est enregistré. ----------

@app.post("/prescriptions/scan")
def scan_prescription(file: UploadFile = File(...), debug: bool = False, moteur: str = "auto"):
    """Image -> OCR -> médicaments détectés, SANS compte et SANS stockage. Pour la version avec compte, historique
    et confirmation persistée : POST /scans. moteur=auto (TrOCR affiné si ses poids sont présents) ou easyocr."""
    if not settings.allow_anonymous_scan:
        raise HTTPException(401, "Connectez-vous : utilisez POST /scans avec un compte.")
    res = scan_pipeline.analyze_pages(upload.read_upload(file), moteur)
    return {
        "avertissement": DISCLAIMER,
        "moteur": res["engine"],
        "lignes_ocr": res["ocr"] if debug else None,
        "medicaments": res["raw_meds"],
        "items": res["items"],          # détail par champ : valeur, statut, confiance, lectures des deux moteurs
        "zones": res["zones"],
        "qualite_image": res["quality"],
        "necessite_confirmation": True,
    }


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
    reveil: str = Field("08:00", pattern=r"^\d{2}:\d{2}$")
    coucher: str = Field("22:00", pattern=r"^\d{2}:\d{2}$")


class AnalyzeIn(BaseModel):
    medicaments: list[MedIn]
    patient: PatientIn = PatientIn()
    debut: date | None = None


@app.post("/prescriptions/analyze")
def analyze_prescription(payload: AnalyzeIn):
    """Médicaments confirmés par le patient -> alertes de sécurité + planning de prises (sans compte)."""
    meds = [m.model_dump() for m in payload.medicaments]
    res = analyze_rules(meds, {"allergies": payload.patient.allergies})
    prises, non_planifies = build_schedule(meds, start=payload.debut, wake=payload.patient.reveil, bed=payload.patient.coucher)
    return {
        "avertissement": DISCLAIMER,
        "niveau_max": res["niveau_max"],
        "alertes": res["alertes"],
        "planning": prises,
        "aujourdhui": prises_du_jour(prises, payload.debut),
        "non_planifies": non_planifies,
    }


# ---------- Interface web (doit rester à la fin du fichier) ----------

class SPAFiles(StaticFiles):
    """Sert l'application React : un chemin inconnu (lien direct vers /web/app/scanner, rechargement) renvoie index.html,
    sauf pour les fichiers de /assets, où un 404 doit rester un 404 (sinon un ancien chunk JS demandé après un
    redéploiement reçoit du HTML avec un statut 200 et l'écran reste blanc).
    index.html n'est jamais mis en cache : il référence les chunks de la version courante."""

    async def get_response(self, path, scope):
        path_url = path.replace("\\", "/")  # Windows : Starlette transmet des antislashs
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and not path_url.startswith("assets/"):
                response = await super().get_response("index.html", scope)
            else:
                raise
        if not path_url.startswith("assets/"):
            response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/app", StaticFiles(directory=STATIC_DIR, html=True), name="ui")          # démo historique, sans compte
if (WEB_DIR / "index.html").is_file():
    app.mount("/web", SPAFiles(directory=WEB_DIR, html=True), name="web")
