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

    cors_origins: str = "http://localhost:5173,http://localhost:3000"   # séparés par des virgules ; vide = aucun

    warmup_models: bool = True                         # charge EasyOCR/TrOCR en arrière-plan au démarrage (1er scan rapide)

    max_upload_bytes: int = 8 * 1024 * 1024
    max_pdf_pages: int = 5
    allow_anonymous_scan: bool = True                  # garde la démo /app/ qui scanne sans compte (rien n'est stocké)

    # Sources de référence pour proposer des médicaments absents du catalogue (fichiers ouverts, lus en local).
    bdpm_dir: str = ""        # dossier contenant CIS_bdpm.txt et CIS_COMPO_bdpm.txt (voir docs/CATALOGUE.md)

    # Enrichissement périodique depuis les sources externes (RxNorm, openFDA…). 0 = désactivé (aucune requête réseau automatique).
    enrich_interval_hours: int = 0
    enrich_batch: int = 20                             # substances traitées à chaque passage

    # Chatbot : "none" = réponse extractive sans LLM ; "anthropic" ou "openai" (API compatible)
    llm_provider: str = "none"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_s: float = 30.0

    emergency_text: str = (
        "En cas d'urgence, appelez immédiatement les secours "
        "(SAMU 190 en Tunisie, 15 en France, 112 en Europe)."
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    if not s.jwt_secret:
        if s.env == "production":
            raise RuntimeError("JWT_SECRET est obligatoire en production.")
        s.jwt_secret = secrets.token_urlsafe(48)
        log.warning("JWT_SECRET absent : secret aléatoire généré (les sessions sautent au redémarrage).")
    return s
