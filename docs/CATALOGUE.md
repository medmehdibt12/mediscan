# Enrichir le catalogue sans le polluer

Principe : **ce que l'OCR ou une source propose n'est jamais du catalogue.** Une information reconnue par l'IA n'est pas
une information médicalement vérifiée. Les médicaments extraits d'une ordonnance et le catalogue de référence restent séparés.

```
Scan → OCR + extraction → nom inconnu (à confirmer)
     → POST /catalog/lookup  (recherche dans une source locale)
     → PROPOSITION « a_verifier »              (table catalog_proposals, hors catalogue)
     → POST .../submit  → « en_attente_validation »
     → relecteur habilité : POST .../approve → « valide » (création d'une ligne Drug)
                            ou POST .../reject → « rejete » (motif obligatoire)
     → l'utilisateur corrige l'item du scan avec le nouveau nom, puis confirme (comme d'habitude)
```

## Ce qui est garanti (testé, `tests/test_catalog.py`)
| Besoin | Réalisation |
|---|---|
| Rien d'ajouté automatiquement | La recherche crée une **proposition**. Aucune ligne `Drug`, aucun effet sur interactions, planning, chatbot ni reconnaissance tant que non validée. |
| Statuts | `a_verifier` → `en_attente_validation` → `valide` / `rejete`. Transitions contrôlées (409 sinon). |
| Personne habilitée | Rôle `reviewer` ou `admin`, attribué **en local** : `python -m tools.set_role email reviewer`. Impossible par l'API ou à l'inscription. |
| Source de chaque information | `provenance` par champ (source, identifiant, date) ; un champ corrigé par le relecteur est marqué `relecteur:<id>`. |
| Version et date | `source_version` (date des fichiers sur le disque, donc de ton téléchargement, pas celle de publication officielle), `retrieved_at`, `reviewed_at`. |
| Doublons | Exact (espaces, accents, casse ignorés) : bloqué à la recherche et à la validation. Proche (≥ 90) : signalé au relecteur. |
| Texte OCR original | `ocr_text` : le nom lu, conservé tel quel. Seul le **nom** est cherché et stocké, jamais la posologie ni le reste de la ligne. |
| Journal | `catalog_audit_log` : create / submit / approve / reject, avant / après, acteur, note. Ajout seulement : aucune route PUT/PATCH/DELETE. |
| DCI cohérente | À la validation, la DCI reprend l'écriture déjà utilisée par le catalogue et les interactions (`omeprazole` → `oméprazole`), sinon elle ne serait jamais reliée aux interactions, en silence. |
| Honnêteté sur les interactions | La réponse de validation indique combien d'interactions sont documentées pour la DCI ; 0 est dit « ne veut pas dire pas de risque ». |
| Association de plusieurs substances | Refusée (une DCI par médicament dans le modèle actuel). Pas de validation tant que le catalogue n'est pas étendu. |

## Source : BDPM en fichiers locaux, pas de scraping
- **Données ouvertes officielles** de la Base de Données Publique des Médicaments (France), téléchargées par toi depuis le site de la BDPM (page « Téléchargement ») :
  `CIS_bdpm.txt` et `CIS_COMPO_bdpm.txt`. Mets-les dans un dossier et définis `BDPM_DIR` (dans Docker : monte le dossier en volume).
- Aucune requête réseau à la recherche : aucun nom de médicament ne quitte le serveur, et il n'y a pas de dépendance à Chrome ni à des pages web.
- Ce que la source donne : nom, forme, substance(s) active(s), dosage, statut d'autorisation, commercialisation. Ce qu'elle ne donne pas : classe thérapeutique, dose maximale. Ces champs restent **vides** (rien d'inventé) ; le relecteur peut les renseigner.
- Fichiers de test : `backend/tests/fixtures/bdpm/` (format documenté, **données inventées**, utilisées seulement par les tests).

### À vérifier chez toi (je n'ai pas pu télécharger les vrais fichiers)
Les hôtes BDPM, RxNorm et openFDA étaient refusés dans mon environnement. Le lecteur suit le format documenté (colonnes séparées par tabulations, encodage UTF-8 ou Latin-1) mais n'a **pas été testé sur les vrais fichiers**. Avant de t'en servir :
```bash
cd backend
BDPM_DIR=/chemin/vers/bdpm python -m tools.check_bdpm Doliprane
```
Compare nom, DCI, dosage et forme avec la fiche officielle (lien `CIS …` affiché). Si une colonne diffère, le lecteur (`app/services/reference_sources.py`) est à ajuster avant tout usage.

## Utilisation
```bash
python -m tools.set_role pharmacien@exemple.fr reviewer     # une fois, en local
```
| Route | Qui | Rôle |
|---|---|---|
| `GET /catalog/sources` | connecté | sources disponibles et version |
| `POST /catalog/lookup` `{query}` ou `{scan_item_id}` | connecté | crée des propositions |
| `GET /catalog/proposals?status=` | connecté | les siennes ; le relecteur voit tout |
| `POST /catalog/proposals/{id}/submit` | auteur ou relecteur | passe en attente de validation |
| `POST /catalog/proposals/{id}/approve` `{dci?, brand_name?, strength?, form?, therapeutic_class?, note?}` | relecteur | crée le médicament |
| `POST /catalog/proposals/{id}/reject` `{note}` | relecteur | rejet motivé |
| `GET /catalog/audit` | relecteur | journal |

Après une validation, la reconnaissance OCR est rechargée immédiatement et au démarrage (`catalog.reload_matcher`) : le nom validé est reconnu aux scans suivants sans redéployer.

## Limites
- Le relecteur doit être un professionnel de santé : valider un médicament influence les contrôles faits ensuite pour tous les utilisateurs. MediScan n'est pas un dispositif médical.
- Une seule source (BDPM, France). RxNorm / openFDA ou le répertoire tunisien de la DPM s'ajoutent en implémentant `search()` et `available()` (voir `BdpmSource`) ; non fait faute d'accès réseau pour les vérifier.
- Les médicaments validés n'ont pas d'interactions tant que la base d'interactions (DDInter) ne couvre pas leur DCI.
- Pas de séparation des tâches imposée (le même compte peut proposer, soumettre et valider s'il est relecteur) : tout est tracé dans le journal.
- La suppression de compte met `created_by` à vide ; le journal garde l'identifiant numérique de l'acteur, sans e-mail.

## Recherche en lecture seule depuis l'écran de vérification

`GET /catalog/search?q=NOM` (sans compte, désactivée si `ALLOW_ANONYMOUS_SCAN=false`) interroge la BDPM locale et renvoie les fiches trouvées ; elle ne crée ni proposition ni médicament. L'ajout au catalogue passe toujours par `POST /catalog/lookup` puis la validation d'un relecteur.
