# Base de connaissances pharmaceutiques, allergies et interactions

Ce document décrit les phases 2, 4 et 5 de la mission « plateforme de connaissances médicales et pharmaceutiques » : le schéma de la base de connaissances, le module d'allergies à quatre niveaux et le moteur d'interactions par paires. Il dit aussi, sans détour, ce qui n'est pas encore fait.

## 1. Ce qui existe réellement

Les données présentes aujourd'hui dans la base de connaissances proviennent uniquement du catalogue du dépôt : 54 médicaments, 46 substances actives (DCI), 22 classes thérapeutiques et 247 paires d'interactions issues de DDInter (30 majeures, 182 modérées, 35 mineures). Aucune donnée n'a été ajoutée à la main ni inventée. Les champs non documentés (indications, contre-indications, effets indésirables, précautions, conservation, mécanisme d'une interaction, excipients) sont vides et l'interface doit les afficher comme « information non disponible ».

Les sources externes (BDPM, RxNorm, openFDA, DailyMed, MedlinePlus, PubChem, OMS) ne sont pas encore importées. Elles feront l'objet de la phase 3 (connecteurs). Le schéma est prêt à les recevoir.

## 2. Schéma (migration 0006)

Chaque ligne de connaissance porte sa provenance : `source_id`, `external_id`, `fetched_at`, `source_updated_at`, `country`, `reliability`, `validation_status`, `validated_by`, `validated_at`. Le pays reste `NULL` tant qu'il n'est pas documenté : un médicament autorisé dans un pays n'est jamais supposé autorisé dans un autre.

Tables : `ref_sources`, `substances`, `substance_aliases`, `substance_families`, `family_members`, `products`, `product_components` (principes actifs et excipients), `knowledge_facts` (indications, contre-indications, effets indésirables, précautions, conservation), `interaction_records`, `health_profiles`, `user_allergies`.

Statuts de validation : `imported`, `pending_review`, `validated`, `rejected`. Seuls `imported` et `validated` alimentent les analyses. Une donnée en `pending_review` est ignorée tant qu'un relecteur ne l'a pas validée (`/knowledge/review`).

La synchronisation `knowledge_service.sync_from_catalog` est idempotente : elle est lancée au démarrage après le seed et ne crée aucun doublon au second passage. La migration a été vérifiée sur une base vierge : les tables et colonnes correspondent exactement aux modèles, et le retour arrière vers 0005 fonctionne.

## 3. Allergies : quatre niveaux distincts

Le profil de santé exige un consentement explicite (`PUT /health-profile/consent`). Sans consentement, déclarer une allergie renvoie 403. `DELETE /health-profile` supprime le profil, les allergies et l'ancienne liste du compte. Chaque utilisateur ne voit que ses propres données.

| Niveau | Quand |
|---|---|
| `confirmed` | La substance, le produit ou l'excipient déclaré figure dans la composition documentée. |
| `to_verify` | Une famille déclarée contient une substance du produit, ou un groupe d'allergie croisée documenté (`chemical_family`, `allergen_group`) relie les deux substances. |
| `insufficient` | Composition ou excipients non documentés, ou famille déclarée inconnue. |
| `none_found` | Aucune correspondance dans les données disponibles. Ce niveau ne prouve jamais l'absence de risque, et le texte le dit. |

Règle importante : une classe thérapeutique (par exemple AINS) n'implique pas une allergie croisée. Une allergie à l'ibuprofène ne signale donc pas le diclofénac. Seuls les groupes chimiques ou allergéniques documentés produisent un « à vérifier ».

## 4. Interactions par paires

`POST /analysis/compare` analyse toutes les paires (A+B, A+C, B+C…), y compris les noms de substances et, au choix, la liste de médicaments de l'utilisateur. Chaque interaction restitue le niveau de la source (contre-indication documentée, majeure, modérée, mineure), la description, le mécanisme, les conséquences, les précautions, la référence, la provenance et une explication de la raison. Les niveaux viennent de la source, jamais d'un modèle de langage.

Statuts par paire : `documented`, `same_substance` (doublon de substance, signalé comme cumul de doses et non comme interaction), `insufficient_data`, `no_documented_interaction` (jamais présenté comme « sans risque »). Le texte ne demande jamais d'arrêter ou de modifier un traitement : il renvoie au pharmacien ou au médecin. Le message d'urgence (190 en Tunisie, 112 en Europe) accompagne chaque analyse.

Limite connue : les données DDInter du catalogue n'ont ni mécanisme ni précautions officielles. Ces champs sont donc vides, et le moteur le montre.

## 5. Notifications

Les allergies déclarées génèrent des alertes réelles dans la cloche : correspondance confirmée = importante, relation à vérifier = point d'attention. Aucune alerte artificielle.

## 6. API

`GET /knowledge/search`, `/knowledge/products/{id}`, `/knowledge/sources`, `/knowledge/stats`, `/knowledge/review`, `POST /knowledge/review/{table}/{id}` (relecteurs), `GET/DELETE /health-profile`, `PUT /health-profile/consent`, `POST /allergies`, `DELETE /allergies/{id}`, `POST /analysis/compare`.

## 7. Tests

`backend/tests/test_knowledge.py` : 23 tests sur données réelles du catalogue (idempotence, provenance, résolution sans devinette, consentement, quatre niveaux, classe thérapeutique ≠ identité, excipients, isolation des utilisateurs, suppression, paires, doublons, symétrie, donnée non validée ignorée, relecture, limites, grossesse, notifications). Suite complète : 303 réussis.

## 8. Ce qui reste à faire

Phase 3 (connecteurs et enrichissement), phase 6 (entraînement ML mesuré), phase 7 (RAG avec sources), phase 8 (interface « analyse intelligente », profil de santé, laboratoire IA), phase 9 (documentation finale). L'interface web ne consomme pas encore ces routes, hormis la cloche de notifications.
