# Performance : mesures avant / après (phases A et B)

Toutes les valeurs viennent des scripts de `docs/mesures/` (`perf_api.py`, `perf_scale.py`, à lancer depuis `backend/` avec le venv activé ; le navigateur a été mesuré avec Playwright et Chrome, non fourni) (voir `AUDIT_V2_ET_PLAN.md`). Elles ont été prises dans un
environnement de test sans GPU et avec rendu logiciel du navigateur : seuls les **rapports avant/après** sont à retenir,
pas les valeurs absolues. Rien n'a été mesuré sur le temps réel d'un scan avec EasyOCR et TrOCR (poids absents de cet
environnement) : voir « Ce qui reste à mesurer ».

## Serveur

| Mesure | Avant | Après |
|---|---|---|
| Chat, base actuelle (54 médicaments) | 16,7 ms, 16 requêtes SQL | 5 ms |
| Chat, base simulée de 15 000 médicaments et 60 000 interactions | ≈ 2,5 s par message | 143 ms |
| Graphe « toute la base » (même base simulée) | 1,6 s, 15 Mo | 183 ms, 124 Ko |
| Recherche catalogue (même base simulée) | 180 ms | 56 ms |

Changements :
- **Index BM25 inversé mis en cache** (`rag_service.shared_index`). Il est reconstruit seulement si le nombre ou le dernier
  identifiant des médicaments ou des interactions change, ou après `reload_matcher`. Avant, il était reconstruit à chaque
  question, jusqu'à trois fois.
- **Un seul chargement des traitements confirmés par message** ; les documents propres à l'utilisateur sont notés avec les
  statistiques du corpus partagé.
- **Correction d'un défaut de pertinence** : une question sur « mes médicaments » ne remonte plus des interactions qui ne
  concernent aucun de ses médicaments.
- **Graphe plafonné** : `GET /interactions/graph?scope=all&limit=300` garde d'abord les interactions les plus graves et
  signale `truncated` et `total_edges`. « Mes médicaments » n'est jamais tronqué.
- **Recherche catalogue** : noms normalisés mis en cache, une seule requête pour charger les résultats.
- **Préchargement des moteurs** au démarrage, dans un thread (`WARMUP_MODELS=false` pour le couper). `GET /health`
  indique l'état (`models.state`). Le premier scan n'attend plus le chargement d'EasyOCR.
- **Observabilité** : en-tête `X-Process-Time-Ms` sur chaque réponse, et durées par étape dans `timings` de chaque scan.

## Navigateur

| Mesure (Chrome sans GPU) | Avant | Après |
|---|---|---|
| Images par seconde, tableau de bord | 12 à 14 | 60 |
| Images par seconde, scanner, alertes, assistant, accueil | 12 à 14 | 60 |

Cause : quatre disques flous de 500 px animés en permanence (`filter: blur(90px)`) et un voile `backdrop-filter` sur chaque
carte. Ils sont supprimés avec le thème clair. La démonstration animée de l'accueil se met à jour 20 fois par seconde au
lieu de chaque image, et s'arrête quand elle n'est plus visible.

Photos : une photo est réduite avant l'envoi (côté le plus long 2 200 px, JPEG 90 %) si elle dépasse 1,5 Mo. Test : un PNG de
16,2 Mo part en 1,2 Mo. Les PDF et les petites images ne sont pas modifiés. Cela corrige aussi le refus des photos de
téléphone de plus de 8 Mo.

## Ce qui reste à mesurer

- Durée réelle d'un scan et chargement à froid des modèles, sur la machine qui exécute EasyOCR et TrOCR. Après un scan, les
  durées par étape sont dans la réponse de `GET /scans/{id}` (`timings`) et dans la table `model_processing_logs`.
- Taille réelle des images envoyées depuis un vrai téléphone.
