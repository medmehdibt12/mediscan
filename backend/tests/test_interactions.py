from conftest import add_meds

START = "2026-12-14"


def test_alertes_sur_medicaments_confirmes(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", START),
                            ("Advil 400mg", "1 comprimé", "2 fois/jour", "7 jours", START)])
    r = client.get("/interactions/analysis", headers=auth).json()
    assert r["niveau_max"] == "danger"
    assert any(a["type"] == "interaction" and a["niveau"] == "danger" for a in r["alertes"])
    assert "ne prouve pas" in r["avis"]


def test_doublon_et_allergie_du_profil(client, auth):
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", START),
                            ("Efferalgan 500mg", "1 comprimé", "3 fois/jour", "5 jours", START)])
    client.patch("/auth/me", headers=auth, json={"allergies": ["paracétamol"]})
    types = {a["type"] for a in client.get("/interactions/analysis", headers=auth).json()["alertes"]}
    assert {"doublon", "allergie"} <= types


def test_absence_de_donnees_n_est_pas_presentee_comme_sure(client, auth):
    add_meds(client, auth, [("Spasfon 80mg", "1 comprimé", "3 fois/jour", "3 jours", START)])
    r = client.get("/interactions/analysis", headers=auth).json()
    assert [a["type"] for a in r["alertes"]] == ["pas_de_donnees"]
    assert "pas absence de risque" in r["alertes"][0]["message"]


def test_scan_non_confirme_ne_declenche_aucune_alerte(client, auth, scan):
    r = client.get("/interactions/analysis", headers=auth).json()
    assert r["alertes"] == [] and r["medicaments_analyses"] == []


def test_graphe_de_mes_medicaments(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", START),
                            ("Advil 400mg", "1 comprimé", "2 fois/jour", "7 jours", START),
                            ("Spasfon 80mg", "1 comprimé", "3 fois/jour", "3 jours", START)])
    g = client.get("/interactions/graph?scope=mine", headers=auth).json()
    ids = {n["id"] for n in g["nodes"]}
    assert ids == {"warfarine", "ibuprofène", "phloroglucinol"} and all(n["mine"] for n in g["nodes"])
    assert len(g["edges"]) == 1 and g["edges"][0]["level"] == "danger"
    spas = next(n for n in g["nodes"] if n["id"] == "phloroglucinol")
    assert spas["has_documented_data"] is False and spas["drugs"] == ["Spasfon 80mg"]
    assert g["legend"] and g["avis"] and g["list"][0]["severity"] == "majeure"   # alternative accessible


def test_graphe_complet_et_filtres(client, auth):
    allg = client.get("/interactions/graph?scope=all", headers=auth).json()
    assert len(allg["edges"]) == 247
    maj = client.get("/interactions/graph?scope=all&severity=majeure", headers=auth).json()
    assert len(maj["edges"]) == 30 and {e["severity"] for e in maj["edges"]} == {"majeure"}
    mine = client.get("/interactions/graph?scope=all&severity=modérée&severity=mineure", headers=auth).json()
    assert len(mine["edges"]) == 182 + 35
    q = client.get("/interactions/graph?scope=all&q=Coumadine", headers=auth).json()
    assert q["edges"] and all("warfarine" in (e["source"], e["target"]) for e in q["edges"])
    assert client.get("/interactions/graph?scope=autre", headers=auth).status_code == 422


def test_graphe_sans_medicament_est_vide(client, auth):
    g = client.get("/interactions/graph?scope=mine", headers=auth).json()
    assert g["nodes"] == [] and g["edges"] == []
