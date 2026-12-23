#!/usr/bin/env bash
# Construit mediscan.apk sans Android Studio (Ubuntu ou WSL) :
#   sudo apt install aapt apksigner zipalign dalvik-exchange libandroid-23-java default-jdk-headless
# Clé de signature : MEDISCAN_CLE (fichier .jks) et MEDISCAN_MDP. Sans elles, une clé locale est créée dans ~/.mediscan. Ne jamais mettre la clé
# dans le dépôt : pour mettre à jour l'application sur un téléphone, il faut signer avec la même.
set -euo pipefail
cd "$(dirname "$0")"
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
CLE=${MEDISCAN_CLE:-$HOME/.mediscan/mediscan.jks}; export MEDISCAN_MDP=${MEDISCAN_MDP:-mediscan-local}
rm -rf build && mkdir -p build/gen build/classes build/test
aapt package -f -m -J build/gen -M AndroidManifest.xml -S res -I "$JAR"
javac -nowarn -Xlint:-options -encoding UTF-8 -source 8 -target 8 -bootclasspath "$JAR" -d build/classes $(find src build/gen -name '*.java')
javac -encoding UTF-8 -d build/test src/tn/mediscan/app/Adresse.java tests/AdresseTest.java && java -cp build/test tn.mediscan.app.AdresseTest
dalvik-exchange --dex --min-sdk-version=24 --output=build/classes.dex build/classes
aapt package -f -M AndroidManifest.xml -S res -I "$JAR" -F build/brut.apk
(cd build && aapt add brut.apk classes.dex >/dev/null)
zipalign -f -p 4 build/brut.apk build/aligne.apk
if [ ! -f "$CLE" ]; then mkdir -p "$(dirname "$CLE")"; keytool -genkeypair -keystore "$CLE" -alias mediscan -keyalg RSA -keysize 3072 -validity 10000 -storepass "$MEDISCAN_MDP" -keypass "$MEDISCAN_MDP" -dname "CN=MediScan"; fi
apksigner sign --ks "$CLE" --ks-key-alias mediscan --ks-pass env:MEDISCAN_MDP --out build/mediscan.apk build/aligne.apk
apksigner verify --min-sdk-version 24 build/mediscan.apk && ls -l build/mediscan.apk
