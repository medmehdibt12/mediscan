# Résultats de l'amélioration OCR et extraction — décembre 2026

Cette note décrit ce qui a été mesuré, ce qui a été corrigé, ce qui reste imparfait et ce que ces chiffres ne prouvent pas.
Elle s'appuie sur l'outil `tools.eval_real` (médicaments retrouvés, exactitude des champs, erreurs silencieuses) et sur l'outil
`tools.eval_noms` (lecture des noms par moteur). La méthode générale est dans `MESURER_SUR_ORDONNANCES_REELLES.md`.

## 1. Jeu de test et protocole

- 10 ordonnances **générées par IA**, dans `data/prescriptions/reelles/` : 4 manuscrites (`ordo_01`, `05`, `06`, `08`) et 6 imprimées.
- Vérité terrain saisie à la main dans `data/prescriptions/verite_terrain.csv` : 20 médicaments, avec dosage, posologie, fréquence et durée.
- Commande : `python -m tools.eval_real --images ..\data\prescriptions\reelles --truth ..\data\prescriptions\verite_terrain.csv`, lancée depuis `backend`.
- Une **erreur silencieuse** est une valeur fausse présentée comme sûre (statut « ok », sans demande de confirmation). C'est la mesure de sécurité principale.

## 2. Résultats

| Étape | Médicaments retrouvés | En trop | Fréquence exacte |
|---|---|---|---|
| Départ | 4 / 20 | 9 | 0,50 (sur 4 seulement) |
| Le cadre de la page n'écarte plus les lignes | 9 / 20 | 15 | 0,22 |
| Marques ANMPS / BDPM utilisées pour la reconnaissance | 16 / 20 | 8 | 0,31 |
| Rythme en heures, prise « si douleur » avec plafond | 16 / 20 | 7 | 0,875 |
| Découpage des zones à deux lignes | 17 / 20 | 7 | 0,82 |
| Dose en cuillères | 17 / 20 | 6 | 0,82 |
| Association des deux moteurs (doublons, lignes orphelines) | 17 / 20 | 3 | 0,88 |
| Nom lu coupé avant la consigne | 18 / 20 | 2 | 0,83 |
| Découpage des lignes manuscrites par seuil d'Otsu | 20 / 20 | 1 | 0,80 |
| Consigne mal lue rattachée au médicament | 20 / 20 | 0 | 0,80 |
| « tastes / routes les 8 h » lu comme « toutes les 8 h » | **20 / 20** | **0** | **0,85** |

Dernière mesure : dosage 0,90, posologie 0,65, fréquence 0,85, durée 0,90, **0 erreur silencieuse**.
Les 14 erreurs de champs restantes sont toutes signalées « à confirmer ».

Lecture des noms (`tools.eval_noms`, mesurée avant le dernier découpage) : sur les 12 noms imprimés, les deux moteurs ont une erreur nulle ;
sur les 8 noms manuscrits, l'erreur moyenne par caractère est de 0,181 pour TrOCR et 0,142 pour EasyOCR, avec 5 et 4 noms lus exactement.
TrOCR n'est donc pas meilleur qu'EasyOCR sur le manuscrit avec ce jeu. Cette mesure n'a pas été refaite après le découpage par seuil d'Otsu.

## 3. Causes trouvées et corrigées

1. Un cadre sombre couvrant la page faisait classer toutes les lignes qu'il entoure comme « non texte ».
2. Les marques importées d'ANMPS et de BDPM n'alimentaient pas la reconnaissance des noms (Augmentin, Zyrtec, Toplexil, Mucolyse). Elles sont maintenant reconnues, au niveau « hors base » : pas de vérification d'interactions, et le produit choisi est enregistré comme produit personnel non vérifié.
3. « (max 3 /jour) » était lu comme un rythme régulier « 3 fois/jour », ce qui est faux : c'est un plafond de prise à la demande.
4. Deux lignes manuscrites étaient lues comme une seule zone. Le seuil qui repère l'encre prenait les 25 % de pixels les plus sombres ; le grain du papier comblait le creux entre les lignes. Le seuil d'Otsu retient le trait seul.
5. « 1 c. à soupe » n'était pas reconnu : TrOCR lisait « 1 comprimé », accepté comme simple lecture incertaine. Les deux lectures divergent maintenant et sont signalées.
6. Quand les deux moteurs découpent une ordonnance différemment, l'association pouvait produire un médicament en double ou une ligne de consigne isolée. Une consigne mal lue par un moteur est maintenant rattachée au médicament que l'autre moteur lit d'un bloc.
7. Le nom lu incluait la condition (« Toplexil si toux »), ce qui faussait la recherche de noms proches. Le nom s'arrête maintenant avant la consigne.
8. Les lignes lues mais rattachées à aucun médicament ne disparaissent plus en silence : un bandeau d'alerte les montre dans le Scanner.

## 4. Ce qui reste imparfait

- **EasyOCR lit « 1 » comme « 4 » en écriture manuscrite** (« 4 cP toutes les 8 h »). TrOCR a raison dans ces cas, mais le système ne tranche pas : 1 comprimé contre 4 est un risque réel. C'est un conflit signalé, ce qui est le bon comportement.
- Une condition et un rythme ne tiennent pas dans un même champ : « Toplexil si toux » avec « 3 fois/jour » donne un conflit signalé.
- « 500 mg » lu comme « 50j » (50 jours) par TrOCR donne un conflit de durée signalé.
- Un rythme impossible comme « toutes les 42 h » est refusé (plage acceptée : 1 à 24 h).
- L'outil d'évaluation prend la première lecture de dosage (celle de TrOCR) ; « &75 mg » face à « 875 mg » est signalé mais compte comme une erreur dans la mesure.
- « 4 cuillère à soupe » n'est pas accordé au pluriel.
- Les médicaments « hors base » n'ont aucune vérification d'interactions.
- Dans le fichier de vérité terrain, Toplexil est noté « 3 fois/jour » alors que l'image écrit « si toux » : à corriger si l'on veut une mesure plus fidèle.

## 5. Ce que ces chiffres ne prouvent pas

- Les 10 images sont générées par IA, dans un style proche les unes des autres.
- **Les réglages ont été faits en regardant ces mêmes images.** Les chiffres sont donc optimistes ; ils montrent que les défauts identifiés sont corrigés, pas que le système tient sur de vraies ordonnances.
- Aucune vraie écriture de médecin n'a été testée.
- Le score de 1,000 du modèle NER est mesuré sur des données synthétiques seulement.
- Les choix pharmaceutiques (noms, dosages, plafonds) n'ont pas été validés par un pharmacien.

## 6. Suite proposée

1. Constituer de **nouvelles ordonnances de test**, sans les regarder pendant le réglage, avec si possible de vraies écritures anonymisées.
2. Refaire la mesure de `tools.eval_noms` avec le découpage actuel.
3. Garder l'entraînement de TrOCR pour une deuxième phase, quand un jeu d'écritures manuscrites réelles, assez grand et représentatif, existera. À faire sur Colab (GPU), avec `--smoke` d'abord, une sauvegarde de `models/trocr_mediscan` avant remplacement, et une évaluation sur des écritures absentes de l'entraînement.
4. Piste sans entraînement non encore explorée : proposer plusieurs lectures candidates de TrOCR et les comparer au lexique de noms. À mesurer avec `eval_noms` avant de la garder.

## 7. Reproduire

```powershell
cd backend
python -m pytest -q
python -m tools.eval_real  --images ..\data\prescriptions\reelles --truth ..\data\prescriptions\verite_terrain.csv
python -m tools.eval_noms  --images ..\data\prescriptions\reelles --truth ..\data\prescriptions\verite_terrain.csv
```

`eval_noms` enregistre les zones lues dans `results\zones_reelles.json` ; `--zones-json` permet de rejouer la mesure sans relancer les moteurs OCR.
