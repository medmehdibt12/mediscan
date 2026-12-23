# Collecte d'écriture manuscrite (phase 2 : entraînement TrOCR)

Objectif : constituer des lignes manuscrites réelles, avec leur texte exact, pour mesurer puis améliorer TrOCR sur de vraies écritures.
Outils : `backend/tools/collecte_ecriture.py` (CLI) et `backend/app/ai/vision/feuille.py` (bibliothèque).

## Séries et rôles

| Série | Lignes | Pages | Rôle | Qui écrit |
|-------|--------|-------|------|-----------|
| A | 60 | 5 | entraînement | pilote : une seule personne |
| B | 60 | 5 | entraînement | pilote : la même personne |
| C | 36 | 3 | validation (choix du modèle) | pilote : la même personne |
| T | 60 | 5 | test indépendant | **uniquement des personnes absentes de A, B, C** |

Les textes sont fictifs (aucune valeur médicale). Les noms de médicaments sont répartis par hachage entre entraînement, validation
et test : un même nom n'apparaît jamais dans deux jeux. Aucun texte n'est partagé entre séries.

## 1. Générer les feuilles (une seule fois)

```powershell
cd C:\Users\hp\mediscan\backend
python -m tools.collecte_ecriture feuilles --sortie ..\data\ecriture_reelle
```

Utiliser ces PDF et ce `textes.csv` tels quels. Ne pas les régénérer après avoir écrit : les textes doivent correspondre.

## 2. Écrire

- Imprimer en A4, échelle 100 % (pas « ajuster à la page »), en noir et blanc.
- Écrire chaque texte `« ... »` dans le cadre gris situé juste dessous, au stylo noir ou bleu, écriture naturelle.
- Ne pas recopier les guillemets ni le petit numéro gris. Ne pas dépasser du cadre.
- Une faute ou une rature : barrer la ligne entière et la réécrire sur un autre exemplaire de la feuille (la ligne barrée sera mal lue).
- Ne rien écrire sur les 4 carrés noirs ni sur les cases de code en haut de la page.

## 3. Photographier

- Feuille entière visible, à plat, les 4 carrés noirs bien visibles, appareil au-dessus de la feuille (éviter les photos très obliques).
- Lumière uniforme, sans ombre de la main ou du téléphone. Le sens de la photo n'a pas d'importance.
- Un fichier par page.

## 4. Découper et générer le manifest

```powershell
python -m tools.collecte_ecriture decouper --sortie ..\data\ecriture_reelle --redacteur RANIM --apercu C:\chemin\vers\photos\*.jpg
```

Sorties dans `--sortie` : `lignes\<serie>_<redacteur>_p<page>_l<NN>.png` et `manifest.csv`
(colonnes `image,text,split,serie,redacteur,page,ligne,photo`). Relancer sur une page déjà traitée remplace ses lignes.
Les lignes vides ou qui débordent du cadre sont signalées et exclues. Une photo inutilisable est signalée sans arrêter les autres.
`--apercu` écrit une image de contrôle par photo (cadres colorés) pour vérifier à l'œil.

## 5. Vérifier l'absence de fuite

```powershell
python -m tools.collecte_ecriture verifier --sortie ..\data\ecriture_reelle
```

Règles contrôlées : images présentes, `split` cohérent avec la série, un même rédacteur jamais à la fois en test et en entraînement/validation,
aucun texte ni nom dans deux jeux. Un avertissement signale l'absence de lignes de test (série T).

## Règles à respecter pour la suite

- Les 12 images de `data\prescriptions\validation` et les 6 photos d'écriture réelle (ordo_17 à ordo_22) ne servent **jamais** à l'entraînement.
- Sauvegarder `backend\models\trocr_mediscan` avant tout entraînement ; le nouveau modèle est écrit dans un autre dossier.
- Aucun entraînement ne démarre sans l'accord explicite de l'utilisateur, après mesure de référence et fixation des seuils de non-régression.

## Règles d'acceptation d'un modèle (fixées le 23/12/2026, avant tout entraînement)

Mesures de référence du modèle en place, faites avant l'entraînement (dossier `results\avant_entrainement`) :
`eval_real` sur les 10 premières ordonnances (20/20, 0 erreur silencieuse), `eval_noms` (12/12 noms imprimés exacts),
`dataset_v2` (CER test 0,037, test_unseen 0,045) et la série C (CER 0,604, nombres exacts 11 %).

Un modèle candidat est comparé avec `python -m tools.comparer_modeles --avant ... --apres ...`. Il ne remplace jamais le modèle en place
automatiquement : sa sortie est un verdict, la décision reste humaine.

Barrières de non-régression (une seule qui échoue = refusé) :
- `eval_real` : médicaments retrouvés >= avant, en trop <= avant, **0 erreur silencieuse**, chaque champ (dosage, posologie, fréquence, durée) >= avant ;
- noms imprimés lus exactement >= avant ; noms manuscrits : CER de TrOCR <= avant + 0,03 ;
- `dataset_v2` test et test_unseen : CER <= avant + 0,005, nombres exacts et unités exactes >= avant - 1 point.

Amélioration attendue :
- série C (même écriture, textes jamais vus) : CER <= 0,5 x avant ;
- série T (**autres personnes**) : CER <= 0,7 x avant et nombres exacts en hausse. Sans série T mesurée des deux côtés, le verdict est
  « non validé » : le modèle est alors au mieux prouvé meilleur sur l'écriture de la collecte, pas sur d'autres écritures.
