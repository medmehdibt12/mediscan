"""Propositions de catalogue : rien n'entre au catalogue sans validation d'un relecteur habilité.
Les fichiers de tests/fixtures/bdpm suivent le format documenté de la BDPM mais contiennent des données inventées."""
from pathlib import Path

import pytest
from conftest import png_bytes, register
from sqlalchemy.orm import Session

from app import extraction, models
from app.core.config import get_settings
from app.database import engine
from app.services import catalog_review as review

FIX = str(Path(__file__).parent / "fixtures" / "bdpm")
LIGNE = "TESTOMEP 20 mg : 1 gélule, 2 fois/jour, 5 jours"


@pytest.fixture
def bdpm(monkeypatch):
    monkeypatch.setattr(get_settings(), "bdpm_dir", FIX)


def make_reviewer(email="pharma@test.fr"):
    with Session(engine) as db:
        db.query(models.User).filter(models.User.email == email).one().role = "reviewer"
        db.commit()


@pytest.fixture
def pharma(client):
    h = register(client, "pharma@test.fr")
    make_reviewer()
    return h


def n_drugs():
    with Session(engine) as db:
        return db.query(models.Drug).count()


def lookup(client, auth, q="Testomep 20mg", **kw):
    r = client.post("/catalog/lookup", headers=auth, json={"query": q, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_sans_source_configuree_503(client, auth, monkeypatch):
    monkeypatch.setattr(get_settings(), "bdpm_dir", "")
    assert client.post("/catalog/lookup", headers=auth, json={"query": "Testomep"}).status_code == 503
    assert client.get("/catalog/sources", headers=auth).json()[0]["disponible"] is False


def test_recherche_cree_une_proposition_pas_du_catalogue(client, auth, bdpm):
    avant = n_drugs()
    out = lookup(client, auth)
    p = out["proposals"][0]
    assert p["status"] == "a_verifier" and p["brand_name"] == "Testomep 20mg" and p["dci"] == "oméprazole"
    assert p["source"] == "BDPM" and p["source_id"] == "900000002" and p["source_version"]
    assert p["provenance"]["dci"]["source"] == "BDPM" and p["provenance"]["dci"]["at"]
    assert any("Classe thérapeutique" in n for n in p["notes"])
    assert "pas une information médicalement vérifiée" in out["avertissement"]
    assert n_drugs() == avant                                   # RIEN n'est ajouté au catalogue
    assert client.get("/drugs", params={"q": "Testomep"}).json() == []
    assert extraction.match_drug("TESTOMEP 20 mg") is None      # et la reconnaissance ne le connaît pas


def test_recherche_idempotente(client, auth, bdpm):
    a = lookup(client, auth)["proposals"][0]["id"]
    b = lookup(client, auth)["proposals"][0]["id"]
    assert a == b and len(client.get("/catalog/proposals", headers=auth).json()) == 1


def test_deja_au_catalogue_pas_de_proposition(client, auth, bdpm):
    out = lookup(client, auth, "Doliprane 1000mg")
    assert out["proposals"] == [] and out["already_in_catalog"][0]["brand_name"] == "Doliprane 1000mg"


def test_recherche_ne_garde_que_le_nom(client, auth, bdpm):
    """La ligne d'ordonnance entière (posologie...) n'est ni cherchée ni stockée."""
    out = lookup(client, auth, "TESTOMEP 20 mg : 1 gélule, 2 fois/jour, 5 jours")
    assert out["query"] == "TESTOMEP 20 mg" and "gélule" not in str(out["proposals"][0]["query"])


def test_doublon_proche_detecte(client):
    with Session(engine) as db:
        exact, near = review.find_duplicates(db, "Doliprane 1000 mg")
        assert exact is not None and exact.brand_name == "Doliprane 1000mg"
        exact, near = review.find_duplicates(db, "Dolipranne 1000mg")
        assert exact is None and near and near[0]["name"] == "Doliprane 1000mg"


def test_lien_avec_le_scan_conserve_le_texte_ocr(client, auth, fake_ocr, bdpm):
    fake_ocr["lines"] = [LIGNE]
    scan = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    item = scan["items"][0]
    assert item["drug_name"] is None
    out = client.post("/catalog/lookup", headers=auth, json={"scan_item_id": item["id"]}).json()
    p = out["proposals"][0]
    assert p["ocr_text"] and "TESTOMEP" in p["ocr_text"].upper()


def test_scan_d_un_autre_utilisateur_refuse(client, auth, fake_ocr, bdpm):
    fake_ocr["lines"] = [LIGNE]
    scan = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    autre = register(client, "autre@test.fr")
    r = client.post("/catalog/lookup", headers=autre, json={"scan_item_id": scan["items"][0]["id"]})
    assert r.status_code == 404


def test_utilisateur_ne_peut_ni_valider_ni_rejeter_ni_lire_le_journal(client, auth, bdpm):
    pid = lookup(client, auth)["proposals"][0]["id"]
    client.post(f"/catalog/proposals/{pid}/submit", headers=auth)
    assert client.post(f"/catalog/proposals/{pid}/approve", headers=auth, json={}).status_code == 403
    assert client.post(f"/catalog/proposals/{pid}/reject", headers=auth, json={"note": "non"}).status_code == 403
    assert client.get("/catalog/audit", headers=auth).status_code == 403
    assert n_drugs() == 52 + 2


def test_impossible_de_s_attribuer_le_role_relecteur(client):
    r = client.post("/auth/register", json={"email": "x@test.fr", "password": "motdepasse1", "accept_terms": True,
                                            "role": "reviewer"})
    assert r.status_code == 201
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    with Session(engine) as db:
        assert db.query(models.User).filter_by(email="x@test.fr").one().role == "patient"
    assert client.get("/catalog/audit", headers=h).status_code == 403


def test_validation_complete_du_scan_au_planning(client, auth, pharma, fake_ocr, bdpm):
    """Scan -> nom inconnu -> proposition -> soumission -> validation relecteur -> l'utilisateur confirme."""
    fake_ocr["lines"] = [LIGNE]
    scan = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    item = scan["items"][0]
    pid = client.post("/catalog/lookup", headers=auth, json={"scan_item_id": item["id"]}).json()["proposals"][0]["id"]

    # pas encore soumise : le relecteur ne peut pas la valider
    assert client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={}).status_code == 409
    r = client.post(f"/catalog/proposals/{pid}/submit", headers=auth, json={"note": "lu sur mon ordonnance"})
    assert r.status_code == 200 and r.json()["status"] == "en_attente_validation"
    assert n_drugs() == 52 + 2                                  # toujours rien au catalogue

    r = client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={"dci": "omeprazole", "note": "vérifié"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["proposal"]["status"] == "valide" and body["drug"]["dci"] == "oméprazole"   # écriture du catalogue reprise
    assert body["interactions_documentees"] > 0
    assert n_drugs() == 52 + 2 + 1

    # reconnu par le moteur d'extraction, et confirmable par l'utilisateur
    assert extraction.match_drug("TESTOMEP 20 mg")[0] == "Testomep 20mg"
    r = client.patch(f"/scans/{scan['id']}/items/{item['id']}", headers=auth, json={"drug_name": "Testomep 20mg"})
    assert r.status_code == 200, r.text
    r = client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [item["id"]]})
    assert r.status_code == 200, r.text
    metas = client.get("/medications", headers=auth).json()
    assert [(m["drug_name"], m["dci"]) for m in metas] == [("Testomep 20mg", "oméprazole")]

    # journal : create, submit, approve (ajout seulement)
    actions = [a["action"] for a in reversed(client.get("/catalog/audit", headers=pharma).json())]
    assert actions == ["create", "submit", "approve"]
    ap = [a for a in client.get("/catalog/audit", headers=pharma).json() if a["action"] == "approve"][0]
    assert ap["after"]["source"] == "BDPM" and ap["after"]["source_version"] and ap["note"] == "vérifié"
    assert ap["before"]["status"] == "en_attente_validation"


def test_association_de_plusieurs_substances_refusee_sans_dci_unique(client, auth, pharma, bdpm):
    pid = lookup(client, auth, "Testassoc")["proposals"][0]["id"]
    client.post(f"/catalog/proposals/{pid}/submit", headers=auth)
    r = client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={})
    assert r.status_code == 422 and "plusieurs substances" in r.json()["detail"]
    assert n_drugs() == 52 + 2


def test_valide_sans_interaction_documentee_le_dit(client, auth, pharma, bdpm):
    pid = lookup(client, auth, "Testamox")["proposals"][0]["id"]
    client.post(f"/catalog/proposals/{pid}/submit", headers=auth)
    body = client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={}).json()
    assert body["interactions_documentees"] == 0 and "ne veut pas dire" in body["message"]


def test_statuts_et_double_validation(client, auth, pharma, bdpm):
    pid = lookup(client, auth, "Testomep")["proposals"][0]["id"]
    client.post(f"/catalog/proposals/{pid}/submit", headers=auth)
    assert client.post(f"/catalog/proposals/{pid}/submit", headers=auth).status_code == 409
    assert client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={}).status_code == 200
    assert client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={}).status_code == 409
    assert client.post(f"/catalog/proposals/{pid}/reject", headers=pharma, json={"note": "trop tard"}).status_code == 409


def test_rejet_motive_et_definitif(client, auth, pharma, bdpm):
    pid = lookup(client, auth, "Testomep")["proposals"][0]["id"]
    assert client.post(f"/catalog/proposals/{pid}/reject", headers=pharma, json={"note": ""}).status_code == 422
    r = client.post(f"/catalog/proposals/{pid}/reject", headers=pharma, json={"note": "nom ambigu"})
    assert r.status_code == 200 and r.json()["status"] == "rejete" and r.json()["review_note"] == "nom ambigu"
    client.post(f"/catalog/proposals/{pid}/submit", headers=auth)
    assert client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={}).status_code == 409
    assert n_drugs() == 52 + 2


def test_doublon_exact_bloque_la_validation(client, auth, pharma, bdpm):
    pid = lookup(client, auth, "Testomep")["proposals"][0]["id"]
    client.post(f"/catalog/proposals/{pid}/submit", headers=auth)
    r = client.post(f"/catalog/proposals/{pid}/approve", headers=pharma, json={"brand_name": "Doliprane 1000mg"})
    assert r.status_code == 409 and n_drugs() == 52 + 2


def test_isolement_des_propositions(client, auth, pharma, bdpm):
    pid = lookup(client, auth, "Testomep")["proposals"][0]["id"]
    autre = register(client, "autre@test.fr")
    assert client.get(f"/catalog/proposals/{pid}", headers=autre).status_code == 404
    assert client.get("/catalog/proposals", headers=autre).json() == []
    assert client.post(f"/catalog/proposals/{pid}/submit", headers=autre).status_code == 404
    assert len(client.get("/catalog/proposals", headers=pharma).json()) == 1      # le relecteur voit tout


def test_journal_en_ajout_seulement():
    from app.main import app
    for r in app.routes:
        if getattr(r, "path", "").startswith("/catalog"):
            assert not ({"PUT", "PATCH", "DELETE"} & set(getattr(r, "methods", [])))


def test_format_inattendu_signale(tmp_path, client, auth, monkeypatch):
    (tmp_path / "CIS_bdpm.txt").write_text("une seule colonne\n", encoding="utf-8")
    (tmp_path / "CIS_COMPO_bdpm.txt").write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "bdpm_dir", str(tmp_path))
    r = client.post("/catalog/lookup", headers=auth, json={"query": "Testomep"})
    assert r.status_code == 503 and "format inattendu" in r.json()["detail"]


def test_nom_trop_court_refuse(client, auth, bdpm):
    assert client.post("/catalog/lookup", headers=auth, json={"query": "ab"}).status_code == 422


# ---- recherche en lecture seule pour l'écran de vérification (sans compte) ----
def test_recherche_publique_lecture_seule(client, bdpm):
    with Session(engine) as db:
        avant = (db.query(models.CatalogProposal).count(), db.query(models.Drug).count())
    r = client.get("/catalog/search", params={"q": "TESTOMEP 20 mg, 1 gélule le matin pendant 5 jours"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["query"] and "gélule" not in body["query"]                       # jamais la posologie dans la requête
    top = body["results"][0]
    assert top["brand_name"].lower().startswith("testomep") and top["dci"] and top["url"] and top["deja_au_catalogue"] is None
    assert "validation" in body["avertissement"]
    with Session(engine) as db:
        assert (db.query(models.CatalogProposal).count(), db.query(models.Drug).count()) == avant   # n'écrit rien


def test_recherche_signale_ce_qui_est_deja_au_catalogue(client, bdpm):
    r = client.get("/catalog/search", params={"q": "Doliprane 1000"}).json()
    assert any(x["deja_au_catalogue"] == "Doliprane 1000mg" for x in r["results"])


def test_recherche_sans_source_503_et_requete_trop_courte_422(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "bdpm_dir", "")
    assert client.get("/catalog/search", params={"q": "Testomep"}).status_code == 503
    assert client.get("/catalog/search", params={"q": "a"}).status_code == 422


def test_recherche_desactivee_avec_la_demo_anonyme(client, bdpm, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_anonymous_scan", False)
    assert client.get("/catalog/search", params={"q": "Testomep"}).status_code == 401
