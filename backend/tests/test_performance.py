"""Garde-fous de performance : index en cache, graphe plafonné, durées exposées, préchargement sans effet de bord."""
from conftest import add_meds

from app import models
from app.ai.chatbot import rag_service
from app.database import SessionLocal
from app.services import catalog, ocr_engines

START = "2026-12-14"


def _queries(engine):
    from sqlalchemy import event
    box = {"n": 0}

    def count(*_a, **_k):
        box["n"] += 1
    event.listen(engine, "before_cursor_execute", count)
    return box, lambda: event.remove(engine, "before_cursor_execute", count)


def test_index_partage_reutilise_et_reconstruit_si_la_base_change(client):
    with SessionLocal() as db:
        first = rag_service.shared_index(db)
        assert rag_service.shared_index(db) is first            # pas de reconstruction à chaque question
        db.add(models.Drug(brand_name="ZZTest 10mg", dci="zztestine", strength="10mg", form="comprimé"))
        db.commit()
        assert rag_service.shared_index(db) is not first        # un médicament ajouté invalide l'index
        top = rag_service.retrieve(db, db.query(models.User).first() or models.User(id=0), "ZZTest", k=1)
        assert top and top[0].meta["drug_name"] == "ZZTest 10mg"


def test_chat_nutilise_plus_qu_une_poignee_de_requetes(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", START)])
    cid = client.post("/chat/conversations", headers=auth).json()["id"]
    client.post(f"/chat/conversations/{cid}/messages", headers=auth, json={"content": "Explique mon traitement"})
    from app.database import engine
    box, stop = _queries(engine)
    try:
        r = client.post(f"/chat/conversations/{cid}/messages", headers=auth, json={"content": "Quelles sont les interactions de mon traitement ?"})
    finally:
        stop()
    assert r.status_code == 200
    assert box["n"] <= 14, box["n"]    # avant : 16 requêtes avec seulement 12 médicaments, et davantage avec une grosse base


def test_mes_medicaments_n_affiche_pas_d_interaction_hors_sujet(client, auth):
    add_meds(client, auth, [("Doliprane 1000mg", "1 comprimé", "3 fois/jour", "5 jours", START)])
    cid = client.post("/chat/conversations", headers=auth).json()["id"]
    m = client.post(f"/chat/conversations/{cid}/messages", headers=auth,
                    json={"content": "Quelles sont les interactions de mes médicaments ?"}).json()
    for s in m["sources"]:
        if s["kind"] == "interaction":
            assert "paracétamol" in (s["text"] + str(s.get("meta", ""))).lower()


def test_recherche_catalogue_cache_suit_les_ajouts(client):
    with SessionLocal() as db:
        assert not catalog.search(db, "QQNouveau")
        db.add(models.Drug(brand_name="QQNouveau 5mg", dci="qqnouvine", strength="5mg", form="comprimé"))
        db.commit()
        assert [d.brand_name for d in catalog.search(db, "qqnouveau")] == ["QQNouveau 5mg"]
        assert catalog.search(db, "QQNOUVINE")[0].dci == "qqnouvine"       # casse et accents ignorés comme avant


def test_graphe_toute_la_base_est_plafonne_et_garde_les_majeures(client, auth):
    full = client.get("/interactions/graph?scope=all&limit=5000", headers=auth).json()
    small = client.get("/interactions/graph?scope=all&limit=10", headers=auth).json()
    assert len(small["edges"]) == 10 and small["truncated"] is True and small["total_edges"] == len(full["edges"])
    assert full["truncated"] is False
    majeures_total = sum(e["severity"] == "majeure" for e in full["edges"])
    assert sum(e["severity"] == "majeure" for e in small["edges"]) == min(10, majeures_total)
    assert {e["source"] for e in small["edges"]} | {e["target"] for e in small["edges"]} == {n["id"] for n in small["nodes"]}


def test_graphe_mes_medicaments_jamais_tronque(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", START),
                            ("Advil 400mg", "1 comprimé", "2 fois/jour", "7 jours", START)])
    g = client.get("/interactions/graph?scope=mine&limit=10", headers=auth).json()
    assert g["edges"] and g["truncated"] is False


def test_entete_duree_et_etat_des_modeles(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.headers["X-Process-Time-Ms"].isdigit()
    assert r.json()["models"]["state"] in {"disabled", "loading", "ready", "partial"}


def test_prechargement_isole_les_echecs(monkeypatch):
    monkeypatch.setattr(ocr_engines, "get_reader", lambda: (_ for _ in ()).throw(ImportError("pas d'easyocr")))
    monkeypatch.setattr(ocr_engines.ml, "has_ocr", lambda: False)
    monkeypatch.setattr(ocr_engines.ml, "has_ner", lambda: False)
    ocr_engines.warm_up()
    assert ocr_engines.warmup["state"] == "partial" and ocr_engines.warmup["easyocr"] is False


def test_durees_par_etape_dans_le_scan(client, auth, scan):
    got = client.get(f"/scans/{scan['id']}", headers=auth).json()
    stages = {t["stage"] for t in got["timings"]}
    assert {"quality", "prepare", "enhance", "ocr", "extraction"} <= stages
    assert all(isinstance(t["duration_ms"], int) for t in got["timings"])
