"""Import du « Répertoire des médicaments génériques » de l'ANMPS (Tunisie, version janvier 2024) dans la base de connaissances.

Entrée : le CSV produit par `app.connectors.anmps_pdf` (data/tunisia/anmps_generiques_2024.csv).
Chaque spécialité devient un produit avec country = 'TN', la source officielle, la date de la version (31/12/2023 : date jusqu'à
laquelle le répertoire recense les spécialités) et son identifiant stable. Rien n'est ajouté à ce que dit le document.

Limites assumées :
- le répertoire ne liste que les « excipients à effet notoire » (pas la composition complète) : la vérification d'une allergie
  à un excipient ne peut donc jamais conclure à l'absence (voir allergy_service) ;
- la substance active vient de l'en-tête « Dénomination commune ». Si cet en-tête est incohérent avec le libellé du groupe
  (défaut du document, repéré par l'extraction), la ligne est importée en `pending_review` SANS substance active, pour relecture ;
- le répertoire ne dit rien des indications, contre-indications, effets indésirables ni interactions.

Usage : python -m app.connectors.anmps [fichier.csv]    (idempotent)"""
import csv
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from .. import models
from ..models_knowledge import IMPORTED, PENDING
from ..services import knowledge_service as ks

CODE = "anmps_generiques_2024"
DEFAULT_CSV = ks.ROOT / "data" / "tunisia" / "anmps_generiques_2024.csv"
VERSION_DATE = datetime(2023, 12, 31)


def _actives(dci: str) -> list[str]:
    """Noms de substances de l'en-tête DCI : séparées par « + », sans le sel entre parenthèses ni le mot « équivalent »."""
    out = []
    for part in re.split(r"\s*\+\s*", dci or ""):
        base = re.sub(r"\(.*?\)", " ", part).strip(" ,.;:-")
        base = re.sub(r"\s+", " ", base)
        if len(base) >= 3:
            out.append(base.lower())
    return out


def import_csv(db: Session, path: Path | str = DEFAULT_CSV) -> dict:
    path = Path(path)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    src = ks.ensure_source(db, CODE)
    now = datetime.now()
    have = {e for (e,) in db.query(models.Product.external_id).filter_by(source_id=src.id).all()}
    subs = {s.key: s for s in db.query(models.Substance).all()}
    rep = {"rows": len(rows), "products_created": 0, "already_present": 0, "substances_created": 0, "excipient_links": 0,
           "pending_review": 0, "without_active": 0, "source": CODE, "file": path.name}

    def substance(name: str) -> models.Substance:
        k = ks.key(name)
        if k not in subs:
            s = models.Substance(key=k, name=name, source_id=src.id, reliability=src.reliability, country="TN",
                                 validation_status=IMPORTED, fetched_at=now, source_updated_at=VERSION_DATE,
                                 external_id=f"anmps-dci:{k}")
            db.add(s)
            db.flush()
            subs[k] = s
            rep["substances_created"] += 1
        return subs[k]

    for r in rows:
        ext = "anmps2024:" + hashlib.sha1("|".join((r["dci"], r["group"], r["name_full"], r["manufacturer"])).encode()).hexdigest()[:16]
        if ext in have:
            rep["already_present"] += 1
            continue
        have.add(ext)
        flagged = "dci_a_verifier" in (r["flags"] or "")
        p = models.Product(name=r["name_full"], key=ks.key(r["name_full"]), form=r["form"] or None, strength=r["strength"] or None,
                           route=r["route"] or None, is_generic=(r["role"] == "G"), manufacturer=r["manufacturer"] or None,
                           source_id=src.id, external_id=ext, country="TN", reliability=src.reliability, fetched_at=now,
                           source_updated_at=VERSION_DATE, validation_status=PENDING if flagged else IMPORTED)
        db.add(p)
        db.flush()
        rep["products_created"] += 1
        if flagged:
            rep["pending_review"] += 1
            rep["without_active"] += 1
        else:
            names = _actives(r["dci"])
            if not names:
                rep["without_active"] += 1
            for n in names:
                s = substance(n)
                db.add(models.ProductComponent(product_id=p.id, role="active", substance_id=s.id, name=s.name, name_key=s.key,
                                               source_id=src.id))
        for e in (r["excipients"] or "").split("|"):
            e = e.strip()
            if e:
                db.add(models.ProductComponent(product_id=p.id, role="excipient", name=e, name_key=ks.key(e), source_id=src.id))
                rep["excipient_links"] += 1
    db.commit()
    return rep


def main(argv) -> int:
    from ..database import SessionLocal
    from .. import seed
    seed.run(create_tables=True)
    with SessionLocal() as db:
        rep = import_csv(db, argv[1] if len(argv) > 1 else DEFAULT_CSV)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
