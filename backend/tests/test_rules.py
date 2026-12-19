from datetime import date

from app.rules import analyze
from app.scheduler import build_schedule, duration_days, times_per_day


def med(nom, dose="1 comprimé", freq="1 fois/jour", duree="5 jours"):
    return {"nom": nom, "dose": dose, "frequence": freq, "duree": duree, "a_confirmer": False}


def types(res):
    return {a["type"] for a in res["alertes"]}


def test_doublon_paracetamol():
    res = analyze([med("Doliprane 1000mg"), med("Efferalgan 500mg")])
    assert "doublon" in types(res)


def test_interaction_majeure():
    res = analyze([med("Coumadine 5mg"), med("Advil 400mg")])
    assert any(a["type"] == "interaction" and a["niveau"] == "danger" for a in res["alertes"])


def test_pas_de_donnees():
    res = analyze([med("Spasfon 80mg")])
    assert "pas_de_donnees" in types(res)


def test_allergie():
    res = analyze([med("Doliprane 1000mg")], {"allergies": ["paracétamol"]})
    assert "allergie" in types(res)


def test_nom_inconnu_a_confirmer():
    res = analyze([{"nom": None, "nom_lu": "TIMOFEROL", "dose": None, "frequence": None, "duree": None}])
    assert "a_confirmer" in types(res)


def test_parsers():
    assert times_per_day("3 fois/jour") == 3
    assert times_per_day("matin et soir") == 2
    assert times_per_day("? fois/jour") is None
    assert duration_days("2 semaines") == 14
    assert duration_days("? jours") is None


def test_planning_matin_et_soir():
    prises, _ = build_schedule(
        [med("Doliprane 1000mg", freq="matin et soir", duree="3 jours")], start=date(2026, 11, 23)
    )
    assert len(prises) == 6
    assert prises[0]["heure"] == "08:00" and prises[1]["heure"] == "20:00"


def test_non_planifiable():
    prises, rest = build_schedule([med("Doliprane 1000mg", freq="? fois/jour")])
    assert prises == [] and len(rest) == 1

def test_allergie_nom_commercial():
    res = analyze([med("Clamoxyl 500mg")], {"allergies": ["Clamoxyl"]})
    assert "allergie" in types(res)


def test_allergie_sans_accent():
    res = analyze([med("Advil 400mg")], {"allergies": ["ibuprofene"]})
    assert "allergie" in types(res)    