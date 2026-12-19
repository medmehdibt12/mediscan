import time

import jwt
import pytest

from app.core import security
from app.core.config import get_settings


def test_hash_et_verification():
    h = security.hash_password("motdepasse1")
    assert h != "motdepasse1" and security.verify_password("motdepasse1", h)
    assert not security.verify_password("autre", h)


def test_mot_de_passe_trop_long_refuse():
    with pytest.raises(ValueError):
        security.hash_password("x" * 73)
    assert not security.verify_password("x" * 73, security.hash_password("x" * 72))


def test_jeton_valide_invalide_expire():
    tok = security.create_access_token(42)
    assert security.decode_access_token(tok) == 42
    assert security.decode_access_token(tok + "x") is None
    assert security.decode_access_token("n'importe quoi") is None
    s = get_settings()
    expired = jwt.encode({"sub": "42", "exp": int(time.time()) - 10}, s.jwt_secret, algorithm=s.jwt_algorithm)
    assert security.decode_access_token(expired) is None
    forged = jwt.encode({"sub": "42", "exp": int(time.time()) + 999}, "autre-secret", algorithm="HS256")
    assert security.decode_access_token(forged) is None
