"""Produits personnels : compléments alimentaires et médicaments hors catalogue, lus, enregistrés et confirmés SANS être
présentés comme vérifiés."""
from app.extraction import name_hints

LACTI = "– LACTIBIANE, 1 sachet dans un verre d'eau le matin pendant 10 jours."


def test_indice_de_nom_en_debut_de_ligne():
    assert name_hints(LACTI)[0] == "LACTIBIANE"
    assert name_hints("Lactibiane 1 sachet le matin pendant 10 jours")[0] == "Lactibiane"
    assert name_hints("– LACTIBIANE ]scchot dans un verre decu le matin pencont 10 jcurs")[0] == "LACTIBIANE"
    assert name_hints("Prendre 1 comprimé le soir") == []


def _scan(client, auth, fake_ocr, lines):
    fake_ocr["lines"], fake_ocr["details"] = list(lines), None
    r = client.post("/scans", files={"file": ("o.png", _png(), "image/png")}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()


def _png():
    from conftest import png_bytes
    return png_bytes()


def test_creer_lister_supprimer_un_produit(client, auth):
    r = client.post("/products", json={"name": "Lactibiane Référence", "category": "complement_alimentaire"}, headers=auth)
    assert r.status_code == 201 and r.json()["verifie"] is False
    again = client.post("/products", json={"name": "LACTIBIANE référence", "category": "autre"}, headers=auth).json()
    assert again["id"] == r.json()["id"] and again["category"] == "complement_alimentaire"     # pas de doublon, pas d'écrasement
    assert [p["name"] for p in client.get("/products", headers=auth).json()["products"]] == ["Lactibiane Référence"]
    assert client.delete(f"/products/{r.json()['id']}", headers=auth).status_code == 204
    assert client.get("/products", headers=auth).json()["products"] == []


def test_validation_des_entrees(client, auth):
    assert client.post("/products", json={"name": "x"}, headers=auth).status_code == 422
    assert client.post("/products", json={"name": "Lactibiane", "category": "magie"}, headers=auth).status_code == 422
    assert client.post("/products", json={"name": "A" * 121}, headers=auth).status_code == 422


def test_produits_prives_par_utilisateur(client, auth):
    from conftest import register
    auth2 = register(client, email="b@test.fr")
    client.post("/products", json={"name": "Lactibiane"}, headers=auth)
    assert client.get("/products", headers=auth2).json()["products"] == []
    pid = client.get("/products", headers=auth).json()["products"][0]["id"]
    assert client.delete(f"/products/{pid}", headers=auth2).status_code == 404


def test_confirmer_un_produit_hors_catalogue(client, auth, fake_ocr):
    scan = _scan(client, auth, fake_ocr, ["LACTIBIANE : 1 sachet le matin pendant 10 jours"])
    item = scan["items"][0]
    assert item["drug_name"] is None
    # sans enregistrement ni choix : toujours refusé
    assert client.post(f"/scans/{scan['id']}/confirm", json={"item_ids": [item["id"]]}, headers=auth).status_code == 422
    # un nom hors base ne passe pas par drug_name
    bad = client.patch(f"/scans/{scan['id']}/items/{item['id']}", json={"drug_name": "Lactibiane"}, headers=auth)
    assert bad.status_code == 422
    ok = client.patch(f"/scans/{scan['id']}/items/{item['id']}",
                      json={"custom_name": "Lactibiane", "category": "complement_alimentaire"}, headers=auth)
    assert ok.status_code == 200 and ok.json()["effective"]["drug_name"] == "Lactibiane" and ok.json()["effective"]["perso"]
    c = client.post(f"/scans/{scan['id']}/confirm", json={"item_ids": [item["id"]]}, headers=auth)
    assert c.status_code == 200 and c.json()["medications"][0]["verifie"] is False
    meds = client.get("/medications", headers=auth).json()
    assert meds[0]["drug_name"] == "Lactibiane" and meds[0]["verifie"] is False
    assert [p["name"] for p in client.get("/products", headers=auth).json()["products"]] == ["Lactibiane"]


def test_nom_du_catalogue_ne_peut_pas_etre_enregistre_comme_perso(client, auth, fake_ocr):
    scan = _scan(client, auth, fake_ocr, ["LACTIBIANE : 1 sachet le matin pendant 10 jours"])
    r = client.patch(f"/scans/{scan['id']}/items/{scan['items'][0]['id']}", json={"custom_name": "Doliprane 1000mg"}, headers=auth)
    assert r.status_code == 422                       # sinon on contournerait la vérification d'interactions du catalogue


def test_produit_deja_enregistre_reconnu_au_scan_suivant_sans_etre_confirme(client, auth, fake_ocr):
    client.post("/products", json={"name": "Lactibiane", "category": "complement_alimentaire"}, headers=auth)
    scan = _scan(client, auth, fake_ocr, ["LACTIBIANE : 1 sachet le matin pendant 10 jours"])
    it = scan["items"][0]
    assert it["fields"]["nom"]["status"] == "uncertain" and it["fields"]["nom"]["source"] == "mes produits"
    assert it["status"] == "pending" and it["effective"]["drug_name"] == "Lactibiane"
    assert client.get("/medications", headers=auth).json() == []               # rien n'est ajouté tant que l'utilisateur ne confirme pas
    assert client.post(f"/scans/{scan['id']}/confirm", json={"item_ids": [it["id"]]}, headers=auth).status_code == 200


def test_alerte_non_verifie_dans_les_interactions(client, auth, fake_ocr):
    scan = _scan(client, auth, fake_ocr, ["LACTIBIANE : 1 sachet le matin pendant 10 jours"])
    client.patch(f"/scans/{scan['id']}/items/{scan['items'][0]['id']}", json={"custom_name": "Lactibiane"}, headers=auth)
    client.post(f"/scans/{scan['id']}/confirm", json={"item_ids": [scan["items"][0]["id"]]}, headers=auth)
    r = client.get("/interactions/analysis", headers=auth)
    assert r.status_code == 200
    types = [a["type"] for a in r.json()["alertes"]]
    assert "non_verifie" in types and "pas_de_donnees" not in types


def test_analyse_sans_compte_produit_hors_base(client):
    r = client.post("/prescriptions/analyze", json={"medicaments": [
        {"nom": "Lactibiane", "dose": "1 sachet", "frequence": "le matin", "duree": "10 jours", "a_confirmer": False}], "patient": {}})
    assert r.status_code == 200 and r.json()["alertes"][0]["type"] == "non_verifie"


def test_analyse_liste_les_produits_non_verifies(client, auth, fake_ocr):
    scan = _scan(client, auth, fake_ocr, ["LACTIBIANE : 1 sachet le matin pendant 10 jours"])
    client.patch(f"/scans/{scan['id']}/items/{scan['items'][0]['id']}", json={"custom_name": "Lactibiane"}, headers=auth)
    client.post(f"/scans/{scan['id']}/confirm", json={"item_ids": [scan["items"][0]["id"]]}, headers=auth)
    assert client.get("/interactions/analysis", headers=auth).json()["produits_non_verifies"] == ["Lactibiane"]


def test_base_de_dev_ancienne_recoit_la_colonne(tmp_path):
    """Une base créée avant la migration 0004 (sans catalog_status) est complétée au démarrage, données conservées."""
    import sqlite3
    import subprocess
    import sys
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.execute("create table user_medications (id integer primary key, user_id integer, drug_name text)")
    c.execute("insert into user_medications values (1, 1, 'Doliprane 1000mg')")
    c.commit(); c.close()
    code = ("from app import seed; seed._ensure_columns(); import sqlite3; c=sqlite3.connect(%r); "
            "print(c.execute('select catalog_status from user_medications').fetchall())" % str(db))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=".",
                         env={**__import__("os").environ, "DATABASE_URL": f"sqlite:///{db}", "JWT_SECRET": "x" * 40})
    assert "[('catalogue',)]" in out.stdout, out.stderr[-400:]


def test_les_pistes_de_nom_sont_renvoyees_par_le_scan(client, auth, fake_ocr):
    scan = _scan(client, auth, fake_ocr, ["– LACTIBIANE, 1 sachet dans un verre d'eau le matin pendant 10 jours."])
    assert scan["items"][0]["hints"][0] == "LACTIBIANE"
    assert client.get(f"/scans/{scan['id']}", headers=auth).json()["items"][0]["hints"][0] == "LACTIBIANE"
