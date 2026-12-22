import cv2
import numpy as np
from conftest import png_bytes

from app.ai.vision import document_classifier, document_compare, document_detector, image_quality


def text_page(w=1000, h=1300, ink=0, bg=255):
    img = np.full((h, w, 3), bg, np.uint8)
    for y in range(100, h - 60, 80):
        cv2.putText(img, "Doliprane 1000mg 1 comprime matin", (40, y), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (ink,) * 3, 2)
    return img


def test_image_nette_ok():
    q = image_quality.assess(text_page())
    assert q["ok"] and q["issues"] == [] and q["score"] == 1.0


def test_flou_detecte():
    blurred = cv2.GaussianBlur(text_page(), (0, 0), 9)
    assert "flou" in image_quality.assess(blurred)["issues"]


def test_sombre_detecte():
    dark = (text_page().astype(np.float32) * 0.25).astype(np.uint8)
    assert "sombre" in image_quality.assess(dark)["issues"]


def test_texte_delave_surexposition():
    assert "surexpose" in image_quality.assess(text_page(ink=190))["issues"]


def test_basse_resolution_et_messages():
    q = image_quality.assess(cv2.resize(text_page(), (400, 520)))
    assert "resolution_faible" in q["issues"] and q["messages"]


def test_ombre_detectee():
    img = text_page().astype(np.float32)
    img *= np.linspace(1.0, 0.45, img.shape[1])[None, :, None]       # dégradé d'éclairage de gauche à droite
    assert "ombre" in image_quality.assess(img.astype(np.uint8))["issues"]


def _photo(pts, w=900, h=700):
    img = np.full((h, w, 3), 40, np.uint8)
    cv2.fillConvexPoly(img, np.array(pts, np.int32), (250, 250, 250))
    for i in range(6):
        y = 200 + i * 55
        cv2.line(img, (230, y), (560, y + 8), (0, 0, 0), 3)
    return img


QUAD = [(150, 100), (700, 160), (650, 620), (100, 560)]


def test_detection_de_la_feuille_et_perspective():
    img = _photo(QUAD)
    d = document_detector.detect(img)
    assert d["found"] and d["should_warp"] and 0.3 < d["area_ratio"] < 0.9
    # ordre : haut-gauche, haut-droit, bas-droit, bas-gauche, à quelques pixels près
    for got, want in zip(d["corners"], QUAD):
        assert np.hypot(got[0] - want[0], got[1] - want[1]) < 20
    out = document_detector.warp(img, d["corners"])
    assert abs(out.shape[1] - 550) < 40 and abs(out.shape[0] - 460) < 40
    assert out.mean() > 200          # le fond sombre a disparu


def test_page_pleine_non_touchee():
    d = document_detector.detect(text_page())
    assert d["should_warp"] is False


def test_image_uniforme_jamais_redressee():
    d = document_detector.detect(np.full((400, 600, 3), 40, np.uint8))
    assert d["should_warp"] is False        # rien à redresser : l'image est laissée telle quelle


def test_comparaison_identiques():
    a = text_page(600, 800)
    r = document_compare.compare(a, a.copy())
    assert r["different_ratio"] == 0 and r["regions"] == []


def test_comparaison_difference_visible():
    a = text_page(600, 800)
    b = a.copy()
    cv2.rectangle(b, (300, 400), (400, 460), (0, 0, 0), -1)
    r = document_compare.compare(a, b)
    assert len(r["regions"]) == 1 and r["different_ratio"] > 0 and r["overlay_png"][:4] == b"\x89PNG"
    reg = r["regions"][0]
    assert reg["x"] <= 300 and reg["x"] + reg["w"] >= 400 and "limits" in r


def test_classification_par_mots_cles():
    p = document_classifier.classify(["Dr Trabelsi", "Ordonnance", "Doliprane 1 comprimé matin et soir pendant 5 jours"])
    assert p["category"] == "prescription" and p["method"] == "keywords-heuristic"
    lab = document_classifier.classify(["Laboratoire", "Hémoglobine 13 g/dL", "Glycémie 5 mmol/L", "Valeurs de référence"])
    assert lab["category"] == "lab_report"
    other = document_classifier.classify(["Bonjour", "recette de gâteau"])
    assert other["category"] == "other" and other["confidence"] == 0.0


# ---------- routes ----------

def test_route_quality(client, auth):
    r = client.post("/vision/quality", headers=auth, files={"file": ("a.png", png_bytes(), "image/png")})
    assert r.status_code == 200 and r.json()["ok"] and "document" in r.json()
    assert client.post("/vision/quality", files={"file": ("a.png", png_bytes(), "image/png")}).status_code == 401


def test_route_compare(client, auth):
    import base64
    a = cv2.imencode(".png", text_page(500, 600))[1].tobytes()
    b_img = text_page(500, 600)
    cv2.rectangle(b_img, (200, 300), (300, 360), (0, 0, 0), -1)
    b = cv2.imencode(".png", b_img)[1].tobytes()
    r = client.post("/vision/compare", headers=auth, files={"a": ("a.png", a, "image/png"), "b": ("b.png", b, "image/png")})
    assert r.status_code == 200 and r.json()["regions"]
    assert base64.b64decode(r.json()["overlay_png_base64"])[:4] == b"\x89PNG"


def test_route_classify(client, auth, fake_ocr):
    r = client.post("/vision/classify", headers=auth, files={"file": ("a.png", png_bytes(), "image/png")})
    assert r.status_code == 200 and r.json()["category"] == "prescription"


def test_route_packaging_exige_confirmation(client, auth, fake_ocr):
    fake_ocr["lines"] = ["DOLIPRANE 1000mg", "Paracétamol", "Sanofi"]
    r = client.post("/vision/packaging", headers=auth, files={"file": ("a.png", png_bytes(), "image/png")})
    body = r.json()
    assert r.status_code == 200 and body["requires_confirmation"] is True
    assert body["candidates"][0]["name"] == "Doliprane 1000mg" and body["visible_text"] == fake_ocr["lines"]


def test_petite_image_feuille_non_rognee():
    """Régression : image < 800 px. Les coins étaient divisés par un facteur > 1 et la feuille rognée (colonne de droite perdue)."""
    img = np.full((371, 660, 3), 90, np.uint8)
    img[10:361, 100:560] = 245
    cv2.putText(img, "QSP 8 jours", (440, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    from app.ai.vision import document_detector as D
    d = D.detect(img)
    assert d["found"]
    xs = [c[0] for c in d["corners"]]
    assert max(xs) >= 555 and min(xs) <= 105                # la feuille entière, pas 70 % de sa largeur
