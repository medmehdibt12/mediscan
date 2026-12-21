"""Application web : servie sur /web/, avec retour sur index.html pour les liens directs, sans masquer les vrais 404."""
import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture()
def web(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>spa</title><div id=root></div>")
    (tmp_path / "assets" / "a.js").write_text("console.log(1)")
    app = main.FastAPI()
    app.mount("/web", main.SPAFiles(directory=tmp_path, html=True))
    return TestClient(app)


def test_index_et_actifs(web):
    assert "spa" in web.get("/web/").text
    assert web.get("/web/assets/a.js").status_code == 200


def test_lien_direct_vers_une_page_de_l_application(web):
    r = web.get("/web/app/scanner")
    assert r.status_code == 200 and "spa" in r.text


def test_un_actif_manquant_reste_un_404(web):
    assert web.get("/web/assets/absent.js").status_code == 404


def test_racine_redirige_vers_la_demo_sans_build(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "WEB_DIR", tmp_path / "nope")
    r = TestClient(main.app).get("/", follow_redirects=False)
    assert r.headers["location"] == "/app/"


def test_racine_redirige_vers_l_application_si_construite(monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("x")
    monkeypatch.setattr(main, "WEB_DIR", tmp_path)
    r = TestClient(main.app).get("/", follow_redirects=False)
    assert r.headers["location"] == "/web/"
