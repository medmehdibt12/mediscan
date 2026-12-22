# Audit ML, OCR, LLM et données d'entraînement (décembre 2026)

Ce document sépare ce qui est **vérifié** (avec la preuve) de ce qui reste une **hypothèse**. Il s'appuie sur le dépôt
fusionné (`main`, commit `24df905`), le notebook Colab `Untitled1.ipynb`, le `manifest.csv` du dataset v2, le
`DATASET_CARD.md` et le dossier `results/` fournis par l'utilisateur. Rien n'a été réentraîné, aucun poids modifié.

## 1. Les « 56 médicaments »

| Chiffre | Ce que c'est | Preuve |
|---|---|---|
| 54 | Catalogue curé chargé par `seed.py` | `data/drugs/drugs_v1.csv` : 54 lignes, 54 marques, 46 substances |
| 598 (« 600 ») | Lexique de lecture du TrOCR v3 | `data/lexique/ocr_v2.csv` : 598 noms, tous `dataset_v2` |
| 4 642 | Produits ANMPS importés (Tunisie) | `python -m app.connectors.sync status` |
| 9 | Étiquettes du NER (O + 4 types en B/I) | `backend/models/ner_mediscan/config.json` |

Aucun fichier du dépôt ne contient « 56 ». **Hypothèse non vérifiée** : les 2 médicaments en plus viennent de la base
locale `mediscan.db`. Vérification : `select count(*) from drugs` (voir la fin du document).

## 2. Les 598 noms du lexique n'ont pas de dosage fiable

`app/build_extra_drugs.py` attribue à chaque nom un dosage tiré au hasard (`rng.choice(STRENGTHS)`) : le lexique contient
par exemple « Acenocoumarol 500mg » ou « Estradiol 200mg », qui n'existent pas. C'est acceptable pour apprendre à **lire**
des caractères, mais ces dosages ne doivent jamais servir de référence médicale. Conséquence : le dataset v2 entraîne le
modèle à lire de faux dosages sans jamais lui apprendre lesquels sont plausibles.

**Correction apportée** : le contrôle de dose (`app/dosage_check.py`) n'utilise que le catalogue curé et le répertoire
ANMPS, jamais ce lexique (test `test_lexique_ocr_non_utilise_comme_reference`).

## 3. Dataset v2

Vérifié sur `manifest.csv` (11 200 lignes) :

- Découpage : train 9 000, val 800, test 800, test_unseen 600. Les polices du test et de la val n'apparaissent pas dans le
  train (0 %).
- **Pas de fuite sur les médicaments** : 0 ligne de médicament de val/test/test_unseen n'a un texte identique à une ligne du
  train. Les textes identiques (val 165, test 155, test_unseen 109) sont tous des lignes **sans médicament** (« Rp/ »,
  noms de médecins, dates), qui forment 19 % du jeu et ne reposent que sur 12 phrases (`DISTRACTORS`).
- Diversité : 565 médicaments distincts en train. Médiane de 7 lignes par médicament (de 1 à 109) ; 44 médicaments sur 564 ont
  3 lignes ou moins. test_unseen contient 89 médicaments jamais vus.
- Limites (reconnues par `DATASET_CARD.md`) : écritures manuscrites simulées par polices, vocabulaire limité à
  `drugs_v1.csv` + lexique, dégradations simulées, une seule ligne par image (pas de page complète, pas de colonnes,
  pas de tampons). Seuls 7 modèles de phrase existent, dont 2 réservés aux tests.
- Génération reproductible : graine fixe (`random.Random(7)`).

## 4. Résultats OCR (Colab, 300 lignes par jeu)

| Moteur | test : CER / nom retrouvé | test_unseen : CER / nom retrouvé |
|---|---|---|
| TrOCR v3 (600 noms) | 0,032 / 91,7 % | 0,043 / 81,0 % |
| TrOCR v2 (54 noms) | 0,051 / 65,8 % | 0,070 / 37,5 % |
| EasyOCR | 0,056 / 99,6 % | 0,058 / 100 % |
| TrOCR de base | 0,625 / 30,8 % | — |

Lecture des dosages (lignes contenant un dosage) : TrOCR v3 97,9 % (test) et 98,5 % (test_unseen) exacts ; EasyOCR
73,8 % / 75,8 % ; TrOCR v2 92,1 % / 80,8 %. Sur ce banc, EasyOCR retrouve mieux les **noms**, TrOCR v3 les **dosages** : la
fusion des deux moteurs du pipeline est justifiée.

**À ne pas conclure** : ces chiffres viennent de texte synthétique. Sur 40 images plus proches du réel, le dosage est lu
juste dans 83 % des cas (76,9 % pour l'imprimé), avec 0 erreur silencieuse sur l'échantillon, mais 40 images ne suffisent
pas pour une conclusion.

### Le prétraitement qui « dégrade le manuscrit »

Dans `ocr_summary.csv`, le mode « prétraité » fait passer le CER du manuscrit de 0,094 à 0,128. Ce mode est
`ocr_eval.preprocess` (débruitage + **binarisation adaptative**). Il n'est **pas** utilisé par l'application : la chaîne de
scan appelle `ai/vision/enhance.py`, qui reste en couleur, ne binarise pas et n'applique que les corrections nécessaires.
Aucun changement n'est donc fait. Mesure à faire sur images réelles : `python -m tools.eval_preprocess`.

## 5. La confiance du modèle ne détecte pas les mauvaises doses

Pour le TrOCR v3, la confiance minimale par ligne (`p_min`) des lignes correctes a pour médiane 0,42. Les lignes à dosage
faux ou absent se situent entre 0,34 et 0,68, donc mêlées aux correctes. Signaler `p_min < 0,5` marque 66,6 % des lignes et
attrape 5 erreurs sur 7 ; `p_min < 0,7` marque 89,2 % des lignes pour attraper les 7. **La confiance seule ne peut pas
valider un dosage.**

**Correction apportée** : contrôle de dose indépendant du modèle, `app/dosage_check.py`, branché dans la fusion
(`services/ocr_fusion.py`). Il compare le dosage lu aux dosages connus (catalogue curé + ANMPS), convertit les unités
(1 g = 1000 mg ; µg ≠ mg, y compris le mu grec) et propose la lecture probable. Il ne corrige jamais seul.

Mesuré sur les 391 lignes TrOCR v3 du test dont la vérité contient un dosage :

| Résultat du contrôle | Dosage lu juste | Dosage lu faux |
|---|---|---|
| Cohérent | 172 | 0 |
| Incohérent (à vérifier) | 17 | 3 |
| Non vérifiable (aucune référence) | 196 | 3 |

- Détectés : « PREDNISOLONE 28MG » (au lieu de 20, lecture probable proposée), « Glucophage 3 50mg » (850 mg proposé) et
  « Lévothyroxine 100 MG » lu à la place de 100 µg (erreur de facteur 1000).
- Manqués : « SPASTON 60MG » (le nom n'a pas été reconnu, donc aucune référence), « Doliprane 100eng » et « Dompérido 1mg mg »
  (unité illisible).
- Les 17 « incohérents » sur des lectures justes sont des dosages inventés par le générateur (Estradiol 200 mg, Lenalidomide
  1000 mg…) : sur de vraies ordonnances, ils signaleraient aussi un dosage absent du répertoire, ce qui reste à vérifier.
- **Couverture : 49 % des lignes seulement** (192 sur 391) ont une référence. Le contrôle est un filet de sécurité, pas une
  validation. Il progresse avec l'import BDPM (France) et d'autres sources.

## 6. NER CamemBERT

Les poids existent en local (`backend/models/ner_mediscan/model.safetensors`, 419,8 Mo) mais aucun notebook d'entraînement n'a été
retrouvé (ni dans Drive, ni dans le dépôt). Première mesure, par entité exacte (`python -m tools.eval_ner`, texte exact du
dataset v2, pas du texte lu par l'OCR) :

| Jeu | Précision | Rappel | F1 | Phrases parfaites |
|---|---|---|---|---|
| test (800) | 0,815 | 0,995 | 0,896 | 421 |
| test_unseen (600) | 0,823 | 0,996 | 0,901 | 313 |

Par type (test) : DOSE F1 0,950 ; DUREE 0,956 ; DRUG 0,862 ; FREQ 0,828. Le rappel est de 98 à 100 % partout ; **la précision est le
problème** (FREQ 0,707, DRUG 0,769) : le modèle ajoute des entités.

Diagnostic vérifié : sur les 155 lignes de test sans médicament, 0 entité en trop ; les 585 entités en trop sont sur les lignes
avec médicament. Sur 8 exemples relus : numéros de liste (`2.`, `3.`) étiquetés DRUG ou DOSE (vraie erreur), et consignes de fin de ligne
(« les repas », « à jeun », « au coucher », « dans un verre d'eau ») étiquetées FREQ, DOSE ou DUREE alors que le dataset les marque « rien »
(« au coucher » est défendable, « un verre » en DUREE est faux). **Hypothèse non vérifiée** : ces cas ne figuraient pas dans les
données d'entraînement d'origine.

Conséquence : dans le pipeline le NER n'est qu'un second avis (`fusion.verify`) ; ses faux positifs rendent des champs « à confirmer »
sans danger direct, mais ils ajoutent du bruit.

### Réentraînement d'essai (22/12/2026, `ml/ner/train_ner.py`, Colab, 846 pas en 2 min 14 s)

| Type (test) | Ancien F1 | Réentraîné F1 |
|---|---|---|
| FREQ | 0,828 | 1,000 |
| DUREE | 0,956 | 1,000 |
| DRUG | 0,862 | 0,972 |
| DOSE | 0,950 | 0,785 (précision 0,646, 353 faux positifs) |
| Global | 0,896 | 0,930 |

Phrases parfaites : 421 → 410 sur 800. Mêmes résultats sur test_unseen. **L'ancien modèle n'est pas remplacé.**

Cause vérifiée (code de `make_dataset_v2.py`) : les numéros de liste (« 3. ») et « : prendre » n'existent que dans les modèles de
phrase 4 et 5, réservés au test. Le nouveau modèle ne les a jamais vus et les étiquette DOSE (exemples : `prendre`, `2.`). Le F1 de 1,0 sur
`val` (mêmes modèles de phrase que `train`) cachait ce défaut. Erreur de ma part : j'avais écrit que le dataset v2 contenait ces cas dans
`train` ; c'est faux, seules les consignes de fin de ligne y sont.

Ce que cela montre : avec 7 modèles de phrase seulement, le NER apprend la structure de la phrase plus que le sens, et le test
mesure surtout la généralisation à une structure inconnue. Sur de vraies ordonnances, la structure varie bien plus.

Suite mise en place (`backend/tools/make_ner_v3.py`, vérifiée par tests, non encore entraînée) : un jeu de phrases **uniquement texte** (pas d'images, donc rapide) avec au moins 12 modèles de phrase
(numérotation, « prendre », dose avant le médicament, abréviations, deux médicaments par ligne…), dont quelques-uns gardés pour le test,
puis un réentraînement de 2 minutes et la même mesure. Le générateur a 14 modèles d'entraînement et 4 modèles de test, et vérifie que chaque mot de structure des phrases de test (« prendre », « QSP », numérotation…) apparaît dans l'entraînement. Cela ne remplace pas la mesure sur ordonnances réelles.

## 7. Entraînement du TrOCR

Relevé du notebook (vérifié) : modèle de base `microsoft/trocr-small-handwritten`, 3 époques, lot 16, lr 4e-5, fp16,
évaluation tous les 300 pas, meilleur modèle selon le CER des **300 premières** lignes de val, longueur maximale 64.

Manques constatés :
1. Le journal d'entraînement (`trainer.state.log_history`) n'était pas enregistré : les courbes de perte et de CER
   sont perdues si la session Colab est fermée. Le dépôt n'avait aucun script d'entraînement.
2. Les 300 premières lignes de val ne sont pas un tirage aléatoire.
3. Pas de graine fixe, pas de trace de la version du jeu de données utilisée.

**Corrections apportées** : `ml/trocr/train_trocr.py` reprend les réglages du notebook et ajoute graine, tirage fixe de la
val, `log_history.json`, `train_config.json` (empreintes du manifest et des poids). `tools/plot_training.py` trace les
courbes. Ce script n'a **pas été exécuté** ici (ni GPU ni torch) : lancez d'abord `--smoke`.

## 8. LLM

`app/ai/chatbot/llm_service.py` accepte un LLM compatible Anthropic ou OpenAI, mais sans clé il retombe sur des réponses
extractives. Le moteur `services/rag_service.py` (documenté dans `docs/CONNECTEURS_ML_RAG.md`) répond uniquement à partir de
sources importées et affiche « information non disponible » sinon ; son crochet LLM est volontairement désactivé. Aucun
risque d'hallucination médicale par ce chemin tant qu'il le reste.

## 9. Plan par priorité

| # | Problème | Cause | Fichier | Solution | Priorité | Validation |
|---|---|---|---|---|---|---|
| 1 | Aucune mesure sur ordonnances réelles | Jeux synthétiques seulement | `tools/eval_real.py` (ajouté) | Photographier 30 à 50 ordonnances, saisir `verite_terrain.csv` | Critique | Rapport `eval_reelles_resume.json` |
| 2 | Dosage faux non repéré par la confiance | `p_min` peu discriminant | `app/dosage_check.py` (ajouté) | Contrôle contre catalogue + ANMPS | Critique | `tests/test_dosage_check.py` |
| 3 | 51 % des lignes sans dosage de référence | Sources limitées | `connectors/` | Importer BDPM et enrichir | Haute | `sync status` |
| 4 | NER trop bavard (précision 0,71 à 0,79, rappel ≈ 1) | Numéros de liste et consignes de fin de ligne mal étiquetés | `ml/ner/train_ner.py` (ajouté) | Réentraîner sur `train` dans un nouveau dossier, comparer | Haute | `tools/eval_ner.py` sur test et test_unseen |
| 5 | Courbes d'entraînement perdues | Journal non enregistré | `ml/trocr/train_trocr.py` (ajouté) | Relancer l'entraînement avec le script | Moyenne | `log_history.json` |
| 6 | Lexique à dosages aléatoires | `build_extra_drugs.py` | `app/build_extra_drugs.py` | Remplacer par de vrais dosages ANMPS avant le dataset v3 | Moyenne | Plus aucun nom du lexique absent du répertoire |
| 7 | Déséquilibre (44 médicaments à ≤ 3 lignes) | Tirage uniforme des modèles | `app/make_dataset_v2.py` | Plancher de lignes par médicament au v3 | Moyenne | Distribution du manifest |
| 8 | Manuscrit synthétique | Polices | dataset | Ajouter des écritures réelles consenties | Moyenne | Test sur images réelles |

Aucun entraînement n'est lancé avant validation de la stratégie (voir `docs/MESURER_SUR_ORDONNANCES_REELLES.md`).

## 10. Vérifier le « 56 »

Dans `backend/` : `python -c "import sqlite3;c=sqlite3.connect('mediscan.db');print(c.execute('select count(*) from drugs').fetchone());print(c.execute('select id,brand_name from drugs order by id desc limit 4').fetchall())"`.
