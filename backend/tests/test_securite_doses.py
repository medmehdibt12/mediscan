"""Garde-fous sur les doses, à partir de lectures réelles : « &75 mg » (875), « 100 mg » (100 µg), « 7 cp » / « 4 cP » (1 cp)."""
import pytest

from app import dosage_check as dc
from app.services import ocr_fusion


def _z(easy, trocr, conf=0.95):
    return {"box": [0, 0, 10, 10], "kind": "texte", "trocr": {"text": trocr, "conf": conf}, "easyocr": {"text": easy, "conf": 0.9}}


def test_nombre_ampute_non_retenu():
    assert dc.parse_strengths("Augmentin &75 mg") == []
    assert dc.parse_strengths("Augmentin &75 mg 1 cp Augmentin 875 mg") == [("mg", 875.0)]      # l'autre lecture prend le relais


@pytest.mark.parametrize("texte,attendu", [("Inexium 40 mq", 40), ("Oméprazole 20 m9", 20), ("Clamoxyl500mg", 500), ("(500 mg)", 500),
                                           ("Smecta 3 g", 3000)])
def test_dosages_lus(texte, attendu):
    assert dc.parse_strengths(texte) == [("mg", float(attendu))]


def test_3_9_n_est_pas_devine():
    assert dc.parse_strengths("Smecta 3 9") == []


def _index():
    ix = dc.StrengthIndex()
    ix.add("Ventoline", "salbutamol", "100 µg")
    ix.add("Xyzal", "x", "100 mg")
    return ix


def test_mg_au_lieu_de_microgrammes():
    r = dc.check("Ventoline", "Ventoline 100 mg", ix=_index())
    assert r.status == dc.INCOHERENTE and r.suggestion == "100 µg" and "1000" in r.note
    assert dc.check("Ventoline", "Ventoline 100 µg", ix=_index()).status == dc.COHERENTE
    assert dc.check("Xyzal", "Xyzal 100 mg", ix=_index()).status == dc.COHERENTE


@pytest.mark.parametrize("valeur,oui", [("4 comprimés", True), ("7 sachets", True), ("4 cuillère à soupe", True), ("3 comprimés", False),
                                        ("1 comprimé", False), ("8 bouffées", False), ("? comprimé", False), (None, False)])
def test_prise_inhabituelle(valeur, oui):
    assert ocr_fusion.unusual_intake(valeur) is oui


def test_deux_moteurs_d_accord_sur_4_ne_suffisent_pas():
    it = ocr_fusion.fuse([_z("Doliprane 1000 mg 4 cp 3 fois/jour", "Doliprane 1000 mg 4 cp 3 fois/jour")])[0]
    d = it["fields"]["dose"]
    assert d["value"] == "4 comprimés" and d["status"] == "uncertain" and it["a_confirmer"]     # signalé, jamais remplacé par 1
    assert "inhabituelle" in it["note"]


def test_prise_ordinaire_inchangee():
    it = ocr_fusion.fuse([_z("Doliprane 1000 mg 1 cp 3 fois/jour", "Doliprane 1000 mg 1 cp 3 fois/jour")])[0]
    assert it["fields"]["dose"]["status"] == "ok" and "inhabituelle" not in (it["note"] or "")


def test_7_contre_4_avertit_que_les_deux_peuvent_etre_faux():
    it = ocr_fusion.fuse([_z("Doliprane 1000 mg 4 cP 3 fois/jour", "Doliprane 1000 mg 7 cp 3 fois/jour")])[0]
    assert it["fields"]["dose"]["status"] == "conflict" and "inhabituelle" in it["note"]
