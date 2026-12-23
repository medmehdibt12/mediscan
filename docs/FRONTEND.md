# Application web (React + Vite + TypeScript)

Dossier `frontend/`. Elle remplace la page de démonstration `/app/` (conservée, sans compte) par une application complète avec compte.

## Lancer

```bash
# développement (le backend tourne sur le port 8000)
cd frontend
npm install
npm run dev            # http://localhost:5173/web/  — les appels API passent par le proxy Vite

# production : FastAPI sert l'application construite
npm run build          # produit frontend/dist
cd ../backend && uvicorn app.main:app --reload     # http://localhost:8000/  → redirige vers /web/
```

`VITE_API_TARGET=http://autre-hote:8000 npm run dev` change la cible du proxy. Avec Docker, `docker compose up --build` construit l'application dans une première étape (Node), sans l'embarquer dans l'image finale.

Sans `frontend/dist`, `/` redirige vers la démo `/app/` comme avant.

## Pages

| Route (`/web/…`) | Contenu |
|---|---|
| `/` | Accueil : démonstration animée (pause / défilement), principes de sécurité |
| `/connexion`, `/inscription` | Compte ; l'inscription exige l'acceptation de l'avertissement et du traitement des données |
| `/app` | Aujourd'hui : prises du jour, alertes, dépôt rapide d'une ordonnance (glisser n'importe où dans la page) |
| `/app/scanner` | Glisser-déposer / coller (Ctrl+V) / photo, analyse, relecture champ par champ, confirmation |
| `/app/ordonnances`, `/app/ordonnances/:id` | Historique : recherche, ordonnances à vérifier, détail ligne par ligne (retenu, corrigé, écarté), reprise, suppression |
| `/app/medicaments` | Liste, modification dose / fréquence / durée, arrêt, suppression |
| `/app/planning` | Jour / semaine / mois, médicaments sans horaire calculable, avancement des traitements |
| `/app/alertes` | Alertes documentées, produits non vérifiés, graphe d'interactions (nœuds déplaçables) + liste équivalente |
| `/app/assistant` | MediSense : conversations, réponses sourcées |
| `/app/produits` | Produits personnels (compléments, parapharmacie) : jamais présentés comme vérifiés |
| `/app/parametres` | Horaires, allergies, rappels, export des données, suppression du compte |

## Règles de sécurité appliquées par l'interface

- Une lecture **incertaine** ou deux lectures **en désaccord** bloquent la confirmation tant que l'utilisateur ne l'a pas validée (« C'est exact »), corrigée ou tranchée. Un champ **manquant** peut rester vide (« Laisser vide »).
- Le nom n'est jamais choisi seul : propositions cliquables ou glissables vers le champ, recherche dans le catalogue, liste officielle française (BDPM) en lecture seule, ou produit personnel **non vérifié**.
- Seul `POST /scans/{id}/confirm` crée des médicaments, et seulement ceux qui sont prêts.
- L'image reste dans le navigateur (aperçu local) ; le serveur ne la conserve pas.
- Les mots techniques (noms des moteurs de lecture, « hors base »…) n'apparaissent pas à l'écran, sauf dans le laboratoire : `src/lib/mots.ts`, vérifié par un test.
- Les règles de blocage sont des fonctions pures testées : `src/lib/scanValidation.ts` (`npm test`).

## Choix techniques et limites

- Le jeton JWT est conservé dans `localStorage` : simple, mais lisible par un script injecté (XSS). La page n'embarque aucun script tiers. Une évolution possible : cookie `HttpOnly` + protection CSRF côté API.
- Les animations respectent `prefers-reduced-motion`. Thème clair médical par défaut (blanc cassé, bleu, turquoise), thème sombre au choix dans le menu du profil. Aucun élément flottant, aucun flou animé : voir `PERFORMANCE.md`.
- La démonstration animée de l'accueil utilise un exemple **fictif**.
- Pas de test automatisé des composants (seulement la logique de validation) ; l'interface a été vérifiée dans Chrome avec un OCR simulé, pas avec les vrais moteurs.
- Les liens directs (`/web/app/scanner`) sont gérés par `SPAFiles` dans `backend/app/main.py`.

## Interface (phase B)

- Barre supérieure : fil d'Ariane, cloche d'alertes (le nombre vient de `/interactions/analysis`, elle sonne une fois si une alerte existe) et menu du profil (profil et paramètres, thème, déconnexion ; pour un invité : connexion et inscription).
- États : `components/States.tsx` fournit chargement, vide et erreur avec bouton « Réessayer ». Le tableau de bord et les alertes ne laissent plus de squelette infini si le serveur ne répond pas.
- Micro-animations utiles, toutes en CSS, originales et désactivées par `prefers-reduced-motion` : bouclier qui s'ouvre quand le formulaire de connexion est complet (et tremble en cas d'erreur), bouton d'export avec état « préparation » puis coche, page 404 avec une loupe qui cherche parmi des gélules.
- Photos : réduites avant l'envoi (`lib/compress.ts`), voir `PERFORMANCE.md`.
