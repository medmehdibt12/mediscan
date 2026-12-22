"""Deux lignes d'écriture fusionnées en une seule boîte par le détecteur sont lues séparément (sinon TrOCR lit mal :
« Topleaf, Sapt. » au lieu de « Toplexil si toux » sur une ordonnance manuscrite de test)."""
import cv2
import numpy as np

from app.ai.vision import zones as zn
from app.services import ocr_engines


def _page(deux_lignes=True):
    img = np.full((420, 560, 3), 240, np.uint8)
    cv2.putText(img, "Toplexil si toux", (20, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (30, 30, 30), 3, cv2.LINE_AA)
    if deux_lignes:
        cv2.putText(img, "1 c. a soupe 3 fois", (20, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (30, 30, 30), 3, cv2.LINE_AA)
    return img


def test_boite_a_deux_lignes_est_coupee_entre_les_lignes():
    parts = zn.split_double_lines(_page(), [10, 45, 550, 210], ref_h=60)
    assert len(parts) == 2
    assert parts[0][3] == parts[1][1] and 100 < parts[0][3] < 155              # coupe dans l'espace entre les deux lignes


def test_ligne_unique_n_est_pas_coupee():
    box = [10, 45, 550, 210]
    assert zn.split_double_lines(_page(deux_lignes=False), box, ref_h=60) == [box]   # pas de creux : on ne coupe pas un mot


def test_boite_de_taille_normale_n_est_pas_examinee():
    box = [10, 30, 550, 110]
    assert zn.split_double_lines(_page(), box, ref_h=60) == [box]


class _Lecteur:
    def detect(self, _img):
        return [[[10, 550, 30, 220], [10, 550, 250, 330], [10, 550, 340, 410]]], [[]]


def test_run_zones_lit_deux_zones_pour_une_boite_double(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda *a, **k: _Lecteur())
    zs = ocr_engines.run_zones(_page(), "easyocr")
    assert sum(1 for z in zs if z["kind"] == "texte") >= 4


def test_deux_lignes_manuscrites_photographiees_sont_coupees():
    """Zone réelle (ordonnance manuscrite de test, nom du médicament + ligne de posologie lues ensemble : « Spp 3 fois par jours »).
    Le seuil doit retenir le TRAIT, pas les 25 % de pixels les plus sombres : sur ce papier photographié le grain comblait le
    creux entre les deux lignes et la zone n'était pas coupée."""
    from pathlib import Path
    g = cv2.imread(str(Path(__file__).parent / "fixtures" / "zone_manuscrite_deux_lignes.png"), cv2.IMREAD_GRAYSCALE)
    h, w = g.shape
    parts = zn.split_double_lines(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR), [0, 0, w, h], ref_h=96)
    assert len(parts) == 2 and 0.4 * h < parts[0][3] < 0.65 * h
