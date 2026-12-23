"""Choix du meilleur point de contrôle TrOCR d'après le journal (ml/trocr/selection.py)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ml" / "trocr"))
from selection import choisir_point  # noqa: E402

P, G = "eval_val_reel_cer", "eval_val_synth_cer"


def _log(*pts):
    """Une entrée par jeu et par pas, comme le Trainer l'écrit avec deux jeux de validation."""
    out = [{"depart_val_reel_cer": 0.6, "step": 0}]
    for pas, reel, synth in pts:
        out += [{"loss": 1.0, "step": pas}, {P: reel, "step": pas, "epoch": 1.0}, {G: synth, "step": pas, "epoch": 1.0}]
    return out


def test_meilleur_parmi_ceux_qui_respectent_la_garde():
    m, pts = choisir_point(_log((100, 0.40, 0.0050), (200, 0.30, 0.0049), (300, 0.25, 0.0200)), P, G, 0.0046, 0.005)
    assert m["step"] == 200 and m["garde_respectee"] and len(pts) == 3
    assert [p["garde_respectee"] for p in pts] == [True, True, False]


def test_un_point_qui_degrade_la_garde_passe_apres_meme_avec_un_meilleur_reel():
    m, _ = choisir_point(_log((100, 0.50, 0.0046), (200, 0.10, 0.0500)), P, G, 0.0046, 0.005)
    assert m["step"] == 100


def test_aucun_point_ne_respecte_la_garde():
    """Cas réel de l'essai rapide du 23/12 (départ synthétique 0,0046 ; réel 0,604)."""
    m, _ = choisir_point(_log((25, 0.296, 0.01496), (50, 0.2583, 0.01182)), P, G, 0.0046154, 0.005)
    assert m["step"] == 50 and not m["garde_respectee"] and m["selection"] > 1.0


def test_egalite_le_pas_le_plus_precoce():
    m, _ = choisir_point(_log((100, 0.30, 0.004), (200, 0.30, 0.004)), P, G, 0.0046, 0.005)
    assert m["step"] == 100


def test_seuil_exactement_a_la_tolerance_est_accepte():
    m, _ = choisir_point(_log((100, 0.3, 0.0096)), P, G, 0.0046, 0.005)
    assert m["garde_respectee"]


def test_un_seul_jeu_sans_garde():
    log = [{"eval_cer": 0.20, "step": 300}, {"eval_cer": 0.10, "step": 600}, {"eval_cer": 0.15, "step": 900}, {"loss": 1, "step": 50}]
    m, pts = choisir_point(log, "eval_cer")
    assert m["step"] == 600 and m["garde"] is None and len(pts) == 3


def test_valeurs_en_texte_et_pas_incomplets():
    log = [{P: "0.3", "step": 100}, {G: "0.004", "step": 100}, {P: 0.1, "step": 200}]  # le pas 200 n'a pas de mesure de garde
    m, pts = choisir_point(log, P, G, 0.0046, 0.005)
    assert m["step"] == 100 and len(pts) == 1


def test_journal_sans_evaluation():
    with pytest.raises(ValueError, match="aucune évaluation"):
        choisir_point([{"loss": 1.0, "step": 5}], P, G)
