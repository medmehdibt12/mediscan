# MediScan AI : rapport final (23 décembre 2026)

MediScan lit une ordonnance, fait vérifier chaque ligne à l'utilisateur, contrôle les interactions connues et répond à ses questions.
Il ne remplace ni un médecin ni un pharmacien.

## L'IA dans le projet

| Rôle | Technique |
|---|---|
| Lire le manuscrit | TrOCR ajusté sur des lignes d'ordonnances, comparé à EasyOCR |
| Remettre la page droite (90°, 180°, 270°) | Vision par ordinateur et comparaison de lectures |
| Comprendre les questions en français, arabe et darija | Classifieur entraîné sur des phrases d'exemple |
| Répondre avec des sources | Recherche dans une base documentée |
| Rendre une réponse générale plus naturelle (en français) | Modèle de langage local (LLM) Qwen 3.5 4b, facultatif et contrôlé |

Les interactions, doses maximales et urgences reposent sur des règles et des données, pas sur un modèle.

## Pages refaites

Accueil public, connexion et inscription (lampe animée), tableau de bord, scanner et vérification, mes ordonnances et détail (nouveau), mes médicaments,
mes prises, alertes, MediSense, comparer des médicaments, mes produits, profil de santé, paramètres. Ordinateur et téléphone, thème clair et sombre.

## MediSense

- **Avatar :** animé en SVG et CSS, sans image. Il salue de la main, cligne des yeux, réfléchit, parle et vérifie. Les animations s'arrêtent si l'utilisateur
  a demandé moins de mouvement.
- **Langues :** français, arabe, darija en lettres arabes et latines, y compris des mélanges et des fautes courantes.
- **Prudence :** pas de diagnostic, de prescription ni de changement de dose ; urgences orientées vers les secours.
- **Mesure :** sur des phrases écrites pour le test, premier passage avant correction : 51/67, 60/64 et 57/64. Aucune mesure sur de vrais utilisateurs.

## Problèmes corrigés

Confusion 1 / 4 signalée et jamais tranchée seule, produits hors catalogue contrôlés par substance, compléments alimentaires, notifications d'ordonnance à vérifier,
fenêtres du navigateur remplacées, pages à l'envers, essais de connexion conservés après un redémarrage, urgences en darija non reconnues (« حرابش »).

## Limites connues

- La lecture du manuscrit fait des erreurs : c'est pour cela que chaque ligne est vérifiée. Mesures et petits échantillons : `RESULTATS_OCR_2026-12.md`.
- Une interaction absente des données ne prouve pas l'absence de risque. Les doses maximales des produits hors catalogue ne sont pas contrôlées.
- Les contenus de santé viennent de sources citées (ameli.fr, ANSM). **Aucun professionnel de santé ne les a validés.**
- Le modèle de langage local ne fait que reformuler, en 7 à 8 secondes sur le PC d'essai. Pour comprendre des questions, il inventait trop : cette fonction est désactivée (`LLM_LOCAL.md`).
- Un refus d'inscription laisse deviner qu'une adresse est déjà utilisée (pas d'e-mail de confirmation).
- Application Android légère (`MOBILE.md`) : elle affiche le MediScan du PC, qui doit rester allumé sur le même réseau.

## Lancer et tester (Windows, PowerShell)

```powershell
cd frontend; npm install; npm run build; cd ..\backend
..\venv\Scripts\python.exe -m uvicorn app.main:app
```
Puis ouvrir <http://127.0.0.1:8000/web/>. Tests : `..\venv\Scripts\python.exe -m pytest -q` dans `backend`, `npm test` dans `frontend`.
