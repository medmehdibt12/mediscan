# Connecteurs, apprentissage, assistant avec sources, laboratoire IA

Ce document dit ce qui existe, ce qui a été mesuré et ce qui ne l'a pas été. Rien n'y est présenté comme réel s'il ne l'est pas.

## 1. Données importées

### Répertoire tunisien (ANMPS, « Répertoire des médicaments génériques », version janvier 2024)
- Fichier fourni par l'utilisateur (PDF de 430 pages). Extraction : `python -m app.connectors.anmps_pdf <pdf> data/tunisia/anmps_generiques_2024.csv` (PyMuPDF : mots + filets des tableaux, pour délimiter lignes et colonnes).
- Résultat : 4 652 lignes, 621 DCI, 3 680 génériques. Import : `python -m app.connectors.sync anmps` (idempotent, pays `TN`, source `anmps_generiques_2024`, identifiant externe par ligne).
- **93 lignes sont marquées « à relire »** (DCI illisible dans l'en-tête du PDF) : statut `pending_review`, sans composant actif, donc exclues des analyses tant qu'un relecteur ne les valide pas. Environ 325 dosages et 2 laboratoires n'ont pas pu être extraits ; ils sont signalés dans la colonne `flags`.
- Ce répertoire ne contient **ni indications, ni contre-indications, ni effets indésirables, ni interactions**. Il liste seulement les excipients « à effet notoire » : une allergie à un excipient absent de cette liste donne `insufficient`, jamais « sans risque ».
- Aucune autorisation n'est supposée d'un pays à l'autre : chaque produit porte son pays.

### BDPM (France)
`python -m app.connectors.sync bdpm <dossier>` : fichiers officiels CIS_bdpm, CIS_COMPO_bdpm, CIS_CPD_bdpm, CIS_GENER_bdpm téléchargés sur le site de la base publique. Importe les AMM actives (pays `FR`), la composition en substances actives, le statut de délivrance et les génériques. La BDPM ne donne pas les notices : les rubriques indications / effets restent vides.

### RxNorm, openFDA, DailyMed, MedlinePlus Connect, PubChem
`python -m app.connectors.sync enrich --limit 20` (ou `POST /knowledge/sync/enrich`, relecteurs). Par substance : identifiant RxNorm, étiquette openFDA (indications, contre-indications, effets indésirables, précautions, conservation, texte d'interactions), identifiant DailyMed, liens MedlinePlus, identifiant PubChem. Les textes sont repris **tels quels** (anglais, pays `US`, tronqués à 6 000 caractères avec mention). Identité exacte = `imported` ; correspondance par synonyme ou sans nom canonique = `pending_review`. Cache en base (7 jours), cache périmé servi si la source est en panne, message « Impossible de vérifier… » sinon ; l'enrichissement est en tâche de fond et ne bloque jamais l'utilisateur.

**Important : ces connecteurs n'ont été testés que sur des réponses simulées** (l'environnement de développement n'a pas accès à ces sites). L'import réel doit être lancé sur votre machine ; tant qu'il n'a pas eu lieu, les champs indications, contre-indications et effets indésirables restent vides, et l'interface écrit « information non disponible ».

## 2. Apprentissage (package `backend/medml/`)

Commande : `cd backend && python -m medml.train_all` (≈ 1 minute, CPU). Écrit `medml/runs/<id>/report.json`, `medml/runs/index.json`, `medml/models/...` (modèles versionnés, `current.json`).

### Jeux de données : SYNTHÉTIQUES
Les phrases sont générées par des gabarits écrits à la main (français, anglais, arabizi tunisien) avec de vrais noms de médicaments (catalogue + ANMPS). Ce ne sont pas des questions d'utilisateurs réels, et chaque rapport le dit. Un **jeu de test manuel** de 144 phrases (16 par intention, avec les médicaments attendus) est écrit à part ; il ne sert ni à entraîner ni à choisir un modèle, et ses noms de médicaments sont retirés des gabarits.

### 1) Reconnaissance d'un nom de médicament
5 algorithmes comparés (exact, rapidfuzz, TF-IDF n-grammes de caractères ×2, hybride) sur des noms réels dégradés (fautes, accents, bruit de type OCR). Découpage 50/50 par **entité** (un médicament n'apparaît jamais dans les deux moitiés), seuil choisi sur la validation avec ≤ 3 % de faux positifs sur des mots qui ne sont pas des médicaments, mesure sur le test. Résultat de la dernière exécution : rapidfuzz retenu, exactitude top-1 93,8 % sur le test, 3,4 % de faux positifs (ex. « glycémie », « souris »). Les mots courts approximatifs ont un seuil relevé (« demain » ressemblait à DERMATIN).
Extraction dans des phrases libres (jeu manuel) : précision 97,2 %, rappel 99,1 %, F1 98,1 % (échantillon petit).

### 2) Intention de la question (9 classes)
Information médicament, allergie, interaction, effets indésirables, information biomédicale, explication scientifique, aide au scan, demande de conseil médical (refusée), hors sujet. 17 configurations (TF-IDF caractères / mots, LinearSVC, régression logistique, ComplementNB, SGD) comparées par validation croisée en groupes (par gabarit). Retenu : TF-IDF caractères + LinearSVC. Dernière exécution : F1 macro **0,67** sur des gabarits tenus à l'écart, **0,81** sur le jeu manuel (26 phrases mal classées sur 144, listées dans le laboratoire). Ces chiffres sont optimistes (données synthétiques) et le jeu manuel est petit.

### Ce qui n'est pas mesuré
OCR TrOCR, EasyOCR, CamemBERT : poids et torch absents de l'environnement d'entraînement. La seule mesure existante (CER 0,0318 sur 300 lignes synthétiques) est dans `docs/EVALUATION.md`.

## 3. Assistant extractif avec sources (`POST /knowledge/ask`)
Intention → médicaments cités → récupération dans la base → réponse composée de **textes de la base** avec source, pays, date et statut de validation. **Aucun LLM** (point d'extension `LLM_HOOK` désactivé : un LLM ne pourrait que reformuler ce qui a été récupéré).
Garde-fous par règles, prioritaires sur le modèle : dose, arrêt, doublement, diagnostic, prescription, grossesse, « quel est le meilleur » → refus + orientation vers un médecin/pharmacien ; signes d'urgence → 190 / 112. Si le modèle est absent, un repli par règles prend le relais et la réponse l'indique. Information absente → « information non disponible », jamais une invention. Deux médicaments + « avec / ensemble / et » → question d'interaction (règle de structure, hors métriques).

## 4. Interface web
Nouvelles pages : **Analyse intelligente** (sélection de plusieurs médicaments, tableau comparatif sans classement, 4 niveaux d'allergie, interactions avec source et « pourquoi », rubriques manquantes signalées, question libre), **Profil de santé** (consentement, allergies, grossesse/allaitement, suppression totale), **Laboratoire IA** (comptages réels de la base, historique des exécutions, jeux de données, algorithmes comparés, matrices de confusion, précision/rappel/F1, courbe d'apprentissage, non mesuré).

## 5. Tests
`backend/tests/test_ml_rag.py` (17 tests : extraction, refus des conseils médicaux, urgence, interaction avec source, champs absents, repli par règles, laboratoire) ; `frontend/src/lib/knowledge.test.ts`. Migration `0007` vérifiée sur base vierge (tables et colonnes identiques aux modèles, retour arrière correct).
