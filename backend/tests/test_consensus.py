from app.consensus import veto


def med(nom, dose, freq, duree):
    return {"nom": nom, "dose": dose, "frequence": freq, "duree": duree, "a_confirmer": False}


def test_desaccord_devient_inconnu():
    out = veto([med("Efferalgan 500mg", "1 comprimé", "3 fois/jour", "14 jours")],
               [med("Efferalgan 500mg", "1 comprimé", "1 fois/jour", "14 jours")])
    assert out[0]["frequence"] == "?"
    assert out[0]["dose"] == "1 comprimé"
    assert out[0]["duree"] == "14 jours"


def test_accord_garde_la_valeur():
    m = med("Losec 20mg", "1 gélule", "le matin", "1 mois")
    assert veto([m], [dict(m)])[0] == m


def test_champ_vide_cote_easyocr_ne_change_rien():
    out = veto([med("Losec 20mg", "1 gélule", "le matin", "1 mois")],
               [med("Losec 20mg", "?", None, None)])
    assert out[0]["dose"] == "1 gélule"
    assert out[0]["frequence"] == "le matin"