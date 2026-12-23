"""Déformations des lignes réelles pour l'entraînement TrOCR (ml/trocr/augmentation.py) : bornées, déterministes, sans trait coupé."""
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ml" / "trocr"))
import augmentation as aug  # noqa: E402


def _ligne(w=400, h=60, fond=(235, 232, 225)):
    """Papier légèrement jaune, trait noir épais jusqu'à 3 px du bord (cas le plus dur : encre contre le bord)."""
    im = Image.new("RGB", (w, h), fond)
    d = ImageDraw.Draw(im)
    d.line([(3, 30), (w - 4, 30)], fill=(10, 10, 10), width=5)
    d.line([(3, 8), (3, h - 9)], fill=(10, 10, 10), width=5)
    d.line([(w - 4, 8), (w - 4, h - 9)], fill=(10, 10, 10), width=5)
    return im


def _encre(im):
    return np.asarray(im.convert("L")) < 110


def test_deterministe_et_variable():
    im = _ligne()
    a = aug.augmenter(im, np.random.default_rng(1))
    b = aug.augmenter(im, np.random.default_rng(1))
    c = aug.augmenter(im, np.random.default_rng(2))
    assert np.array_equal(np.asarray(a), np.asarray(b))
    assert not np.array_equal(np.asarray(a), np.asarray(c))


def test_ne_modifie_pas_l_image_d_origine():
    im = _ligne()
    avant = np.asarray(im).copy()
    aug.augmenter(im, np.random.default_rng(3))
    assert np.array_equal(avant, np.asarray(im))


@pytest.mark.parametrize("graine", range(40))
def test_aucun_trait_coupe(graine):
    im = _ligne()
    out = aug.augmenter(im, np.random.default_rng(graine))
    e = _encre(out)
    assert out.mode == "RGB"
    assert e.any()
    # l'encre ne touche aucun bord de l'image : la marge ajoutée avant transformation a tout absorbé
    assert not (e[0].any() or e[-1].any() or e[:, 0].any() or e[:, -1].any())
    # quantité d'encre conservée (échelle <= ±7 %, flou, contraste : jamais divisée ni doublée)
    assert 0.6 < e.sum() / _encre(im).sum() < 1.5


def test_taille_de_sortie_bornee():
    im = _ligne()
    out = aug.augmenter(im, np.random.default_rng(0))
    p = aug.PARAMS
    assert out.size == (im.width + 2 * round(p["marge_x"] * im.width), im.height + 2 * round(p["marge_y"] * im.height))


def test_parametres_a_zero_ne_changent_que_la_marge():
    nul = {"rotation_deg": 0, "echelle": 0, "cisaillement": 0, "decalage_x": 0, "decalage_y": 0, "contraste": 0,
           "luminosite": 0, "p_flou": 0, "p_bruit": 0}
    im = _ligne()
    out = aug.augmenter(im, np.random.default_rng(0), nul)
    mx, my = round(aug.PARAMS["marge_x"] * im.width), round(aug.PARAMS["marge_y"] * im.height)
    centre = out.crop((mx, my, mx + im.width, my + im.height))
    assert np.abs(np.asarray(centre).astype(int) - np.asarray(im).astype(int)).max() <= 1


def test_la_rotation_reste_dans_la_limite():
    """Un trait horizontal ne penche jamais de plus que la rotation maximale + cisaillement (quelques pixels sur 400)."""
    im = _ligne()
    for g in range(30):
        e = _encre(aug.augmenter(im, np.random.default_rng(g)))
        ys, xs = np.nonzero(e[:, e.shape[1] // 4: 3 * e.shape[1] // 4])
        pente = np.polyfit(xs, ys, 1)[0]
        assert abs(np.degrees(np.arctan(pente))) < aug.PARAMS["rotation_deg"] + np.degrees(aug.PARAMS["cisaillement"]) + 1.0
