"""Vérifie que les fichiers BDPM téléchargés sont bien lus : affiche ce que MediScan comprend pour un nom.
Comparez le résultat avec la fiche officielle (colonne 'url') avant de faire confiance à la source.

    BDPM_DIR=/chemin/vers/bdpm python -m tools.check_bdpm Doliprane
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from app.services.reference_sources import BdpmSource, SourceError  # noqa: E402


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage : python -m tools.check_bdpm NOM")
    src = BdpmSource(get_settings().bdpm_dir)
    if not src.available():
        sys.exit("Fichiers introuvables : définissez BDPM_DIR (dossier contenant CIS_bdpm.txt et CIS_COMPO_bdpm.txt).")
    try:
        recs = src.search(sys.argv[1], limit=8)
    except SourceError as e:
        sys.exit(str(e))
    print(f"Version des fichiers : {src.version()} — {len(recs)} résultat(s)")
    for r in recs:
        print(f"- {r.brand_name} | DCI : {r.dci} | dosage : {r.strength} | forme : {r.form} | score {r.score}")
        print(f"    CIS {r.source_id} | {r.url}")
        for n in r.notes:
            print(f"    ! {n}")


if __name__ == "__main__":
    main()
