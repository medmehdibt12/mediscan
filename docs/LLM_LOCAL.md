# Modèle de langage local

Désactivé par défaut (`LLM_PROVIDER=none`). MediSense fonctionne entièrement sans lui ; s'il est éteint, lent ou absent, la réponse habituelle s'affiche.

## Ce qu'il fait

1. **Comprendre.** Quand MediSense ne reconnaît pas une question (darija, fautes), le modèle la réécrit en français simple. La question réécrite repasse
   par tous les garde-fous, puis MediSense répond avec ses propres textes. L'écran affiche « J'ai compris : … » pour que l'utilisateur puisse corriger.
2. **Reformuler.** Pour une question générale en français ou en arabe, il rend la réponse plus naturelle. L'écran le signale.

## Ce qu'il ne fait jamais

- Reformuler le traitement de l'utilisateur, une ordonnance ou une interaction : ces réponses restent celles de MediSense.
- Décider d'une urgence : les garde-fous passent avant lui et ne dépendent pas de lui.
- Répondre avec ses propres connaissances : sans source, il n'est pas appelé pour reformuler.

## Contrôles d'une reformulation (`app/services/llm_local.py`)

Réponse d'origine gardée si le texte contient un nombre, une quantité, un moment de prise, un médicament, un symptôme ou une maladie absents des sources,
une promesse ou une autorisation (« sans danger », « vous pouvez prendre »…), une population sensible non citée, une autre langue, ou une phrase
interdite par les garde-fous. **Limite :** ces règles réduisent le risque d'invention, elles ne l'annulent pas. Une phrase fausse sans aucun de ces
éléments peut passer.

## Installer

PC visé : 8 Go de mémoire, RTX 2050 (4 Go). Modèle proposé : `qwen3.5:2b-q4_K_M` (1,9 Go). Un modèle 4b (3,3 Go) ne laisserait pas assez de place.

1. Installer Ollama (site officiel), puis `ollama pull qwen3.5:2b-q4_K_M`.
2. Depuis `backend` : `..\venv\Scripts\python.exe tools\essai_llm_local.py`. L'outil n'utilise aucune donnée personnelle.
3. Si le résultat convient, dans `.env` : `LLM_PROVIDER=ollama` et `LLM_MODEL=qwen3.5:2b-q4_K_M`. Pour revenir en arrière : `LLM_PROVIDER=none`.

## État

Branchement, contrôles et repli testés avec un modèle **simulé** (`tests/test_llm_local.py`). La qualité du vrai modèle n'a pas été mesurée pendant le
développement : elle se mesure sur le PC avec l'outil ci-dessus. Résultat à noter ici après l'essai.
