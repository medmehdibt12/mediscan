# Audit V2 et plan d'évolution (décembre 2026)

Cet audit complète `AUDIT.md` (état initial) et `EVALUATION.md` (résultats OCR). Il répond à la mission « audit, optimisation et évolution intelligente ». **Aucun code n'a été modifié pour l'écrire** : les chiffres viennent de mesures lancées sur le dépôt tel qu'il est, avec les scripts décrits en annexe.

Règle suivie partout : ce qui est mesuré est chiffré et daté ; ce qui ne l'est pas est écrit « non mesuré ». Rien n'est présenté comme un résultat d'entraînement s'il n'est pas dans un fichier de sortie réel.

---

## 1. Où sont les ralentissements ?

### 1.1 Mesures

**API** (client de test en mémoire, SQLite, 12 médicaments confirmés, médiane de 15 appels, catalogue actuel : 54 médicaments, 247 interactions) :

| Appel | Médiane | Requêtes SQL | Taille |
|---|---|---|---|
| `GET /medications` | 2,1 ms | 2 | 2 Ko |
| `GET /interactions/analysis` | 2,3 ms | 2 | 6 Ko |
| `GET /interactions/graph?scope=mine` | 4,1 ms | 4 | 11 Ko |
| `GET /interactions/graph?scope=all` | 6,8 ms | 3 | **98 Ko** |
| `GET /schedule?view=month` | 3,4 ms | 2 | 19 Ko |
| `GET /medications/search/catalog?q=par` | 1,6 ms | 1 | 0,4 Ko |
| `POST /chat/.../messages` | **16,7 ms** | **16** | 4 Ko |

Avec le catalogue actuel, **l'API n'est pas la cause du lag**. Limites de cette mesure : pas de réseau, SQLite, données minuscules.

**Même appels quand la base grossit** (catalogue *simulé* : 15 000 médicaments et 60 000 interactions, ordre de grandeur de la BDPM ; noms générés, donc la valeur exacte changera avec de vraies données) :

| Appel | 54 méd. / 247 inter. | 2 000 / 8 000 | 15 000 / 60 000 |
|---|---|---|---|
| Message du chatbot | 14 ms | 293 ms | **≈ 2,5 s** |
| `GET /interactions/graph?scope=all` | 7 ms | non mesuré | **1,6 s, 15 Mo** |
| `GET /medications/search/catalog?q=ba` | 2 ms | non mesuré | 180 ms |

Le temps du chatbot est **linéaire en la taille de la base**. Faire grandir la base de connaissances sans changer la récupération rendrait l'assistant inutilisable.

**Navigateur** (Chrome headless, rendu logiciel sans GPU : les valeurs absolues sont pessimistes, la comparaison entre variantes est fiable ; 1280×860, 4 s de mesure) :

| Variante | Images / s |
|---|---|
| Interface actuelle (accueil ou tableau de bord) | **12 à 14** |
| `filter: blur(90px)` des 4 taches du fond coupé | **60** |
| Animation du fond coupée, flou conservé | 15,6 |
| `backdrop-filter` (verre) coupé | 16,0 |
| Fond aurore + grain masqués | 60 |

**Cause principale du lag ressenti : le flou CSS géant (`blur(90px)`) des quatre grandes taches animées du fond** (`styles/base.css`, classe `.aurora i`). Ce n'est ni l'API, ni React, ni le verre dépoli. L'animation de la démo de l'accueil recalcule React à chaque image (47 ms de script sur 4 s contre 2 ms en pause) : coût réel mais secondaire.

**Poids du code** : paquet principal 331 Ko (108 Ko compressé) chargé sur toutes les pages, car `framer-motion`, React et le routeur y sont regroupés ; chaque page secondaire pèse 1 à 19 Ko (Scanner 19 Ko). Les pages sont déjà chargées à la demande. Pas de problème majeur ; on peut gagner en retirant `framer-motion` des pages qui n'animent presque rien.

### 1.2 Non mesuré (moteurs OCR absents de mon environnement)

- **Durée d'un scan** (EasyOCR + TrOCR sur CPU). Le pipeline enregistre déjà la durée de chaque étape en base (`scan_pipeline.py`, table `model_processing_logs`, champ `duration_ms`) mais aucune route ni page ne la montre : vous pouvez les lire dès maintenant dans la base de votre machine après un scan.
- **Démarrage à froid** : aucun préchargement des modèles au démarrage du serveur (`main.py`, `lifespan` ne fait que le catalogue). EasyOCR et TrOCR se chargent à la première requête de scan, qui paie donc seule tout le chargement. C'est probablement le « lag » le plus visible au premier scan, mais **je ne l'ai pas chronométré**.
- **Images** : le navigateur envoie l'original (jusqu'à 8 Mo) ; aucune réduction côté client.

---

## 2. Que contient réellement la partie IA ?

| Élément | Où | État |
|---|---|---|
| **TrOCR affiné** (encodeur DeiT + décodeur TrOCR) | `backend/models/trocr_mediscan/`, `trocr_mediscan_54med/` | Dans Git : `config.json` et tokenizer seulement. **Les poids (`model.safetensors`) ne sont pas versionnés** ; ils sont sur votre machine / Colab. |
| **NER CamemBERT** (9 étiquettes BIO : DRUG, DOSE, FREQ, DUREE) | `backend/models/ner_mediscan/` | Idem : configuration seule. **Aucun résultat d'évaluation dans le dépôt.** |
| EasyOCR (préentraîné, non affiné) | `services/ocr_engines.py` | Second moteur et détection de lignes. |
| Extraction par règles | `extraction.py` (579 lignes) | Regex + rapidfuzz ; pas d'apprentissage. |
| Fusion des deux moteurs | `services/ocr_fusion.py` | Règles de désaccord et de confiance ; pas d'apprentissage. |
| Recherche du chatbot | `ai/chatbot/rag_service.py` | **BM25 en Python pur**, pas d'embeddings. |
| LLM | `ai/chatbot/llm_service.py` | Optionnel (Anthropic ou API compatible OpenAI) ; sans clé, réponse extractive. |

**Ce qui est vraiment entraîné aujourd'hui : deux réseaux profonds (TrOCR, CamemBERT).** Il n'y a **aucun modèle de Machine Learning classique** (scikit-learn, XGBoost, SVM, Random Forest) nulle part dans le code. Pour un jury, la démonstration repose donc sur TrOCR, dont les résultats existent (`EVALUATION.md`, tirés du notebook Colab) :

- Données : `dataset_v2`, lignes d'ordonnance **synthétiques** ; 300 lignes évaluées par découpe.
- TrOCR v3 (600 noms) : CER 0,0318 sur `test` (EasyOCR 0,0562, TrOCR de base 0,6248) ; 24,0 % de lignes exactes.
- Faiblesse documentée : sur les 90 médicaments jamais vus, le nom retrouvé tombe de 91,7 % à 81,0 %.
- Les résultats sont synthétiques : à confirmer sur de vraies photos.

**Ce qui manque pour « montrer au jury » :** taille et composition du jeu de données dans un fichier versionné, scripts d'entraînement dans le dépôt (ils sont dans le notebook Colab), courbes d'apprentissage, matrice de confusion, version et date de chaque modèle, comparaison d'algorithmes. Rien de cela n'est consultable dans l'application aujourd'hui.

---

## 3. Chatbot : constats

1. **Récupération reconstruite à chaque message** : `_gather` appelle `build_corpus` jusqu'à 3 fois, qui relit toutes les tables et recrée l'index BM25. C'est la cause du temps linéaire du §1.1 (16 requêtes SQL par message).
2. **Réponse hors sujet observée** : à « Quelles interactions entre mes médicaments ? », l'assistant a listé des interactions sur des médicaments que l'utilisateur ne prend pas (aténolol, ciprofloxacine…). Cause : pour une question « mes… », les résultats BM25 généraux sont ajoutés après les médicaments confirmés au lieu d'être filtrés sur les substances de l'utilisateur.
3. **Aucune langue autre que le français** (le tokenizer retire les accents et des mots vides français) ; ni arabe, ni derja, ni voix.
4. **Pas de conversation de fond** (contexte limité aux 8 derniers messages, bien) mais **appel LLM synchrone** (bloque un thread jusqu'à 30 s, pas de streaming).
5. Garde-fous en place (diagnostic, urgence, citations invalides retirées) : à conserver.

---

## 4. Base de connaissances : constats

- **54 médicaments**, 247 interactions (DDInter), un lexique OCR. Insuffisant pour la mission (molécules, pathologies, effets indésirables, notices).
- Les 600 noms du dataset d'OCR (`build_extra_drugs.py`) ne sont pas versionnés avec leurs DCI.
- Une source locale existe : la **BDPM** (lecture seule via `/catalog/search`, fonctionne sur votre machine).
- Depuis mon environnement, **les API externes (BDPM, RxNorm, openFDA) sont bloquées** : je ne peux pas les interroger ni valider un connecteur sur le vrai service. Les connecteurs seront écrits avec des réponses enregistrées pour les tests, puis **exécutés sur votre machine**.

---

## 5. Interface : constats

- Le fond animé flouté est la cause du lag (§1.1) et de l'impression « sombre et chargée » : thème sombre par défaut, dégradés, objets flottants déplaçables sur l'accueil.
- Navigation : barre latérale fixe ; pas de fil d'Ariane ; pas de menu de profil ; pas de tableau de bord d'activité ni d'espace « IA ».
- Plusieurs écrans fonctionnent déjà (scanner, validation, planning, alertes) et sont **à conserver** : seul l'habillage change.

---

## 6. Architecture cible

```
Navigateur (React)
 ├─ Interface claire (tokens CSS, composants réutilisables, fil d'Ariane, menu profil)
 ├─ Chat : texte + micro (Web Speech API) + lecture vocale (speechSynthesis)
 └─ AI Laboratory : lit /ai/models (rapports JSON versionnés)

API FastAPI
 ├─ Scan : OCR zones → fusion → (modèle de confiance appris) → validation utilisateur
 ├─ Connaissances : fiches médicaments avec source et date ; enrichissement validé
 ├─ Assistant
 │    1. normalisation (langue/écriture, derja, arabizi)            ← ML appris (TF-IDF + classifieur)
 │    2. intention (fiche, interaction, effet indésirable, aide…)    ← ML appris
 │    3. récupération hybride : BM25 + embeddings multilingues      ← index construit une fois, mis en cache
 │    4. LLM (optionnel) avec contexte sourcé et citations vérifiées
 │    5. garde-fous entrée/sortie (existants)
 └─ Tâches longues (scan, enrichissement) hors requête HTTP

Données : SQLite/PostgreSQL + index de recherche persistant + dossier models/<nom>/<version>/ {poids, metrics.json, card.md}
```

Rôle de chaque technologie (aucune ne remplace une autre) : TrOCR/EasyOCR lisent ; le modèle de confiance appris décide si une lecture est assez sûre ; le classifieur d'intention route la question ; BM25 + embeddings trouvent les sources ; le LLM n'écrit que la reformulation à partir de ces sources ; les règles de sécurité restent le dernier mot.

### Modèles Machine Learning proposés (chacun justifié par des données disponibles)

1. **Modèle de confiance des lectures** (régression logistique, Random Forest, gradient boosting comparés) : prédit si une lecture de champ est correcte à partir de la confiance des deux moteurs, de leur accord, de la longueur, de la présence du nom dans le lexique. *Données réelles disponibles* : sorties des moteurs sur `dataset_v2` (à générer sur votre machine). *Pourquoi* : `EVALUATION.md` montre que la confiance de TrOCR est mieux calibrée que celle d'EasyOCR et que le tri couverture/erreur est le levier de sécurité principal. *Mesures* : précision/rappel/F1 de « lecture correcte », courbe couverture/erreur avant/après.
2. **Détection de langue/écriture** (n-grammes de caractères + TF-IDF + Naive Bayes / SVM linéaire) : français, anglais, arabe, derja en lettres latines (arabizi). *Données* : à constituer (phrases que j'écrirais + les vôtres) : **synthétiques, donc à relire par un locuteur de derja** ; résultats présentés comme tels.
3. **Classifieur d'intention du chatbot** (TF-IDF + régression logistique / SVM, comparés à Naive Bayes et Random Forest par validation croisée). Mêmes réserves sur les données.
4. **Embeddings multilingues** (modèle préentraîné de type `multilingual-e5-small` ou `paraphrase-multilingual-MiniLM`, **à télécharger sur votre machine**, pas depuis mon environnement) : comparés à BM25 seul sur un jeu de questions annotées.

**Je ne propose pas** XGBoost ou SVM « pour faire sérieux » : ils ne sont retenus que s'ils battent la régression logistique sur la validation croisée. Un modèle vision-langage ou une reconnaissance de pilules restent exclus (voir `ROADMAP.md`).

### Voix et derja : ce qui est honnête de promettre

- **Reconnaissance vocale** : API Web Speech du navigateur (Chrome/Edge) avec les langues `fr-FR`, `en-US`, `ar-TN` ; gratuit, sans serveur, **qualité variable sur la derja** et envoi de l'audio au fournisseur du navigateur (à écrire dans la page de confidentialité). Option serveur : Whisper (faster-whisper), plus lourd, très correct en arabe standard, **non garanti en derja tunisienne**.
- **Synthèse vocale** : `speechSynthesis` ; les voix arabes dépendent du système (souvent absentes sous Windows sans pack de langue).
- **Derja** : normalisation (arabizi → arabe ou français, chiffres 3/7/9, variantes d'écriture), lexique médical derja-français (« edwa » → médicament, « chnowa » → quoi, etc.), recherche multilingue. **Ce n'est pas de la compréhension native de la derja** : les phrases du cahier des charges seront testées une à une et les échecs listés.

---

## 7. Plan d'implémentation (par phases, chacune testée et livrée en patch)

| Phase | Contenu | Fichiers principaux | Preuve attendue |
|---|---|---|---|
| **A. Performance** | Supprimer le flou géant ; index de recherche construit une fois et mis en cache ; pagination du graphe « toute la base » ; requêtes chat réduites ; compression des images avant envoi ; préchargement des modèles OCR au démarrage ; durées par étape exposées | `styles/base.css`, `rag_service.py`, `chat_service.py`, `routers/interactions.py`, `Dropzone`/`Scanner.tsx`, `main.py` | Mêmes scripts de mesure avant/après (§1) ; 60 images/s ; chat < 50 ms à 15 000 médicaments simulés |
| **B. Refonte UX** | Thème clair médical, suppression des objets flottants, menu profil (connexion, inscription, profil, déconnexion), fil d'Ariane, états vides/chargement/erreur, micro-animations utiles (cloche de rappel, bouton d'export, page 404 interactive, formulaire de connexion animé) | `frontend/src/**` | Captures avant/après, vérification mobile, 0 erreur console |
| **C. Base de connaissances** | Fiche médicament sourcée ; connecteurs (BDPM déjà locale, RxNorm, openFDA, MedlinePlus, PubChem) avec normalisation, provenance et validation avant enregistrement ; distinction officiel / scientifique / généré par IA | nouveau `services/knowledge/`, migration Alembic | Tests sur réponses enregistrées ; exécution réelle sur votre machine |
| **D. IA appris** | Scripts d'entraînement reproductibles pour les modèles §6 ; split train/validation/test, validation croisée, recherche d'hyperparamètres, matrice de confusion, P/R/F1 ; sauvegarde avec `metrics.json` | nouveau `backend/ml/` | Rapports JSON générés par exécution réelle, jamais saisis à la main |
| **E. AI Laboratory + tableau de bord** | Page lisant les rapports (jeu de données, échantillons, algorithmes, métriques, version, date) et les statistiques d'activité | `routers/ai.py`, `pages/AiLab.tsx`, `pages/Dashboard.tsx` | Chaque chiffre affiché provient d'un fichier ou de la base |
| **F. Assistant** | Intention + normalisation derja, récupération hybride, citations, LLM optionnel, streaming | `ai/chatbot/*` | Jeu de questions de test (dont celles du cahier des charges) avec résultats réels |
| **G. Voix** | Micro et lecture vocale côté navigateur ; Whisper optionnel | `pages/Assistant.tsx` | Test manuel sur Chrome, limites documentées |
| **H. Scan étendu** | Boîtes de médicament et notices (classification de document, OCR, lien à la fiche), confiance par résultat | `services/scan_pipeline.py` | Évaluation sur images réelles fournies par vous |

Ordre recommandé : **A → B → C → D → E → F → G → H** : A et B règlent ce que vous voyez aujourd'hui ; D est la priorité « jury » et dépend de C pour les données ; F et G s'appuient sur D.

---

## 8. Ce que je ne peux pas faire d'ici (et qui sera fait sur votre machine)

- Entraîner TrOCR/CamemBERT ou lancer les moteurs OCR (poids et `torch` absents de mon environnement).
- Appeler BDPM, RxNorm, openFDA, MedlinePlus, PubChem ou télécharger des modèles d'embeddings.
- Mesurer la fluidité sur un vrai GPU, ou la durée réelle d'un scan.

Pour chacun, je fournis des scripts testés sur des données simulées ou enregistrées, **que vous exécutez**, et dont les sorties alimentent le dépôt.

## 9. Décisions attendues

1. **LLM** : API externe (Anthropic ou compatible OpenAI, avec votre clé dans `.env`), modèle local (Ollama), ou assistant extractif seulement.
2. **Phase de départ** (recommandé : A puis B).

---

## Annexe : reproduire les mesures

Scripts utilisés (copiés dans `backend/tools/` à la phase A) : latence et requêtes SQL par endpoint (client de test), simulation d'un catalogue de 15 000 médicaments, images/s du navigateur avec Playwright et les métriques du protocole Chrome DevTools. Chaque chiffre de ce document peut être recalculé avec eux.
