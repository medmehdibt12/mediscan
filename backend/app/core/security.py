"""Mots de passe (bcrypt) et jetons d'accès (JWT)."""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import get_settings

MAX_PASSWORD_BYTES = 72  # limite de bcrypt


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("mot de passe trop long (72 octets maximum)")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, hashed.encode("ascii"))
    except ValueError:
        return False


# Comparé quand l'e-mail est inconnu, pour que la réponse prenne le même temps (sinon la durée révèle les comptes existants).
DUMMY_HASH = hash_password("compte-inexistant")


def create_access_token(user_id: int) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def decode_access_token(token: str) -> int | None:
    """Renvoie l'id utilisateur, ou None si le jeton est invalide ou expiré."""
    s = get_settings()
    try:
        data = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
        return int(data["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
