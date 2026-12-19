from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_analyze_doublon_et_planning():
    body = {
        "medicaments": [
            {"nom": "Doliprane 1000mg", "dose": "1 comprimé", "frequence": "3 fois/jour", "duree": "5 jours"},
            {"nom": "Efferalgan 500mg", "dose": "1 comprimé", "frequence": "3 fois/jour", "duree": "5 jours"},
        ]
    }
    r = client.post("/prescriptions/analyze", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["niveau_max"] == "danger"
    assert any(a["type"] == "doublon" for a in data["alertes"])
    assert len(data["planning"]) == 30


def test_scan_fichier_invalide():
    r = client.post("/prescriptions/scan", files={"file": ("x.png", b"pas une image", "image/png")})
    assert r.status_code == 400

def test_interface_web():
    r = client.get("/app/")
    assert r.status_code == 200 and "MediScan" in r.text
