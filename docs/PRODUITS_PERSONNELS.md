# Produits personnels : compléments alimentaires, parapharmacie, médicaments hors catalogue

Tout ce qui figure sur une ordonnance doit pouvoir être **lu, retenu et reconnu aux scans suivants**, y compris ce que le
catalogue ne connaît pas (Lactibiane, Timoférol, Uvédose…). Mais MediScan n'a **aucune donnée d'interaction ni de dose maximale**
sur ces produits : ils sont donc enregistrés à part et toujours présentés comme **non vérifiés**.

## Principes
- **Par utilisateur, jamais partagé.** Un produit saisi par un utilisateur n'entre pas dans le catalogue commun (sinon une
  erreur de saisie deviendrait une « vérité » pour tous). Le catalogue commun ne change que par `/catalog/lookup` + validation
  d'un relecteur (voir `CATALOGUE.md`).
- **Jamais confirmé tout seul.** Un nom lu n'est qu'une piste (`hints`). L'utilisateur le retient lui-même (« Utiliser… »,
  saisie), puis confirme.
- **Jamais « vérifié ».** `UserMedication.catalog_status = "personnel"`, `verifie: false` dans l'API, alerte
  `non_verifie` dans l'analyse : « interactions et doses maximales NON vérifiées, demandez conseil à un pharmacien ».
  L'absence d'alerte d'interaction ne signifie donc rien pour ces produits.
- **Pas de contournement du catalogue.** Un nom qui existe au catalogue ne peut pas être enregistré comme produit personnel
  (422) : on ne désactive pas la vérification d'un vrai médicament.
- **Rien d'inventé.** La composition n'est jamais complétée : seulement ce que l'utilisateur écrit.

## API (avec compte)
| Route | Rôle |
|---|---|
| `GET /products` | vos produits (catégories : médicament, complément alimentaire, parapharmacie, autre) |
| `POST /products` | enregistre `{name, category, composition?, form?}` (idempotent sur le nom, accents/casse ignorés) |
| `DELETE /products/{id}` | supprime un de vos produits |
| `PATCH /scans/{id}/items/{item}` avec `custom_name`, `category` | retient un nom hors catalogue pour ce médicament **et** l'enregistre |
| `POST /scans/{id}/confirm` | accepte un nom du catalogue **ou** un de vos produits (`verifie: false`) |

Aux scans suivants, un nom lu **identique** à un de vos produits est proposé en « incertain » (à valider d'un clic) ; un nom
proche (≥ 85 %) n'est qu'une proposition. Limite : 300 produits par compte.

## Page de démonstration (sans compte)
« Mes produits » est stocké dans **ce navigateur** (`localStorage`), jamais envoyé au serveur. Bouton « Enregistrer dans mes produits »
sous le nom, avec la catégorie. Au scan suivant, le produit est proposé (« ⭐ Mes produits »). L'analyse (`/prescriptions/analyze`)
renvoie l'alerte `non_verifie` pour tout nom hors base.

## Migration
`alembic upgrade head` (0004 : table `user_products`, colonne `user_medications.catalog_status`). Une base de développement
créée par `create_all` reçoit la colonne manquante au démarrage (`seed._ensure_columns`).

## Limites
- Les noms sont reconnus par **lecture** (marque en majuscules, début de ligne, substance avant « ; ») : un produit dont le nom
  est mal lu par les deux moteurs doit être retapé.
- Pas (encore) de promotion d'un produit personnel vers le catalogue commun : elle passerait par une fiche de source fiable
  et un relecteur.
- Pas de données d'interaction pour ces produits : un complément (fer, vitamine C, calcium…) peut interagir avec un médicament sans que
  MediScan le sache.
