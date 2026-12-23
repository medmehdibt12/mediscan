# MediScan AI

*See Beyond the Prescription. Understand. Verify. Organize.*

Scanner d'ordonnances (OCR TrOCR + EasyOCR), vérification par l'utilisateur, sécurité médicamenteuse (interactions documentées DDInter, doublons, doses max, allergies), planning de prises et assistant **MediSense AI** (RAG + garde-fous). Backend Python / FastAPI / PostgreSQL.

> MediScan ne remplace ni un médecin ni un pharmacien. Il ne diagnostique pas, ne prescrit pas, ne modifie aucune dose.

## État du projet
| Brique | État |
|---|---|
| API (auth, scans, vérification, médicaments, interactions, planning, chatbot, vision) | ✅ implémentée, testée (voir plus bas) |
| OCR TrOCR + EasyOCR + consensus | ✅ (poids TrOCR à fournir, voir *Modèles*) |
| Démo web mono-page `/app/` | ✅ (ancienne, sans compte) |
| Application web React/TypeScript `/web/` | ✅ — `docs/FRONTEND.md` |
| Modèle de langage local (facultatif, désactivé par défaut) | ✅ reformule les réponses générales, avec contrôle — `docs/LLM_LOCAL.md` |
| Application Android (se connecte au PC par le Wi-Fi) et iPhone par le navigateur | ✅ à essayer sur chaque téléphone — `docs/MOBILE.md` |
| VLM, LayoutLM, détection de pilules | ⏳ non commencé, pour de bonnes raisons — `docs/ROADMAP.md` |

Bilan : `docs/RAPPORT_FINAL.md` · Audit initial : `docs/AUDIT.md` · Résultats OCR réels : `docs/EVALUATION.md`.

## Démarrage rapide (sans Docker, SQLite)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt              # API seule
pip install -r requirements-ml.txt           # + torch / transformers / easyocr (nécessaire pour scanner)
cp ../.env.example .env                      # puis éditez (DATABASE_URL=sqlite:///./mediscan.db suffit en local)
uvicorn app.main:app --reload
```
Documentation interactive : <http://localhost:8000/docs> · démo : <http://localhost:8000/app/>.

## Docker (PostgreSQL + API)
```bash
cp .env.example .env                         # changez POSTGRES_PASSWORD et JWT_SECRET
INSTALL_ML=1 docker compose up --build       # INSTALL_ML=1 : image avec OCR (lourde)
```
Le conteneur exécute `alembic upgrade head` puis démarre l'API. *(Fichier compose validé syntaxiquement ; l'image n'a pas pu être construite dans l'environnement de développement — à tester chez vous.)*

Base déjà créée avec l'ancienne version (`create_all`) : `alembic stamp 0001 && alembic upgrade head`.

## Modèles
Placez les poids (non versionnés) dans `backend/models/trocr_mediscan/model.safetensors` (et `ner_mediscan/` si `MEDISCAN_FUSION=1`). Sans eux, le scan retombe sur EasyOCR seul.

## Parcours utilisateur → API
1. `POST /auth/register` (consentement obligatoire) · `POST /auth/login` → jeton `Bearer`.
2. `POST /scans` (JPG, PNG, PDF ≤ 8 Mo, ≤ 5 pages) → qualité d'image, médicaments lus **avec provenance de chaque champ** (valeur, texte OCR d'origine, moteur, confiance, lectures en conflit, statut). L'image n'est jamais stockée. Rien n'est confirmé.
3. `PATCH /scans/{id}/items/{item}` → corrections ; `GET /scans/{id}/report` → rapport de scan.
4. `POST /scans/{id}/confirm` → **seul** moyen d'ajouter un médicament à la liste ; un nom non reconnu est refusé (422) tant que l'utilisateur ne l'a pas choisi dans la base.
5. `GET /interactions/analysis`, `GET /interactions/graph` → alertes et graphe sur les médicaments **confirmés**.
6. `GET /schedule?view=day|week|month`, `/schedule/timeline`, `/notifications/upcoming` → planning et rappels (réglages : `PATCH /auth/me`).
7. `/chat/conversations…` → MediSense AI (`scan_id` pour parler d'un scan joint).

Autres : `/vision/quality`, `/vision/classify`, `/vision/packaging`, `/vision/compare` · `GET /auth/me/export`, `DELETE /auth/me` (portabilité, effacement) · routes historiques sans compte `/prescriptions/scan`, `/prescriptions/analyze`, `/drugs`, `/interactions/check`.

## Garanties de conception (testées)
- Rien d'incertain n'entre dans la liste : la confirmation est explicite, par élément.
- Les lectures en conflit entre moteurs sont **conservées** (`conflicts`), pas écrasées.
- « Aucune interaction documentée » n'est jamais présenté comme « sans risque ».
- Le chatbot : garde-fous déterministes avant **et** après le LLM (diagnostic, prescription, dose, arrêt, urgence) ; sources numérotées ; citations inventées supprimées ; scan non confirmé étiqueté « NON VÉRIFIÉ ». Sans clé LLM (`LLM_PROVIDER=none`) il répond de façon extractive, avec ses sources.
- Identité visuelle : jetons de couleur dans `frontend/src/styles/base.css` (bleu nuit, turquoise ; orange réservé à ce qui est à vérifier), police Readex Pro auto-hébergée (latin et arabe, licence OFL), logo dans `components/Art.tsx`. MediSense (`components/MediSense.tsx`) et la lampe de connexion (`components/Lamp.tsx`) sont dessinées en SVG et animées en CSS ; tout s'arrête si l'appareil demande moins d'animations.
- Garde-fous en français, arabe et darija tunisienne (lettres arabes ou latines) : urgence, détresse, effet indésirable ressenti, arrêt, dose, remplacement, diagnostic, prescription. Le refus est donné dans la langue de la question. **Limite mesurée** : les tournures à mots connus sont reconnues, les phrases très indirectes souvent pas (14 sur 37 dans `backend/tests/data/chat_securite_difficile.tsv`). Toute réponse sans modèle de langage se termine donc par un rappel : ne rien changer au traitement, et les numéros d'urgence.
- Un utilisateur ne voit jamais les scans, médicaments ou conversations d'un autre (404).
- Connexion limitée à 5 essais par compte et par adresse sur 15 minutes, 20 créations de compte par heure et par adresse. Les essais sont gardés en base (empreintes, sans e-mail ni adresse, effacées après 24 h) : un redémarrage ne les remet pas à zéro.
- Dimensions d'une image vérifiées avant décodage (60 millions de pixels au plus) ; en-têtes de sécurité (CSP, etc.) sur toutes les réponses.
- `ENV=production` refuse de démarrer sans `JWT_SECRET` d'au moins 32 caractères. Derrière un proxy HTTPS, lancez uvicorn avec `--proxy-headers` et `--forwarded-allow-ips=<adresse du proxy>`, sinon toutes les connexions semblent venir de la même adresse.
- Les journaux techniques (`model_processing_logs`) ne contiennent aucun texte d'ordonnance.

## Limites connues
- Le garde-fou d'entrée repose sur des motifs de phrases : une formulation inhabituelle peut passer. La consigne du LLM et le filtre de sortie sont la 2ᵉ et 3ᵉ ligne de défense, mais **le chatbot doit être relu par un professionnel de santé avant tout usage réel**.
- Seuils de qualité d'image et classifieur de documents : heuristiques, non calibrées sur de vraies photos.
- OCR évalué uniquement sur données synthétiques (`docs/EVALUATION.md`).
- Catalogue : 51 médicaments versionnés.
- Le redressement de perspective (détection de la feuille) n'est validé que sur images synthétiques.
- Sens de la page : 90°, 180° et 270° sont corrigés quand le texte est lisible. Une écriture illisible dans les deux sens, ou une feuille à lignes couchée, reste telle quelle.
- Limitation du nombre d'essais : connexion et création de compte seulement, pas les autres routes.
- Sans e-mail de confirmation, un refus d'inscription laisse deviner qu'une adresse est déjà utilisée ; seul le nombre d'essais est limité.

## Tests
```bash
cd backend && python -m pytest -q
```
Aucun modèle lourd ni réseau requis : les moteurs OCR sont simulés dans les tests, le reste du pipeline (qualité, redressement, extraction, consensus, base, API) tourne pour de vrai.

## Qualité de l'extraction

`docs/ETUDE_EXTRACTION.md` explique pourquoi une ordonnance pouvait n'être presque pas reconnue (catalogue plus petit que le vocabulaire d'entraînement) et chiffre le correctif.
Banc d'essai : `cd backend && python -m tools.eval_extraction MANIFEST.csv`. Corrections utilisateurs vers un CSV (texte seulement) : `python -m tools.export_corrections corrections.csv`.

## Catalogue : propositions validées par un relecteur
Un médicament absent peut être cherché dans la BDPM (fichiers locaux) mais n'entre au catalogue qu'après validation : voir `docs/CATALOGUE.md`.

## Lecture de l'ordonnance : pipeline OCR

Prétraitement conditionnel, OCR **par zones** (la signature n'est pas lue), fusion TrOCR + EasyOCR avec confiance **par champ**,
matching « sûr » (un nom n'est jamais choisi sur une ressemblance approximative) et interface de validation. Détails, mesures
et limites : [docs/PIPELINE_OCR.md](docs/PIPELINE_OCR.md). Outils : `python -m tools.eval_fusion`, `python -m tools.eval_preprocess`.

## Produits hors catalogue
Compléments alimentaires, parapharmacie et médicaments non référencés : lus, retenus et reconnus aux scans suivants comme « produits personnels » non vérifiés. Voir `docs/PRODUITS_PERSONNELS.md`.


## Modèle de langage local (facultatif)
MediSense répond sans LLM. Un petit modèle local (Ollama) peut rendre ses réponses générales plus naturelles, en français. Désactivé par défaut : `docs/LLM_LOCAL.md`.

## Application web

Une interface complète (React + Vite + TypeScript) est dans `frontend/` : accueil animé, scanner par glisser-déposer avec validation obligatoire, médicaments, planning, alertes, assistant. `cd frontend && npm install && npm run build`, puis le backend la sert sur `/web/`. Détails : [docs/FRONTEND.md](docs/FRONTEND.md).


## Connaissances, ML et laboratoire IA
Voir `docs/CONNAISSANCES.md` et `docs/CONNECTEURS_ML_RAG.md` (imports `python -m app.connectors.sync ...`, entraînement `python -m medml.train_all`).

**Audit et mesures** : `docs/AUDIT_ML_OCR_DONNEES.md` (constats vérifiés, plan par priorité) et `docs/MESURER_SUR_ORDONNANCES_REELLES.md` (procédure sur ordonnances réelles : `python -m tools.eval_real`, `python -m tools.eval_ner`, `ml/trocr/train_trocr.py`). Le contrôle de dosage lu contre le catalogue et l'ANMPS est dans `backend/app/dosage_check.py`.

**Conversation de MediSense** (français, arabe, darija) : `docs/CONVERSATION_MEDISENSE.md`.
