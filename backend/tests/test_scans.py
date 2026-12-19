import cv2
import numpy as np
import pytest
from conftest import png_bytes, register

from app.services import ocr_engines


def test_scan_ne_confirme_rien(client, auth, scan):
    assert scan["status"] == "needs_review" and scan["necessite_confirmation"] is True
    assert len(scan["items"]) == 3
    assert client.get("/medications", headers=auth).json() == []        # rien dans la liste tant que non confirmé


def test_provenance_par_champ(scan):
    it = scan["items"][0]
    assert it["drug_name"] == "Doliprane 1000mg"
    f = it["fields"]["frequence"]
    # un seul moteur : valeur proposée mais jamais « ok » (rien ne la recoupe)
    assert f["value"] == "3 fois/jour" and f["status"] == "uncertain" and f["source"] == "easyocr"
    assert 0.45 <= f["confidence"] <= 0.75
    assert "Doliprane" in f["original_ocr"]
    assert set(f) >= {"value", "normalized", "original_ocr", "source", "confidence", "conflicts", "status"}
    assert scan["quality"][0]["ok"] is True


def test_nom_inconnu_jamais_auto_confirme(client, auth, scan):
    unknown = scan["items"][2]
    assert unknown["drug_name"] is None and unknown["a_confirmer"] is True and unknown["note"]
    r = client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [unknown["id"]]})
    assert r.status_code == 422
    assert client.get("/medications", headers=auth).json() == []


def test_confirmation_explicite_seulement_des_elements_choisis(client, auth, scan):
    first = scan["items"][0]["id"]
    r = client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [first], "start_date": "2026-12-20"})
    assert r.status_code == 200 and r.json()["scan_status"] == "needs_review"
    meds = client.get("/medications", headers=auth).json()
    assert [m["drug_name"] for m in meds] == ["Doliprane 1000mg"] and meds[0]["start_date"] == "2026-12-20"
    assert client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [first]}).status_code == 409


def test_confirmation_atomique(client, auth, scan):
    ids = [i["id"] for i in scan["items"]]
    r = client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [ids[0], ids[2]]})   # le 3e : nom inconnu
    assert r.status_code == 422
    assert client.get("/medications", headers=auth).json() == []                   # rien d'enregistré, même pour le 1er
    assert client.get(f"/scans/{scan['id']}", headers=auth).json()["items"][0]["status"] == "pending"


def test_correction_puis_confirmation(client, auth, scan):
    unknown = scan["items"][2]["id"]
    bad = client.patch(f"/scans/{scan['id']}/items/{unknown}", headers=auth, json={"drug_name": "Inventé 5mg"})
    assert bad.status_code == 422
    ok = client.patch(f"/scans/{scan['id']}/items/{unknown}", headers=auth,
                      json={"drug_name": "Spasfon 80mg", "dose": "2 comprimés"})
    assert ok.status_code == 200 and ok.json()["status"] == "corrected"
    assert ok.json()["effective"]["drug_name"] == "Spasfon 80mg"
    assert ok.json()["fields"]["dose"]["value"] == "2 comprimés"       # la lecture d'origine est conservée
    r = client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [unknown]})
    assert r.status_code == 200 and r.json()["medications"][0]["drug_name"] == "Spasfon 80mg"


def test_rejet_et_statut_confirme(client, auth, scan):
    ids = [i["id"] for i in scan["items"]]
    client.patch(f"/scans/{scan['id']}/items/{ids[2]}", headers=auth, json={"reject": True})
    r = client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": ids[:2]})
    assert r.json()["scan_status"] == "confirmed"
    assert client.patch(f"/scans/{scan['id']}/items/{ids[0]}", headers=auth, json={"dose": "9"}).status_code == 409


def test_isolation_entre_utilisateurs(client, scan):
    other = register(client, "autre@test.fr")
    assert client.get(f"/scans/{scan['id']}", headers=other).status_code == 404
    assert client.post(f"/scans/{scan['id']}/confirm", headers=other, json={"item_ids": [1]}).status_code == 404
    assert client.get(f"/scans/{scan['id']}/report", headers=other).status_code == 404
    assert client.delete(f"/scans/{scan['id']}", headers=other).status_code == 404
    assert client.get("/scans", headers=other).json() == []


def test_rapport_de_scan(client, auth, scan):
    client.patch(f"/scans/{scan['id']}/items/{scan['items'][2]['id']}", headers=auth, json={"drug_name": "Spasfon 80mg"})
    rep = client.get(f"/scans/{scan['id']}/report", headers=auth).json()
    assert rep["entrees_detectees"] == 3 and "easyocr" in rep["moteurs_ocr"]
    assert rep["verification"]["corrected"] == 1 and rep["verification"]["pending"] == 2
    assert rep["corrections_utilisateur"]
    assert rep["avertissement"]


def test_conflit_entre_moteurs_conserve_les_deux_lectures(client, auth, fake_ocr):
    fake_ocr["lines"] = ["Coumadine 5mg : 1 comprimé, le soir, 14 jours"]
    fake_ocr["details"] = [{"text": "Coumadine 5mg : 1 comprimé, matin et soir, 14 jours", "conf": 0.95, "box": [0, 0, 10, 10]}]
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    f = r["items"][0]["fields"]["frequence"]
    assert r["engine"] == "trocr+easyocr"
    assert f["status"] == "conflict" and f["value"] is None
    assert f["conflicts"] == {"trocr": "matin et soir", "easyocr": "le soir"}
    rep = client.get(f"/scans/{r['id']}/report", headers=auth).json()
    assert any(c["champ"] == "frequence" for c in rep["champs_incertains"])


def test_confiance_faible_marque_a_verifier(client, auth, fake_ocr):
    fake_ocr["lines"] = ["Coumadine 5mg : 1 comprimé, le soir, 14 jours"]
    fake_ocr["details"] = [{"text": "Coumadine 5mg : 1 comprimé, le soir, 14 jours", "conf": 0.2, "box": [0, 0, 10, 10]}]
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    it = r["items"][0]
    assert it["a_confirmer"] and it["fields"]["dose"]["status"] == "uncertain" and "peu fiable" in it["note"]
    assert it["fields"]["dose"]["engine_conf"]["trocr"] == 0.2 and it["fields"]["dose"]["confidence"] < 0.85


def test_journal_technique_sans_contenu(client, auth, scan):
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        logs = db.query(models.ProcessingLog).filter_by(scan_id=scan["id"]).all()
        assert {l.stage for l in logs} >= {"quality", "prepare", "ocr", "extraction"}
        assert all(not hasattr(l, "text") for l in logs)


# ---------- validation des fichiers ----------

def test_fichier_non_image(client, auth):
    r = client.post("/scans", headers=auth, files={"file": ("x.png", b"pas une image", "image/png")})
    assert r.status_code == 400


def test_extension_mensongere_refusee(client, auth):
    r = client.post("/scans", headers=auth, files={"file": ("x.png", b"MZ\x90\x00exe", "image/png")})
    assert r.status_code == 400


def test_image_corrompue(client, auth):
    r = client.post("/scans", headers=auth, files={"file": ("x.png", b"\x89PNG\r\n\x1a\n" + b"junk", "image/png")})
    assert r.status_code == 400


def test_fichier_trop_gros(client, auth, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 1000)
    r = client.post("/scans", headers=auth, files={"file": ("x.png", png_bytes(), "image/png")})
    assert r.status_code == 413


def test_pdf_multipage(client, auth, fake_ocr):
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    for n in range(2):
        doc.new_page().insert_text((72, 72), f"page {n}")
    r = client.post("/scans", headers=auth, files={"file": ("o.pdf", doc.tobytes(), "application/pdf")})
    assert r.status_code == 201
    body = r.json()
    assert body["page_count"] == 2 and {i["page"] for i in body["items"]} == {1, 2} and len(body["items"]) == 6


def test_pdf_trop_long(client, auth, monkeypatch):
    fitz = pytest.importorskip("fitz")
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_pdf_pages", 1)
    doc = fitz.open()
    doc.new_page(); doc.new_page()
    r = client.post("/scans", headers=auth, files={"file": ("o.pdf", doc.tobytes(), "application/pdf")})
    assert r.status_code == 413


def test_ancienne_route_sans_compte_toujours_la(client, fake_ocr):
    r = client.post("/prescriptions/scan", files={"file": ("o.png", png_bytes(), "image/png")})
    assert r.status_code == 200
    body = r.json()
    assert body["necessite_confirmation"] is True and body["moteur"] == "easyocr"
    assert [m["nom"] for m in body["medicaments"]][:2] == ["Doliprane 1000mg", "Coumadine 5mg"]


def test_ancienne_route_desactivable(client, fake_ocr, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "allow_anonymous_scan", False)
    r = client.post("/prescriptions/scan", files={"file": ("o.png", png_bytes(), "image/png")})
    assert r.status_code == 401
