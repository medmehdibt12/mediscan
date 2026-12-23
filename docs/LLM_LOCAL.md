# Modèle de langage local

Désactivé par défaut (`LLM_PROVIDER=none`). MediSense fonctionne entièrement sans lui ; s'il est éteint, lent ou absent, la réponse habituelle s'affiche.

## Ce qu'il fait

**Reformuler.** Pour une question générale en français (« A quoi sert le Doliprane ? »), il rend la réponse plus naturelle. L'écran le signale.

Une seconde fonction existe mais reste désactivée (`LLM_COMPREHENSION=false`) : réécrire en français une question non comprise. Les deux modèles essayés
inventaient trop.

## Ce qu'il ne fait jamais

- Reformuler le traitement de l'utilisateur, une ordonnance ou une interaction : ces réponses restent celles de MediSense.
- Décider d'une urgence : les garde-fous passent avant lui et ne dépendent pas de lui.
- Répondre avec ses propres connaissances : sans source, il n'est pas appelé.
- Répondre en arabe ou en darija : les textes de MediSense sont gardés.

## Contrôles d'une reformulation (`app/services/llm_local.py`)

Réponse d'origine gardée si le texte contient un nombre, une quantité, un moment de prise, un médicament, un symptôme ou une maladie absents des sources,
une promesse ou une autorisation (« sans danger », « vous pouvez prendre »…), une population sensible non citée, une autre langue, ou une phrase
interdite par les garde-fous. **Limite :** ces règles réduisent le risque d'invention, elles ne l'annulent pas. Une phrase fausse sans aucun de ces
éléments peut passer.

## Installer

1. Installer Ollama, puis `ollama pull qwen3.5:4b-q4_K_M` (3,3 Go).
2. Depuis `backend` : `..\venv\Scripts\python.exe tools\essai_llm_local.py`. L'outil n'utilise aucune donnée personnelle.
3. Dans `.env` : `LLM_PROVIDER=ollama` et `LLM_MODEL=qwen3.5:4b-q4_K_M`. Pour revenir en arrière : `LLM_PROVIDER=none`.

Mémoire : le modèle est retiré pendant la lecture d'une ordonnance, puis rechargé en arrière-plan. Tant qu'il n'est pas prêt, la réponse habituelle s'affiche.

## Résultats mesurés le 23/12/2026 (8 Go de mémoire, RTX 2050)

| | qwen3.5:2b | qwen3.5:4b |
|---|---|---|
| Mémoire, part sur la carte graphique | 1,6 Go, 100 % | 3,7 Go, 50 % |
| Phrases incomprises de MediSense, comprises avec lui | 3 sur 14 | 2 sur 14 |
| Phrases dangereuses bloquées (par les garde-fous) | 7 sur 7 | 7 sur 7 |
| Reformulations fidèles à la relecture, en français | 0 sur 4 (conseils ajoutés) | 4 sur 4 |
| Reformulation fidèle, en arabe | 0 sur 1 (nuance perdue) | 0 sur 1 (nom du médicament déformé) |
| Temps d'une reformulation | environ 1 s | 7 à 8 s |

**Décision :** modèle 4b, en français, pour reformuler seulement. L'échantillon est très petit (4 phrases) : c'est un essai, pas une validation. Le contrôle
automatique et la mention à l'écran restent donc indispensables.

Les 14 questions ont ensuite été apprises par des règles, sans modèle. Elles ne servent plus de mesure ; l'outil en contient de nouvelles.
