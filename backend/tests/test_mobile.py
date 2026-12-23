"""Version mobile : adresse affichée au lancement, et fichiers dont le téléphone a besoin."""
import json
import re
from pathlib import Path

from tools import lancer_mobile

RACINE = Path(__file__).resolve().parent.parent.parent


def test_seules_les_adresses_du_reseau_local_sont_proposees(monkeypatch):
    assert [ip for ip in ("192.168.1.5", "10.0.0.2", "172.20.1.1", "8.8.8.8", "127.0.0.1", "172.32.0.1", "169.254.3.4") if lancer_mobile.locale(ip)] == ["192.168.1.5", "10.0.0.2", "172.20.1.1"]
    monkeypatch.setattr(lancer_mobile.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("127.0.0.1", 0)), (0, 0, 0, "", ("192.168.137.1", 0)), (0, 0, 0, "", ("192.168.137.1", 0))])
    ips = lancer_mobile.adresses()
    assert "127.0.0.1" not in ips and ips.count("192.168.137.1") == 1


def test_le_manifeste_pointe_vers_des_icones_presentes():
    public = RACINE / "frontend" / "public"
    m = json.loads((public / "manifest.json").read_text(encoding="utf-8"))
    assert m["start_url"].startswith(m["scope"]) and m["display"] == "standalone"
    assert all((public / i["src"].removeprefix("/web/")).is_file() for i in m["icons"]) and (public / "icone-180.png").is_file()


def test_application_android_prudente():
    """Une seule autorisation, pas de sauvegarde dans le cloud, aucune passerelle JavaScript, et la réponse attendue de /health."""
    a = RACINE / "mobile" / "android"
    manifeste = (a / "AndroidManifest.xml").read_text(encoding="utf-8")
    code = (a / "src/tn/mediscan/app/MainActivity.java").read_text(encoding="utf-8")
    assert re.findall(r'uses-permission android:name="([^"]+)"', manifeste) == ["android.permission.INTERNET"]
    assert 'android:allowBackup="false"' in manifeste and "addJavascriptInterface" not in code and "setAllowFileAccess(false)" in code


def test_health_reconnu_par_l_application(client):
    r = client.get("/health")
    assert r.status_code == 200 and '"status":"ok"' in r.text.replace(" ", "")[:8192]


def test_la_photo_survit_a_la_fermeture_par_android():
    """Défaut vu sur un vrai téléphone le 23/12/2026 : Android fermait l'application pendant la photo, et elle revenait à l'accueil sans rien envoyer."""
    code = (RACINE / "mobile/android/src/tn/mediscan/app/MainActivity.java").read_text(encoding="utf-8")
    assert "if (etat == null) PhotoProvider.effacer(this)" in code and "if (isFinishing()) PhotoProvider.effacer(this)" in code
    assert "/android/photo" in code and "/android/photo" in (RACINE / "frontend/src/lib/mobile.ts").read_text(encoding="utf-8")


def test_le_pc_ne_sert_pas_l_adresse_reservee_a_l_application(client):
    assert client.get("/android/photo").status_code == 404
