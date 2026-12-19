# Étude : pourquoi l'ordonnance de démonstration n'était pas détectée

Date : 19/12/2026. Données : `dataset_v2/manifest.csv` (11 200 lignes ; découpes train 9 000 / val 800 / test 800 / test_unseen 600).
Outil : `backend/tools/eval_extraction.py` (reproductible, graine fixe).

## 1. Ce que montrait la capture

| Ligne lue par l'OCR | Résultat avant | Vraie cause |
|---|---|---|
| `LOSEC 20 mg, 1 gélule le matin pendant 1 mois` | nom « à choisir » | **L'OCR a bien lu.** `Losec 20mg` est dans le dataset (109 lignes) mais absent de `drugs_v1.csv`. |
| `AKOXICILUINE 500 mg, CLAMOXYL 500 ma …` | dosage « 500011 » ≠ base | `Clamoxyl 500mg` absent du catalogue (seul `Clamoxyl 1g`) + parseur qui concaténait les chiffres parasites (`500` + `011`). |
| `LaCTICIONE, 1 sachet …` (Lactibiane) | nom à choisir | **Lactibiane n'existe ni au catalogue, ni dans les 652 noms du dataset.** Le TrOCR ne l'a jamais vu. |
| `Impict hocrOMIMIM 5mg 1 fois par jours par jours…` | ligne fantôme | Texte halluciné par le TrOCR sur la **signature** manuscrite (motif répété, aucun mot réel). |

Conclusion : le problème n'est pas d'abord l'OCR, c'est la **couverture** : le catalogue de l'application (52 noms) était plus petit que le
vocabulaire sur lequel le modèle a été entraîné (652 noms). Seulement 48 % des lignes du dataset portaient un médicament de la base.

## 2. Méthode

- Point de départ : le texte vérité terrain de chaque ligne des découpes **test** et **test_unseen** (1 400 lignes, 1 136 avec médicament, 264 leurres).
- Bruit OCR **simulé** (substitutions de caractères confondables, suppressions, insertions) aux taux de 0 %, 3,2 % (CER réel du TrOCR v3 sur test) et 5,8 % (CER réel d'EasyOCR).
  C'est une simulation : elle mesure la robustesse de la couche d'extraction, pas la qualité de l'OCR sur images (celle-ci reste mesurée dans ton notebook Colab).
- Les règles (fréquence, durée, dose) ont été corrigées en regardant **uniquement train/val** (7 901 lignes : 0 erreur après correction) ; les chiffres ci-dessous sont sur **test / test_unseen**, jamais utilisés pour développer.
- « nom FAUX » = un médicament **différent** proposé comme reconnu. C'est le pire cas.

## 3. Quatre causes trouvées, et ce qui a été fait

1. **Couverture du catalogue** : ajout de `Losec 20mg` et `Clamoxyl 500mg` (DCI et classe recopiées des lignes existantes `Mopral 20mg` et `Amoxicilline 500mg`, `max_daily_mg` d'oméprazole seulement ; à faire valider par un pharmacien). Les 598 autres noms du dataset forment un **lexique de reconnaissance** (`data/lexique/ocr_v2.csv`) : le nom est reconnu et signalé, mais il **ne peut pas être confirmé** (pas de DCI, donc aucun contrôle d'interactions).
   Le seed ajoute maintenant les médicaments manquants à une base existante (avant : seulement si la table était vide).
2. **Règles de fréquence, durée, dose écrites pour l'ancien format** : `1/j`, `2x/jour`, `au réveil`, `au coucher`, `matin midi soir`, `le matin et le soir`, `sem.`, `jrs`, `gél.`, `sach.`, `bouff.` n'étaient pas compris (fréquence exacte : 60 % même sur du texte parfait).
3. **Confusion de médicaments différents** (trouvée par l'étude, absente avant) : la recherche « contenu dans » lisait `Levamlodipine` comme `Amlodipine`, `Méthylprednisolone` comme `Prednisolone`, `Dihydrocodéine` comme `Codéine`, `Lévocétirizine` comme `Cétirizine`, `Benzatropine` comme `Atropine`. Garde-fou : un nom collé à ≥ 3 lettres d'un même mot n'est pas retenu ; entre deux noms aussi bien lus, le plus spécifique gagne.
4. **Dosage non écrit** (`Clamoxyl : prendre 2 gélules…`) : le système choisissait `Clamoxyl 1g` en silence. Il demande maintenant de choisir parmi les dosages possibles.
   Deux noms sur la même ligne : DCI + marque (`AMOXICILLINE …, CLAMOXYL …`) = une seule prise ; deux marques (`Doliprane + Efferalgan`) restent **deux lignes** (double prise de paracétamol à ne jamais masquer).

## 4. Résultats (test + test_unseen, même graine)

Cellules « a / b » : a = valeur exacte (%), b = valeur remplie mais **fausse** (%) ; le reste est vide, donc signalé à l'utilisateur.

### Avant

| bruit (CER) | groupe | lignes | nom exact | nom FAUX | dose | fréquence | durée | à confirmer | faux positifs |
|---|---|---|---|---|---|---|---|---|---|
| 0.0% | dans le catalogue | 556 | 100.0 % |   0.0 % | 94.2 / 0.0 | 60.4 / 9.4 | 80.4 / 0.0 |   9.4 % | - |
| 0.0% | hors catalogue (lexique) | 580 |   0.0 % |   4.1 % | 77.4 / 0.0 | 58.3 / 9.7 | 80.3 / 0.0 |  98.1 % | - |
| 0.0% | leurre (aucun médicament) | 264 | - | - | - | - | - | - |   0.0 % |
| 3.2% | dans le catalogue | 556 |  94.6 % |   0.0 % | 83.3 / 0.0 | 49.1 / 11.5 | 68.5 / 3.2 |  14.7 % | - |
| 3.2% | hors catalogue (lexique) | 580 |   0.0 % |   3.8 % | 67.4 / 0.0 | 47.2 / 11.7 | 69.1 / 2.8 |  95.0 % | - |
| 3.2% | leurre (aucun médicament) | 264 | - | - | - | - | - | - |   0.0 % |
| 5.8% | dans le catalogue | 556 |  93.7 % |   0.0 % | 71.0 / 0.0 | 43.7 / 11.7 | 60.6 / 4.3 |  21.8 % | - |
| 5.8% | hors catalogue (lexique) | 580 |   0.0 % |   2.6 % | 57.9 / 0.0 | 43.4 / 12.2 | 60.0 / 4.0 |  94.0 % | - |
| 5.8% | leurre (aucun médicament) | 264 | - | - | - | - | - | - |   0.0 % |

### Après

| bruit (CER) | groupe | lignes | nom exact | nom FAUX | dose | fréquence | durée | à confirmer | faux positifs |
|---|---|---|---|---|---|---|---|---|---|
| 0.0% | dans le catalogue | 568 |  99.8 % |   0.2 % | 100.0 / 0.0 | 100.0 / 0.0 | 100.0 / 0.0 |   1.2 % | - |
| 0.0% | hors catalogue (lexique) | 568 |  99.5 % |   0.0 % | 100.0 / 0.0 | 100.0 / 0.0 | 100.0 / 0.0 |   0.5 % | - |
| 0.0% | leurre (aucun médicament) | 264 | - | - | - | - | - | - |   0.0 % |
| 3.2% | dans le catalogue | 568 |  95.1 % |   0.4 % | 88.6 / 0.0 | 82.2 / 6.0 | 85.6 / 4.0 |   9.3 % | - |
| 3.2% | hors catalogue (lexique) | 568 |  95.4 % |   0.0 % | 88.7 / 0.0 | 82.9 / 5.3 | 86.4 / 2.8 |   5.5 % | - |
| 3.2% | leurre (aucun médicament) | 264 | - | - | - | - | - | - |   0.0 % |
| 5.8% | dans le catalogue | 568 |  93.1 % |   0.2 % | 75.4 / 0.0 | 74.3 / 6.5 | 75.2 / 4.6 |  16.9 % | - |
| 5.8% | hors catalogue (lexique) | 568 |  88.4 % |   0.0 % | 76.6 / 0.0 | 74.1 / 7.7 | 76.1 / 4.2 |  12.7 % | - |
| 5.8% | leurre (aucun médicament) | 264 | - | - | - | - | - | - |   0.0 % |

Lecture :
- Nom : de **0 %** reconnus pour les noms hors catalogue à **99,5 %** (texte parfait) et **95 %** (CER 3,2 %) ; noms faux : 0 % (lexique) / 0,2 à 0,4 % (catalogue, cas du dosage non écrit, signalé « à confirmer »).
- Fréquence exacte sur texte parfait : 60 % → 100 %. Durée : 80 % → 100 %. Dose : 77 à 94 % → 100 %.
- Aucun faux positif sur les 264 leurres.

## 5. Ce qui reste, honnêtement

- **Valeurs fausses mais remplies sous bruit** : à CER 3,2 %, fréquence fausse dans 5 à 6 % des cas, durée 3 à 4 %. Un chiffre mal lu (`2x/j` → `1x/j`) est indétectable dans le texte seul. Seules la confiance TrOCR, l'accord TrOCR/EasyOCR et **ta vérification** les rattrapent. C'est la raison pour laquelle la confirmation reste obligatoire et qu'aucun champ n'est validé d'office.
- Le format du dataset est synthétique et fermé : 100 % sur texte parfait ne dit rien des vraies ordonnances (abréviations, notes libres, posologies fractionnées). Il faut des ordonnances réelles annotées (anonymisées) pour mesurer cela.
- **Lactibiane et tout nom hors vocabulaire** ne sont pas devinés. Il faut l'ajouter au catalogue **et** au prochain jeu d'entraînement.
- **Signature lue comme du texte** : non corrigé. Piste : classer les zones (texte imprimé / manuscrit / signature) avant le TrOCR, mais cela demande des images annotées.
- `Losec 20mg` et `Clamoxyl 500mg` : classe, forme et dose maximale sont déduites des lignes équivalentes du catalogue. À faire relire par un professionnel de santé.

## 6. Boucle d'apprentissage (sans rien automatiser à l'aveugle)

1. Les utilisateurs corrigent à l'écran → chaque correction est stockée (`ExtractedMedication.corrections`), **sans l'image** (elle n'est jamais conservée).
2. `python -m tools.export_corrections corrections.csv` sort un CSV **texte seulement** : lu par l'OCR / proposé / corrigé, sans identifiant. Il donne : les noms absents du catalogue, les confusions fréquentes, le taux de correction par champ.
3. Tu ajoutes les noms manquants au catalogue (avec DCI vérifiée), tu les ajoutes à `build_extra_drugs.py`, tu régénères le dataset (v3) et tu réentraînes le TrOCR dans Colab, puis tu relances `tools.eval_extraction` : la comparaison avant/après est chiffrée.
4. Réentraîner sur des **images** d'utilisateurs demanderait de les conserver : choix de confidentialité majeur (données de santé), à ne faire qu'avec un consentement explicite et séparé. Non implémenté.

## 7. Reproduire

```bash
cd backend
python -m tools.eval_extraction ../dataset_v2/manifest.csv --cer 0 0.032 0.058
python -m tools.eval_extraction ../dataset_v2/manifest.csv --splits train val --cer 0   # développement
```
