# Audit technique initial (dépôt `abbb4d5`)

Réalisé avant toute modification. Chaque point a été vérifié en lisant le code ou en exécutant les tests.

## Ce qui existait et fonctionne (conservé)
| Composant | Fichiers | État |
|---|---|---|
| Lecture des lignes | `ml.py`, `ocr_eval.py` | TrOCR affiné + EasyOCR (détection de lignes). Poids **non versionnés** (`*.safetensors` ignoré) : seuls les `config.json`/tokenizers sont dans Git. |
| Extraction | `extraction.py` | Règles (regex + rapidfuzz) : nom, dose, fréquence, durée. |
| Accord entre moteurs | `consensus.py`, `fusion.py` | Un champ en désaccord devient `?`. |
| Redressement | `imgprep.py` | Correction d'inclinaison (profil horizontal). |
| Règles de sécurité | `rules.py` | Doublons, interactions, dose max, allergies, « pas de données ». |
| Planning | `scheduler.py` | Prises à partir de fréquence/durée. |
| Données | `data/drugs/drugs_v1.csv` (51 médicaments), `data/interactions/interactions_v1.csv` (247 paires, source DDInter) | Gravité = celle de la source. |
| Interface | `static/index.html` | Démo mono-page branchée sur `/prescriptions/scan` et `/analyze`. |

## Constats

| # | Gravité | Constat | Correction |
|---|---|---|---|
| 1 | Bloquant | `requirements.txt` = `pip freeze` de 280 paquets **en UTF-16** (Jupyter, Kubernetes, XGBoost, torch…). Illisible par `pip` sous Linux/Docker. | Trois fichiers UTF-8 : `requirements.txt` (API), `-ml`, `-dev`. |
| 2 | Bloquant | `ml.py` importait `torch`, `ocr_eval.py` importait `easyocr` **au chargement** : sans eux, impossible d'importer l'API ni de lancer 4 des 6 fichiers de tests. | Imports paresseux ; poids absents = modèle indisponible (repli EasyOCR). |
| 3 | Bloquant | Aucune authentification ; `User` jamais utilisé. | Comptes JWT + bcrypt, consentement, export et effacement. |
| 4 | Majeur | Aucune persistance : un scan disparaît, la « confirmation » n'existe que côté navigateur. | `scan_sessions`, `extracted_medications`, `user_medications` ; la liste de l'utilisateur ne se remplit que par `POST /scans/{id}/confirm`. |
| 5 | Majeur | `Base.metadata.create_all` exécuté à l'import de `main.py`, `DATABASE_URL` obligatoire pour même importer, pas d'Alembic. | `lifespan` + migrations Alembic (`0001` historique, `0002` nouveautés). |
| 6 | Majeur | Deux sources de vérité : `/interactions/check` lit PostgreSQL, `rules.analyze` lit les CSV. | Même contenu (le CSV alimente la base via `seed.py`) ; documenté. Unification complète : voir ROADMAP. |
| 7 | Moyen | Fichiers vides : `schemas.py`, `routers/__init__`, `services/{chatbot,drug_matcher,extraction,ocr,rules,scheduler}.py`, `tasks.py`. | Les stubs inutiles supprimés ; `services/` et `routers/` réellement utilisés. |
| 8 | Moyen | `docker-compose.yml` = base seule ; pas de `.env.example`, pas de Dockerfile. | Dockerfile, service `api`, `.env.example`. |
| 9 | Moyen | Test `test_allergie_nom_commercial` **échouait déjà** : il cherche « Clamoxyl 500mg », absent du catalogue versionné (seul « Clamoxyl 1g » y est). Les 51 médicaments du CSV ≠ les ~600 noms du dataset v2 (`build_extra_drugs.py` génère les autres, hors Git). | Test corrigé (`Clamoxyl 1g`). **À toi de décider** s'il faut versionner le catalogue étendu. |
| 10 | Moyen | `README.md` vide. | README + docs. |
| 11 | Faible | `quick_norm.py`, `quick_source.py` : scripts jetables avec chemins `C:\Users\hp\…` codés en dur. | Laissés ; à déplacer vers `scripts/` ou supprimer. |
| 12 | Faible | `.gitignore` en double ; `data/drugs/` ignoré alors que `drugs_v1.csv` est suivi. | Non modifié (suivi déjà acquis). |
| 13 | Faible | `/prescriptions/scan` public : n'importe qui peut déclencher de l'OCR (coût CPU). Rien n'est stocké. | `ALLOW_ANONYMOUS_SCAN=false` pour l'interdire. Par défaut `true` pour ne pas casser `/app/`. |

## Non fait volontairement
Aucun modèle de langage visuel, LayoutLM, détection de pilules : rien dans le dépôt ni dans les données ne permet de les évaluer honnêtement (voir `ROADMAP.md`).
