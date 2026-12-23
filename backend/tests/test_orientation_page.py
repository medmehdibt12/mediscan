"""Page photographiée couchée (90° ou 270°, sans EXIF) : détectée et remise droite avant l'OCR ; une page droite n'est jamais tournée."""
import cv2
import numpy as np
import pytest

from app.ai.vision import orientation
from app.services import ocr_engines, scan_pipeline

LIGNES = ["Ordonnance", "Doliprane 500 mg", "1 cp 3 fois par jour", "pendant 5 jours", "Augmentin 1 g", "1 cp matin et soir"]


def _page(h=1400, w=1000):
    img = np.full((h, w, 3), 235, np.uint8)
    for i, t in enumerate(LIGNES):
        cv2.putText(img, t, (90, 160 + 110 * i), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.6, (60, 40, 30), 3, cv2.LINE_AA)
    return img


def _lecteur(droite):
    """OCR simulé : reconnaît beaucoup de lettres sur la page droite, peu sur la page à l'envers."""
    return lambda im: 50.0 if im.shape == droite.shape and np.array_equal(im, droite) else 5.0


@pytest.mark.parametrize("code,attendu", [(cv2.ROTATE_90_CLOCKWISE, 270), (cv2.ROTATE_90_COUNTERCLOCKWISE, 90)])
def test_page_couchee_remise_droite(code, attendu):
    p = _page()
    img, rot = orientation.redresser(cv2.rotate(p, code), _lecteur(p))
    assert rot == attendu and np.array_equal(img, p)


@pytest.mark.parametrize("forme", [(1400, 1000), (1000, 1400)])
def test_page_droite_jamais_tournee_ni_lue(forme):
    p = _page(*forme)

    def interdit(_):
        raise AssertionError("aucun OCR supplémentaire pour une page droite")
    img, rot = orientation.redresser(p, interdit)
    assert rot == 0 and img is p


@pytest.mark.parametrize("lire", [None, lambda _: None, lambda _: 0.0])
def test_sans_ocr_la_mise_en_page_decide(lire):
    """Texte en haut de page, bas vide : le bon sens est trouvé même si EasyOCR est indisponible."""
    p = _page(1800)
    img, rot = orientation.redresser(cv2.rotate(p, cv2.ROTATE_90_CLOCKWISE), lire)
    assert rot == 270 and np.array_equal(img, p)


@pytest.mark.parametrize("img", [np.full((800, 600, 3), 240, np.uint8), np.zeros((50, 50, 3), np.uint8)])
def test_page_vide_inchangee(img):
    assert orientation.redresser(img)[1] == 0


def test_le_pipeline_redresse_et_le_signale(monkeypatch):
    p = _page()
    monkeypatch.setattr(ocr_engines, "lettres_lues", _lecteur(p))
    img, infos = scan_pipeline.prepare(cv2.rotate(p, cv2.ROTATE_90_CLOCKWISE))
    assert infos["rotation"] == 270 and img.shape[0] > img.shape[1]
    assert scan_pipeline.prepare(p)[1]["rotation"] == 0


def test_lettres_lues_sans_easyocr(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: (_ for _ in ()).throw(ImportError("pas d'easyocr")))
    assert ocr_engines.lettres_lues(_page()) is None


def test_lettres_lues_ponderees(monkeypatch):
    class Lecteur:
        def readtext(self, img):
            assert max(img.shape[:2]) <= 1200
            return [(None, "abc 12", 0.5), (None, "3", 0.9)]
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: Lecteur())
    assert ocr_engines.lettres_lues(_page()) == 1.5
