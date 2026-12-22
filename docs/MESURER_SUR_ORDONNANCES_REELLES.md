# Mesurer MediScan sur des ordonnances réelles

Les chiffres obtenus sur le dataset v2 viennent de lignes synthétiques : ils servent à comparer des versions entre elles,
pas à promettre une performance réelle. Cette procédure donne la mesure qui compte, en 4 étapes, sans rien envoyer en ligne.

## 1. Obtenir des ordonnances (légalement et sans exposer personne)

- Ordonnances de l'étudiante et de proches, **avec leur accord**. 30 à 50 ordonnances imprimées suffisent pour une première
  mesure ; ajoutez 10 à 20 manuscrites pour voir l'écart.
- Pharmacie ou médecin partenaire, avec **accord écrit** ; demandez l'appui de l'encadrant ou de l'école.
- Ne jamais déposer d'ordonnance nominative dans Git : `data/prescriptions/` et `data/images/` sont déjà ignorés.

## 2. Anonymiser avant tout

Masquez (rectangle opaque, pas un simple flou) : nom et prénom du patient, âge si précis, adresse, numéros (sécurité
sociale, téléphone), cachet et signature du médecin. Gardez intacts les médicaments, dosages, posologies et durées.
Photographiez à plat, bien éclairé, sans reflet, la page entière.

## 3. Saisir la vérité terrain

Placez les images dans `data/prescriptions/reelles/`. Copiez `docs/modeles/verite_terrain_modele.csv` en
`data/prescriptions/verite_terrain.csv` et saisissez une ligne par médicament **réellement écrit** :

| Colonne | Contenu | Exemple |
|---|---|---|
| image | nom du fichier | `ordo_01.jpg` |
| medicament | marque ou substance, sans dosage | `Doliprane` |
| dosage | force écrite | `1000 mg` |
| posologie | quantité par prise | `1 comprimé` |
| frequence | rythme | `3 fois/jour` |
| duree | durée | `5 jours` |

Laissez vide ce qui n'est pas écrit sur l'ordonnance (le pipeline ne doit alors rien inventer).

## 4. Lancer la mesure

Depuis `backend/`, avec les moteurs OCR installés :

```
python -m tools.eval_real --images ../data/prescriptions/reelles --truth ../data/prescriptions/verite_terrain.csv
```

Le rapport (`results/eval_reelles_resume.json` et `_detail.csv`) donne le taux de médicaments retrouvés, l'exactitude de
chaque champ et surtout les **erreurs silencieuses** : une valeur fausse présentée comme sûre. C'est l'indicateur à faire
descendre en priorité, avant le taux de réussite global.

## Autres mesures utiles

- NER : `python -m tools.eval_ner CHEMIN/dataset_v2/ner.jsonl` (poids dans `backend/models/ner_mediscan/`). Pour mesurer un modèle candidat sans remplacer l'actuel : définir `MEDISCAN_NER_DIR` vers son dossier. Réentraînement : `ml/ner/train_ner.py` (Colab).
- Jeu de phrases NER plus varié (texte seulement, sans images) : `python -m tools.make_ner_v3 --out ../data/ner_v3` ; entraînement
  `ml/ner/train_ner.py --file ner_v3.jsonl` ; mesure `python -m tools.eval_ner ..\data\ner_v3\ner_v3.jsonl --splits test test_unseen`
  (à faire pour l'ancien ET le nouveau modèle, avec `MEDISCAN_NER_DIR`, sur ce jeu et sur celui du dataset v2).
- Courbes d'entraînement : lancer `ml/trocr/train_trocr.py` (il enregistre `log_history.json`), puis
  `python -m tools.plot_training log_history.json`.
- Prétraitement : `python -m tools.eval_preprocess` sur vos images, avant de modifier `ai/vision/enhance.py`.

## Règle de décision

Aucun réentraînement tant que la mesure réelle n'a pas montré **où** le pipeline échoue (nom, dosage, durée, écriture
manuscrite). Réentraîner sur plus de données synthétiques ne corrige pas un défaut qui n'existe que sur le réel.
