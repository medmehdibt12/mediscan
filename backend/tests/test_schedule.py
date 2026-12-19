from datetime import datetime

from conftest import add_meds

S = "2026-12-14"


def setup_meds(client, auth):
    return add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", S)])


def test_vue_jour_semaine_mois(client, auth):
    setup_meds(client, auth)
    day = client.get("/schedule?view=day&day=2026-12-16", headers=auth).json()
    assert day["total"] == 3 and [e["heure"] for e in day["days"]["2026-12-16"]] == ["08:00", "14:00", "20:00"]
    week = client.get("/schedule?view=week&day=2026-12-16", headers=auth).json()
    assert (week["from"], week["to"]) == ("2026-12-14", "2026-12-20") and week["total"] == 15
    month = client.get("/schedule?view=month&day=2026-12-16", headers=auth).json()
    assert (month["from"], month["to"]) == ("2026-12-01", "2026-12-31") and month["total"] == 15
    other = client.get("/schedule?view=month&day=2027-01-10", headers=auth).json()
    assert other["total"] == 0


def test_vue_invalide(client, auth):
    assert client.get("/schedule?view=annee", headers=auth).status_code == 422


def test_planning_utilise_les_horaires_du_profil(client, auth):
    setup_meds(client, auth)
    client.patch("/auth/me", headers=auth, json={"wake": "07:00", "bed": "23:00"})
    day = client.get("/schedule?view=day&day=2026-12-14", headers=auth).json()
    assert [e["heure"] for e in day["days"]["2026-12-14"]] == ["07:00", "14:00", "21:00"]


def test_duree_et_suivi_de_traitement(client, auth):
    setup_meds(client, auth)
    t = client.get("/schedule/timeline?day=2026-12-16", headers=auth).json()[0]
    assert (t["start"], t["end"], t["state"], t["days_left"]) == ("2026-12-14", "2026-12-18", "en cours", 3)
    assert client.get("/schedule/timeline?day=2026-12-20", headers=auth).json()[0]["state"] == "terminé"
    assert client.get("/schedule/timeline?day=2026-12-01", headers=auth).json()[0]["state"] == "à venir"


def test_duree_illisible_non_planifiee(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", None, S)])
    s = client.get("/schedule?view=week&day=2026-12-16", headers=auth).json()
    assert s["total"] == 0 and s["non_planifies"][0]["medicament"] == "Coumadine 5mg"
    assert client.get("/schedule/timeline", headers=auth).json()[0]["state"] == "durée inconnue"


def test_medicament_arrete_exclu_et_modifiable(client, auth):
    mid = setup_meds(client, auth)[0]
    assert client.patch(f"/medications/{mid}", headers=auth, json={"active": False}).json()["active"] is False
    assert client.get("/schedule?view=week&day=2026-12-16", headers=auth).json()["total"] == 0
    assert client.get("/schedule/timeline", headers=auth).json()[0]["state"] == "arrêté"
    client.patch(f"/medications/{mid}", headers=auth, json={"active": True, "frequence": "matin et soir"})
    assert client.get("/schedule?view=day&day=2026-12-16", headers=auth).json()["total"] == 2


def test_scan_non_confirme_pas_dans_le_planning(client, auth, scan):
    assert client.get("/schedule?view=month", headers=auth).json()["total"] == 0


def test_rappels_et_preferences(client, auth):
    setup_meds(client, auth)
    now = "2026-12-16T07:00:00"
    r = client.get(f"/notifications/upcoming?now={now}", headers=auth).json()
    assert r["enabled"] and [x["at"] for x in r["reminders"]][:3] == [
        "2026-12-16T08:00:00", "2026-12-16T14:00:00", "2026-12-16T20:00:00"]
    client.patch("/auth/me", headers=auth, json={"notify_lead_min": 30})
    r2 = client.get(f"/notifications/upcoming?now={now}&hours=2", headers=auth).json()
    assert r2["reminders"][0]["remind_at"] == "2026-12-16T07:30:00"
    client.patch("/auth/me", headers=auth, json={"notify_enabled": False})
    r3 = client.get(f"/notifications/upcoming?now={now}", headers=auth).json()
    assert r3 == {"enabled": False, "reminders": []}


def test_medicaments_d_un_autre_utilisateur_invisibles(client, auth):
    from conftest import register
    mid = setup_meds(client, auth)[0]
    other = register(client, "autre@test.fr")
    assert client.get("/medications", headers=other).json() == []
    assert client.patch(f"/medications/{mid}", headers=other, json={"active": False}).status_code == 404
    assert client.delete(f"/medications/{mid}", headers=other).status_code == 404
    assert client.get("/schedule?view=month&day=2026-12-16", headers=other).json()["total"] == 0


def test_recherche_catalogue_sans_accents(client, auth):
    r = client.get("/medications/search/catalog?q=ibuprofene", headers=auth).json()
    assert {d["brand_name"] for d in r} >= {"Advil 400mg", "Ibuprofène 200mg"}
