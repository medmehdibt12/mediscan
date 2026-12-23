"""Le nom lu s'arrête où la consigne commence (« Toplexil si toux » -> « Toplexil »), sans quoi la recherche de noms proches
et la comparaison avec la vérité terrain échouent sur un nom pourtant bien lu."""
from app import extraction as ex


def test_nom_lu_coupe_avant_la_condition():
    ex.set_product_names(["Toplexil"])
    e = ex.extract_line("Toplexil si  toux 4 c. à soupe 3 tois / Jour 5 jou")
    assert e["nom_lu"] == "Toplexil" and e["nom"] == "Toplexil"


def test_nom_compose_conserve():
    assert ex.name_hints("Co Amoxicilline 500 mg 3 fois/jour") == ["Co Amoxicilline"]
    assert ex.name_hints("Doliprane pendant 5 jours")[0] == "Doliprane"
