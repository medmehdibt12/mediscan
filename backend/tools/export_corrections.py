"""Exporte les corrections faites par les utilisateurs pour améliorer le système (réentraînement, catalogue, règles).

Ce qui sort : TEXTE seulement, jamais l'image (elle n'est pas conservée), jamais l'identité (pas d'id, pas d'e-mail).
Pour chaque médicament corrigé ou rejeté : ce que l'OCR a lu, ce que le système a proposé, ce que l'humain a mis.
Usage (en local, sur ta propre base) :
    python -m tools.export_corrections corrections.csv [--confirmed-only]
Le CSV sert à : 1) trouver les noms absents du catalogue (colonne nom_corrige hors base) ;
2) lister les confusions fréquentes de l'OCR (nom_lu -> nom_corrige) pour le prochain jeu d'entraînement ;
3) mesurer le taux réel de correction par champ. Rien n'est réinjecté automatiquement dans le modèle."""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import Session  # noqa: E402

from app import models  # noqa: E402
from app.database import engine  # noqa: E402
from app.extraction import FIELDS  # noqa: E402

COLS = ["nom_lu", "nom_propose", "nom_corrige", "statut",
        *[f"{f}_{k}" for f in FIELDS for k in ("lu", "corrige")]]


def rows(db: Session, confirmed_only: bool):
    q = db.query(models.ExtractedMedication)
    for it in q.all():
        if it.status not in ("corrected", "confirmed", "rejected") or (confirmed_only and it.status != "confirmed"):
            continue
        corr = it.corrections or {}
        row = {"nom_lu": it.nom_lu, "nom_propose": it.drug_name, "nom_corrige": corr.get("drug_name", ""),
               "statut": it.status}
        for f in FIELDS:
            row[f + "_lu"] = ((it.fields or {}).get(f) or {}).get("value")
            row[f + "_corrige"] = corr.get(f, "")
        yield row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--confirmed-only", action="store_true")
    a = ap.parse_args()
    with Session(engine) as db:
        data = list(rows(db, a.confirmed_only))
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(data)
    n = len(data) or 1
    print(f"{len(data)} lignes exportées vers {a.out}")
    for f in FIELDS:
        c = sum(1 for r in data if r[f + "_corrige"] not in ("", None))
        print(f"  {f} corrigé : {c} ({100 * c / n:.0f} %)")
    conf = Counter((r["nom_lu"], r["nom_corrige"]) for r in data if r["nom_corrige"])
    for (lu, ok), k in conf.most_common(10):
        print(f"  {k}× « {lu} » -> {ok}")


if __name__ == "__main__":
    main()
