"""Contrôle du dosage lu contre les dosages connus (catalogue curé + ANMPS), cas réels issus de l'évaluation Colab."""
from app import dosage_check as dc
from app.dosage_check import COHERENTE, INCOHERENTE, NON_VERIFIABLE
from app.services.ocr_fusion import fuse


def test_dosage_juste_cohérent():
    assert dc.check("Glucophage 850mg", "Glucophage 850mg : 1 comprimé matin").status == COHERENTE


def test_unites_converties_1g_egal_1000mg():
    r = dc.check("Doliprane", "Doliprane 1 g : 1 comprimé")
    assert r.status == COHERENTE


def test_dose_fausse_prednisolone_28_au_lieu_de_20():
    r = dc.check("Prednisolone 20mg", "3 - PREDNISOLONE 28MG : 2 comprimés 2x/jour")
    assert r.status == INCOHERENTE and r.suggestion == "20 mg"


def test_dose_fausse_glucophage_espace_parasite():
    r = dc.check("Glucophage 850mg", "3 glucophage 3 50mg : 1 comprimé matin midi soir")
    assert r.status == INCOHERENTE and r.suggestion == "850 mg"


def test_dose_fausse_spasfon_60_au_lieu_de_80():
    r = dc.check("Spasfon 80mg", "SPASTON 60MG : prendre 2 comprimés matin & soir")
    assert r.status == INCOHERENTE and r.suggestion == "80 mg"


def test_microgrammes_lus_milligrammes_erreur_de_facteur_1000():
    # « 100 µg » lu « 100 MG » : erreur grave, doit être attrapée (le mu grec est reconnu comme micro)
    r = dc.check("Lévothyroxine 100µg", "LÉVOTHROXINE 100MG : Prende 2 cp au coucher")
    assert r.status == INCOHERENTE
    assert dc.check("Lévothyroxine 100µg", "LÉVOTHYROXINE 100ΜG : prendre 2 cp").status == COHERENTE


def test_dosage_hors_reference_non_verifiable_jamais_valide():
    # dosages tirés au hasard par build_extra_drugs.py : ne servent pas de référence
    r = dc.check("Acenocoumarol 500mg", "Acenocoumarol 500mg : 1 comprimé")
    assert r.status == NON_VERIFIABLE and r.connus == []


def test_aucun_dosage_lu():
    assert dc.check("Glucophage 850mg", "Glucophage : 1 comprimé").status == NON_VERIFIABLE


def test_gelule_n_est_pas_un_dosage_en_grammes():
    assert dc.parse_strengths("1 gélule matin, 2 g max") == [("mg", 2000.0)]
    assert dc.parse_strengths("2 gélules par jour") == []


def test_deux_moteurs_un_incoherent_donne_incoherent():
    r = dc.check_readings("Glucophage 850mg", ["Glucophage 850mg : 1 cp", "Glucophage 650mg : 1 cp"])
    assert r.status == INCOHERENTE


def test_lexique_ocr_non_utilise_comme_reference():
    assert dc.index().known("Acenocoumarol 500mg")[0] == set()


def test_integration_fusion_signale_et_propose_la_lecture_probable():
    z = [{"box": [0, 0, 100, 10], "kind": "texte",
          "trocr": {"text": "SPASFON 60MG : 2 comprimés matin et soir pendant 5 jours", "conf": 0.95},
          "easyocr": {"text": "SPASFON 60MG : 2 comprimés matin et soir pendant 5 jours", "conf": 0.95}}]
    it = fuse(z)[0]
    assert it["dosage_check"]["status"] == INCOHERENTE
    assert it["a_confirmer"] is True
    assert "80 mg" in it["note"]


def test_integration_fusion_dosage_juste_ne_change_rien():
    z = [{"box": [0, 0, 100, 10], "kind": "texte",
          "trocr": {"text": "– LOSEC 20 mg, 1 gélule le matin pendant 1 mois", "conf": 0.95},
          "easyocr": {"text": "– LOSEC 20 mg, 1 gélule le matin pendant 1 mois", "conf": 0.9}}]
    it = fuse(z)[0]
    assert it["dosage_check"]["status"] == COHERENTE and not it["a_confirmer"]
