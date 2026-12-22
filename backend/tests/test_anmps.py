"""Import du répertoire ANMPS (Tunisie) : provenance, pays, doublons, lignes à relire, excipients partiels."""
from pathlib import Path

from app import models
from app.connectors import anmps, anmps_pdf
from app.database import SessionLocal
from app.services import knowledge_service as ks
from tests.conftest import register

FIX = Path(__file__).parent / "fixtures" / "tunisie" / "anmps_extrait.csv"
REAL = Path(__file__).resolve().parents[2] / "data" / "tunisia" / "anmps_generiques_2024.csv"


def run(path=FIX):
    with SessionLocal() as db:
        return anmps.import_csv(db, path)


def prod(name):
    with SessionLocal() as db:
        return db.query(models.Product).filter(models.Product.name.like(name + "%")).first()


def test_import_idempotent_et_provenance(client):
    rep = run()
    assert rep["products_created"] == rep["rows"] and rep["pending_review"] == 2
    again = run()
    assert again["products_created"] == 0 and again["already_present"] == rep["rows"]
    with SessionLocal() as db:
        p = db.query(models.Product).filter(models.Product.name.like("ZYTIGA%")).one()
        assert p.country == "TN" and p.is_generic is False and p.manufacturer.startswith("JANSSEN")
        assert p.external_id.startswith("anmps2024:") and p.validation_status == "imported" and p.reliability == "official"
        assert p.source_updated_at.date().isoformat() == "2023-12-31"
        src = db.get(models.RefSource, p.source_id)
        assert src.code == "anmps_generiques_2024" and src.country == "TN"
        ex = {c.name for c in db.query(models.ProductComponent).filter_by(product_id=p.id, role="excipient")}
        assert ex == {"Lactose", "Sodium"}


def test_substance_existante_reutilisee_et_pays_non_suppose(client):
    run()
    with SessionLocal() as db:
        n0 = db.query(models.Substance).filter_by(key="paracetamol").count()
        d = db.query(models.Product).filter(models.Product.name.like("DOLIPRANE 1000 mg%")).one()
        act = db.query(models.ProductComponent).filter_by(product_id=d.id, role="active").one()
        assert n0 == 1 and db.get(models.Substance, act.substance_id).key == "paracetamol"
        legacy = db.query(models.Product).filter_by(name="Doliprane 1000mg").one()
        assert legacy.country is None            # le produit français du catalogue n'est pas déclaré tunisien


def test_ligne_a_dci_incoherente_est_a_relire_sans_substance(client):
    run()
    with SessionLocal() as db:
        p = db.query(models.Product).filter(models.Product.name.like("APIXADIS 5%")).first()
        assert p.validation_status == "pending_review"
        assert db.query(models.ProductComponent).filter_by(product_id=p.id, role="active").count() == 0
        assert ks.resolve(db, p.name) is None    # non utilisable tant qu'un relecteur ne l'a pas validée


def test_resolution_ambigue_listee_avec_pays(client):
    run()
    with SessionLocal() as db:
        r = ks.resolve(db, "clamoxyl 500")
    assert r["type"] == "ambiguous" and {c["country"] for c in r["candidates"]} >= {"TN"}


def test_allergie_excipient_liste_partielle(client, auth):
    run()
    client.put("/health-profile/consent", headers=auth, json={"accept": True})
    pid = prod("TIAFEN 200").id
    assert client.post("/allergies", headers=auth, json={"kind": "excipient", "label": "lactose"}).status_code == 201
    lvl = client.post("/analysis/compare", headers=auth, json={"items": [{"product_id": pid}]}).json()["items"][0]["allergy_check"]
    assert lvl["level"] == "confirmed" and lvl["findings"][0]["source"]["country"] == "TN"
    assert client.post("/allergies", headers=auth, json={"kind": "excipient", "label": "gluten"}).status_code == 201
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"product_id": prod("GLUCOR 100").id}]}).json()["items"][0]["allergy_check"]
    assert r["level"] == "insufficient" and "ne liste que les excipients à effet notoire" in r["findings"][0]["explanation"]


def test_analyseur_de_noms_et_dci():
    assert anmps._actives("AMLODIPINE (BÉSILATE D') + VALSARTAN + HYDROCHLOROTHIAZIDE") == ["amlodipine", "valsartan", "hydrochlorothiazide"]
    assert anmps._actives("INDAPAMIDE+PERINDOPRIL") == ["indapamide", "perindopril"]
    assert anmps_pdf._split_name("CLAMOXYL 500 mg Gélule B/12") == ("CLAMOXYL", "500 mg", "Gélule", "B/12")
    assert anmps_pdf._split_name("TOMYCOSE 1% Lotion FL/25 ML")[:2] == ("TOMYCOSE", "1%")
    assert anmps_pdf._split_name("EXFORGE HTC 5 mg/160 mg/25 mg Comprimé pelliculé B/28")[1] == "5 mg/160 mg/25 mg"


def test_fichier_reel_complet_et_coherent():
    import csv
    rows = list(csv.DictReader(REAL.open(encoding="utf-8")))
    assert len(rows) > 4500 and {r["role"] for r in rows} == {"R", "G"}
    assert all(r["name_full"] and r["dci"] and r["group"] for r in rows)
    assert sum(1 for r in rows if "dci_a_verifier" in r["flags"]) < 120            # ces lignes sont importées « à relire »
    assert not any("regroupe une spécialité" in r["group"] for r in rows)         # la préface n'est jamais prise pour un groupe
