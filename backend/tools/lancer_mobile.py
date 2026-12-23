"""Lance MediScan pour ce PC ET pour les téléphones du même réseau, puis affiche l'adresse à écrire sur le téléphone.

    ..\\venv\\Scripts\\python.exe tools\\lancer_mobile.py        (depuis le dossier backend)

À utiliser sur un réseau de confiance (Wi-Fi de la maison, partage de connexion du PC) : les échanges ne sont pas chiffrés. `uvicorn app.main:app` seul
reste réservé à ce PC."""
import argparse
import ipaddress
import os
import socket
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
LOCAUX = [ipaddress.ip_network(r) for r in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]


def locale(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return a.version == 4 and any(a in r for r in LOCAUX)


def adresses() -> list[str]:
    """Adresses de ce PC sur le réseau local, la carte qui mène à Internet d'abord. Aucun paquet n'est envoyé."""
    trouvees = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            trouvees.append(s.getsockname()[0])
        except OSError:
            pass
    try:
        trouvees += [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(trouvees) if locale(ip)]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8000)
    port = p.parse_args().port
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    if not (BACKEND.parent / "frontend" / "dist" / "index.html").is_file():
        print("L'interface n'est pas construite : lancez `npm run build` dans le dossier frontend.")
        raise SystemExit(1)
    ips = adresses()
    print("\n" + "=" * 64)
    if ips:
        print("  Sur le téléphone, écrivez cette adresse :\n")
        for n, ip in enumerate(ips):
            print(f"     Application Android : {ip}" + ("" if port == 8000 else f":{port}") + ("" if n == 0 else "   (à essayer si la première échoue)"))
            print(f"     Navigateur          : http://{ip}:{port}/web/\n")
        print("  Si Windows demande une autorisation, acceptez pour les réseaux PRIVÉS.")
    else:
        print("  Aucun réseau local trouvé : connectez le PC au Wi-Fi ou activez son point d'accès mobile.")
    print("  Pour arrêter : Ctrl+C\n" + "=" * 64 + "\n", flush=True)
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
