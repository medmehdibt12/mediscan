"""Un numéro de liste en début de ligne (« 2) Oméprazole 20 mg ») ne doit pas devenir le nom lu : le chiffre arrêtait la lecture
du nom, et la ligne entière (numéro et dosage compris) était gardée comme nom."""
from app import extraction as ex


def test_numero_de_liste_retire_du_nom_lu():
    ex.set_product_names(["Omeprazole", "Aerius"])
    e = ex.extract_line("2)   Oméprazole   20 m9 cP   matin")
    assert e["nom_lu"] == "Oméprazole"


def test_numero_lu_comme_barre_oblique():
    assert ex.name_hints("2/ Osiprazole 20mg")[0] == "Osiprazole"
    assert ex.name_hints("1) Flagyl 500 mg")[0] == "Flagyl"


def test_consignes_commencant_par_un_chiffre_inchangees():
    assert ex.strip_list_mark("2 bouffées 3 fois/jour") == "2 bouffées 3 fois/jour"
    assert ex.strip_list_mark("1/j") == "1/j"
    assert ex.strip_list_mark("2.5 mg") == "2.5 mg"
    assert ex.strip_list_mark("Doliprane 1000 mg") == "Doliprane 1000 mg"
