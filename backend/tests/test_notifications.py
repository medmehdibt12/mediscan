"""Notifications : calculées sur les données réelles, état « lu » par utilisateur, aucune donnée inventée."""
from datetime import date, datetime, timedelta

from tests.conftest import add_meds, register


def _get(client, auth, now=None):
    p = {"now": now.isoformat()} if now else {}
    r = client.get("/notifications", headers=auth, params=p)
    assert r.status_code == 200, r.text
    return r.json()


def test_necessite_une_authentification(client):
    assert client.get("/notifications").status_code == 401
    assert client.post("/notifications/read", json={}).status_code == 401


def test_compte_vide_aucune_notification(client, auth):
    d = _get(client, auth)
    assert d == {"items": [], "unread": 0, "unread_important": 0}


def test_scan_a_verifier_est_important_et_pointe_vers_le_scanner(client, auth, scan):
    d = _get(client, auth)
    n = next(i for i in d["items"] if i["kind"] == "scan")
    assert n["important"] and n["link"] == "/app/scanner" and not n["read"]
    assert d["unread_important"] >= 1


def test_alerte_de_securite_et_marquage_lu(client, auth):
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", date.today().isoformat()),
                            ("Efferalgan 500mg", "1 comprimé", "3 fois/jour", "5 jours", date.today().isoformat())])
    d = _get(client, auth)
    al = [i for i in d["items"] if i["kind"] == "alerte"]
    assert al and al[0]["important"] and al[0]["link"] == "/app/alertes"
    key = al[0]["key"]

    assert client.post("/notifications/read", headers=auth, json={"keys": [key]}).json() == {"marked": 1}
    d2 = _get(client, auth)
    assert next(i for i in d2["items"] if i["key"] == key)["read"] is True
    assert d2["unread"] == d["unread"] - 1
    # relire la même clé ne crée pas de doublon
    assert client.post("/notifications/read", headers=auth, json={"keys": [key]}).json() == {"marked": 0}


def test_tout_marquer_comme_lu(client, auth, scan):
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", date.today().isoformat())])
    assert _get(client, auth)["unread"] > 0
    assert client.post("/notifications/read", headers=auth, json={}).json()["marked"] > 0
    d = _get(client, auth)
    assert d["unread"] == 0 and all(i["read"] for i in d["items"])


def test_lu_est_propre_a_chaque_utilisateur(client, auth, scan):
    other = register(client, "b@test.fr")
    client.post("/notifications/read", headers=auth, json={})
    assert _get(client, auth)["unread"] == 0
    assert _get(client, other) == {"items": [], "unread": 0, "unread_important": 0}


def test_rappel_de_prise_dans_les_6_heures(client, auth):
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", date.today().isoformat())])
    day = datetime.combine(date.today(), datetime.min.time())
    d = _get(client, auth, now=day + timedelta(hours=7))
    prises = [i for i in d["items"] if i["kind"] == "prise"]
    assert prises and prises[0]["link"] == "/app/planning" and "Doliprane" in prises[0]["message"]
    # trop loin d'une prise : aucun rappel
    assert not [i for i in _get(client, auth, now=day - timedelta(days=30))["items"] if i["kind"] == "prise"]


def test_rappels_coupes_si_notifications_desactivees(client, auth):
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", date.today().isoformat())])
    client.patch("/auth/me", headers=auth, json={"notify_enabled": False})
    day = datetime.combine(date.today(), datetime.min.time())
    assert not [i for i in _get(client, auth, now=day + timedelta(hours=7))["items"] if i["kind"] == "prise"]


def test_fin_de_traitement_proche(client, auth):
    start = (date.today() - timedelta(days=4)).isoformat()
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", start)])
    d = _get(client, auth)
    assert any(i["kind"] == "traitement" for i in d["items"])
