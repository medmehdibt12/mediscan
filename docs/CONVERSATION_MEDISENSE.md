# Conversation de MediSense

## Fonctionnement (sans service payant)
1. **Garde-fous** (`app/ai/chatbot/safety_guardrails.py`, `regles_arabe_darija.py`) : urgence, détresse, arrêt, dose, remplacement, diagnostic, prescription. Toujours en premier.
2. **Dialogue** (`app/services/dialogue_service.py`) : intention, contexte, données confirmées de l'utilisateur, fiches santé. Intentions : petit classifieur local entraîné au démarrage sur `app/ai/chatbot/intentions.tsv` ; sous le seuil de confiance, MediSense dit qu'elle n'a pas compris.
3. **Recherche documentaire** existante (médicaments, interactions) quand le dialogue ne reconnaît rien.
4. **Modèle de langage facultatif** (local : voir `LLM_LOCAL.md`) (`LLM_PROVIDER`) : il ne reformule que des sources fournies, dans la langue de l'utilisateur. Désactivé par défaut. Avec le modèle local : reformulation contrôlée des réponses générales en français seulement.

Contexte : le sujet et la question en attente sont gardés dans `meta` du dernier message. Langue : celle du message, ou celle choisie en haut de la page.

## Informations de santé
`data/sante/sante_v1.json` : 14 maladies, 12 symptômes, 26 familles de médicaments, en français, arabe, darija (lettres arabes et latines). Source : Assurance Maladie (ameli.fr), pages consultées le 23/12/2026, textes reformulés ; chaque réponse montre le lien. **À faire relire par un médecin ou un pharmacien, et la darija par des locuteurs, avant tout usage réel.** Quand une page n'était lisible qu'en partie, les signes d'urgence ont été complétés de façon prudente (mal de tête, mal de gorge).

Pour ajouter une maladie : compléter le JSON (nom, motif, texte dans les 4 écritures, familles, source), puis `tests/data/chat_dialogue_*.tsv`.

## Mesures (premier passage, phrases jamais vues ; écrites pour les tests, pas recueillies auprès d'utilisateurs)
| Jeu | Juste | Erreurs | Sans réponse |
|---|---|---|---|
| Intentions (67) | 51 | 2 | 14 |
| Dialogue, contrôle (64) | 60 | 3 | 1 |
| Dialogue, final (64) | 57 | 1 | 6 |

Ces phrases ont ensuite servi à corriger : elles ne mesurent plus la qualité réelle. Il faut de vraies questions d'utilisateurs.

## Limites
Les phrases longues ou très indirectes peuvent être mal comprises. Pas de mémoire entre deux conversations. Pas de diagnostic, pas de dose, pas de choix de traitement. Les signes graves dits de façon inhabituelle peuvent échapper : le rappel avec les numéros d'urgence accompagne donc toute réponse de santé.

## Fenêtres de confirmation (web)
`frontend/src/lib/confirmer.tsx` : `await confirmer({ titre, cible, detail, confirmer, action, succes })`. Un test interdit `alert()`, `confirm()` et `prompt()` natifs.
