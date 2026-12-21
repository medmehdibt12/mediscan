"""Import en masse de la BDPM sur des fichiers de TEST (CIS 9000000xx inventés, aucun médicament réel)."""
from pathlib import Path

import pytest

from app import models
from app.connectors import bdpm
from app.database import SessionLocal
from app.services import knowledge_service as ks

DIR = Path(__file__).parent / "fixtures" / "bdpm"


def test_import_bdpm_provenance_pays_et_statuts(client):
    with SessionLocal() as db:
        rep = bdpm.import_dir(db, DIR)
        assert rep["products_created"] >= 3 and rep["skipped_not_active"] == 1        # l'autorisation abrogée est écartée
        p = db.query(models.Product).filter_by(external_id="cis:900000001").one()
        assert p.country == "FR" and p.reliability == "official" and p.rx_status == "ordonnance" and p.is_generic is False
        assert db.query(models.Product).filter_by(external_id="cis:900000002").one().rx_status == "hospitalier"
        assert db.query(models.Product).filter_by(external_id="cis:900000003").one().rx_status is None    # absence de ligne : inconnu, pas « libre »
        comps = db.query(models.ProductComponent).filter_by(product_id=p.id).all()
        assert [(c.role, c.name, c.amount) for c in comps] == [("active", "amoxicilline testee", "500 mg")]   # « TRIHYDRATE » (FT) ignoré
        assert db.get(models.RefSource, p.source_id).code == "bdpm"
        assert db.query(models.Product).filter_by(external_id="cis:900000004").count() == 0


def test_import_bdpm_idempotent_et_fichier_manquant(client, tmp_path):
    with SessionLocal() as db:
        bdpm.import_dir(db, DIR)
        again = bdpm.import_dir(db, DIR)
        assert again["products_created"] == 0 and again["already_present"] >= 3
        with pytest.raises(FileNotFoundError):
            bdpm.import_dir(db, tmp_path)


def test_bdpm_n_invente_pas_les_excipients(client, auth):
    with SessionLocal() as db:
        bdpm.import_dir(db, DIR)
        pid = db.query(models.Product).filter_by(external_id="cis:900000001").one().id
    client.put("/health-profile/consent", headers=auth, json={"accept": True})
    client.post("/allergies", headers=auth, json={"kind": "excipient", "label": "lactose"})
    r = client.post("/analysis/compare", headers=auth, json={"items": [{"product_id": pid}]}).json()["items"][0]
    assert r["allergy_check"]["level"] == "insufficient"
