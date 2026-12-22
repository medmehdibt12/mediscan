# Feuille de route

## Phases terminées (backend)
**Phase 0 – audit** : `docs/AUDIT.md`.
**Phase 1 – fondations** : imports paresseux, configuration, auth JWT/bcrypt, modèles + migrations Alembic, scans persistés avec provenance par champ, vérification/confirmation, rapport, validation d'upload (JPG/PNG/PDF), qualité d'image, détection de feuille + perspective.
**Phase 2 – intelligence** : moteur de sécurité sur médicaments confirmés + graphe d'interactions, planning jour/semaine/mois + suivi de durée + rappels, chatbot (garde-fous, RAG BM25, LLM Anthropic/OpenAI optionnel), vision (qualité, classification heuristique, boîtes de médicaments, comparaison de documents).

## À faire, dans l'ordre recommandé
1. **Application web React + TypeScript + Tailwind + Framer Motion** — se branche sur l'API existante (Swagger : `/docs`). Écrans : connexion, tableau de bord, scanner + vérification côte à côte (image / champs, `fields[*].status` pour surligner), médicaments, interactions (graphe depuis `/interactions/graph`, liste alternative = champ `list`), planning, MediSense AI, paramètres. Prérequis : valider la charte (palette, polices du cahier des charges).
2. **Application Flutter** — mêmes endpoints ; caméra avec retour en direct via `POST /vision/quality` ; notifications locales programmées depuis `/notifications/upcoming` ; stockage sécurisé du jeton ; cache hors ligne du planning.
3. **Évaluation sur vraies images** (le plus important pour la crédibilité) : photographier/anonymiser ≥ 100 ordonnances, annoter, mesurer CER/WER, P/R/F1 champ par champ, exactitude d'appariement, latence ; calibrer `image_quality.py`. Sans cela, aucune affirmation de performance réelle.
4. **Catalogue** : versionner le catalogue étendu (~600 noms de `build_extra_drugs.py`) avec leurs DCI et interactions ; unifier `rules.py` sur PostgreSQL (une seule source de vérité).
5. **RAG** : documents de référence approuvés dans `data/reference/*.md` (ex. notices officielles) — le chargement existe, aucun contenu n'est fourni car aucun contenu médical n'est inventé ; puis embeddings + pgvector si BM25 devient insuffisant.
6. **Sécurité de production** : limitation de débit, verrouillage après échecs de connexion, rotation/révocation des jetons, chiffrement du stockage, sauvegardes, politique de rétention.
7. **Traitement asynchrone** (Redis + Celery) quand le scan dépasse quelques secondes sous charge.

## Volontairement non réalisé (et pourquoi)
- **Modèle vision-langage / LayoutLM** : aucun jeu d'ordonnances annotées pour les évaluer ; en intégrer un sans mesure risquerait d'inventer des posologies. À reprendre après l'étape 3, avec sortie structurée validée par le pipeline existant.
- **Reconnaissance de pilules** : couleur/forme seules ne suffisent pas à identifier un médicament ; à ne considérer qu'avec un jeu de données validé et une présentation « hypothèse à confirmer ». Aucune route n'existe donc.
- **Détection de zones manuscrit / imprimé, orientation 90°/180°** : nécessitent des images réelles pour être évaluées.
