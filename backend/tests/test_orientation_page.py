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


# ---------------------------------------------------------------- page à l'envers (180°)
@pytest.mark.parametrize("mesures,attendu", [
    ([(2, 20), (1, 15), (3, 1), (0, 9)], True),          # nettement mieux lue une fois retournée
    ([(20, 2), (15, 1)], False),                         # droite
    ([(10, 14), (12, 15), (9, 13)], False),              # écart trop faible : on ne touche à rien
    ([(0.1, 2), (0.2, 3), (0, 1)], False),               # écriture illisible dans les deux sens
    ([(1, 60), (2, 1), (2, 1)], False),                  # une seule ligne fait tout l'écart
    ([(0, 80)], False), ([], False),
])
def test_decision_page_a_l_envers(mesures, attendu):
    assert orientation.a_l_envers(mesures) is attendu


def _zones(conf, n=4):
    return [{"box": [50, 50 + 100 * i, 650, 100 + 100 * i], "kind": "texte", "trocr": None,
             "easyocr": {"text": "Doliprane matin", "conf": conf}} for i in range(n)]


class _LecteurSens:
    """Lit bien une ligne dont l'encre est à gauche (repère de la page droite), mal sinon."""
    def recognize(self, img, horizontal_list, free_list):
        g = 255 - cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        w = g.shape[1] // 2
        bon = int(g[:, :w].sum()) > int(g[:, w:].sum())
        return [(None, "Doliprane matin", 0.9 if bon else 0.05)]


def _page_reperes():
    img = np.full((500, 700, 3), 255, np.uint8)
    for i in range(4):
        img[60 + 100 * i:90 + 100 * i, 70:250] = 0
    return img


def test_page_bien_lue_aucune_verification(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: (_ for _ in ()).throw(AssertionError("inutile")))
    assert ocr_engines.page_a_l_envers(_page_reperes(), _zones(0.9)) is False


def test_page_a_l_envers_reconnue_et_page_droite_mal_lue_gardee(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: _LecteurSens())
    droite = _page_reperes()
    assert ocr_engines.page_a_l_envers(droite, _zones(0.2)) is False
    envers = cv2.rotate(droite, cv2.ROTATE_180)
    assert ocr_engines.page_a_l_envers(envers, [{**z, "box": [50, 500 - z["box"][3], 650, 500 - z["box"][1]]} for z in _zones(0.2)]) is True


def test_sans_easyocr_la_page_n_est_pas_tournee(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: (_ for _ in ()).throw(ImportError("pas d'easyocr")))
    assert ocr_engines.page_a_l_envers(_page_reperes(), _zones(0.2)) is False


def test_le_pipeline_relit_la_page_retournee(monkeypatch):
    lues = []

    def zones(img, moteur="auto"):
        lues.append(img.copy())
        return [{"box": [10, 10, 700, 30], "kind": "texte", "trocr": None, "easyocr": {"text": "Doliprane 1000mg : 1 comprimé, le soir, 5 jours", "conf": 0.9}}]
    monkeypatch.setattr(ocr_engines, "run_zones", zones)
    monkeypatch.setattr(ocr_engines, "page_a_l_envers", lambda img, z: True)
    r = scan_pipeline.analyze_page(_page())
    assert len(lues) == 2 and np.array_equal(cv2.rotate(lues[0], cv2.ROTATE_180), lues[1])
    assert r["quality"]["document"]["rotation"] == 180 and r["items"]
