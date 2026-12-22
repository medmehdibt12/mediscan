"""Import en masse de la BDPM (Base de Données Publique des Médicaments, France) dans la base de connaissances.

Les fichiers sont téléchargés par le propriétaire du serveur (https://base-donnees-publique.medicaments.gouv.fr/telechargement)
et lus en local : aucune requête réseau. Fichiers utilisés (séparés par tabulations) :
  CIS_bdpm.txt        spécialités : CIS, dénomination, forme, voies, statut AMM, procédure, commercialisation, date AMM, …, titulaire
  CIS_COMPO_bdpm.txt  composition : CIS, élément, code substance, substance, dosage, référence, nature (SA = active), liaison
  CIS_CPD_bdpm.txt    conditions de prescription et de délivrance (facultatif)
  CIS_GENER_bdpm.txt  groupes génériques : groupe, libellé, CIS, type (0 = princeps ; 1, 2, 4 = génériques) (facultatif)

Règles : seules les spécialités à autorisation ACTIVE sont importées ; pays = FR ; la BDPM ne liste que les substances actives
(les excipients ne sont donc PAS documentés : une allergie à un excipient donne « information insuffisante ») ; le statut
ordonnance/libre n'est renseigné que si le fichier de conditions de prescription le dit, jamais déduit de son absence.

Usage : python -m app.connectors.bdpm <dossier>    (idempotent ; le dossier peut aussi venir de BDPM_DIR)"""
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from .. import models
from ..models_knowledge import IMPORTED
from ..services import knowledge_service as ks
from ..services.reference_sources import _read, fold

CODE = "bdpm"


def _rx(cond: str) -> str | None:
    f = fold(cond)
    if "hospital" in f:
        return "hospitalier"
    if any(w in f for w in ("liste i", "liste ii", "stupefiant", "ordonnance", "prescription")):
        return "ordonnance"
    return None


def import_dir(db: Session, directory: str | Path) -> dict:
    d = Path(directory)
    spec, compo = d / "CIS_bdpm.txt", d / "CIS_COMPO_bdpm.txt"
    if not spec.is_file() or not compo.is_file():
        raise FileNotFoundError("CIS_bdpm.txt et CIS_COMPO_bdpm.txt sont obligatoires dans le dossier BDPM.")
    src = ks.ensure_source(db, CODE)
    fetched = datetime.fromtimestamp(spec.stat().st_mtime)
    cpd = {r[0].strip(): r[1].strip() for r in _read(d / "CIS_CPD_bdpm.txt") if len(r) >= 2} if (d / "CIS_CPD_bdpm.txt").is_file() else {}
    gen = {}
    if (d / "CIS_GENER_bdpm.txt").is_file():
        for r in _read(d / "CIS_GENER_bdpm.txt"):
            if len(r) >= 4 and r[2].strip().isdigit():
                gen[r[2].strip()] = r[3].strip() in ("1", "2", "4")
    actives: dict[str, list[tuple[str, str]]] = {}
    for r in _read(compo):
        if len(r) >= 7 and r[6].strip() == "SA":
            if all(a[0] != r[3].strip().lower() for a in actives.get(r[0].strip(), [])):
                actives.setdefault(r[0].strip(), []).append((r[3].strip().lower(), r[4].strip()))
    have = {e for (e,) in db.query(models.Product.external_id).filter_by(source_id=src.id).all()}
    subs = {s.key: s for s in db.query(models.Substance).all()}
    rep = {"source": CODE, "rows": 0, "products_created": 0, "already_present": 0, "skipped_not_active": 0, "substances_created": 0,
           "without_composition": 0, "with_prescription_status": 0, "directory": str(d)}
    for r in _read(spec):
        if len(r) < 11 or not r[0].strip().isdigit():
            continue
        rep["rows"] += 1
        cis = r[0].strip()
        if "active" not in fold(r[4]) or "abrog" in fold(r[4]) or "archiv" in fold(r[4]):
            rep["skipped_not_active"] += 1
            continue
        ext = f"cis:{cis}"
        if ext in have:
            rep["already_present"] += 1
            continue
        comps = actives.get(cis, [])
        p = models.Product(name=r[1].strip(), key=ks.key(r[1]), form=r[2].strip() or None, route=r[3].strip() or None,
                           strength=" / ".join(c[1] for c in comps if c[1]) or None, rx_status=_rx(cpd[cis]) if cis in cpd else None,
                           is_generic=gen.get(cis), manufacturer=r[10].strip() or None, source_id=src.id, external_id=ext, country="FR",
                           reliability=src.reliability, fetched_at=fetched, validation_status=IMPORTED)
        db.add(p)
        db.flush()
        rep["products_created"] += 1
        rep["with_prescription_status"] += p.rx_status is not None
        if not comps:
            rep["without_composition"] += 1
        for name, dose in comps:
            k = ks.key(name)
            if k not in subs:
                subs[k] = models.Substance(key=k, name=name, source_id=src.id, reliability=src.reliability, country="FR",
                                           validation_status=IMPORTED, fetched_at=fetched, external_id=f"bdpm-sub:{k}")
                db.add(subs[k])
                db.flush()
                rep["substances_created"] += 1
            db.add(models.ProductComponent(product_id=p.id, role="active", substance_id=subs[k].id, name=subs[k].name, name_key=k,
                                           amount=dose or None, source_id=src.id))
    db.commit()
    return rep


def main(argv) -> int:
    from ..core.config import get_settings
    from ..database import SessionLocal
    from .. import seed
    folder = argv[1] if len(argv) > 1 else get_settings().bdpm_dir
    if not folder:
        print("Indiquez le dossier BDPM : python -m app.connectors.bdpm <dossier> (ou BDPM_DIR).")
        return 2
    seed.run(create_tables=True)
    with SessionLocal() as db:
        print(json.dumps(import_dir(db, folder), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
