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
| surlignage (jaune, vert, rose vifs) sur > 0,4 % de l'image | présent | fond remplacé par du papier clair (aplatissement de la luminosité dans la zone, encre conservée) |
| éclairage de fond inégal (écart relatif p95-p5 / médiane) | > 15 % | division par l'éclairage estimé (canal L) |
| bruit (Immerkaer, médiane) | > 5 | débruitage non local, force proportionnelle au bruit |
| contraste encre / papier (Otsu) | < 100 | étirement + CLAHE sur L |
| hauteur de caractère (mesurée après débruitage) | < 14 px | agrandissement bicubique, ×3 maximum, 3200 px maximum |

Le surlignage a été ajouté après un scan réel : sur ton ordonnance, le TrOCR « lisait » la ligne surlignée en jaune comme du texte absurde alors qu'EasyOCR la lisait presque juste. **Hypothèse non vérifiée** (pas de TrOCR ici) : le fond jaune perturbe le TrOCR ; à confirmer en rescannant. Vérifié seulement que le texte reste intact après traitement (`tests/test_enhance_zones.py`).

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

**Lecture illisible écartée** : si une lecture n'identifie aucun nom et a une confiance basse alors que l'autre moteur lit un nom exact, ses valeurs (dose...) ne sont pas rattachées au médicament (note « lecture écartée »). Sans cette règle, la dose parasite « 1 comprimé » d'un TrOCR perdu s'affichait sur le bon médicament lu par EasyOCR. Un TrOCR confiant mais en désaccord n'est jamais écarté : c'est un désaccord affiché.

Seuils « lecture peu fiable » séparés : TrOCR `OCR_CONF_MIN` (0,6), EasyOCR `EASYOCR_CONF_MIN` (0,3, **non calibré** : l'échelle de confiance d'EasyOCR n'est pas celle du TrOCR). Une confiance de ligne TrOCR < `OCR_CONF_MIN` (0,6) ou une lecture suspecte rétrograde `ok` en `uncertain`. Ce sont des **scores à
seuils**, pas des probabilités calibrées. Avec un seul moteur disponible, les champs numériques sont `uncertain` (rien ne les recoupe).

## 4. Matching sécurisé

Un nom n'est **présélectionné** que s'il est lu **tel quel** (occurrence exacte du nom du catalogue, dosage compatible). Sinon :

- ressemblance approximative seule -> `to_choose` : 0 à 5 propositions classées (ressemblance ≥ 70 %), **aucune choisie** ;
- deux noms exacts différents selon les moteurs -> `conflict` ;
- nom du vocabulaire OCR absent du catalogue -> `hors_base`, non confirmable (aucun contrôle d'interactions possible) ;
- un exact d'un côté, un approximatif de l'autre -> l'exact est proposé en `uncertain` (jamais l'approximatif).

Le choix de l'utilisateur est un `PATCH /scans/{id}/items/{item}` explicite ; sans nom du catalogue, `confirm` renvoie 422.

### Nom absent de la base : recherche officielle, jamais d'ajout automatique

Sur un nom « À choisir », « Hors base » ou manquant, l'écran propose **« Chercher dans la base officielle »** (`GET /catalog/search`,
lecture seule, sans compte, rien n'est écrit) : substance active, dosage, forme, avertissements (autorisation abrogée, non
commercialisé) et lien vers la fiche officielle de la BDPM. Si le médicament est déjà au catalogue sous un autre nom, un bouton le
sélectionne. Pour qu'un résultat **entre au catalogue** : `POST /catalog/lookup` (compte) puis validation par un relecteur
(`docs/CATALOGUE.md`). Pourquoi pas d'ajout automatique : un nom mal lu par l'OCR ajouterait une fausse substance active au
catalogue de référence, qui sert ensuite aux contrôles d'interactions. La BDPM ne contient que des médicaments autorisés : un
complément alimentaire n'y figure pas.

### Plusieurs noms sur une ligne

« AMOXICILLINE 500 mg, CLAMOXYL 500 mg, 2 gélules matin et soir » = **une seule prise** (générique + marque de la même substance) : une
seule carte, avec une note « même substance citée sous plusieurs noms ». Deux **marques** de la même substance (Doliprane +
Efferalgan) restent **deux** cartes : c'est une double prise de paracétamol à signaler, pas à masquer. Corrigé après un scan réel :
la fusion ne s'appliquait pas quand la consigne était illisible.

## 5. Confiance indépendante par champ

`fields.nom|dose|frequence|duree` portent chacun `value, status, confidence, readings{trocr,easyocr}, conflicts, engine_conf,
original_ocr, source`. Le rapport `/scans/{id}/report` liste `champs_incertains` (dont `to_choose`) et `informations_manquantes`.

## 6. Interface de validation (`static/index.html`)

Une carte par médicament et quatre cases (médicament, dose, fréquence, durée), chacune avec son badge (Reconnu / Incertain /
Désaccord / Manquant / À choisir / Hors base / Validé par vous) et sa confiance. L'application React dit la même chose avec des mots
simples : Bien lu / À vérifier / Deux lectures différentes / Non trouvé / À choisir / Pas dans notre liste / Validé par vous. En cas de désaccord, les deux lectures sont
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

## Lignes à colonnes (consigne + marge) et correction de la détection de feuille

**Cause réelle de la durée « Manquant »** (scan de l'ordonnance de démonstration, 660 px de large) : `document_detector.detect`
divisait les coins par un facteur `800 / max(h, w)` supérieur à 1 pour les images de moins de 800 px, alors que l'image n'était
pas agrandie. La feuille redressée était rognée à ~70 % de sa largeur : la colonne de droite (« QSP 8 jours », « AR 3 fois, NS »,
« NR ») disparaissait **avant** toute lecture, ce qui explique qu'aucun des deux moteurs ne l'ait vue. Corrigé (`s = min(1, …)`),
test de non-régression `test_petite_image_feuille_non_rognee`. Les images de 800 px ou plus n'étaient pas concernées.

**Découpe en colonnes** (`zones.split_columns`) : une ligne contenant un vide horizontal de plus de 2,5 hauteurs de caractère est
lue colonne par colonne (un modèle entraîné sur des lignes continues lit mal une ligne avec un grand vide). Seule la marge qui
ressemble à une durée (`QSP`, `pendant`, « 8 jours », « 1 mois »…) est rattachée à la ligne ; « AR 3 fois, NS », « NR » sont
écartés (tracés dans `zone["marge"]`) : « AR 3 fois » = à renouveler 3 fois, pas « 3 fois par jour ».
Seuil heuristique, **non calibré sur des ordonnances réelles** ; il est vérifié sur l'image de démonstration (3 lignes à marge
découpées, 3 lignes d'en-tête non découpées) et sur des tests synthétiques (espaces entre mots : jamais coupés).

**Diagnostic** : `python -m tools.debug_zones ordonnance.jpg` écrit `ordonnance.debug.png` (zones, colonnes) et affiche, par zone,
la lecture de chaque moteur et la fusion.

## Ordonnances « DCI ; voie ; forme (MARQUE) » et lignes d'en-tête (2e scan réel)

Constats sur un scan de pharmacie (3 lignes de texte typographié, 1 ligne patient/date) et corrections :

| Constat | Correction |
|---|---|
| La ligne « Patiente … Le jeudi 10 décembre 2020 » devenait une carte « médicament » (durée « 10 jours » lue par TrOCR) | `ocr_fusion.mark_headers` : une ligne qui contient patient(e), madame, docteur, une date, « 59 ans », « 64 kg »… et aucun nom de médicament est marquée `entete` et n'entre pas dans les cartes |
| Dose « cp » (forme galénique) au lieu de « 1 comprimé » | `parse_dose` préfère l'occurrence avec quantité chiffrée |
| TrOCR illisible sur une ligne de ~110 caractères (« aside ascorbique : 30 mg : 1 fer… », durée « 50 jours » en désaccord avec EasyOCR « 3 mois ») | `zones.split_wide` : une ligne de plus de 70 caractères (`TROCR_MAX_CHARS`, longueur connue par EasyOCR ; ~50 par morceau, `TROCR_CHUNK_CHARS`) ou de rapport largeur/hauteur > 32 (`TROCR_MAX_RATIO`) est lue par morceaux, coupés dans les espaces entre mots, pour TrOCR seulement ; confiance = minimum des morceaux. Le nombre de caractères remplace le seul rapport l/h : le cadre de détection a une marge, et sur un vrai scan le rapport restait sous le seuil alors que la ligne (110 caractères) était illisible pour TrOCR |
| « Cholecalciferol 250mg » affiché alors que l'ordonnance dit 100 000 UI | le nom du lexique est affiché sans son dosage (« Cholecalciferol »), avec « dosage à vérifier sur l'ordonnance » |
| Aucune piste pour un produit hors catalogue | `extraction.name_hints` : marque en majuscules entre parenthèses (TIMOFEROL, UVEDOSE) puis substances avant le premier « ; » ; l'écran lance seul **une recherche en lecture seule** dans la base officielle (BDPM locale) avec la première piste, et propose un bouton par autre piste |

Limites à connaître :
- Les seuils TrOCR (70 caractères / 50 par morceau, ou rapport 32 / 22) sont des **hypothèses** : ils n'ont pas été calibrés sur de vraies lignes, car TrOCR n'est pas exécutable ici. Réglez-les avec `tools/debug_zones.py` ; ils se changent dans `.env`.
- Un médicament absent du catalogue (Timoférol, Uvédose…) ou un complément alimentaire (Lactibiane) se retient désormais comme **produit personnel non vérifié** (voir `PRODUITS_PERSONNELS.md`) ; il n'entre dans le catalogue commun que par `/catalog/lookup` + relecteur.
- Les compléments alimentaires et produits de parapharmacie (Lactibiane) ne sont pas dans la BDPM : la recherche automatique répond « aucun résultat » ; on les retient comme produits personnels.
- Le motif d'en-tête est une liste de mots français : une ligne d'en-tête sans aucun de ces mots reste une carte (à supprimer avec ✕).

## Page à l'envers (180°)

`ocr_engines.page_a_l_envers` est appelée après la première lecture, et seulement si elle est mauvaise (confiance moyenne sous 0,6) :
une page bien lue ne coûte rien. Les 8 lignes les plus larges sont relues par EasyOCR telles quelles puis retournées. La page n'est
retournée que si les trois conditions sont réunies : au moins 20 lettres reconnues (pondérées par la confiance) une fois retournée,
2,5 fois plus que dans l'autre sens, et la majorité des lignes d'accord. Puis toute la page est relue.

Mesure du 23/12/2026 sur 10 photos différentes, chacune à l'endroit puis retournée (EasyOCR réel) :

| Photos | Telles quelles | Retournées à 180° |
|---|---|---|
| 4 lisibles (dont 1 image de test fabriquée) | gardées | 4 sur 4 remises à l'endroit |
| 4 couchées | redressées par l'étape des 90° | redressées de même, sans besoin de cette vérification |
| 2 illisibles dans les deux sens pour EasyOCR | gardées | non reconnues : laissées telles quelles |

Aucune photo à l'endroit n'a été retournée à tort. Sur les photos lisibles, rapport « retournée / telle quelle » : 0,03 à 0,40 à l'endroit, 3,4 à 19 à l'envers. L'échantillon est petit : le seuil de 2,5 est
volontairement prudent, une page droite ne doit jamais être retournée. Une page à l'envers prend environ deux fois plus de temps.
Les seuils d'acceptation des valeurs lues ne changent pas.
