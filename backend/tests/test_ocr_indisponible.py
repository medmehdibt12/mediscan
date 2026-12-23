"""Aucun moteur OCR : le scan doit échouer clairement (503), jamais répondre « 201, aucun médicament »."""
import pytest
from conftest import png_bytes

from app import models
from app.database import SessionLocal
from app.services import ocr_engines



def _sans_easyocr():
    raise ImportError("pas d'easyocr")


@pytest.fixture
def sans_ocr(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", _sans_easyocr)
    monkeypatch.setattr(ocr_engines.ml, "has_ocr", lambda: False)


def _image():
    return {"file": ("o.png", png_bytes(), "image/png")}


def test_scan_avec_compte_503_et_rien_d_enregistre(client, auth, sans_ocr):
    r = client.post("/scans", files=_image(), headers=auth)
    assert r.status_code == 503 and "n'a pas été lue" in r.json()["detail"] and r.headers["Retry-After"]
    assert client.get("/scans", headers=auth).json() == []
    with SessionLocal() as db:
        assert db.query(models.ScanSession).count() == 0


@pytest.mark.parametrize("chemin", ["/prescriptions/scan", "/vision/classify", "/vision/packaging"])
def test_autres_routes_503(client, auth, sans_ocr, chemin):
    assert client.post(chemin, files=_image(), headers=auth).status_code == 503


def test_easyocr_demande_mais_absent(client, auth, monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", _sans_easyocr)
    monkeypatch.setattr(ocr_engines.ml, "has_ocr", lambda: True)
    assert client.post("/scans?moteur=easyocr", files=_image(), headers=auth).status_code == 503


def test_trocr_seul_suffit(client, auth, monkeypatch):
    """EasyOCR absent mais TrOCR présent : le scan continue, comme avant."""
    monkeypatch.setattr(ocr_engines, "get_reader", _sans_easyocr)
    monkeypatch.setattr(ocr_engines.ml, "has_ocr", lambda: True)
    monkeypatch.setattr(ocr_engines.ml, "recognize", lambda img: ("Doliprane 1000 mg 1 cp 3 fois/jour", 0.9))
    r = client.post("/scans", files=_image(), headers=auth)
    assert r.status_code == 201 and r.json()["items"]


def test_page_lue_sans_medicament_reste_un_succes(client, auth, fake_ocr):
    fake_ocr["lines"] = ["Bonjour"]
    r = client.post("/scans", files=_image(), headers=auth)
    assert r.status_code == 201 and r.json()["items"] == []
