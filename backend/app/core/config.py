"""Configuration centralisée : tout vient de variables d'environnement (voir .env.example)."""
import logging
import secrets
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    env: str = "dev"                                   # "production" : exige un JWT_SECRET explicite
    database_url: str = "sqlite:///./mediscan.db"      # PostgreSQL en production (voir docker-compose)
    auto_create_tables: bool = True                    # dev uniquement ; en production : alembic upgrade head

    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 8

    login_max_attempts: int = 5                        # essais de connexion par compte et par adresse...
    login_max_attempts_ip: int = 50                    # ... et par adresse, tous comptes confondus (réseau partagé : école, cabinet)
    login_window_minutes: int = 15
    register_max_attempts_ip: int = 20                 # créations de compte par adresse (large : une classe entière partage la même)
    register_window_minutes: int = 60

    cors_origins: str = "http://localhost:5173,http://localhost:3000"   # séparés par des virgules ; vide = aucun

    warmup_models: bool = True                         # charge EasyOCR/TrOCR en arrière-plan au démarrage (1er scan rapide)

    max_upload_bytes: int = 8 * 1024 * 1024
    max_pdf_pages: int = 5
    max_image_pixels: int = 60_000_000                 # 8 Mo compressés peuvent en donner des milliers une fois décodés
    allow_anonymous_scan: bool = True                  # garde la démo /app/ qui scanne sans compte (rien n'est stocké)

    # Sources de référence pour proposer des médicaments absents du catalogue (fichiers ouverts, lus en local).
    bdpm_dir: str = ""        # dossier contenant CIS_bdpm.txt et CIS_COMPO_bdpm.txt (voir docs/CATALOGUE.md)

    # Enrichissement périodique depuis les sources externes (RxNorm, openFDA…). 0 = désactivé (aucune requête réseau automatique).
    enrich_interval_hours: int = 0
    enrich_batch: int = 20                             # substances traitées à chaque passage

    # Chatbot : "none" = sans LLM ; "ollama" = modèle local (docs/LLM_LOCAL.md) ; "anthropic" ou "openai" (API compatible) = en ligne
    llm_provider: str = "none"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_s: float = 30.0
    llm_context: int = 4096                            # modèle local : taille du contexte (tient dans 4 Go de mémoire graphique)
    llm_keep_alive: str = "30m"                        # modèle local : libère la mémoire après 30 minutes sans question
    llm_comprehension: bool = False                    # modèle local : réécrire les questions non comprises (peu fiable, docs/LLM_LOCAL.md)

    emergency_text: str = (
        "En cas d'urgence, appelez immédiatement les secours "
        "(SAMU 190 en Tunisie, 15 en France, 112 en Europe)."
    )


JWT_SECRET_MIN = 32        # octets : minimum recommandé pour HS256 (RFC 7518, 3.2)
_EXEMPLES = ("changez", "changeme", "change-me", "secret", "password", "motdepasse")


def weak_secret(valeur: str) -> str | None:
    """Raison pour laquelle cette clé est trop faible, ou None. La valeur n'est jamais renvoyée ni journalisée."""
    if len(valeur.encode("utf-8")) < JWT_SECRET_MIN:
        return f"trop courte (moins de {JWT_SECRET_MIN} caractères)"
    if len(set(valeur)) < 10 or valeur.strip().lower().startswith(_EXEMPLES):
        return "trop prévisible"
    return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.env = s.env.strip().lower()
    if s.env == "prod":                                # sans cela, « prod » ou « Production » désactivait les contrôles en silence
        s.env = "production"
    if not s.jwt_secret:
        if s.env == "production":
            raise RuntimeError("JWT_SECRET est obligatoire en production.")
        s.jwt_secret = secrets.token_urlsafe(48)
        log.warning("JWT_SECRET absent : secret aléatoire généré (les sessions sautent au redémarrage).")
    elif raison := weak_secret(s.jwt_secret):
        aide = 'Générez-en une : python -c "import secrets; print(secrets.token_urlsafe(48))"'
        if s.env == "production":
            raise RuntimeError(f"JWT_SECRET {raison} : refusée en production. {aide}")
        log.warning("JWT_SECRET %s : acceptée en développement, refusée en production. %s", raison, aide)
    return s
