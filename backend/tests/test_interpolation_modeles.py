"""Interpolation de poids entre deux modèles TrOCR (tools.interpoler_modeles) : mélange exact, rien d'altéré, refus nets."""
from pathlib import Path

import numpy as np
import pytest

from tools import interpoler_modeles as im


def _etat(v, entier=7):
    return {"w": np.full((2, 3), v, dtype=np.float32), "b": np.array([v, 2 * v], dtype=np.float32),
            "pas": np.array([entier], dtype=np.int64)}


def test_alpha_zero_donne_le_modele_en_place_et_un_donne_le_candidat():
    a, b = _etat(1.0), _etat(5.0)
    assert np.allclose(im.interpoler_etats(a, b, 0.0)["w"], 1.0)
    assert np.allclose(im.interpoler_etats(a, b, 1.0)["w"], 5.0)


def test_melange_lineaire_exact():
    r = im.interpoler_etats(_etat(1.0), _etat(5.0), 0.25)
    assert np.allclose(r["w"], 2.0) and np.allclose(r["b"], [2.0, 4.0])


def test_les_entrees_non_flottantes_viennent_du_modele_en_place():
    r = im.interpoler_etats(_etat(1.0, entier=7), _etat(5.0, entier=99), 0.5)
    assert r["pas"].tolist() == [7]


def test_les_entrees_ne_sont_pas_modifiees():
    a, b = _etat(1.0), _etat(5.0)
    im.interpoler_etats(a, b, 0.5)
    assert np.allclose(a["w"], 1.0) and np.allclose(b["w"], 5.0)


def test_poids_differents_refuses():
    b = _etat(5.0); b.pop("b")
    with pytest.raises(im.InterpolationRefusee, match="mêmes poids"):
        im.interpoler_etats(_etat(1.0), b, 0.5)


def test_formes_differentes_refusees():
    b = _etat(5.0); b["w"] = np.zeros((3, 3), dtype=np.float32)
    with pytest.raises(im.InterpolationRefusee, match="forme différente"):
        im.interpoler_etats(_etat(1.0), b, 0.5)


@pytest.mark.parametrize("alpha", [-0.1, 1.1])
def test_alpha_hors_bornes_refuse(alpha):
    with pytest.raises(im.InterpolationRefusee):
        im.interpoler_etats(_etat(1.0), _etat(5.0), alpha)


def test_valider_alphas():
    assert im.valider_alphas("0.3, 0.5,0.7") == [0.3, 0.5, 0.7]
    for mauvais in ("", "0", "1", "0.5,abc", "1.2"):
        with pytest.raises(im.InterpolationRefusee):
            im.valider_alphas(mauvais)


def test_nom_de_sortie_stable():
    base = Path("C:/x/interp_20261223")
    assert [im.nom_sortie(base, a).name for a in (0.3, 0.5, 0.7)] == ["interp_20261223_a030", "interp_20261223_a050", "interp_20261223_a070"]
