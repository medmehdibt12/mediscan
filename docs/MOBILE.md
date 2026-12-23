# MediScan sur téléphone

La lecture d'ordonnance et l'IA tournent sur le PC. Le téléphone s'y connecte par le réseau local : **le PC doit être allumé et MediScan lancé.**

## Sur le PC

Depuis `backend` : `..\\venv\\Scripts\\python.exe tools\\lancer_mobile.py`. L'adresse à utiliser s'affiche. Accepter la demande de Windows pour les réseaux privés.

Sans Wi-Fi commun, ou si le Wi-Fi isole les appareils (école, hôtel) : activer « Point d'accès mobile » dans les paramètres de Windows et y connecter le téléphone.

## Sur le téléphone

- **Android, application :** installer `mediscan.apk`, écrire l'adresse du PC. La photo d'ordonnance passe par l'appareil photo du téléphone, reste dans l'espace
  privé de l'application et est effacée à sa fermeture ou à la photo suivante ; elle n'entre pas dans la galerie.
- **iPhone ou tout navigateur :** ouvrir `http://ADRESSE:8000/web/`. Sur iPhone : Partager, puis « Sur l'écran d'accueil ».

## Construire l'application

`mobile/android/construire.sh` (Ubuntu ou WSL, sans Android Studio). Une seule activité, aucune bibliothèque externe, une seule autorisation (Internet).
La clé de signature reste hors du dépôt.

## Limites

- Échanges **non chiffrés** (HTTP) entre le téléphone et le PC : réseau de confiance seulement. L'application refuse une adresse publique sans HTTPS.
- Pas d'utilisation hors ligne, pas de notification quand l'application est fermée, pas d'export des données dans l'application.
- L'APK est vérifié (format, signature, contrôle des adresses) et le site a été essayé dans Chrome aux dimensions d'un téléphone. Premier essai
  sur un vrai téléphone le 23/12/2026 : connexion et pages correctes, mais la photo était perdue quand Android fermait l'application pendant la prise de vue.
  Corrigé dans la version 1.1 (la photo est gardée puis remise au scanner).
