"""« 2) Xyzaline 250 mg » puis « 1 cp après repas » : un nom ABSENT de la base doit être présenté comme nom lu, à confirmer.
Avant : la ligne du nom disparaissait et la consigne (« 1 cp après repas ») était affichée à la place du nom."""
import pytest

from app import extraction as ex
from app.services import ocr_fusion


def _z(easy, trocr):
    return {"box": [0, 0, 10, 10], "kind": "texte", "trocr": {"text": trocr, "conf": 0.8}, "easyocr": {"text": easy, "conf": 0.6}}


def test_nom_inconnu_puis_consigne_un_seul_element():
    items = ocr_fusion.fuse([_z("1)   Xyzaline   250 m9", "1j Xyzalne 250 mg"), _z("1 cp 2 fois / jour", "1 cp 2 fois/jour"),
                             _z("pendant 7 jours", "pendant 7 jours")])
    assert len(items) == 1
    it = items[0]
    assert it["nom"] is None and it["nom_lu"] == "Xyzaline" and it["a_confirmer"]      # jamais validé en silence
    assert [it["fields"][f]["value"] for f in ("dose", "frequence", "duree")] == ["1 comprimé", "2 fois/jour", "7 jours"]


def test_deux_medicaments_inconnus_ne_se_melangent_pas():
    out = ex.extract_all(["1) Xyzaline 250 mg", "1 cp 2 fois/jour", "pendant 7 jours", "2) Wokutrine 10 mg", "2 cp 3 fois/jour", "pendant 5 jours"])
    assert [(e["nom_lu"], e["dose"], e["duree"]) for e in out] == [("Xyzaline", "1 comprimé", "7 jours"), ("Wokutrine", "2 comprimés", "5 jours")]


def test_medicament_connu_suivi_d_un_inconnu():
    out = ex.extract_all(["1) Doliprane 1000 mg", "1 cp 3 fois/jour", "2) Xyzaline 250 mg", "2 cp 2 fois/jour"])
    assert out[0]["nom"].startswith("Doliprane") and out[0]["dose"] == "1 comprimé"
    assert out[1]["nom"] is None and out[1]["nom_lu"] == "Xyzaline" and out[1]["dose"] == "2 comprimés"


def test_appliquer_est_une_consigne_pas_un_medicament():
    out = ex.extract_all(["2) Xyzaline crème", "appliquer 2 fois/jour"])
    assert len(out) == 1 and out[0]["nom_lu"] == "Xyzaline crème" and out[0]["frequence"] == "2 fois/jour"


@pytest.mark.parametrize("ligne", ["2j Gaviskol 250 mg", "2J gaviskol 250 mg", "2j Gaviskol"])
def test_numero_lu_2j_n_est_pas_une_duree_de_2_jours(ligne):
    out = ex.extract_all([ligne, "1 cp 2 fois/jour"])
    assert len(out) == 1 and out[0]["duree"] is None and out[0]["nom_lu"].lower() == "gaviskol"


@pytest.mark.parametrize("ligne,duree", [("7j Toutes les 8 h", "7 jours"), ("7j toute les 8h", "7 jours"), ("14j", "14 jours"),
                                         ("3j Matin et soir", "3 jours")])
def test_les_vraies_durees_restent_des_durees(ligne, duree):
    assert ex.extract_line(ligne)["duree"] == duree


@pytest.mark.parametrize("lignes", [["12. Rue Habib Bourguiba", "Tunis"], ["1) Patient : Ali"], ["3. Prendre au repas"],
                                    ["1) Dr Ali Mansour"], ["Cabinet médical"], ["2) Repos"]])
def test_lignes_qui_ne_sont_pas_des_medicaments(lignes):
    assert ocr_fusion.fuse([_z(t, t) for t in lignes]) == []


def test_dosage_mal_lu_et_pendant_ampute():
    """Lectures réelles d'EasyOCR : « mq » pour « mg » (numéro de liste perdu), « endant » pour « pendant »."""
    out = ex.extract_all(["Xyzaline   500 mq", "1 cp 2 fois/jour", "endant 7 jours"])
    assert [(e["nom_lu"], e["dose"], e["frequence"], e["duree"]) for e in out] == [("Xyzaline", "1 comprimé", "2 fois/jour", "7 jours")]
