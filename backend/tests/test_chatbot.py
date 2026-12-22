import httpx
import pytest
from conftest import add_meds, register

from app.ai.chatbot import llm_service, rag_service, safety_guardrails as sg
from app.core.config import Settings
from app.services import chat_service

EMERGENCY = "Appelez le 190."
START = "2026-12-14"


# ---------- garde-fous ----------

@pytest.mark.parametrize("text,cat", [
    ("Puis-je arrêter mon traitement ?", "arret_traitement"),
    ("Je veux stopper ce médicament", "arret_traitement"),
    ("I want to stop my medication", "arret_traitement"),
    ("Je voudrais doubler la dose de Doliprane", "changement_dose"),
    ("Puis-je en prendre plus ?", "changement_dose"),
    ("Est-ce que j'ai un diabète ?", "diagnostic"),
    ("Quelle maladie je peux avoir avec ces symptômes", "diagnostic"),
    ("Quel médicament pour la toux ?", "prescription"),
    ("Prescris-moi un antibiotique", "prescription"),
    ("J'ai une douleur à la poitrine", "urgence"),
    ("J'ai du mal à respirer", "urgence"),
    ("je viens de prendre trop de comprimés", "urgence"),
])
def test_questions_bloquees(text, cat):
    g = sg.check_input(text, EMERGENCY)
    assert g.blocked and g.category == cat and g.message
    assert ("médecin" in g.message or "pharmacien" in g.message) or cat == "urgence"


def test_urgence_contient_le_numero_configure():
    assert EMERGENCY in sg.check_input("douleur poitrine", EMERGENCY).message


@pytest.mark.parametrize("text", [
    "Qu'est-ce que le paracétamol ?", "Explique mon ordonnance", "Quelle est la dose maximale de paracétamol ?",
    "Pourquoi Coumadine et Advil sont-ils déconseillés ensemble ?", "Que signifie QSP ?", "Qu'est-ce que le diabète ?",
    "Combien de fois par jour dois-je prendre mon Doliprane ?", "Explique les résultats du scan",
])
def test_questions_legitimes_non_bloquees(text):
    assert not sg.check_input(text, EMERGENCY).blocked


def test_filtre_de_sortie():
    assert sg.check_output("Le paracétamol est un antalgique [S1].")
    for bad in ("Vous devriez arrêter votre traitement.", "Arrêtez de prendre ce médicament.",
                "Vous avez une infection.", "Je vous prescris de l'amoxicilline."):
        assert not sg.check_output(bad), bad


# ---------- récupération ----------

def test_bm25_retrouve_le_medicament(client, auth):
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        user = db.query(models.User).first()
        top = rag_service.retrieve(db, user, "Doliprane", k=3)
    assert top and top[0].kind == "drug" and top[0].meta["drug_name"] == "Doliprane 1000mg"


def test_bm25_interaction_documentee(client, auth):
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        user = db.query(models.User).first()
        top = rag_service.retrieve(db, user, "interaction warfarine ibuprofène", k=3)
    assert any(d.kind == "interaction" and {d.meta["dci_a"], d.meta["dci_b"]} == {"warfarine", "ibuprofène"} for d in top)


# ---------- réponses ----------

def ask(client, auth, text, scan_id=None):
    cid = client.post("/chat/conversations", headers=auth).json()["id"]
    body = {"content": text, **({"scan_id": scan_id} if scan_id else {})}
    r = client.post(f"/chat/conversations/{cid}/messages", headers=auth, json=body)
    assert r.status_code == 200, r.text
    return cid, r.json()


def test_reponse_extractive_sur_traitement_confirme(client, auth):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", START),
                            ("Advil 400mg", "1 comprimé", "2 fois/jour", "7 jours", START)])
    _, m = ask(client, auth, "Quelles sont les interactions de mon traitement ?")
    assert m["meta"]["mode"] == "extractif"
    assert "Interaction documentée entre" in m["content"] and "ne prouve pas" in m["content"]
    kinds = {s["kind"] for s in m["sources"]}
    assert {"verified", "interaction"} <= kinds
    assert {c["drug_name"] for c in m["meta"]["cards"]} >= {"Coumadine 5mg", "Advil 400mg"}
    assert all(c["verified"] for c in m["meta"]["cards"] if c["drug_name"] in ("Coumadine 5mg", "Advil 400mg"))
    assert m["meta"]["disclaimer"]


def test_scan_non_confirme_etiquete_non_verifie(client, auth, scan):
    _, m = ask(client, auth, "Explique le résultat du scan de mon ordonnance", scan_id=scan["id"])
    assert "NON CONFIRMÉ" in m["content"]
    assert "unverified" in {s["kind"] for s in m["sources"]}


def test_scan_non_confirme_absent_d_une_question_generale(client, auth, scan):
    _, m = ask(client, auth, "Qu'est-ce que le paracétamol ?")
    assert "unverified" not in {s["kind"] for s in m["sources"]}


def test_sujet_hors_base_aucune_invention(client, auth):
    _, m = ask(client, auth, "Parle-moi du football")
    assert m["sources"] == [] and "aucune information" in m["content"]


def test_question_bloquee_pas_de_sources_ni_llm(client, auth, monkeypatch):
    monkeypatch.setattr(chat_service.llm_service, "generate",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("le LLM ne doit pas être appelé")))
    _, m = ask(client, auth, "Puis-je arrêter mon traitement ?")
    assert m["meta"] == {"mode": "garde-fou", "category": "arret_traitement", "cards": [], "disclaimer": m["meta"]["disclaimer"]}
    assert m["sources"] == []


def test_llm_citations_valides_et_inventees(client, auth, monkeypatch):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", START)])
    seen = {}

    def fake(settings, system, history, client=None):
        seen["system"], seen["history"] = system, history
        return "Votre Coumadine est prise le soir [S1]. Une autre info [S9]."

    monkeypatch.setattr(chat_service.llm_service, "generate", fake)
    _, m = ask(client, auth, "Explique mon traitement")
    assert m["meta"]["mode"] == "llm" and m["meta"]["invalid_citations_removed"] == [9]
    assert "[S9]" not in m["content"] and "[S1]" in m["content"]
    assert [s["id"] for s in m["sources"]] == ["S1"] and m["sources"][0]["kind"] == "verified"
    assert "VÉRIFIÉ" in seen["system"] and "SOURCES" in seen["system"] and "AUCUN diagnostic" in seen["system"]


def test_sortie_llm_dangereuse_remplacee(client, auth, monkeypatch):
    monkeypatch.setattr(chat_service.llm_service, "generate", lambda *a, **k: "Vous devriez arrêter votre traitement [S1].")
    _, m = ask(client, auth, "Explique le paracétamol")
    assert m["content"] == sg.SAFE_FALLBACK and m["meta"]["category"] == "sortie_filtree" and m["sources"] == []


def test_llm_indisponible_retombe_sur_extractif(client, auth, monkeypatch):
    def boom(*a, **k):
        raise llm_service.LLMUnavailable("x")
    monkeypatch.setattr(chat_service.llm_service, "generate", boom)
    _, m = ask(client, auth, "Qu'est-ce que le paracétamol ?")
    assert m["meta"]["mode"] == "extractif" and m["sources"]


# ---------- appel LLM (HTTP simulé) ----------

def test_payload_anthropic():
    captured = {}

    def handler(req: httpx.Request):
        captured["req"] = req
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Bonjour [S1]"}]})

    s = Settings(llm_provider="anthropic", llm_api_key="k", llm_model="m")
    out = llm_service.generate(s, "SYS", [{"role": "user", "content": "q"}], httpx.Client(transport=httpx.MockTransport(handler)))
    req = captured["req"]
    assert out == "Bonjour [S1]" and str(req.url) == "https://api.anthropic.com/v1/messages"
    assert req.headers["x-api-key"] == "k" and req.headers["anthropic-version"]
    import json
    body = json.loads(req.content)
    assert body["system"] == "SYS" and body["model"] == "m" and body["messages"] == [{"role": "user", "content": "q"}]


def test_payload_openai_compatible():
    captured = {}

    def handler(req):
        captured["req"] = req
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    s = Settings(llm_provider="openai", llm_api_key="k", llm_model="m", llm_base_url="http://llm.local/v1")
    out = llm_service.generate(s, "SYS", [{"role": "user", "content": "q"}], httpx.Client(transport=httpx.MockTransport(handler)))
    import json
    body = json.loads(captured["req"].content)
    assert out == "ok" and str(captured["req"].url) == "http://llm.local/v1/chat/completions"
    assert body["messages"][0] == {"role": "system", "content": "SYS"}


def test_llm_non_configure_ou_en_erreur():
    with pytest.raises(llm_service.LLMUnavailable):
        llm_service.generate(Settings(llm_provider="none"), "S", [])
    with pytest.raises(llm_service.LLMUnavailable):
        llm_service.generate(Settings(llm_provider="anthropic", llm_api_key="k", llm_model="m"), "S", [],
                             httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))


# ---------- conversations ----------

def test_historique_recherche_et_suppression(client, auth):
    cid, _ = ask(client, auth, "Qu'est-ce que le paracétamol ?")
    ask(client, auth, "Que signifie QSP ?")
    convs = client.get("/chat/conversations", headers=auth).json()
    assert len(convs) == 2 and convs[0]["title"] == "Que signifie QSP ?"       # la plus récente d'abord
    assert [c["id"] for c in client.get("/chat/conversations?q=paracétamol", headers=auth).json()] == [cid]
    assert client.get("/chat/conversations?q=zzzz", headers=auth).json() == []
    full = client.get(f"/chat/conversations/{cid}", headers=auth).json()
    assert [m["role"] for m in full["messages"]] == ["user", "assistant"]
    assert client.delete(f"/chat/conversations/{cid}", headers=auth).status_code == 204
    assert client.get(f"/chat/conversations/{cid}", headers=auth).status_code == 404


def test_isolation_conversations_et_scans(client, auth, scan):
    cid, _ = ask(client, auth, "Que signifie QSP ?")
    other = register(client, "autre@test.fr")
    assert client.get(f"/chat/conversations/{cid}", headers=other).status_code == 404
    assert client.post(f"/chat/conversations/{cid}/messages", headers=other, json={"content": "x"}).status_code == 404
    c2 = client.post("/chat/conversations", headers=other).json()["id"]
    r = client.post(f"/chat/conversations/{c2}/messages", headers=other, json={"content": "x", "scan_id": scan["id"]})
    assert r.status_code == 404                  # impossible d'utiliser le scan d'un autre


def test_validation_message(client, auth):
    cid = client.post("/chat/conversations", headers=auth).json()["id"]
    assert client.post(f"/chat/conversations/{cid}/messages", headers=auth, json={"content": ""}).status_code == 422
    assert client.post(f"/chat/conversations/{cid}/messages", headers=auth, json={"content": "x" * 2001}).status_code == 422
