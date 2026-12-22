# Évaluation de l'OCR (résultats réels, issus du notebook Colab fourni)

Source : sortie de `evaluate_ocr.py --data dataset_v2 --limit 300`, exécuté sur Colab. **Rien n'a été recalculé ici** : le dépôt ne contient ni les poids ni le jeu de données.

Jeu `dataset_v2` : lignes d'ordonnance **synthétiques** (polices imprimées et « manuscrites », dégradations simulées). 300 lignes évaluées par découpe.
- `test` : polices et modèles de phrase jamais vus à l'entraînement.
- `test_unseen` : idem, avec 90 médicaments absents de l'entraînement.

CER = taux d'erreur de caractères moyen par ligne (plus bas = mieux). « Lignes exactes » = lecture identique à la référence.

## Toutes lignes confondues (300 lignes)

| Moteur | Découpe | CER | Lignes exactes | Nom retrouvé |
|---|---|---|---|---|
| EasyOCR | test | 0,0562 | 13,0 % | 99,6 % |
| TrOCR de base | test | 0,6248 | 0,3 % | 30,8 % |
| TrOCR v2 (54 noms) | test | 0,0514 | 20,3 % | 65,8 % |
| **TrOCR v3 (600 noms)** | test | **0,0318** | **24,0 %** | 91,7 % |
| EasyOCR | test_unseen | 0,0579 | 12,0 % | 100,0 % |
| TrOCR de base | test_unseen | 0,6384 | 0,0 % | 28,2 % |
| TrOCR v2 (54 noms) | test_unseen | 0,0700 | 18,0 % | 37,5 % |
| **TrOCR v3 (600 noms)** | test_unseen | **0,0431** | **19,7 %** | 81,0 % |

## Par style, `test_unseen`
| Moteur | Style | CER | Lignes exactes | Nom retrouvé |
|---|---|---|---|---|
| EasyOCR | imprimée | 0,0470 | 13,4 % | 100,0 % |
| TrOCR v3 | imprimée | 0,0372 | 20,1 % | 85,3 % |
| EasyOCR | manuscrite | 0,0740 | 9,9 % | 100,0 % |
| TrOCR v3 | manuscrite | 0,0518 | 19,0 % | 74,5 % |

## Courbe couverture / erreur (`test`)
Lecture du graphique fourni : si l'on accepte automatiquement 100 % des lignes, la part de lignes fausses parmi les acceptées vaut 1 − lignes exactes (≈ 76 % pour TrOCR v3, ≈ 87 % pour EasyOCR). En ne gardant que les lignes les plus confiantes (≈ 22 % de couverture), TrOCR v3 tombe à ≈ 8 % de lignes fausses, alors que le point le plus sûr d'EasyOCR (≈ 17 % de couverture) reste à ≈ 58 %.

## Ce que ces chiffres permettent de dire — et pas plus
- TrOCR v3 a le meilleur CER partout. Sa confiance est **bien mieux calibrée** qu'EasyOCR : elle sert à trier les lignes sûres des douteuses (`OCR_CONF_MIN`, défaut 0,6).
- Même le meilleur moteur ne lit exactement que ≈ 20–24 % des lignes : **la confirmation par l'utilisateur est indispensable**, pas optionnelle.
- *Interprétation (non mesurée directement)* : TrOCR v3 perd ≈ 10 points de « nom retrouvé » sur les médicaments jamais vus (91,7 → 81,0 %), alors qu'EasyOCR reste à ≈ 100 %. Cela justifie de garder EasyOCR comme second avis (`consensus.veto`).
- Données synthétiques : toute conclusion doit être confirmée sur de **vraies** photos d'ordonnances.

## Non mesuré (à ne pas inventer)
WER ; précision / rappel / F1 de l'extraction champ par champ (`extraction.py evaluate`, `fusion_eval.py` existent mais leurs résultats ne sont pas fournis) ; exactitude de l'appariement de médicaments sur images réelles ; latence par étape (EasyOCR CPU vs TrOCR) ; calibration des seuils de `image_quality.py` ; classification de documents (heuristique, aucun jeu annoté).

Pour mesurer : `python backend/app/evaluate_ocr.py --data <dataset_v2> --out <dossier> --engines easyocr trocr:<poids> --limit 300` (voir la cellule 5 du notebook), puis ajouter les résultats ici avec la date et la commande.
