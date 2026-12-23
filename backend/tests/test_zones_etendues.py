"""Ligne coupée par le détecteur (« D|oliprane », « pendant |7 jours ») : la zone est prolongée sur l'écriture laissée dehors, sans
avaler la ligne voisine, une autre colonne, une signature ou le bord d'ombre."""
import cv2
import numpy as np

from app.ai.vision import zones as zn
from app.services import ocr_engines


def _page(h=400, w=1000):
    return np.full((h, w, 3), 235, np.uint8)


def _ecrire(img, texte, x, y):
    cv2.putText(img, texte, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (60, 40, 30), 3, cv2.LINE_AA)
    (w, h), _ = cv2.getTextSize(texte, cv2.FONT_HERSHEY_SIMPLEX, 1.3, 3)
    return [x - 5, y - h - 8, x + w + 5, y + 14]


def test_debut_et_fin_de_mot_recuperes():
    img = _page()
    b = _ecrire(img, "Doliprane 1000 mg", 100, 100)
    coupe = [b[0] + 45, b[1], b[2] - 70, b[3]]                  # sans le « D » ni le « mg »
    r = zn.etendre_zones(img, [coupe])[0]
    assert abs(r[0] - b[0]) < 15 and abs(r[2] - b[2]) < 15
    assert (r[1], r[3]) == (coupe[1], coupe[3])                 # seule la largeur change


def test_zone_complete_inchangee():
    img = _page()
    b = _ecrire(img, "pendant 7 jours", 100, 100)
    assert zn.etendre_zones(img, [b]) == [b]
    assert zn.etendre_zones(img, []) == []


def test_ligne_voisine_non_absorbee():
    img = _page()
    b1 = _ecrire(img, "Augmentin 1 g", 100, 100)
    b2 = _ecrire(img, "1 cp matin et soir pendant 7 jours", 60, 155)
    assert zn.etendre_zones(img, [b1, b2]) == [b1, b2]
    assert zn.etendre_zones(img, [b1])[0] == b1                 # même si la ligne du dessous n'a pas de zone


def test_autre_colonne_non_absorbee():
    img = _page()
    b = _ecrire(img, "Doliprane", 60, 100)
    _ecrire(img, "AR 3 fois", 700, 100)
    assert zn.etendre_zones(img, [b])[0] == b


def test_deux_zones_de_la_meme_ligne_ne_se_chevauchent_pas():
    img = _page()
    b = _ecrire(img, "Doliprane 1000 mg", 100, 100)
    g, d = [b[0], b[1], 330, b[3]], [345, b[1], b[2], b[3]]
    rg, rd = zn.etendre_zones(img, [g, d])
    assert rg[2] <= d[0] and rd[0] >= g[2]


def test_signature_et_bord_d_ombre_non_suivis():
    img = _page()
    b = _ecrire(img, "5 jours", 100, 200)
    cv2.polylines(img, [np.array([[270, 330], [330, 90], [380, 320], [460, 110], [520, 300]])], False, (120, 40, 30), 4)
    cv2.rectangle(img, (0, 0), (60, 399), (20, 20, 20), -1)
    assert zn.etendre_zones(img, [b])[0] == b


def test_grain_du_papier_non_suivi():
    img = _page()
    b = _ecrire(img, "Smecta 3 g", 200, 200)
    for x, y in ((185, 190), (175, 200), (165, 185), (480, 195)):
        cv2.circle(img, (x, y), 2, (90, 90, 90), -1)
    assert zn.etendre_zones(img, [b])[0] == b


def test_run_zones_lit_la_zone_prolongee(monkeypatch):
    img = _page()
    b = _ecrire(img, "Doliprane 1000 mg", 100, 100)
    lues = []

    class Lecteur:
        def detect(self, _):
            return [[[b[0] + 45, b[2], b[1], b[3]]]], [[]]

        def recognize(self, _, horizontal_list, free_list):
            lues.append(horizontal_list[0])
            return [([[0, 0]], "Doliprane 1000 mg", 0.9)]
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: Lecteur())
    z = next(z for z in ocr_engines.run_zones(img, "easyocr") if z["kind"] == "texte")
    assert z["box"][0] <= b[0] + 10 and lues[0][0] <= b[0] + 10


def _scan_deux_lectures(monkeypatch, prolongee, origine):
    """Le lecteur renvoie `prolongee` pour la zone élargie et `origine` pour la zone du détecteur."""
    img = _page()
    b = _ecrire(img, "Doliprane 1000 mg", 100, 100)

    class Lecteur:
        def detect(self, _):
            return [[[b[0] + 45, b[2], b[1], b[3]]]], [[]]

        def recognize(self, _, horizontal_list, free_list):
            return [([[0, 0]], prolongee if horizontal_list[0][0] < b[0] + 20 else origine, 0.9)]
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: Lecteur())
    return next(z for z in ocr_engines.run_zones(img, "easyocr") if z["kind"] == "texte")["easyocr"]["text"]


def test_nom_perdu_en_prolongeant_la_zone_est_relu(monkeypatch):
    assert _scan_deux_lectures(monkeypatch, "Dqlxpzone 1000", "Doliprane 1000") == "Doliprane 1000"


def test_la_lecture_prolongee_reste_sinon(monkeypatch):
    assert _scan_deux_lectures(monkeypatch, "Doliprane 1000 mg", "oliprane 1000") == "Doliprane 1000 mg"
    assert _scan_deux_lectures(monkeypatch, "Xyzaline 250 mg", "yzaline 250 mg") == "Xyzaline 250 mg"      # aucun nom reconnu : pas de retour
    assert _scan_deux_lectures(monkeypatch, "pendant 7 jours", "Doliprane 1000") == "pendant 7 jours"       # consigne lisible : rien à relire
