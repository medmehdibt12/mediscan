# Pipeline OCR : prétraitement, zones, fusion, matching sécurisé

Ce document décrit les six améliorations de la lecture d'ordonnance, ce qui a été **mesuré** et ce qui ne l'a **pas** été.
Rien ici ne mesure la qualité de l'OCR réel (EasyOCR / TrOCR) : ils ne tournent pas dans l'environnement de développement
(pas de GPU, pas de poids TrOCR). Les mesures sont des simulations ou des proxies, étiquetés comme tels.

```
image -> qualité -> feuille redressée -> prétraitement conditionnel -> zones (1 ligne = 1 zone)
      -> lecture TrOCR + lecture EasyOCR de CHAQUE zone -> fusion par champ -> matching sécurisé -> validation par l'utilisateur
```

## 1. Prétraitement intelligent (`app/ai/vision/enhance.py`)

On **mesure** d'abord (`diagnose`), puis on n'applique que la correction nécessaire. Une image propre sort inchangée.

| mesure | seuil | correction |
|---|---|---|
| éclairage de fond inégal (écart relatif p95-p5 / médiane) | > 15 % | division par l'éclairage estimé (canal L) |
| bruit (Immerkaer, médiane) | > 5 | débruitage non local, force proportionnelle au bruit |
| contraste encre / papier (Otsu) | < 100 | étirement + CLAHE sur L |
| hauteur de caractère (mesurée après débruitage) | < 14 px | agrandissement bicubique, ×3 maximum, 3200 px maximum |

Pas de binarisation : le TrOCR est entraîné sur des lignes en couleur. Chaque étape appliquée est renvoyée avec sa mesure avant /
après dans `quality[].pretraitement`. `MEDISCAN_PREPROCESS=off` désactive tout.

### Mesure (proxy Tesseract, polices imprimées)

`python -m tools.eval_preprocess MANIFEST.csv --pages 12`

| dégradation | CER sans prétraitement | CER avec | variation | corrections déclenchées |
|---|---|---|---|---|
| propre | 1.5% | 1.5% | +0.0% pt | aucune |
| ombre | 64.4% | 1.4% | -63.0% pt | luminosite (12/12) |
| contraste faible | 1.5% | 1.5% | -0.0% pt | contraste (12/12) |
| bruit | 1.6% | 1.5% | -0.1% pt | bruit (12/12) |
| petit texte | 0.3% | 0.7% | +0.4% pt | agrandissement (12/12) |
| flou | 1.2% | 1.2% | +0.0% pt | aucune |
| combiné | 70.6% | 1.5% | -69.2% pt | luminosite (12/12), bruit (12/12), contraste (12/12) |

À retenir : la correction de **luminosité** est l'apport net (ombre : 64 % -> 1,4 % de CER ; ombre + faible contraste + bruit :
71 % -> 1,5 %). Sur les autres dégradations Tesseract s'en sortait déjà seul (il normalise lui-même le contraste), donc
**aucun gain n'est démontré** pour le contraste, le bruit et l'agrandissement. L'agrandissement dégrade même légèrement (+0,4 pt)
le petit texte avec Tesseract. Tesseract n'est **pas** EasyOCR ni TrOCR : relancez `--engine easyocr` sur votre machine, et
idéalement sur de vraies photos, avant de garder ces réglages. Aucune conclusion sur le manuscrit (polices imprimées).

## 2. OCR par zones (`app/ai/vision/zones.py`, `ocr_engines.run_zones`)

- Une ligne de texte = une zone, lue **séparément** par chaque moteur (`reader.recognize` sur la zone côté EasyOCR, crop côté TrOCR).
- Zones : détecteur d'EasyOCR s'il est disponible, sinon morphologie OpenCV (secours).
- Les zones qui ne sont pas du texte d'ordonnance sont **listées mais non lues** : signature (encre bleue, bien plus haute qu'une
  ligne), bord d'ombre. Cause du « Impict hocrOMIMIM… » vu dans le journal : TrOCR forcé à « lire » une signature.
- Vérifié sur votre ordonnance de démonstration : 6 lignes de texte, signature bleue et bord d'ombre écartés
  (`tests/test_enhance_zones.py`). Heuristiques (hauteur relative, part d'encre bleue), pas un classifieur entraîné : une
  signature noire ou un tampon de la hauteur d'une ligne passeraient pour du texte. La lecture suspecte (texte répété) est
  en plus signalée par la fusion.

## 3. Fusion TrOCR + EasyOCR (`app/services/ocr_fusion.py`)

Chaque moteur est extrait séparément, puis les résultats sont alignés par zone commune. Par champ :

| situation | statut | valeur | confiance |
|---|---|---|---|
| deux lectures identiques | `ok` | retenue | 0,93 à 0,98 |
| une seule lecture | `uncertain` | proposée, à valider | 0,45 à 0,75 |
| deux valeurs différentes | `conflict` | **aucune** ; les deux sont conservées et affichées | 0,15 |
| rien | `missing` | aucune | 0 |

Une confiance de ligne TrOCR < `OCR_CONF_MIN` (0,6) ou une lecture suspecte rétrograde `ok` en `uncertain`. Ce sont des **scores à
seuils**, pas des probabilités calibrées. Avec un seul moteur disponible, les champs numériques sont `uncertain` (rien ne les recoupe).

## 4. Matching sécurisé

Un nom n'est **présélectionné** que s'il est lu **tel quel** (occurrence exacte du nom du catalogue, dosage compatible). Sinon :

- ressemblance approximative seule -> `to_choose` : 0 à 5 propositions classées, **aucune choisie** ;
- deux noms exacts différents selon les moteurs -> `conflict` ;
- nom du vocabulaire OCR absent du catalogue -> `hors_base`, non confirmable (aucun contrôle d'interactions possible) ;
- un exact d'un côté, un approximatif de l'autre -> l'exact est proposé en `uncertain` (jamais l'approximatif).

Le choix de l'utilisateur est un `PATCH /scans/{id}/items/{item}` explicite ; sans nom du catalogue, `confirm` renvoie 422.

## 5. Confiance indépendante par champ

`fields.nom|dose|frequence|duree` portent chacun `value, status, confidence, readings{trocr,easyocr}, conflicts, engine_conf,
original_ocr, source`. Le rapport `/scans/{id}/report` liste `champs_incertains` (dont `to_choose`) et `informations_manquantes`.

## 6. Interface de validation (`static/index.html`)

Une carte par médicament et quatre cases (médicament, dose, fréquence, durée), chacune avec son badge (Reconnu / Incertain /
Désaccord / Manquant / À choisir / Hors base / Validé par vous) et sa confiance. En cas de désaccord, les deux lectures sont
des boutons ; pour un nom approximatif, les propositions sont des boutons (aucune n'est choisie d'office). Un bandeau résume les
champs reconnus, incertains, manquants. L'analyse est refusée tant qu'un médicament n'a pas de nom. Testé dans Chrome avec
des lectures OCR simulées (captures non versionnées).

## Mesure de la fusion (simulation)

`python -m tools.eval_fusion MANIFEST.csv --shared 0 0.5` : 1 400 lignes (test + test_unseen), bruit OCR injecté sur le texte
vérité terrain (CER TrOCR 3,2 %, EasyOCR 5,8 %), une ligne = une zone. **Simulation de la logique de fusion** : les confiances de ligne
ne sont pas simulées, seul l'accord / désaccord l'est. « Erreur silencieuse » = valeur fausse affichée avec le statut `ok`.

## Bruit commun aux deux moteurs : 0%

« Erreur silencieuse » = valeur FAUSSE affichée avec le statut « ok » (rien n'alerte l'utilisateur).

| configuration | champ | ok : part | ok : fausses | incertain : part | incertain : fausses | conflit : part | vide / à choisir |
|---|---|---|---|---|---|---|---|
| 1 moteur, lecture brute (avant) | nom | 45.3 % | **0.18 %** (2) | 0.0 % | 0.0 % des incertains | 0.0 % | 54.7 % |
| 1 moteur, lecture brute (avant) | dose | 76.1 % | **0.00 %** (0) | 0.0 % | 0.0 % des incertains | 0.0 % | 23.9 % |
| 1 moteur, lecture brute (avant) | frequence | 81.7 % | **7.57 %** (86) | 0.0 % | 0.0 % des incertains | 0.0 % | 18.3 % |
| 1 moteur, lecture brute (avant) | duree | 79.6 % | **4.05 %** (46) | 0.0 % | 0.0 % des incertains | 0.0 % | 20.4 % |
| EasyOCR seul + règles de confiance | nom | 26.0 % | **0.00 %** (0) | 0.0 % | 0.0 % des incertains | 0.0 % | 74.0 % |
| EasyOCR seul + règles de confiance | dose | 0.0 % | **0.00 %** (0) | 76.1 % | 0.0 % des incertains | 0.0 % | 23.9 % |
| EasyOCR seul + règles de confiance | frequence | 0.0 % | **0.00 %** (0) | 81.7 % | 9.3 % des incertains | 0.0 % | 18.3 % |
| EasyOCR seul + règles de confiance | duree | 0.0 % | **0.00 %** (0) | 79.6 % | 5.1 % des incertains | 0.0 % | 20.4 % |
| TrOCR + EasyOCR fusionnés | nom | 19.9 % | **0.00 %** (0) | 23.1 % | 0.0 % des incertains | 0.0 % | 57.0 % |
| TrOCR + EasyOCR fusionnés | dose | 64.2 % | **0.00 %** (0) | 32.1 % | 0.0 % des incertains | 0.2 % | 3.5 % |
| TrOCR + EasyOCR fusionnés | frequence | 64.5 % | **0.88 %** (10) | 23.3 % | 1.5 % des incertains | 9.4 % | 2.7 % |
| TrOCR + EasyOCR fusionnés | duree | 65.6 % | **0.09 %** (1) | 26.8 % | 1.6 % des incertains | 4.9 % | 2.6 % |

Nom : parmi les 568 lignes dont le médicament est au catalogue, part PRÉSÉLECTIONNÉE ET JUSTE (ok + incertain) :
- 1 moteur, lecture brute (avant) : 90.3 %
- EasyOCR seul + règles de confiance : 51.9 %
- TrOCR + EasyOCR fusionnés : 85.9 %

Faux positifs sur 264 lignes leurres (nom présélectionné) : 1 moteur, lecture brute (avant) = 0, EasyOCR seul + règles de confiance = 0, TrOCR + EasyOCR fusionnés = 0

## Bruit commun aux deux moteurs : 50%

« Erreur silencieuse » = valeur FAUSSE affichée avec le statut « ok » (rien n'alerte l'utilisateur).

| configuration | champ | ok : part | ok : fausses | incertain : part | incertain : fausses | conflit : part | vide / à choisir |
|---|---|---|---|---|---|---|---|
| 1 moteur, lecture brute (avant) | nom | 47.1 % | **0.09 %** (1) | 0.0 % | 0.0 % des incertains | 0.0 % | 52.9 % |
| 1 moteur, lecture brute (avant) | dose | 81.2 % | **0.00 %** (0) | 0.0 % | 0.0 % des incertains | 0.0 % | 18.8 % |
| 1 moteur, lecture brute (avant) | frequence | 85.1 % | **6.07 %** (69) | 0.0 % | 0.0 % des incertains | 0.0 % | 14.9 % |
| 1 moteur, lecture brute (avant) | duree | 85.5 % | **3.08 %** (35) | 0.0 % | 0.0 % des incertains | 0.0 % | 14.5 % |
| EasyOCR seul + règles de confiance | nom | 32.1 % | **0.00 %** (0) | 0.0 % | 0.0 % des incertains | 0.0 % | 67.9 % |
| EasyOCR seul + règles de confiance | dose | 0.0 % | **0.00 %** (0) | 81.2 % | 0.0 % des incertains | 0.0 % | 18.8 % |
| EasyOCR seul + règles de confiance | frequence | 0.0 % | **0.00 %** (0) | 85.1 % | 7.1 % des incertains | 0.0 % | 14.9 % |
| EasyOCR seul + règles de confiance | duree | 0.0 % | **0.00 %** (0) | 85.5 % | 3.6 % des incertains | 0.0 % | 14.5 % |
| TrOCR + EasyOCR fusionnés | nom | 27.8 % | **0.00 %** (0) | 13.1 % | 0.0 % des incertains | 0.0 % | 59.1 % |
| TrOCR + EasyOCR fusionnés | dose | 75.3 % | **0.00 %** (0) | 16.2 % | 0.0 % des incertains | 0.0 % | 8.5 % |
| TrOCR + EasyOCR fusionnés | frequence | 74.6 % | **2.11 %** (24) | 14.3 % | 6.1 % des incertains | 5.5 % | 5.6 % |
| TrOCR + EasyOCR fusionnés | duree | 77.3 % | **1.32 %** (15) | 14.1 % | 2.5 % des incertains | 2.6 % | 6.0 % |

Nom : parmi les 568 lignes dont le médicament est au catalogue, part PRÉSÉLECTIONNÉE ET JUSTE (ok + incertain) :
- 1 moteur, lecture brute (avant) : 94.0 %
- EasyOCR seul + règles de confiance : 64.3 %
- TrOCR + EasyOCR fusionnés : 81.9 %

Faux positifs sur 264 lignes leurres (nom présélectionné) : 1 moteur, lecture brute (avant) = 0, EasyOCR seul + règles de confiance = 0, TrOCR + EasyOCR fusionnés = 0


Lecture :
- Erreurs silencieuses de **fréquence** : 7,6 % -> 0,9 % (bruits indépendants) et 6,1 % -> 2,1 % (la moitié du bruit commun aux
  deux moteurs) ; de **durée** : 4,1 % -> 0,1 % et 3,1 % -> 1,3 % ; dose et nom : 0. Le gain dépend de l'indépendance des erreurs des
  deux moteurs : sur de l'écriture difficile pour les deux, il est plus faible. **Il reste des erreurs silencieuses : la confirmation
  par l'utilisateur reste obligatoire.**
- Prix à payer : davantage de champs à vérifier (23 à 32 % de champs incertains, 5 à 9 % en désaccord) et un nom présélectionné
  moins souvent (86 % au lieu de 90 % des lignes du catalogue à bruits indépendants, 82 % au lieu de 94 % à bruit à moitié commun ;
  EasyOCR seul : 52 % à 64 %). Le bon nom est alors dans les propositions, à un clic.
- À refaire sur de vraies lectures (crops du dataset passés dans EasyOCR / TrOCR sur votre machine) avant de figer les seuils.

## Limites connues

- Aucune mesure sur de vraies images avec EasyOCR / TrOCR (non installables ici). Le Docker n'a pas été construit.
- Heuristiques de zones non entraînées ; manuscrit non testé.
- `reader.recognize(..., horizontal_list=...)` d'EasyOCR : **jamais exécuté ici** (EasyOCR non installé) et non vérifié sur sa
  documentation ; en cas d'erreur le moteur est ignoré proprement (journalisé) et le TrOCR continue seul. Premier test à faire chez vous.
- Le « second avis » du NER (`MEDISCAN_FUSION=1`, `app/fusion.py`) n'est plus branché dans le pipeline : la fusion TrOCR/EasyOCR le
  remplace. Le module reste dans le dépôt, inutilisé.
