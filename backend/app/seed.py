from pathlib import Path
import pandas as pd

from .database import SessionLocal, engine, Base
from . import models

ROOT = Path(__file__).resolve().parents[2]  # dossier mediscan


def run():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(models.Drug).count() == 0:
            df = pd.read_csv(ROOT / "data" / "drugs" / "drugs_seed.csv", encoding="utf-8")
            for r in df.itertuples():
                db.add(models.Drug(
                    brand_name=r.brand_name,
                    dci=r.dci.strip().lower(),
                    strength=r.strength,
                    form=r.form,
                    therapeutic_class=r.therapeutic_class,
                    max_daily_mg=int(r.max_daily_mg) if pd.notna(r.max_daily_mg) else None,
                ))

        if db.query(models.Interaction).count() == 0:
            df = pd.read_csv(ROOT / "data" / "interactions" / "interactions_seed.csv", encoding="utf-8")
            for r in df.itertuples():
                db.add(models.Interaction(
                    dci_a=r.dci_a.strip().lower(),
                    dci_b=r.dci_b.strip().lower(),
                    severity=r.severity,
                    message=r.message,
                ))

        db.commit()
        print("Import terminé :",
              db.query(models.Drug).count(), "médicaments,",
              db.query(models.Interaction).count(), "interactions")
    finally:
        db.close()


if __name__ == "__main__":
    run()