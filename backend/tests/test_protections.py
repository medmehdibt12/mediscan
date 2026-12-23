"""Protections de l'application : essais de connexion, images géantes, en-têtes de sécurité, clé secrète en production."""
import io
import struct
import threading
import time
import zlib

import pytest
from conftest import png_bytes, register
from fastapi import HTTPException
from PIL import Image

from app.core import config, entetes
from app.core.limiteur import Limiteur, connexions
from app.main import STATIC_DIR
from app.services import upload

BON, FAUX = "motdepasse1", "faux-faux-1"


def _login(client, mdp, email="a@test.fr"):
    return client.post("/auth/login", json={"email": email, "password": mdp})


# ---------------------------------------------------------------- essais de connexion
def test_blocage_apres_5_echecs_meme_avec_le_bon_mot_de_passe(client):
    register(client)
    assert [_login(client, FAUX).status_code for _ in range(5)] == [401] * 5
    r = _login(client, BON)
    assert r.status_code == 429 and "Réessayez dans 15 minutes" in r.json()["detail"] and 0 < int(r.headers["Retry-After"]) <= 900
    assert _login(client, FAUX, "A@TEST.fr").status_code == 429            # changer la casse ne contourne rien


def test_un_autre_compte_n_est_pas_bloque(client):
    register(client)
    register(client, "b@test.fr")
    for _ in range(6):
        _login(client, FAUX)
    assert _login(client, BON, "b@test.fr").status_code == 200


def test_une_connexion_reussie_remet_le_compteur_a_zero(client):
    register(client)
    for _ in range(4):
        _login(client, FAUX)
    assert _login(client, BON).status_code == 200
    assert [_login(client, FAUX).status_code for _ in range(5)] == [401] * 5


def test_compte_inconnu_limite_de_la_meme_facon(client):
    """Sinon le blocage lui-même révélerait quels comptes existent."""
    assert [_login(client, FAUX, "z@test.fr").status_code for _ in range(6)] == [401] * 5 + [429]


def test_limite_par_adresse_tous_comptes_confondus(client, monkeypatch):
    monkeypatch.setattr(config.get_settings(), "login_max_attempts_ip", 8)
    codes = [_login(client, FAUX, f"u{i}@test.fr").status_code for i in range(9)]
    assert codes == [401] * 8 + [429]


def test_connexions_reussies_non_comptees_par_adresse(client, monkeypatch):
    register(client)
    monkeypatch.setattr(config.get_settings(), "login_max_attempts_ip", 3)
    assert all(_login(client, BON).status_code == 200 for _ in range(6))


def test_limiteur_fenetre_glissante():
    t = [0.0]
    li = Limiteur(horloge=lambda: t[0])
    assert [li.reserver("k", 2, 60) for _ in range(2)] == [0, 0]
    assert li.reserver("k", 2, 60) == 60
    t[0] = 59.0
    assert li.reserver("k", 2, 60) == 1                                    # un essai refusé n'allonge pas l'attente
    t[0] = 60.0
    assert li.reserver("k", 2, 60) == 0


def test_limiteur_requetes_simultanees():
    li, ok = Limiteur(), []
    ts = [threading.Thread(target=lambda: ok.append(li.reserver("k", 5, 60) == 0)) for _ in range(40)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sum(ok) == 5


def test_limiteur_memoire_bornee():
    li = Limiteur(cles_max=100)
    for i in range(1000):
        li.reserver(f"k{i}", 5, 60)
    assert len(li._essais) <= 100


# ---------------------------------------------------------------- images géantes
def _png_geant(w, h) -> bytes:
    """PNG valide de quelques octets qui annonce w x h pixels."""
    bloc = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(b"\0" * 1000)) + bloc(b"IEND", b""))


@pytest.mark.parametrize("dims", [(10_000, 10_000), (30_000, 30_000), (60_000, 1_001)])
def test_image_geante_refusee_sans_etre_decodee(client, auth, monkeypatch, dims):
    def interdit(*_):
        raise AssertionError("l'image ne doit pas être décodée")
    monkeypatch.setattr(upload.cv2, "imdecode", interdit)
    t0 = time.perf_counter()
    r = client.post("/scans", files={"file": ("x.png", _png_geant(*dims), "image/png")}, headers=auth)
    assert r.status_code == 413 and "trop grande" in r.json()["detail"] and time.perf_counter() - t0 < 2


def test_photo_de_telephone_acceptee(monkeypatch):
    buf = io.BytesIO()
    Image.new("L", (8160, 6120), 255).save(buf, "PNG")                     # 50 millions de pixels
    upload._check_pixels(buf.getvalue(), config.get_settings().max_image_pixels)


def test_image_ordinaire_et_corrompue(client, auth, fake_ocr):
    assert client.post("/scans", files={"file": ("x.png", png_bytes(), "image/png")}, headers=auth).status_code == 201
    r = client.post("/scans", files={"file": ("x.png", b"\x89PNG\r\n\x1a\n" + b"x" * 50, "image/png")}, headers=auth)
    assert r.status_code == 400


def test_page_de_pdf_geante_refusee():
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    doc.new_page(width=14_000, height=14_000)
    with pytest.raises(HTTPException) as e:
        upload._pdf_pages(doc.tobytes(), 5, 60_000_000)
    assert e.value.status_code == 413
    doc = fitz.open()
    doc.new_page()                                                         # A4
    assert len(upload._pdf_pages(doc.tobytes(), 5, 60_000_000)) == 1


# ---------------------------------------------------------------- en-têtes
@pytest.mark.parametrize("chemin", ["/health", "/app/", "/auth/me", "/inexistant"])
def test_en_tetes_sur_toutes_les_reponses(client, chemin):
    h = client.get(chemin).headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY" and h["Referrer-Policy"] == "no-referrer"
    csp = h["Content-Security-Policy"]
    script = next(d for d in csp.split("; ") if d.startswith("script-src"))
    assert "'unsafe-inline'" not in script and "'unsafe-eval'" not in script and "frame-ancestors 'none'" in csp
    assert "Strict-Transport-Security" not in h                            # seulement en production, derrière HTTPS


def test_script_de_la_demo_autorise_par_son_empreinte(client):
    e = entetes.empreintes_scripts(STATIC_DIR / "index.html")
    assert e and all(x in client.get("/app/").headers["Content-Security-Policy"] for x in e)


def test_documentation_toujours_utilisable(client):
    assert "Content-Security-Policy" not in client.get("/docs").headers


def test_donnees_personnelles_jamais_en_cache(client, auth):
    assert client.get("/medications", headers=auth).headers["Cache-Control"] == "no-store"
    assert _login(client, BON).headers["Cache-Control"] == "no-store"


# ---------------------------------------------------------------- clé secrète
@pytest.fixture
def demarrer(monkeypatch):
    def f(env, cle):
        monkeypatch.setenv("ENV", env)
        monkeypatch.setenv("JWT_SECRET", cle)
        return config.get_settings.__wrapped__()
    return f


@pytest.mark.parametrize("env", ["production", "Production", " PROD "])
@pytest.mark.parametrize("cle", ["", "xK7", "a" * 64, "changez-moi-changez-moi-changez-moi-123", "x7Kd92mQpL0vB3nR8sT1wY5zC4hF6jG"])
def test_production_refuse_une_cle_faible(demarrer, env, cle):
    with pytest.raises(RuntimeError, match="JWT_SECRET") as e:
        demarrer(env, cle)
    assert not cle or cle not in str(e.value)                              # la clé n'apparaît jamais dans le message


def test_production_accepte_une_cle_forte(demarrer):
    import secrets
    assert demarrer("production", secrets.token_urlsafe(48)).env == "production"


def test_developpement_avertit_seulement(demarrer, caplog):
    assert demarrer("dev", "xK7").jwt_secret == "xK7"
    assert "refusée en production" in caplog.text and "xK7" not in caplog.text


def test_compteurs_isoles_entre_les_tests():
    assert not connexions._essais
