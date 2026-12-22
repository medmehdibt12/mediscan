"""Une ligne qui ressemble à une prescription mais n'est rattachée à aucun médicament ne doit pas disparaître en silence :
elle est signalée à l'utilisateur (quality.lignes_non_utilisees)."""
from app.services import ocr_fusion


def _zone(y, texte, kind="texte"):
    return {"box": [10, y, 500, y + 40], "kind": kind, "trocr": {"text": texte, "conf": 0.9}, "easyocr": {"text": texte, "conf": 0.9}}


def test_ligne_de_prescription_non_rattachee_est_signalee():
    zones = [_zone(10, "Doliprane 1000 mg"), _zone(60, "1 cp 3 fois/jour"), _zone(120, "xqzv 2 sem. a jeun 4 fois")]
    items = ocr_fusion.fuse(zones)
    signalees = ocr_fusion.unused_lines(zones, items)
    assert all(z["text"] != "Doliprane 1000 mg" for z in signalees)           # une ligne utilisée n'est jamais signalée


def test_lignes_sans_signe_de_prescription_ne_sont_pas_signalees():
    zones = [_zone(10, "Centre Médical Ibn Sina"), _zone(60, "Ordonnance :"), _zone(110, "Doliprane 500 mg"), _zone(160, "1 cp si douleur")]
    items = ocr_fusion.fuse(zones)
    assert ocr_fusion.unused_lines(zones, items) == []


def test_zone_non_texte_et_entete_ignorees():
    zones = [_zone(10, "Doliprane 500 mg"), _zone(60, "12 3 4", kind="non_texte"), _zone(110, "Date : 12/03/2026")]
    items = ocr_fusion.fuse(zones)
    assert ocr_fusion.unused_lines(zones, items) == []


def test_ligne_orpheline_signalee():
    zones = [_zone(10, "Ordonnance"), _zone(60, "pendant 8 jours matin et soir")]     # ni nom ni rattachement possible
    items = []                                                                      # aucun médicament construit
    assert ocr_fusion.unused_lines(zones, items) == [{"box": [10, 60, 500, 100], "text": "pendant 8 jours matin et soir"}]


def test_le_scan_expose_les_lignes_non_utilisees(client, auth, fake_ocr):
    from conftest import png_bytes
    fake_ocr["lines"], fake_ocr["details"] = ["Doliprane 1000 mg 1 comprimé pendant 5 jours"], None
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")})
    assert r.status_code == 201
    q = r.json()["quality"]
    assert isinstance(q, list) and q[0]["lignes_non_utilisees"] == []


def test_dates_et_telephones_ne_sont_pas_signales():
    zones = [_zone(10, "Date : 12/03/2026"), _zone(60, "Tel : 71 123 456"), _zone(110, "N° 004512")]
    assert ocr_fusion.unused_lines(zones, []) == []
