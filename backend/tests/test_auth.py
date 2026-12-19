from conftest import register


def test_inscription_connexion_et_profil(client):
    h = register(client)
    me = client.get("/auth/me", headers=h).json()
    assert me["email"] == "a@test.fr" and me["consent_version"]
    r = client.post("/auth/login", json={"email": "A@Test.fr", "password": "motdepasse1"})   # e-mail insensible à la casse
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_consentement_obligatoire(client):
    r = client.post("/auth/register", json={"email": "b@test.fr", "password": "motdepasse1", "accept_terms": False})
    assert r.status_code == 422


def test_email_deja_utilise(client):
    register(client)
    r = client.post("/auth/register", json={"email": "a@test.fr", "password": "motdepasse1", "accept_terms": True})
    assert r.status_code == 409


def test_mauvais_identifiants_meme_message(client):
    register(client)
    bad_pw = client.post("/auth/login", json={"email": "a@test.fr", "password": "faux-faux-1"})
    unknown = client.post("/auth/login", json={"email": "z@test.fr", "password": "motdepasse1"})
    assert bad_pw.status_code == unknown.status_code == 401
    assert bad_pw.json() == unknown.json()


def test_mot_de_passe_trop_court(client):
    r = client.post("/auth/register", json={"email": "c@test.fr", "password": "court", "accept_terms": True})
    assert r.status_code == 422


def test_routes_protegees_sans_jeton(client):
    for path in ("/auth/me", "/scans", "/medications", "/schedule", "/interactions/analysis", "/chat/conversations"):
        assert client.get(path).status_code == 401, path
    assert client.get("/auth/me", headers={"Authorization": "Bearer faux"}).status_code == 401


def test_reglages(client, auth):
    r = client.patch("/auth/me", headers=auth, json={"wake": "07:30", "notify_lead_min": 10, "allergies": ["pénicilline"]})
    assert r.status_code == 200 and r.json()["wake"] == "07:30" and r.json()["allergies"] == ["pénicilline"]
    assert client.patch("/auth/me", headers=auth, json={"wake": "25:99"}).status_code == 422


def test_effacement_du_compte_supprime_tout(client, scan, auth):
    item = scan["items"][0]["id"]
    client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [item]})
    exp = client.get("/auth/me/export", headers=auth).json()
    assert exp["medications"] and exp["scans"]
    assert client.delete("/auth/me", headers=auth).status_code == 204
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        assert db.query(models.User).count() == 0
        assert db.query(models.ScanSession).count() == 0
        assert db.query(models.ExtractedMedication).count() == 0
        assert db.query(models.UserMedication).count() == 0
