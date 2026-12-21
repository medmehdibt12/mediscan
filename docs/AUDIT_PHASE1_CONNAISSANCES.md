# Phase 1 : audit des données, des modèles et de la base de connaissances

Date : 21/12/2026. Règle suivie : un fait est chiffré s'il a été vérifié dans le dépôt ; sinon il est écrit « non vérifié » ou « non mesuré ».
Cet audit complète `AUDIT_V2_ET_PLAN.md` (performance et architecture) et `EVALUATION.md` (résultats OCR).

## 1. Données présentes dans le dépôt

| Fichier | Contenu vérifié | Origine |
| --- | --- | --- |
| `data/drugs/drugs_v1.csv` | 54 médicaments, 46 DCI distinctes, 22 classes thérapeutiques, 6 colonnes (`brand_name`, `dci`, `strength`, `form`, `therapeutic_class`, `max_daily_mg`). `max_daily_mg` renseigné pour 14 lignes seulement. | Constitué à la main (le dépôt ne documente pas de source par ligne) |
| `data/interactions/interactions_v1.csv` | 247 paires uniques : 30 majeures, 182 modérées, 35 mineures. 43 des 46 DCI ont au moins une interaction. Toutes les DCI des interactions existent dans le catalogue. | Fichiers DDInter, via `app/build_interactions.py`, avec `dci_map.csv` (45 correspondances DCI français / anglais). Les fichiers DDInter eux-mêmes ne sont pas versionnés. |
| `data/lexique/ocr_v2.csv` | 598 noms de médicaments pour l'OCR (colonne `source` = `dataset_v2`). | Jeu synthétique `dataset_v2` |
| `backend/tests/fixtures/bdpm/` | 2 fichiers au format BDPM, **données inventées**, utilisés uniquement par les tests. | Tests |

Le message d'interaction est un texte générique par niveau de gravité. Il n'y a ni mécanisme, ni conséquence, ni conduite à tenir, ni référence, ni date.

## 2. Modèles : ce qui est réellement entraîné

| Modèle | Fichiers dans le dépôt | Poids | Résultats vérifiables |
| --- | --- | --- | --- |
| TrOCR affiné (`trocr_mediscan`, `trocr_mediscan_54med`) | `config.json`, tokenizer, `generation_config.json` | **Absents** (aucun `.safetensors` ni `.bin` dans le dépôt) | Oui : `EVALUATION.md`, copiés depuis la sortie du notebook Colab (CER 0,0318 pour la v3 sur 300 lignes synthétiques). Non recalculé ici. |
| CamemBERT NER (`ner_mediscan`) | `config.json` (9 étiquettes : DRUG, DOSE, FREQ, DUREE en BIO), tokenizer | **Absents** | **Aucun résultat** (ni précision, ni rappel, ni F1) |
| EasyOCR | Préentraîné, non affiné | Téléchargés à l'exécution | Mesuré dans `EVALUATION.md` |

Conclusions :

- Deux réseaux profonds sont entraînés. Un seul (TrOCR) a des résultats consultables, et sur des **données synthétiques**.
- **Aucun modèle de Machine Learning classique** (scikit-learn) n'existe dans le code. Aucun modèle d'intention, aucun embedding, aucun classifieur.
- **Aucun script d'entraînement** dans le dépôt : l'entraînement est dans le notebook Colab. Le jury ne peut pas rejouer les résultats.
- Je n'ai pu ni charger les poids, ni lancer `torch`, ni recalculer une métrique dans mon environnement.

## 3. Base de données

- SQLite par défaut (`mediscan.db`), PostgreSQL 16 dans `docker-compose.yml` ; migrations Alembic 0001 à 0005.
- Table `drugs` : une ligne = une marque. Pas de table de substances, de présentations, de pays, de sources ni de provenance.
- Allergies : liste de textes libres dans `users.allergies` (JSON). La comparaison se fait sur le nom de la DCI ou de la marque, sans classes ni excipients, et sans niveaux de certitude.
- Interactions : table `interactions` (dci_a, dci_b, gravité, message). Pas de mécanisme, de source par ligne, de date ni de référence.
- Catalogue : propositions de catalogue avec relecteur et journal d'audit (`catalog_proposals`, `catalog_audit_log`). C'est la base de la « validation humaine » demandée.
- Source externe : `reference_sources.BdpmSource` lit des **fichiers BDPM locaux** (`BDPM_DIR`). Non testée sur les vrais fichiers. Aucune autre source (RxNorm, openFDA, PubChem, DailyMed, MedlinePlus, OMS, répertoire tunisien).

## 4. Chatbot, recherche, OCR, API

| Élément | État vérifié |
| --- | --- |
| Recherche | BM25 en mémoire (index en cache) sur les médicaments, interactions et traitements de l'utilisateur. Aucun embedding, aucune recherche sémantique ni multilingue. |
| Chatbot | Réponse extractive par défaut (`llm_provider = "none"`). Un client LLM existe (`anthropic` ou API compatible OpenAI) mais aucune clé n'est configurée. Garde-fous déterministes déjà en place : urgence, arrêt de traitement, changement de dose, diagnostic, prescription. |
| OCR | Pipeline complet (prétraitement, zones, fusion TrOCR + EasyOCR, confiance par champ, appariement sécurisé, validation par l'utilisateur). |
| Boucle d'apprentissage | `tools/export_corrections.py` exporte les corrections des utilisateurs. Aucune anonymisation systématique des images ni consentement stocké : non vérifié. |
| Notifications | Calculées à la demande à partir des données réelles (voir `UX_V3.md`). Les types « allergie », « mise à jour d'une information » et « informations incomplètes » n'existent pas encore. |

## 5. Écarts avec la mission (ce qui manque)

1. Base de connaissances : 54 médicaments contre « une grande variété ». Aucun champ de provenance (source, identifiant externe, dates, pays, fiabilité, validation).
2. Pas de modèle de données multi-pays, ni de distinction produit / substance / présentation.
3. Aucune donnée sur les indications, contre-indications, effets indésirables, notices, excipients, conservation.
4. Allergies : pas de familles, pas d'excipients, pas de 4 niveaux (confirmée, à vérifier, insuffisante, aucune correspondance).
5. Interactions : gravité à 3 niveaux sans « contre-indication » ni « données insuffisantes » ; pas de mécanisme ni de source par entrée.
6. Profil de santé : pas de consentement explicite, pas de suppression des données de santé, pas de grossesse ou allaitement.
7. ML : aucun jeu de données versionné, aucun script d'entraînement, aucun rapport de métriques.
8. AI Laboratory : la page n'existe pas.

## 6. Contraintes d'environnement qui décident du plan

- Mon environnement n'a **pas accès** à BDPM, RxNorm, openFDA, MedlinePlus, PubChem. Je peux écrire et tester les connecteurs contre des réponses enregistrées (fixtures), mais **je ne peux pas importer les vraies données depuis ici**. L'import réel se lance sur ta machine.
- Je n'ai ni `torch`, ni les poids, ni GPU : les entraînements réels se lancent sur ta machine ou sur Colab. Je fournis les scripts, tests et rapports au format JSON que l'application lit.
- Aucune donnée médicale ne sera inventée pour « remplir » la base. Les fixtures de test sont étiquetées comme telles et exclues de la base de production.

## 7. Ordre de travail proposé

Les phases 2, 4, 5 et 9 sont entièrement vérifiables ici ; les phases 3, 6 et 7 nécessitent des exécutions sur ta machine.

1. **Phase 2** : schéma de connaissances (substances, produits, présentations, pays, sources, provenance, validation) et migration 0006.
2. **Phase 4** : allergies à 4 niveaux, familles et excipients provenant de données sourcées.
3. **Phase 5** : moteur d'interactions par paires (A+B, A+C, B+C), niveaux de la source, explication de chaque alerte.
4. **Phase 3** : connecteurs et enrichissement asynchrone avec cache ; import réel exécuté par toi.
5. **Phase 8** (partie notifications) : alertes d'allergie et d'interaction branchées sur le panneau existant.
6. **Phases 6, 7, 9** : scripts d'entraînement, RAG, Smart Medication Analysis, AI Laboratory.
