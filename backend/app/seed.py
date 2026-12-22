from pathlib import Path
import pandas as pd

from .database import Base, SessionLocal, engine
from . import models

ROOT = Path(__file__).resolve().parents[2]  # dossier mediscan


def _ensure_columns():
    """create_all ne modifie pas une table existante : une base de développement créée avant la migration 0004 reçoit ici la
    colonne manquante (sans toucher aux données). Alembic reste la voie normale en production."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    if "user_medications" in insp.get_table_names() and \
            "catalog_status" not in {c["name"] for c in insp.get_columns("user_medications")}:
        with engine.begin() as cx:
            cx.execute(text("ALTER TABLE user_medications ADD COLUMN catalog_status VARCHAR(12) NOT NULL DEFAULT 'catalogue'"))


def run(create_tables: bool = True):
    """Importe médicaments et interactions (une seule fois). create_tables=False quand Alembic gère le schéma."""
    if create_tables:
        Base.metadata.create_all(bind=engine)
        _ensure_columns()
    db = SessionLocal()
    try:
        # Ajoute les médicaments absents (sans toucher aux existants) : une base déjà créée reçoit les nouveaux ajouts.
        existing = {n for (n,) in db.query(models.Drug.brand_name).all()}
        df = pd.read_csv(ROOT / "data" / "drugs" / "drugs_v1.csv", encoding="utf-8")
        for r in df.itertuples():
            if r.brand_name in existing:
                continue
            db.add(models.Drug(
                brand_name=r.brand_name,
                dci=r.dci.strip().lower(),
                strength=r.strength,
                form=r.form,
                therapeutic_class=r.therapeutic_class,
                max_daily_mg=int(r.max_daily_mg) if pd.notna(r.max_daily_mg) else None,
            ))

        if db.query(models.Interaction).count() == 0:
            df = pd.read_csv(ROOT / "data" / "interactions" / "interactions_v1.csv", encoding="utf-8")
            for r in df.itertuples():
                db.add(models.Interaction(
                    dci_a=r.dci_a.strip().lower(),
                    dci_b=r.dci_b.strip().lower(),
                    severity=r.severity,
                    message=r.message,
                ))

        db.commit()
        from .services import catalog, knowledge_service
        knowledge_service.sync_from_catalog(db)   # reprend le catalogue dans le schéma avec provenance (idempotent)
        catalog.reload_matcher(db)   # la reconnaissance suit le catalogue en base (médicaments validés inclus)
        print("Import terminé :",
              db.query(models.Drug).count(), "médicaments,",
              db.query(models.Interaction).count(), "interactions")
    finally:
        db.close()


if __name__ == "__main__":
    run()