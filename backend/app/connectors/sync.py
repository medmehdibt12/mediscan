"""Commandes de synchronisation des sources, à lancer sur le serveur ou sur la machine du propriétaire.

  python -m app.connectors.sync anmps [fichier.csv]     répertoire tunisien (fichier fourni dans data/tunisia/)
  python -m app.connectors.sync bdpm <dossier>          BDPM téléchargée (fichiers CIS_*.txt)
  python -m app.connectors.sync complements <fichier.csv>   compléments déclarés en France (Compl'Alim, data.gouv.fr)
  python -m app.connectors.sync enrich [--limit 20]     notices et identifiants depuis RxNorm, openFDA, DailyMed, MedlinePlus, PubChem
  python -m app.connectors.sync status                  derniers passages et effectifs

Chaque commande est idempotente et écrit son rapport au format JSON (à envoyer pour contrôle)."""
import argparse
import json
import sys

from .. import seed
from ..database import SessionLocal


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("anmps").add_argument("file", nargs="?")
    sub.add_parser("bdpm").add_argument("folder")
    sub.add_parser("complements").add_argument("file")
    e = sub.add_parser("enrich")
    e.add_argument("--limit", type=int, default=20)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    seed.run(create_tables=True)
    from ..connectors import anmps, bdpm, complalim
    from ..connectors.http import Fetcher
    from ..services import enrichment_service
    from .. import models
    with SessionLocal() as db:
        if a.cmd == "anmps":
            out = anmps.import_csv(db, a.file or anmps.DEFAULT_CSV)
        elif a.cmd == "bdpm":
            out = bdpm.import_dir(db, a.folder)
        elif a.cmd == "complements":
            try:
                out = complalim.import_csv(db, a.file)
            except (OSError, ValueError, UnicodeDecodeError) as x:
                print(f"Import impossible : {x}")
                return 2
        elif a.cmd == "enrich":
            out = enrichment_service.run_enrichment(db, Fetcher(db), a.limit)
            run = db.get(models.SyncRun, out.get("run_id")) if out.get("run_id") else None
            if run and run.report:
                out["details"] = [{"substance": d["substance"], "verified": d.get("verified"), "message": d.get("message"),
                                   "sources": {k: v["status"] for k, v in d.get("sources", {}).items()}} for d in run.report["details"]]
        else:
            from sqlalchemy import func
            out = {"supplements": db.query(func.count(models.Supplement.id)).scalar(), "products_by_country": dict(db.query(models.Product.country, func.count()).group_by(models.Product.country).all()),
                   "facts_by_source": dict(db.query(models.RefSource.code, func.count()).join(models.KnowledgeFact, models.KnowledgeFact.source_id == models.RefSource.id).group_by(models.RefSource.code).all()),
                   "runs": [(r.id, r.kind, r.status) for r in db.query(models.SyncRun).order_by(models.SyncRun.id.desc()).limit(5)]}
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
