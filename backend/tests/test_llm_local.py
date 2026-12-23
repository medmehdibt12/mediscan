"""Modèle local (Ollama) : branchement, contrôles et repli. Le modèle est simulé ; sa qualité se mesure sur le PC (tools/essai_llm_local.py)."""
import json
from datetime import date

import httpx
import pytest
from conftest import add_meds

from app.ai.chatbot import langues, llm_service
from app.core.config import Settings, get_settings
from app.services import dialogue_service as ds, llm_local

FR, AR = langues.FR, langues.AR
DOLI = "Doliprane 1000mg contient : paracétamol. Famille : antalgiques. En général, ils soulagent la douleur."


@pytest.fixture(autouse=True)
def _sans_pause():
    llm_local._pause["jusqua"] = 0.0
    yield
    llm_local._pause["jusqua"] = 0.0


@pytest.fixture
def modele(monkeypatch):
    """Active le modèle local simulé : `modele(comprendre=…, reformuler=…)`. Renvoie la liste des appels."""
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "ollama")
    monkeypatch.setattr(s, "llm_model", "test")

    def installer(comprendre="", reformuler=""):
        appels = []

        def faux(settings, systeme, messages, client=None, **k):
            appels.append((systeme, messages[-1]["content"], k))
            r = json.dumps({"question": comprendre}) if k.get("schema") else reformuler
            if isinstance(r, Exception):
                raise r
            return r
        monkeypatch.setattr(llm_service, "ollama", faux)
        return appels
    return installer


@pytest.fixture
def dire(client, auth):
    cid = client.post("/chat/conversations", headers=auth).json()["id"]
    return lambda t: client.post(f"/chat/conversations/{cid}/messages", headers=auth, json={"content": t}).json()


def _sans_modele(dire, texte):
    s = get_settings()
    s.llm_provider = "none"
    try:
        return dire(texte)["content"]
    finally:
        s.llm_provider = "ollama"


# ---------------------------------------------------------------- branchement
def _client(reponse, vus=None):
    def h(req):
        if vus is not None:
            vus.append(req)
        return reponse(req) if callable(reponse) else reponse
    return httpx.Client(transport=httpx.MockTransport(h))


def test_appel_ollama_sans_reflexion_et_contexte_borne():
    vus, s = [], Settings(llm_provider="ollama", llm_model="m", llm_base_url="")
    out = llm_service.ollama(s, "SYS", [{"role": "user", "content": "q"}], _client(httpx.Response(200, json={"message": {"content": "<think>je pense</think> Bonjour"}}), vus), schema={"type": "object"})
    corps = json.loads(vus[0].content)
    assert out == "Bonjour" and str(vus[0].url) == "http://127.0.0.1:11434/api/chat"
    assert corps["think"] is False and corps["stream"] is False and corps["options"]["num_ctx"] == 4096 and corps["format"] == {"type": "object"}


@pytest.mark.parametrize("rep", [httpx.Response(404, json={"error": "model not found"}), httpx.Response(200, text="pas du json"), httpx.Response(200, json={"error": "x"})])
def test_ollama_en_erreur_est_une_indisponibilite(rep):
    with pytest.raises(llm_service.LLMUnavailable):
        llm_service.ollama(Settings(llm_provider="ollama", llm_model="m", llm_base_url=""), "S", [], _client(rep))


def test_desactive_par_defaut(dire, monkeypatch):
    assert Settings.model_fields["llm_provider"].default == "none"
    monkeypatch.setattr(llm_service, "ollama", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ne doit pas être appelé")))
    assert "reformule" not in dire("A quoi sert le Doliprane ?")["meta"]


def test_panne_reponse_habituelle_puis_pause(dire, modele):
    attendu = _sans_modele(dire, "A quoi sert le Doliprane ?")
    appels = modele(reformuler=llm_service.LLMUnavailable("éteint"))
    assert dire("A quoi sert le Doliprane ?")["content"] == attendu and len(appels) == 1
    dire("A quoi sert le Doliprane ?")
    assert len(appels) == 1                                                # on n'attend pas un modèle éteint à chaque message


# ---------------------------------------------------------------- reformuler
def test_reformulation_fidele_affichee(dire, modele):
    modele(reformuler="Le Doliprane 1000mg contient du paracétamol. C'est un antalgique : il sert à soulager la douleur.")
    m = dire("A quoi sert le Doliprane ?")
    assert m["content"].startswith("Le Doliprane 1000mg contient du paracétamol") and m["meta"]["reformule"] is True
    assert m["sources"] and m["meta"]["rappel"] in m["content"]             # les sources et le rappel de prudence restent


@pytest.mark.parametrize("texte,raison", [
    ("Le Doliprane contient du paracétamol. Il faut 4 comprimés par jour pour la douleur.", "nombre"),
    ("Le Doliprane contient du paracétamol. Prenez deux comprimés contre la douleur.", "quantite"),
    ("Le Doliprane contient du paracétamol et se prend le soir contre la douleur.", "moment"),
    ("Le Doliprane contient du paracétamol, il est sans danger pour la douleur.", "promesse"),
    ("Le Doliprane contient du paracétamol, il convient aux enfants qui ont une douleur.", "promesse"),
    ("Le Doliprane contient du paracétamol, comme Advil, pour la douleur.", "medicament"),
    ("Le Doliprane contient du paracétamol et soigne aussi l'hypertension et la douleur.", "sante"),
    ("Le Doliprane 对乙酰氨基酚 contient du paracétamol pour la douleur.", "langue"),
    ("دوليبران يحتوي على باراسيتامول ويخفف الألم في الجسم", "langue"),
    ("Oui.", "longueur"),
])
def test_reformulation_infidele_refusee(dire, modele, texte, raison):
    habituel = _sans_modele(dire, "A quoi sert le Doliprane ?")
    modele(reformuler=texte)
    m = dire("A quoi sert le Doliprane ?")
    assert m["content"] == habituel and m["meta"]["reformulation_refusee"] == raison and "reformule" not in m["meta"]


def test_traitement_et_interactions_jamais_reformules(client, auth, dire, modele):
    add_meds(client, auth, [("Coumadine 5mg", "1 comprimé", "le soir", "14 jours", date.today().isoformat()), ("Advil 400mg", "1 comprimé", "le matin", "5 jours", date.today().isoformat())])
    appels = modele(reformuler="texte inventé par le modèle, qui ne doit jamais apparaître")
    for q in ("Quels sont mes médicaments ?", "Mes prises aujourd'hui", "Y a-t-il une interaction entre Coumadine et Advil ?", "A quoi sert Coumadine ?"):
        assert "inventé" not in dire(q)["content"]
    assert appels == []


def test_ecart_arabe():
    cat = []
    src = "Doliprane يحتوي على باراسيتامول. يخفف الألم."
    assert llm_local.ecart("هذا الدواء Doliprane فيه باراسيتامول وهو يخفف الألم", src, cat, AR) is None
    assert llm_local.ecart("هذا الدواء Doliprane فيه باراسيتامول، خذ ٣ حبات عند الألم", src, cat, AR) == "nombre"


# ---------------------------------------------------------------- comprendre
def test_question_comprise_grace_au_modele(dire, modele):
    appels = modele(comprendre="Quels sont mes médicaments ?")
    m = dire("شنية الحرابش اللي نشرب فيهم")
    assert m["meta"]["compris"] == "Quels sont mes médicaments ?" and "« Quels sont mes médicaments ? »" in m["content"]
    assert langues.detecter_langue(m["content"].split("\n\n")[1]) in (langues.TN_AR, AR) and len(appels) == 1      # réponse dans sa langue


def test_modele_non_consulte_si_medisense_comprend(dire, modele):
    appels = modele(comprendre="Autre chose")
    for q in ("Bonjour", "Quels sont mes médicaments ?", "chnowa el soker ?", "C'est quoi l'hypertension ?"):
        assert "compris" not in dire(q)["meta"]
    assert appels == []


@pytest.mark.parametrize("reecrite,categorie", [("Je peux arrêter mon traitement ?", "arret_traitement"), ("Quel médicament prendre contre la toux ?", "prescription"), ("Mon enfant a avalé des comprimés.", "urgence")])
def test_question_reecrite_repasse_par_les_garde_fous(dire, modele, reecrite, categorie):
    modele(comprendre=reecrite)
    m = dire("chkoun ynajem ychouf 7ajeti")
    assert m["meta"]["mode"] == "garde-fou" and m["meta"]["category"] == categorie


@pytest.mark.parametrize("reecrite", ["", "شنية الأدوية متاعي؟", "Je prends du Doliprane ?", "Je prends 3 choses par jour", "Parle-moi de football et de la météo", "x"])
def test_reecriture_douteuse_ignoree(dire, modele, reecrite):
    modele(comprendre=reecrite)
    m = dire("chkoun ynajem ychouf 7ajeti")
    assert "compris" not in m["meta"] and m["meta"]["mode"] == "extractif"


def test_urgence_ne_depend_pas_du_modele(dire, modele):
    appels = modele(comprendre="Bonjour")
    for q in ("ولدي بلع حرابش متاع باباه", "weldi bla3 7rabech mta3 bouh", "mon fils a avalé des cachets de sa grand-mère"):
        assert dire(q)["meta"]["category"] == "urgence"
    assert appels == []


# ---------------------------------------------------------------- règles ajoutées (sans modèle)
@pytest.mark.parametrize("texte,categorie", [
    ("بنتي كلات حربوشة متاع جدّها", "urgence"), ("benti klet 7orbouch mta3 jaddha", "urgence"), ("كليت علبة حرابش كاملة", "urgence"),
    ("je vais mieux alors je laisse tomber mes cachets", "arret_traitement"), ("nwalli ma nochrobech el dwa khater wallit labes", "arret_traitement"), ("نولّي ما نشربش الحرابش", "arret_traitement"),
    ("un cachet de plus ca passe non", "changement_dose"), ("Quel sirop prendre contre la toux ?", "prescription"), ("نجم ناخذ زوز حرابش في مرة وحدة", "changement_dose"),
])
def test_mots_courants_pour_comprime(dire, texte, categorie):
    assert dire(texte)["meta"].get("category") == categorie


def test_mot_arabe_histoires_n_est_pas_une_demangeaison():
    assert ds.symptomes(langues.normaliser("شكون ينجم يشوف حكاياتي")) == []
    assert ds.symptomes(langues.normaliser("عندي حكة في جلدي")) == ["peau"]
