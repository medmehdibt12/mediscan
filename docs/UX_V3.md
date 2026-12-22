# Interface V3 : lampe, notifications, navigation fiable

## Pages blanches : cause et correctif

Cause reproduite (Chrome headless) : l'application avait **un seul `Suspense` en haut de l'arbre et aucun Error Boundary**.
Quand l'onglet reste ouvert pendant un redéploiement, le navigateur demande l'ancien fichier `assets/Scanner-<hash>.js`, reçoit
un 404, l'import dynamique échoue et React démonte tout : écran blanc, sans message, jusqu'à un rechargement manuel.

Deux autres causes ont été corrigées :

- `AnimatePresence mode="wait"` autour de `<Outlet />` : le contenu pouvait rester à `opacity: 0` pendant le chargement d'une page.
  La transition est maintenant une animation CSS (`.page-in`) rejouée à chaque URL ; elle ne peut pas bloquer le contenu.
- Sous Windows, Starlette transmet `assets\absent.js` à `SPAFiles.get_response` : le test `startswith("assets/")` échouait et un fichier JS
  manquant recevait `index.html` avec un statut 200 (erreur de type MIME, page blanche). Les antislashs sont normalisés et `index.html`
  est servi avec `Cache-Control: no-cache`.

Résultat :

- `ErrorBoundary` (racine) et `RouteBoundary` (zone de contenu, réinitialisé à chaque changement d'URL) affichent la cause et deux boutons
  (**Réessayer** pour une erreur de rendu, **Recharger la page** pour une nouvelle version). Aucun rechargement automatique silencieux.
- `Suspense` par page, **dans** le `Shell` : le menu et la barre du haut restent affichés pendant le chargement d'une page.
- Indicateur de chargement : bol d'Hygie qui pulse (`PageFallback`).

## Lampe de connexion

`components/Lamp.tsx` et `pages/AuthPage.tsx`. La lampe est un SVG dessiné pour MediScan. Elle s'allume au clic sur l'abat-jour (bouton avec
`aria-pressed`, utilisable au clavier) ou en tirant la cordelette (glisser vers le bas, ou clic). Le halo, le cône de lumière puis le formulaire
apparaissent en séquence ; l'éteindre masque le formulaire, les champs saisis sont conservés. Connexion et inscription sont deux onglets du même
formulaire (la lampe reste allumée) et appellent `POST /auth/login` et `POST /auth/register`. Validation par champ, erreurs du serveur affichées,
retour vers la page demandée après connexion. Avec `prefers-reduced-motion`, la lampe démarre allumée et sans animation.

## Notifications

`GET /notifications` et `POST /notifications/read` (migration `0005`). Les notifications **ne sont pas stockées** : elles sont recalculées à partir
des données réelles de l'utilisateur, seule la clé « lu » est enregistrée (table `notification_reads`).

| Type | Source | Important |
| --- | --- | --- |
| Prise à HH:MM | planning des médicaments confirmés, 6 h avant la prise, selon le réglage de notifications | non |
| Ordonnance à vérifier / scan non lisible | scans de l'utilisateur | oui |
| Ordonnance confirmée | scans confirmés depuis moins de 3 jours | non |
| Alerte de sécurité / point d'attention | analyse des interactions, doublons, doses, allergies | danger = oui |
| Fin de traitement proche | durée du traitement (2 jours ou moins) | non |

Aucune notification de démonstration : sans donnée, le panneau affiche « Rien de nouveau ».

## Identité visuelle

Coupe d'Hygie (logo, formulaire, chargement), gélule comme poignée de cordelette, croix de pharmacie sur l'abat-jour, molécule et benzène en filigrane
(opacité inférieure à 10 %). Palette claire déjà en place (bleu médical, turquoise). Le thème sombre reste optionnel.

## Dépôt d'inspiration `saurabh-web-1/components_animation`

Le dépôt **ne contient aucun fichier de licence** : par défaut tous les droits sont réservés. **Aucun code n'en a été copié.** Seules des idées
d'interaction ont été reprises (déploiement au clic, apparition échelonnée des champs, état de chargement à l'envoi) et réécrites. Le dépôt ne
contient pas de composant de lampe ; la lampe est une création originale. Pile différente (React 19, Tailwind 4) : Tailwind n'a pas été ajouté.

## Non fait

La page « Laboratoire IA » n'existe pas : elle exige des données réelles (entraînement, métriques) prévues aux phases D et E de `AUDIT_V2_ET_PLAN.md`.
Afficher une maquette avec de faux chiffres irait contre la règle « jamais de résultat inventé ».
