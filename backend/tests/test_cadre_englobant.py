"""Un cadre sombre qui entoure la page (bord de table, ombre, filet) ne doit pas faire écarter les lignes de texte.

Avant le correctif, toute ligne contenue dans cette grande forme « non texte » était marquée non lue : sur 10 ordonnances
de test, 16 médicaments sur 20 n'étaient pas retrouvés (voir docs/MESURER_SUR_ORDONNANCES_REELLES.md)."""
import cv2
import numpy as np

from app.services import ocr_engines


def _page_avec_cadre():
    img = np.full((520, 360, 3), 235, np.uint8)
    cv2.rectangle(img, (4, 4), (355, 515), (40, 40, 40), 9)             # cadre sombre continu autour de la page
    for i, t in enumerate(["Ordonnance", "Doliprane 1000 mg", "1 cp 3 fois / jour", "pendant 5 jours", "Spasfon 80 mg", "1 cp si douleur"]):
        cv2.putText(img, t, (30, 90 + i * 55), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
    return img


class _LecteurFactice:
    """Détecteur de lignes d'EasyOCR simulé : une boîte [x1, x2, y1, y2] par ligne de texte dessinée."""
    def detect(self, _img):
        return [[[30, 330, 65 + i * 55, 100 + i * 55] for i in range(6)]], [[]]


def test_lignes_dans_un_cadre_restent_du_texte(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda *a, **k: _LecteurFactice())
    zs = ocr_engines.run_zones(_page_avec_cadre(), "easyocr")
    assert sum(1 for z in zs if z["kind"] == "texte") == 6


def test_cadre_englobant_detecte():
    page = (400, 300, 3)
    cadre = {"kind": "non_texte", "box": [0, 0, 300, 400]}
    assert ocr_engines._cadre_englobant(cadre, [cadre], page)                       # couvre toute la page
    petit = {"kind": "non_texte", "box": [200, 20, 280, 90]}
    assert not ocr_engines._cadre_englobant(petit, [petit], page)                   # un tampon isolé reste non texte
    lignes = [{"kind": "texte", "box": [20, 120, 150, 140]}, {"kind": "texte", "box": [20, 160, 150, 180]}]
    moyen = {"kind": "non_texte", "box": [10, 100, 160, 200]}
    assert ocr_engines._cadre_englobant(moyen, [moyen] + lignes, page)              # contient deux lignes de texte
