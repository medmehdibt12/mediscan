"""Apprentissage automatique de MediScan : jeux de données, entraînement, évaluation, modèles versionnés.

Tout ce qui est écrit dans `runs/` et `models/` provient d'une EXÉCUTION réelle (`python -m medml.train_all`) : aucun chiffre
n'est saisi à la main. Les jeux de questions sont SYNTHÉTIQUES (générés à partir de gabarits) et les noms de médicaments sont
réels (catalogue MediScan + répertoire ANMPS) ; chaque rapport le dit."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # racine du dépôt
HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
MODELS = HERE / "models"
SEED = 20260921
