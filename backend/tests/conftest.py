"""Environnement de test : base SQLite jetable, aucun modèle lourd (EasyOCR / TrOCR) ni réseau."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="mediscan_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["JWT_SECRET"] = "secret-de-test-assez-long-pour-hs256-0123456789"
os.environ["LLM_PROVIDER"] = "none"
os.environ["AUTO_CREATE_TABLES"] = "true"
os.environ["WARMUP_MODELS"] = "false"

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import ocr_engines  # noqa: E402

LINES = [
    "Doliprane 1000mg : 1 comprimé, 3 fois/jour, 5 jours",
    "Coumadine 5mg : 1 comprimé, le soir, 14 jours",
    "TIMOFEROL 2 comprimés 2 fois/jour pendant 5 jours",
]


@pytest.fixture(autouse=True)
def _compteurs_a_zero():
    from app.routers.auth import connexions
    connexions.vider()


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed.run()
    with TestClient(app) as c:
        yield c


def png_bytes(w=800, h=1000) -> bytes:
    img = np.full((h, w, 3), 255, np.uint8)
    for i, y in enumerate(range(80, h - 40, 70)):
        cv2.putText(img, f"Ligne {i} Doliprane", (30, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    return cv2.imencode(".png", img)[1].tobytes()


@pytest.fixture
def fake_ocr(monkeypatch):
    """Remplace les moteurs OCR par des lignes fixes (le pipeline réel tourne tout autour)."""
    state = {"lines": list(LINES), "details": None, "kinds": {}, "easy_conf": 0.9}

    def zones(img, moteur="auto"):
        """Une zone par ligne : EasyOCR = state['lines'], TrOCR = state['details'] (même position). `kinds` : {index: type}."""
        det = state["details"] or []
        out = []
        for i in range(max(len(state["lines"]), len(det))):
            tr = det[i] if i < len(det) else None
            out.append({"box": [10, 10 + 30 * i, 700, 30 + 30 * i], "kind": state["kinds"].get(i, "texte"),
                        "trocr": {"text": tr["text"], "conf": tr.get("conf", 0.9)} if tr else None,
                        "easyocr": {"text": state["lines"][i], "conf": state["easy_conf"]} if i < len(state["lines"]) else None})
        return out

    monkeypatch.setattr(ocr_engines, "run_zones", zones)
    monkeypatch.setattr(ocr_engines, "page_a_l_envers", lambda img, z: False)      # sinon EasyOCR, s'il est installé, serait chargé
    monkeypatch.setattr(ocr_engines, "run_engines", lambda img, moteur="auto": (state["lines"], state["details"]))
    return state


def register(client, email="a@test.fr", password="motdepasse1"):
    r = client.post("/auth/register", json={"email": email, "password": password, "accept_terms": True})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return register(client)


@pytest.fixture
def scan(client, auth, fake_ocr):
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()


def add_meds(client, auth, meds):
    """Insère directement des médicaments CONFIRMÉS : (nom, dose, frequence, duree, début)."""
    from datetime import date

    from app import models
    from app.database import SessionLocal
    uid = client.get("/auth/me", headers=auth).json()["id"]
    ids = []
    with SessionLocal() as db:
        for nom, dose, freq, duree, start in meds:
            d = db.query(models.Drug).filter_by(brand_name=nom).one()
            m = models.UserMedication(user_id=uid, drug_name=nom, dci=d.dci.strip().lower(), dose=dose, frequence=freq,
                                      duree=duree, start_date=date.fromisoformat(start))
            db.add(m)
            db.flush()
            ids.append(m.id)
        db.commit()
    return ids
