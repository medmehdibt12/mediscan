"""En-têtes de sécurité ajoutés à toutes les réponses."""
import base64
import hashlib
import re
from pathlib import Path

PERMISSIONS = "camera=(self), microphone=(), geolocation=(), payment=(), usb=()"
# Pages de documentation de FastAPI : elles chargent Swagger / ReDoc depuis un CDN et un script en ligne.
DOCS = ("/docs", "/redoc")


def empreintes_scripts(page: Path) -> list[str]:
    """Empreintes CSP des scripts écrits dans une page : eux seuls sont autorisés, pas un script injecté."""
    if not page.is_file():
        return []
    html = page.read_bytes().decode("utf-8").replace("\r\n", "\n")      # le navigateur normalise les fins de ligne avant de calculer
    return ["'sha256-" + base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode() + "'"
            for s in re.findall(r"<script>(.*?)</script>", html, re.S)]


def politique(scripts=()) -> str:
    return "; ".join([
        "default-src 'self'",
        " ".join(["script-src 'self'", *scripts]),
        "style-src 'self' 'unsafe-inline'",                 # animations de l'interface : styles posés sur les éléments
        "img-src 'self' data: blob:",                       # aperçu local de l'ordonnance
        "connect-src 'self'",
        "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'",
    ])


def ajouter(reponse, chemin: str, csp: str, authentifiee: bool, https: bool) -> None:
    h = reponse.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Permissions-Policy"] = PERMISSIONS
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    if not chemin.startswith(DOCS):
        h["Content-Security-Policy"] = csp
    if authentifiee or chemin.startswith("/auth/"):
        h["Cache-Control"] = "no-store"                     # données de santé et jetons : jamais gardés en cache
    if https:
        h["Strict-Transport-Security"] = "max-age=31536000"
