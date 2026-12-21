"""Base de connaissances, allergies (4 niveaux), interactions par paires, analyse comparative, relecture humaine."""
from datetime import date

import pytest

from app import models
from app.database import SessionLocal
from app.services import knowledge_service as ks
from tests.conftest import add_meds, register


def consent(client, auth, **kw):
    r = client.put("/health-profile/consent", headers=auth, json={"accept": True, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def allergy(client, auth, kind, label, **kw):
    return client.post("/allergies", headers=auth, json={"kind": kind, "label": label, **kw})


def pid(name):
    with SessionLocal() as db:
        return db.query(models.Product).filter_by(name=name).one().id


# ---------- Phase 2 : schéma et provenance ----------

def test_synchronisation_complete_et_idempotente(client):
    with SessionLocal() as db:
        n_drugs = db.query(models.Drug).count()
        before = {t: db.query(m).count() for t, m in (("p", models.Product), ("s", models.Substance), ("i", models.InteractionRecord))}
        assert before["p"] == n_drugs and before["i"] == db.query(models.Interaction).count()
        assert ks.sync_from_catalog(db)["products"] == 0 and ks.sync_from_catalog(db)["interactions"] == 0
        assert {t: db.query(m).count() for t, m in (("p", models.Product), ("s", models.Substance), ("i", models.InteractionRecord))} == before


def test_chaque_donnee_porte_sa_provenance(client, auth):
    p = client.get(f"/knowledge/products/{pid('Doliprane 1000mg')}", headers=auth).json()
    assert p["source"]["code"] == "mediscan_catalog" and p["external_id"].startswith("drug:")
    assert p["validation_status"] == "imported" and p["reliability"] == "curated" and p["fetched_at"]
    assert p["country"] is None                      # le pays n'est pas inventé
    assert p["components"][0]["name"] == "paracétamol" and p["components"][0]["amount"] == "1000 mg"
    assert p["facts"] == {}                          # aucune indication fabriquée
    srcs = {s["code"] for s in client.get("/knowledge/sources", headers=auth).json()}
    assert {"mediscan_catalog", "ddinter"} <= srcs


def test_resolution_exacte_alias_et_inconnu(client):
    with SessionLocal() as db:
        assert ks.resolve(db, "DOLIPRANE 1000mg")["type"] == "product"
        assert ks.resolve(db, "acetaminophen")["name"] == "paracétamol"        # alias anglais
        assert ks.resolve(db, "Paracetamol")["name"] == "paracétamol"          # accents ignorés
        assert ks.resolve(db, "doliprane")["type"] == "product"                # début de nom, un seul produit : accepté
        assert ks.resolve(db, "dolpirane") is None                             # faute de frappe : jamais de devinette
        assert ks.resolve(db, "zzzz") is None


def test_recherche_et_stats(client, auth):
    r = client.get("/knowledge/search", headers=auth, params={"q": "dolip"}).json()
    assert r["found"] and r["products"][0]["name"].startswith("Doliprane")
    assert client.get("/knowledge/search", headers=auth, params={"q": "xqzxq"}).json()["message"] == "Non trouvé dans la base locale."
    st = client.get("/knowledge/stats", headers=auth).json()
    assert st["products"] == 54 and st["interaction_records"] == 247 and st["interactions_by_level"]["major"] == 30
    assert client.get("/knowledge/search", params={"q": "dol"}).status_code == 401


# ---------- Phase 4 : allergies ----------

def test_consentement_obligatoire(client, auth):
    assert allergy(client, auth, "substance", "paracétamol").status_code == 403
    assert client.put("/health-profile/consent", headers=auth, json={"accept": False}).status_code == 400
    consent(client, auth)
    assert allergy(client, auth, "substance", "paracétamol").status_code == 201


def test_correspondance_confirmee_par_substance_et_par_alias(client, auth):
    consent(client, auth)
    a = allergy(client, auth, "substance", "acetaminophen").json()
    assert a["recognised_as"] == {"type": "substance", "name": "paracétamol"}
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}, {"name": "Efferalgan 500mg"}]}).json()
    for card in r["items"]:
        chk = card["allergy_check"]
        assert chk["level"] == "confirmed"
        f = chk["findings"][0]
        assert f["component"] == "paracétamol" and f["source"]["code"] == "mediscan_catalog" and f["external_id"].startswith("drug:")
    assert r["allergy_summary"]["confirmed"] == 2


def test_famille_declaree_donne_a_verifier_pas_confirme(client, auth):
    consent(client, auth)
    allergy(client, auth, "family", "AINS")
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Advil 400mg"}, {"name": "Doliprane 1000mg"}]}).json()
    by = {c["name"]: c["allergy_check"] for c in r["items"]}
    assert by["Advil 400mg"]["level"] == "to_verify"
    assert "ne prouve pas" in by["Advil 400mg"]["findings"][0]["explanation"]
    assert by["Doliprane 1000mg"]["level"] == "none_found" and "ne prouve pas l'absence de risque" in by["Doliprane 1000mg"]["notice"]


def test_meme_classe_therapeutique_ne_vaut_pas_identite(client, auth):
    """Allergie à l'ibuprofène : le diclofénac (aussi AINS) n'est PAS signalé, la classe n'implique pas d'allergie croisée."""
    consent(client, auth)
    allergy(client, auth, "substance", "ibuprofène")
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Voltarène 50mg"}, {"name": "Advil 400mg"}]}).json()
    by = {c["name"]: c["allergy_check"]["level"] for c in r["items"]}
    assert by == {"Voltarène 50mg": "none_found", "Advil 400mg": "confirmed"}


def test_groupe_d_allergie_croisee_documente_donne_a_verifier(client, auth):
    """Un groupe chemical_family issu d'une source (ici créé par le test) déclenche « à vérifier », jamais « confirmé »."""
    with SessionLocal() as db:
        src = ks.ensure_source(db, "mediscan_catalog")
        g = models.SubstanceFamily(key="penicillines", name="pénicillines", kind="chemical_family", source_id=src.id,
                                   reliability="official", validation_status="validated")
        db.add(g); db.flush()
        for n in ("amoxicilline", "céfixime"):
            db.add(models.FamilyMember(family_id=g.id, substance_id=db.query(models.Substance).filter_by(key=ks.key(n)).one().id))
        db.commit()
    consent(client, auth)
    allergy(client, auth, "substance", "amoxicilline")
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Céfixime 200mg"}, {"name": "Clamoxyl 1g"}]}).json()
    by = {c["name"]: c["allergy_check"] for c in r["items"]}
    assert by["Céfixime 200mg"]["level"] == "to_verify" and "pénicillines" in by["Céfixime 200mg"]["findings"][0]["explanation"]
    assert by["Clamoxyl 1g"]["level"] == "confirmed"


def test_excipient_information_insuffisante_puis_confirmee(client, auth):
    consent(client, auth)
    allergy(client, auth, "excipient", "lactose")
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}]}).json()
    assert r["items"][0]["allergy_check"]["level"] == "insufficient"
    with SessionLocal() as db:                                     # une source documente l'excipient
        p = db.query(models.Product).filter_by(name="Doliprane 1000mg").one()
        db.add(models.ProductComponent(product_id=p.id, role="excipient", name="Lactose", name_key="lactose", source_id=p.source_id))
        db.commit()
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}]}).json()
    assert r["items"][0]["allergy_check"]["level"] == "confirmed"


def test_famille_inconnue_ou_substance_sans_composition_donne_insuffisant(client, auth):
    consent(client, auth)
    allergy(client, auth, "family", "famille inventée")
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}]}).json()
    assert r["items"][0]["allergy_check"]["level"] == "insufficient"


def test_ancienne_liste_d_allergies_est_lue(client, auth):
    client.patch("/auth/me", headers=auth, json={"allergies": ["paracétamol"]})
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}]}).json()
    assert r["items"][0]["allergy_check"]["level"] == "confirmed"


def test_allergies_privees_et_suppression(client, auth):
    consent(client, auth)
    a = allergy(client, auth, "substance", "ibuprofène").json()
    other = register(client, "b@test.fr")
    assert client.get("/health-profile", headers=other).json()["allergies"] == []
    assert client.delete(f"/allergies/{a['id']}", headers=other).status_code == 404       # pas celle de l'autre
    r = client.post("/analysis/compare", headers=other, json={"items": [{"name": "Advil 400mg"}]}).json()
    assert r["items"][0]["allergy_check"]["level"] == "none_found"
    client.patch("/auth/me", headers=auth, json={"allergies": ["pénicilline"]})
    out = client.delete("/health-profile", headers=auth).json()
    assert out["profile_deleted"] and out["allergies_deleted"] == 2
    p = client.get("/health-profile", headers=auth).json()
    assert p["consent"] is False and p["allergies"] == [] and p["legacy_allergies"] == []


# ---------- Phase 5 : interactions par paires ----------

def test_paires_a_b_a_c_b_c_et_niveaux_de_la_source(client, auth):
    r = client.post("/analysis/compare", headers=auth, json={"items": [
        {"name": "Coumadine 5mg"}, {"name": "Advil 400mg"}, {"name": "Doliprane 1000mg"}]}).json()["interactions"]
    assert len(r["pairs"]) == 3
    doc = {frozenset(p["entities"]): p["level"] for p in r["pairs"] if p["status"] == "documented"}
    assert doc == {frozenset({"Coumadine 5mg", "Advil 400mg"}): "major", frozenset({"Coumadine 5mg", "Doliprane 1000mg"}): "moderate"}
    i = r["interactions"][0]                                   # triées par gravité : la majeure d'abord
    assert i["level"] == "major" and i["source_level"] == "majeure" and i["source"]["code"] == "ddinter"
    assert set(i["substances"]) == {"warfarine", "ibuprofène"} and "ddinter" not in i["why"] and "DDInter" in i["why"]
    assert "n'arrêtez" in r["notice"] and i["precautions"] is None          # rien n'est inventé : mécanisme / précautions absents
    other = [p for p in r["pairs"] if p["status"] != "documented"]
    assert [p["status"] for p in other] == ["no_documented_interaction"] and set(other[0]["entities"]) == {"Advil 400mg", "Doliprane 1000mg"}
    assert all("ne prouve pas l'absence de risque" in p["note"] for p in other)


def test_doublon_de_substance_distinct_d_une_interaction(client, auth):
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}, {"name": "Efferalgan 500mg"}]}).json()["interactions"]
    assert r["interactions"] == [] and r["pairs"][0]["status"] == "same_substance"
    assert r["duplicates"][0]["substance"] == "paracétamol" and "cumul de doses" in r["duplicates"][0]["message"]


def test_ordre_des_medicaments_sans_effet(client, auth):
    a = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Coumadine 5mg"}, {"name": "Advil 400mg"}]}).json()["interactions"]
    b = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Advil 400mg"}, {"name": "Coumadine 5mg"}]}).json()["interactions"]
    assert [x["level"] for x in a["interactions"]] == [x["level"] for x in b["interactions"]] and a["max_level"] == b["max_level"] == "major"


def test_substance_sans_donnee_donne_donnees_insuffisantes(client, auth):
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Spasfon 80mg"}, {"name": "Doliprane 1000mg"}]})
    p = r.json()["interactions"]["pairs"][0]
    assert p["status"] == "insufficient_data" and p["level"] is None


def test_comparaison_de_substances_entre_elles(client, auth):
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "warfarine"}, {"name": "ibuprofenne"}]}).json()
    assert r["unresolved"][0]["input"] == "ibuprofenne"        # faute de frappe : pas de devinette
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "warfarine"}, {"name": "ibuprofen"}]}).json()   # alias anglais
    assert r["interactions"]["max_level"] == "major" and r["items"][0]["entity"] == "substance"


def test_donnee_non_validee_n_alimente_pas_l_analyse(client, auth):
    with SessionLocal() as db:
        a, b = (db.query(models.Substance).filter_by(key=k).one().id for k in ("paracetamol", "diclofenac"))
        src = ks.ensure_source(db, "ddinter")
        rec = models.InteractionRecord(substance_a_id=min(a, b), substance_b_id=max(a, b), level="contraindicated",
                                       source_level="X", source_id=src.id, validation_status="pending_review")
        db.add(rec); db.commit(); rid = rec.id
    body = {"items": [{"name": "Doliprane 1000mg"}, {"name": "Voltarène 50mg"}]}
    assert client.post("/analysis/compare", headers=auth, json=body).json()["interactions"]["interactions"] == []
    # validation par un relecteur : alors seulement la donnée est utilisée
    assert client.post(f"/knowledge/review/interactions/{rid}", headers=auth, json={"decision": "validate"}).status_code == 403
    with SessionLocal() as db:
        db.query(models.User).filter_by(email="a@test.fr").one().role = "reviewer"; db.commit()
    assert rid in [x["id"] for x in client.get("/knowledge/review", headers=auth).json()["interactions"]]
    assert client.post(f"/knowledge/review/interactions/{rid}", headers=auth, json={"decision": "validate"}).json()["validation_status"] == "validated"
    out = client.post("/analysis/compare", headers=auth, json=body).json()["interactions"]
    assert out["interactions"][0]["level"] == "contraindicated" and out["interactions"][0]["validation_status"] == "validated"


# ---------- Analyse comparative : cas limites ----------

def test_nom_inconnu_et_limites(client, auth):
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Médicament Imaginaire"}, {"name": "Doliprane 1000mg"}]}).json()
    assert r["unresolved"][0]["input"] == "Médicament Imaginaire" and "Non trouvé" in r["unresolved"][0]["reason"]
    assert "indication" in r["items"][0]["missing"] and r["items"][0]["facts"]["indication"] == []
    assert r["disclaimer"] and r["emergency"] and "190" in r["emergency"]
    assert client.post("/analysis/compare", headers=auth, json={"items": []}).status_code == 422
    assert client.post("/analysis/compare", headers=auth, json={"items": [{"name": f"x{i}"} for i in range(13)]}).status_code == 422
    assert client.post("/analysis/compare", json={"items": [{"name": "Doliprane 1000mg"}]}).status_code == 401


def test_comparer_un_medicament_avec_ma_liste(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "1 fois/jour", "14 jours", date.today().isoformat())])
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Advil 400mg"}], "include_my_medications": True}).json()
    assert {c["name"] for c in r["items"]} == {"Advil 400mg", "Coumadine 5mg"} and r["interactions"]["max_level"] == "major"


def test_grossesse_signalee_sans_inventer_de_contre_indication(client, auth):
    consent(client, auth, pregnancy_status="pregnant")
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Advil 400mg"}]}).json()
    assert r["pregnancy_context"]["status"] == "pregnant" and "ne dispose pas" in r["pregnancy_context"]["message"]


# ---------- Notifications ----------

def test_alerte_allergie_dans_les_notifications(client, auth):
    consent(client, auth)
    allergy(client, auth, "substance", "ibuprofène")
    add_meds(client, auth, [("Advil 400mg", "1 comprimé", "2 fois/jour", "5 jours", date.today().isoformat())])
    items = client.get("/notifications", headers=auth).json()["items"]
    n = next(i for i in items if i["kind"] == "allergie")
    assert n["important"] and "ibuprofène" in n["message"] and n["title"].startswith("Allergie déclarée")
