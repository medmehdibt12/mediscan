"""Enrichissement : connecteurs testés sur des réponses SIMULÉES conformes au schéma documenté de chaque API.
Les textes sont des textes de test (préfixe FIXTURE), pas des données médicales. Les vrais appels réseau sont faits par
l'utilisateur sur sa machine (voir docs/CONNAISSANCES.md)."""
from datetime import datetime, timedelta

import httpx

from app import models
from app.connectors.http import Fetcher
from app.database import SessionLocal
from app.services import enrichment_service as es
from app.services import knowledge_service as ks

LABEL = {"results": [{"set_id": "SET-FIXTURE-1", "effective_time": "20240115", "version": "3",
                      "indications_and_usage": ["FIXTURE indication text."], "contraindications": ["FIXTURE contraindication text."],
                      "adverse_reactions": ["FIXTURE adverse reactions text."], "warnings": ["FIXTURE warnings text."],
                      "precautions": ["FIXTURE precautions (ne doit pas doubler)."], "drug_interactions": ["FIXTURE interaction text."],
                      "storage_and_handling": ["FIXTURE storage text."],
                      "openfda": {"generic_name": ["ACETAMINOPHEN"], "spl_set_id": ["SET-FIXTURE-1"]}}]}


def make(handlers=None, calls=None):
    def h(req: httpx.Request):
        url = str(req.url)
        if calls is not None:
            calls.append(url)
        if handlers and "all" in handlers:
            return handlers["all"](req)
        if "rxcui.json" in url:
            return httpx.Response(200, json={"idGroup": {"name": "acetaminophen", "rxnormId": ["161"]}})
        if "/rxcui/161/properties" in url:
            return httpx.Response(200, json={"properties": {"rxcui": "161", "name": "Acetaminophen", "tty": "IN"}})
        if "api.fda.gov" in url:
            return httpx.Response(200, json=LABEL)
        if "dailymed" in url:
            return httpx.Response(200, json={"data": [{"setid": "SET-FIXTURE-1", "title": "FIXTURE title", "published_date": "Jan 15, 2024"}]})
        if "medlineplus" in url:
            return httpx.Response(200, json={"feed": {"entry": [{"title": {"_value": "FIXTURE page"}, "link": [{"href": "https://medlineplus.gov/druginfo/fixture.html"}]}]}})
        if "pubchem" in url:
            return httpx.Response(200, json={"PropertyTable": {"Properties": [{"CID": 1983, "MolecularFormula": "C8H9NO2", "IUPACName": "FIXTURE-iupac"}]}})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(h))


def sub(db, name="paracétamol"):
    return db.query(models.Substance).filter_by(key=ks.key(name)).one()


def test_enrichissement_complet_avec_provenance(client):
    with SessionLocal() as db:
        f = Fetcher(db, client=make())
        rep = es.enrich_substance(db, sub(db), f)
        assert rep["verified"] and {v["status"] for v in rep["sources"].values()} == {"ok"}
        facts = {x.kind: x for x in db.query(models.KnowledgeFact).filter_by(substance_id=sub(db).id).all()}
        assert set(facts) == {"indication", "contraindication", "side_effect", "precaution", "storage", "interaction_text", "reference"}
        ind = facts["indication"]
        assert ind.text == "FIXTURE indication text." and ind.country == "US" and ind.language == "en"          # texte repris tel quel
        assert ind.external_id == "SET-FIXTURE-1:indications_and_usage" and ind.validation_status == "imported"
        assert ind.source_updated_at == datetime(2024, 1, 15) and ind.reference_url.endswith("SET-FIXTURE-1")
        assert facts["precaution"].text == "FIXTURE warnings text."        # un seul champ « précautions » : warnings prime sur precautions
        assert facts["reference"].reference_url == "https://medlineplus.gov/druginfo/fixture.html"
        x = {(r.id_type): r for r in db.query(models.SubstanceXref).filter_by(substance_id=sub(db).id)}
        assert x["rxcui"].value == "161" and x["rxcui"].match == "exact" and x["pubchem_cid"].value == "1983" and "spl_set_id" in x
        # idempotent : une seconde exécution ne crée rien
        again = es.enrich_substance(db, sub(db), f)
        assert again["facts"] == {"created": 0, "updated": 0, "unchanged": 7}


def test_fiche_produit_montre_les_notices_avec_source(client, auth):
    with SessionLocal() as db:
        es.enrich_substance(db, sub(db), Fetcher(db, client=make()))
    p = client.get("/knowledge/search", headers=auth, params={"q": "dolip"}).json()["products"][0]
    card = client.get(f"/knowledge/products/{p['id']}", headers=auth).json()
    ind = card["facts"]["indication"][0]
    assert ind["text"] == "FIXTURE indication text." and ind["source"]["code"] == "openfda" and ind["country"] == "US"
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"name": "Doliprane 1000mg"}]}).json()["items"][0]
    assert "indication" not in r["missing"] and r["facts"]["indication"][0]["source"]["code"] == "openfda"


def test_identite_incertaine_donne_a_relire(client, auth):
    """RxNorm ne reconnaît la substance que par un synonyme : les notices ne sont pas utilisables avant relecture."""
    with SessionLocal() as db:
        s = sub(db, "ibuprofène")
        # le nom essayé « ibuprofen » est reconnu sous un nom différent (« Acetaminophen » dans la réponse simulée)
        es.enrich_substance(db, s, Fetcher(db, client=make()))
        assert {x.validation_status for x in db.query(models.KnowledgeFact).filter_by(substance_id=s.id)} == {"pending_review"}
        assert db.query(models.SubstanceXref).filter_by(substance_id=s.id, id_type="rxcui").one().match == "alias"
    p = client.get("/knowledge/search", headers=auth, params={"q": "advil"}).json()["products"][0]
    assert client.get(f"/knowledge/products/{p['id']}", headers=auth).json()["facts"] == {}


def test_source_indisponible_ne_bloque_pas_et_dit_non_verifie(client):
    def down(req):
        raise httpx.ConnectError("réseau coupé")
    with SessionLocal() as db:
        rep = es.enrich_substance(db, sub(db), Fetcher(db, client=make({"all": down})))
        assert rep["verified"] is False and "Impossible de vérifier" in rep["message"]
        assert rep["sources"]["rxnorm"]["status"] == "unavailable"
        assert db.query(models.KnowledgeFact).count() == 0


def test_erreur_http_et_reponse_illisible(client):
    with SessionLocal() as db:
        r = es.enrich_substance(db, sub(db), Fetcher(db, client=make({"all": lambda q: httpx.Response(503)})))
        assert r["sources"]["rxnorm"]["status"] == "unavailable" and "503" in r["sources"]["rxnorm"]["reason"]
        r = es.enrich_substance(db, sub(db), Fetcher(db, client=make({"all": lambda q: httpx.Response(200, text="<html>")}), ttl_hours=0))
        assert r["sources"]["rxnorm"]["status"] == "unavailable"


def test_introuvable_n_est_pas_une_erreur(client):
    with SessionLocal() as db:
        r = es.enrich_substance(db, sub(db), Fetcher(db, client=make({"all": lambda q: httpx.Response(404)})))
        assert r["sources"]["rxnorm"]["status"] == "not_found" and r["verified"] is False


def test_cache_evite_les_appels_et_sert_de_secours(client):
    calls = []
    with SessionLocal() as db:
        f = Fetcher(db, client=make(calls=calls))
        es.enrich_substance(db, sub(db), f)
        n = len(calls)
        es.enrich_substance(db, sub(db), f)
        assert len(calls) == n                                   # tout vient du cache
        # cache périmé + source coupée : la réponse en cache est utilisée et signalée comme périmée
        for row in db.query(models.SourceCache):
            row.fetched_at = datetime.now() - timedelta(days=30)
        db.commit()

        def down(req):
            raise httpx.ConnectError("coupé")
        rep = es.enrich_substance(db, sub(db), Fetcher(db, client=make({"all": down})))
        assert rep["sources"]["rxnorm"].get("stale_cache") is True and rep["sources"]["rxnorm"]["status"] == "ok"


def test_notice_d_une_autre_substance_est_ignoree(client):
    other = {"results": [{**LABEL["results"][0], "openfda": {"generic_name": ["SOMETHING ELSE"]}}]}
    def h(req):
        if "api.fda.gov" in str(req.url):
            return httpx.Response(200, json=other)
        return httpx.Response(404)
    with SessionLocal() as db:
        r = es.enrich_substance(db, sub(db), Fetcher(db, client=make({"all": h})), sources=("openfda",))
        assert r["sources"]["openfda"]["status"] == "not_found" and db.query(models.KnowledgeFact).count() == 0


def test_seules_des_donnees_publiques_sont_envoyees(client, auth):
    calls = []
    client.patch("/auth/me", headers=auth, json={"allergies": ["pénicilline"]})
    with SessionLocal() as db:
        es.enrich_substance(db, sub(db), Fetcher(db, client=make(calls=calls)))
    assert calls and not any("a@test.fr" in c or "p%C3%A9nicilline" in c for c in calls)


def test_execution_consignee_et_selection(client):
    with SessionLocal() as db:
        picked = es.pick_substances(db, 3)
        assert len(picked) == 3
        out = es.run_enrichment(db, Fetcher(db, client=make({"all": lambda q: httpx.Response(404)})), limit=3)
        assert out["status"] == "failed" and out["unverified"] == 3
        run = db.query(models.SyncRun).one()
        assert run.kind == "enrich" and run.finished_at and run.report["counts"]["substances"] == 3
        assert [x.id for x in es.pick_substances(db, 3)] == [x.id for x in picked]   # rien d'enrichi : on réessaiera les mêmes


def test_routes_de_synchronisation_reservees_aux_relecteurs(client, auth):
    assert client.post("/knowledge/sync/enrich", headers=auth, json={"limit": 2}).status_code == 403
    assert client.get("/knowledge/sync/status", headers=auth).status_code == 403
    with SessionLocal() as db:
        db.query(models.User).filter_by(email="a@test.fr").one().role = "reviewer"
        db.commit()
    st = client.get("/knowledge/sync/status", headers=auth).json()
    assert st["running"] is False and st["runs"] == [] and st["facts"] == []
    assert client.post("/knowledge/sync/enrich", headers=auth, json={"limit": 0}).status_code == 422


def test_cli_status(client, capsys):
    from app.connectors import sync
    assert sync.main(["status"]) == 0
    assert '"products_by_country"' in capsys.readouterr().out
