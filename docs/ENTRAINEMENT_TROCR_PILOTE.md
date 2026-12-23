# Entraînement pilote de TrOCR sur écriture réelle (guide pas à pas)

Statut : outils prêts et testés en local (`tools.preparer_entrainement`, `ml/trocr/augmentation.py`). Le script
`ml/trocr/train_trocr.py` modifié n'a **pas** été exécuté (ni torch ni GPU là où il a été écrit) : l'essai `--smoke`
(étape C3) est justement là pour le vérifier. Les règles d'acceptation du modèle sont dans `docs/COLLECTE_ECRITURE.md`
(section « Règles d'acceptation d'un modèle », fixées avant tout entraînement).

## Ce que ce pilote peut et ne peut pas prouver
- Il s'entraîne sur **une seule écriture** (la vôtre, séries A et B) et se valide sur la série C (même écriture, textes inédits).
  Un bon résultat sur C prouve que la chaîne fonctionne et que le modèle lit mieux **votre** écriture.
- Il ne prouve **pas** que le modèle lit mieux l'écriture d'un autre. Seule la série T, écrite par d'autres personnes, le peut.
  Sans T mesurée avant et après, l'outil de comparaison rend « NON VALIDÉ », jamais « ACCEPTÉ ».
- Le modèle en place (`backend\models\trocr_mediscan`) n'est jamais modifié par ces étapes. Son remplacement est une décision
  séparée, prise après le verdict de `tools.comparer_modeles`.

## Contenu du mélange (voir l'en-tête de `backend/tools/preparer_entrainement.py`)
| jeu | origine | lignes |
|---|---|---|
| `train` | séries A+B réelles, répétées 15 fois par époque avec de petites déformations | 108 uniques |
| `train` | rejeu : échantillon fixe de `dataset_v2` (train), protège les dosages et les imprimés | 2 000 |
| `val_reel` | série C réelle, jamais entraînée : choisit le meilleur point | 36 |
| `val_synth` | échantillon fixe de `dataset_v2` (val) : garde contre l'oubli | 200 |

Jamais dans le mélange : série T, `dataset_v2` test et test_unseen, les 12 ordonnances de validation, les photos d'ordonnances.

## A. Sur votre PC : préparer le mélange
```powershell
cd C:\Users\hp\mediscan\backend
python -m pytest tests\test_preparer_entrainement.py tests\test_augmentation_trocr.py -q
python -m tools.preparer_entrainement preparer --reel ..\data\ecriture_reelle --synth ..\data\dataset_v2 --sortie ..\data\melange_trocr_v1
python -m tools.preparer_entrainement verifier --sortie ..\data\melange_trocr_v1
```
Lisez la sortie : chaque contrôle doit afficher `OK`. Un `REFUSÉ` arrête tout sans rien écrire. `data\melange_trocr_v1\resume.json`
garde les empreintes des sources et ce qui a été retiré.

## B. Sur votre PC : préparer ce qu'on envoie à Colab
On envoie une **copie** de la sauvegarde du modèle, pas le modèle en place.
```powershell
cd C:\Users\hp
mkdir colab_envoi
Compress-Archive -Path mediscan\data\melange_trocr_v1 -DestinationPath colab_envoi\melange_trocr_v1.zip
Compress-Archive -Path sauvegardes_modeles\trocr_mediscan_20261222 -DestinationPath colab_envoi\trocr_mediscan_20261222.zip
copy mediscan\ml\trocr\train_trocr.py colab_envoi\
copy mediscan\ml\trocr\augmentation.py colab_envoi\
```
Déposez ensuite les 4 fichiers de `colab_envoi` dans Google Drive, dossier `MediScan_colab`.

## C. Dans Google Colab
1. Nouveau notebook, menu *Exécution → Modifier le type d'exécution → GPU T4*.
2. Monter Drive puis tout décompresser :
```python
from google.colab import drive
drive.mount('/content/drive')
!mkdir -p /content/w && cd /content/w && cp /content/drive/MyDrive/MediScan_colab/* . && unzip -q melange_trocr_v1.zip -d . && unzip -q trocr_mediscan_20261222.zip -d .
!ls /content/w
```
Notez les noms de dossiers obtenus (`melange_trocr_v1` et `trocr_mediscan_20261222`). Si le zip a créé un dossier de plus,
adaptez les chemins ci-dessous.
3. Installer et lancer l'**essai rapide** (50 pas ; il vérifie seulement que le script tourne, ses chiffres ne valent rien) :
```python
!pip install -q transformers jiwer accelerate
!cd /content/w && python train_trocr.py --data melange_trocr_v1 --init trocr_mediscan_20261222 --out /content/smoke --work /content/smoke_work --lr 2e-5 --augment --val-splits val_reel,val_synth --smoke
```
Attendu : `CER du modèle de départ` (deux valeurs, voir E), `Points évalués`, `Point retenu`, `CER du modèle retenu (rechargé)`, puis `Journal` et `Config`.
Il ne doit PAS y avoir de message `ATTENTION : le modèle rechargé ne reproduit pas la mesure`. Les points de contrôle (≈ 250 Mo chacun) sont tous conservés dans `--work` pendant l'entraînement : le meilleur est choisi d'après le journal (`ml/trocr/selection.py`), rechargé, puis re-mesuré. En cas d'erreur, copiez-la-moi telle quelle.
*Historique : le premier essai du 23/12 a montré que `load_best_model_at_end` de transformers (version récente de Colab) recharge mal l'encodeur (clés « manquantes/inattendues ») ; cette méthode l'a remplacé.*
4. **Seulement après un essai réussi**, l'entraînement réel (10 à 20 minutes sur T4) :
```python
!cd /content/w && python train_trocr.py --data melange_trocr_v1 --init trocr_mediscan_20261222 --out /content/trocr_candidat_20261223 --work /content/trocr_out --lr 2e-5 --epochs 5 --augment --val-splits val_reel,val_synth --eval-steps 100
```
5. Récupérer le résultat (le candidat va dans un dossier à part ; rien n'écrase le modèle de départ) :
```python
!cp -r /content/trocr_candidat_20261223 /content/drive/MyDrive/MediScan_colab/
```

## D. Sur votre PC : récupérer le candidat, sans toucher au modèle en place
Téléchargez `trocr_candidat_20261223` depuis Drive vers `C:\Users\hp\candidats\trocr_candidat_20261223` (dossier **hors** de `mediscan`).
Ouvrez `train_config.json` : `garde_respectee` doit valoir `true`, `smoke` doit valoir `false`.

## E. Lire le premier signal, sans conclure
- Essai du 23/12 (`--smoke`, 50 pas, sans valeur de mesure) : `cer_depart` Colab de la série C = 0,6039 contre 0,604 mesuré en local : **les deux environnements concordent**.
- `cer_depart` doit être proche de vos mesures locales du modèle de départ (CER lâche série C ≈ 0,59 ; Colab utilise fp16 et
  un autre calcul de CER : un écart de quelques centièmes est normal, un grand écart ne l'est pas, dans ce cas on enquête avant tout).
- `cer_final` : `val_reel` doit baisser nettement ; `val_synth` ne doit pas dépasser `cer_depart` de plus de 0,005.
Ce n'est pas le verdict : le verdict vient de l'étape F.
- **Limites de ces deux chiffres.** `val_reel` (série C) reprend les mêmes tournures de phrase que A et B : une partie de la baisse peut venir de l'apprentissage du gabarit des feuilles et non de l'écriture seule. `val_synth` est très facile (CER de départ 0,005 contre 0,037 sur le test de `dataset_v2`) : c'est une alarme précoce, pas une garantie. Les vraies portes sont celles de F (ordonnances réelles, `dataset_v2` test et test_unseen).

## F. Sur votre PC : toutes les mesures du candidat, puis le verdict
Même `--images` et même `--truth` que pour vos mesures de départ (reprenez ces deux commandes dans l'historique PowerShell),
**seul `--out` change**. `MEDISCAN_TROCR_DIR` fait lire le candidat sans toucher au modèle en place. N'utilisez **pas** `--zones-json`
(il réutiliserait les lectures de l'ancien modèle).
```powershell
cd C:\Users\hp\mediscan\backend
$env:MEDISCAN_TROCR_DIR = "C:\Users\hp\candidats\trocr_candidat_20261223"
python -m tools.eval_real  --images <comme avant> --truth <comme avant> --out ..\results\apres_20261223\eval_real
python -m tools.eval_noms  --images <comme avant> --truth <comme avant> --out ..\results\apres_20261223\eval_noms
python -m tools.eval_trocr_lignes --data ..\data\dataset_v2 --splits test,test_unseen --out ..\results\apres_20261223\dataset_v2
python -m tools.eval_trocr_lignes --data ..\data\ecriture_reelle --splits val,train --out ..\results\apres_20261223\ecriture
Remove-Item Env:MEDISCAN_TROCR_DIR
python -m tools.comparer_modeles --avant ..\results\avant_entrainement --apres ..\results\apres_20261223 --sortie ..\results\verdict_20261223.json
```
Le verdict est `REFUSÉ` si une seule porte de non-régression échoue (dosages, posologies, imprimés, dataset_v2 …),
`NON VALIDÉ` s'il n'y a pas de série T mesurée des deux côtés, `ACCEPTÉ` seulement avec T.

## G. Pour un entraînement définitif
Faire écrire `feuille_T.pdf` par d'autres personnes (codes rédacteur différents de RANIM), mesurer le modèle en place sur
`--splits test` (dossier `ecriture`, côté « avant »), puis recommencer l'entraînement avec plus de rédacteurs dans A et B.

## H. Si un candidat gagne sur l'écriture réelle mais échoue une barrière : interpolation de poids
Les deux essais du 23/12 (lr 2e-5 puis lr 1e-5 avec moins de lignes réelles) ont tous deux été `REFUSÉ` sur les nombres exacts de
`dataset_v2` (94,6 % -> 91,0 % et 88,8 %). Réduire la part des lignes réelles n'a pas aidé. Piste sans entraînement : mélanger les poids
du modèle en place et du candidat, `(1 - alpha) * en place + alpha * candidat`. Rien n'est écrasé ; chaque alpha crée un nouveau dossier.
```powershell
cd C:\Users\hp\mediscan\backend
python -m tools.interpoler_modeles --en-place C:\Users\hp\sauvegardes_modeles\trocr_mediscan_20261222 --candidat C:\Users\hp\candidats\trocr_candidat_20261223 --alphas 0.3,0.5,0.7 --sortie C:\Users\hp\candidats\interp_20261223
```
Puis, pour chaque dossier `interp_20261223_aXXX`, les mêmes mesures qu'en F (`MEDISCAN_TROCR_DIR` = ce dossier, `--out` = `..\results\apres_interp_aXXX\...`)
et `tools.comparer_modeles`. Choisir alpha en regardant `dataset_v2` rend ces deux jeux un peu moins indépendants : le dire dans le verdict.
Les barrières ne sont pas modifiées pour faire passer un candidat.

## I. Modèle interpolé alpha = 0,5 : installation expérimentale et réversible (23/12/2026)
**Statut : NON VALIDÉ** (verdict de `tools.comparer_modeles`, seuils inchangés). Aucune barrière de non-régression n'échoue, mais la série T,
écrite par d'autres personnes, n'est pas mesurée : rien ne prouve encore que le gain vaut pour d'autres écritures.

| mesure | ancien modèle | alpha = 0,5 |
|---|---|---|
| ordonnances réelles de développement (20 médicaments) : retrouvés / erreurs silencieuses | 20 / 0 | 20 / 0 |
| dosage / posologie / fréquence / durée exacts | 90 / 65 / 85 / 90 % | 90 / 65 / 90 / 95 % |
| `dataset_v2` test : CER / nombres / unités | 0,037 / 94,6 % / 97,2 % | 0,031 / 94,2 % / 97,2 % |
| `dataset_v2` test_unseen : CER / nombres / unités | 0,045 / 91,7 % / 99,5 % | 0,040 / 93,4 % / 99,7 % |
| série C (36 lignes, rédactrice de l'entraînement) : CER / nombres / unités | 0,604 / 11,1 % / 61,5 % | 0,185 / 58,3 % / 84,6 % |

Limites : alpha a été choisi en regardant `dataset_v2` et la série C ; les 10 ordonnances réelles ont servi à régler les règles d'extraction.
Autres modèles essayés : candidats 1 et 2 `REFUSÉ` (nombres exacts), alpha = 0,3 `REFUSÉ` (série C : 0,304 pour un maximum de 0,302),
alpha = 0,7 écarté (nombres exacts : 92,7 % sur test).

L'échange ne touche que `model.safetensors` (non suivi par Git). Empreintes MD5 : ancien `b5a57744aa10a1e57579dfc433e12c1e`,
alpha = 0,5 `dc51c8a957debb08e056d93291b1a3f6`. Arrêter le serveur backend avant chaque bascule, le relancer après.
```powershell
cd C:\Users\hp\mediscan\backend
# installer
python -m tools.basculer_modele installer --sauvegarde C:\Users\hp\sauvegardes_modeles\trocr_mediscan_20261222 --nouveau C:\Users\hp\candidats\interp_20261223_a050
# revenir à l'ancien modèle
python -m tools.basculer_modele restaurer --sauvegarde C:\Users\hp\sauvegardes_modeles\trocr_mediscan_20261222
```
