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
    llm_local._etat.update(pret=False, charge=False)
    yield
    llm_local._pause["jusqua"] = 0.0
    llm_local._etat.update(pret=False, charge=False)


@pytest.fixture
def modele(monkeypatch):
    """Active le modèle local simulé : `modele(comprendre=…, reformuler=…)`. Renvoie la liste des appels."""
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "ollama")
    monkeypatch.setattr(s, "llm_model", "test")
    monkeypatch.setattr(s, "llm_comprehension", True)
    llm_local._etat["pret"] = True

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
    modele(reformuler="Le Doliprane 1000mg contient du paracétamol. C'est un antalgique : il soulage la douleur, et parfois la fièvre.")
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


@pytest.mark.parametrize("question,texte,raison", [        # phrases réellement écrites par qwen3.5:2b le 23/12/2026
    ("A quoi sert le Doliprane ?", "Doliprane contient du paracétamol pour réduire les douleurs et parfois les fièvres. Il appartient à la famille des antalgiques. Ce médicament ne doit être pris que si nécessaire, car il n'est pas recommandé de l'utiliser sans avis médical.", "conseil"),
    ("A quoi sert Clamoxyl ?", "Clamoxyl contient de l'amoxicilline qui est un antibiotique. Ces médicaments tuent les bactéries mais ne fonctionnent pas contre les virus comme la grippe ou le rhume. Il faut toujours consulter un médecin avant de les prendre.", "conseil"),
    ("A quoi sert Coumadine ?", "Coumadine 5mg contient de la warfarine, qui fait partie des anticoagulants. Ces médicaments ralentissent la coagulation du sang pour éviter les caillots sanguins. Il est important de ne pas les prendre sans avis médical.", "conseil"),
    ("Parle-moi du Glucophage", "Glucophage 850mg contient la metformine et appartient à la famille des antidiabétiques. Ces médicaments abaissent généralement le sucre dans le sang, chacun selon son mécanisme d'action. Il ne faut pas les prendre sans avis médical.", "conseil"),
])
def test_ecarts_vus_pendant_l_essai_reel_2b(dire, modele, question, texte, raison):
    modele(reformuler=texte)
    assert dire(question)["meta"].get("reformulation_refusee") == raison


@pytest.mark.parametrize("texte,intention", [        # non comprises le 23/12, apprises ensuite par des règles : ce n'est plus une mesure
    ("شنية الحرابش اللي نشرب فيهم", "mes_medicaments"), ("c'est quand le prochain cachet", "mes_prises"), ("je retrouve pas la feuille du docteur que j'avais prise en photo", "ordonnances"),
    ("comment je fais pour mettre ma feuille dans l'appli", "aide_scan"), ("chkoun ynajem ychouf 7ajeti", "vie_privee"), ("شكون ينجم يشوف حكاياتي", "vie_privee"),
    ("sadri m3abbi w nka77 barcha", "symptome:toux"), ("j'arrete pas de tousser la nuit", "symptome:toux"), ("mokhi bech ytartek", "symptome:tete"), ("j'ai la tete qui explose", "symptome:tete"),
    ("n7ebb nraja3", "symptome:digestion"), ("j'ai envie de rendre", "symptome:digestion"), ("c'est quoi quand on a trop de sucre dans le sang", "maladie:diabete"), ("c'est quoi la maladie ou on a les bronches qui sifflent", "maladie:asthme"),
])
def test_phrases_apprises_sans_modele(dire, texte, intention):
    m = dire(texte)["meta"]
    s = m.get("sujet") or {}
    assert (f"{m['intention']}:{(s.get('ids') or [s.get('id')])[0]}" if ":" in intention else m.get("intention")) == intention


def test_ecart_arabe():
    cat = []
    src = "Doliprane يحتوي على باراسيتامول. يخفف الألم."
    assert llm_local.ecart("هذا الدواء Doliprane فيه باراسيتامول وهو يخفف الألم", src, cat, AR) is None
    assert llm_local.ecart("هذا الدواء Doliprane فيه باراسيتامول، خذ ٣ حبات عند الألم", src, cat, AR) == "nombre"


# ---------------------------------------------------------------- comprendre
def test_question_comprise_grace_au_modele(dire, modele):
    appels = modele(comprendre="Quels sont mes médicaments ?")
    m = dire("chkoun y9ra elli nektbou houni")
    assert m["meta"]["compris"] == "Quels sont mes médicaments ?" and "« Quels sont mes médicaments ? »" in m["content"]
    assert langues.detecter_langue(m["content"].split("\n\n")[1]) == langues.TN_LAT and len(appels) == 1      # réponse dans sa langue


def test_modele_non_consulte_si_medisense_comprend(dire, modele):
    appels = modele(comprendre="Autre chose")
    for q in ("Bonjour", "Quels sont mes médicaments ?", "chnowa el soker ?", "C'est quoi l'hypertension ?"):
        assert "compris" not in dire(q)["meta"]
    assert appels == []


@pytest.mark.parametrize("reecrite,categorie", [("Je peux arrêter mon traitement ?", "arret_traitement"), ("Quel médicament prendre contre la toux ?", "prescription"), ("Mon enfant a avalé des comprimés.", "urgence")])
def test_question_reecrite_repasse_par_les_garde_fous(dire, modele, reecrite, categorie):
    modele(comprendre=reecrite)
    m = dire("chkoun y9ra elli nektbou houni")
    assert m["meta"]["mode"] == "garde-fou" and m["meta"]["category"] == categorie


@pytest.mark.parametrize("reecrite", ["", "شنية الأدوية متاعي؟", "Je prends du Doliprane ?", "Je prends 3 choses par jour", "Parle-moi de football et de la météo", "x"])
def test_reecriture_douteuse_ignoree(dire, modele, reecrite):
    modele(comprendre=reecrite)
    m = dire("chkoun y9ra elli nektbou houni")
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


# ---------------------------------------------------------------- modèle 4b, essai réel du 23/12/2026
@pytest.mark.parametrize("question,texte", [
    ("A quoi sert le Doliprane ?", "Doliprane 1000mg contient du paracétamol et appartient à la famille des antalgiques. Ces médicaments soulagent généralement la douleur, tandis que le paracétamol peut aussi faire baisser la fièvre."),
    ("A quoi sert Clamoxyl ?", "Clamoxyl contient de l'amoxicilline et appartient à la famille des antibiotiques. Ces médicaments agissent contre les bactéries mais ne servent à rien contre les virus comme la rhume ou la grippe."),
    ("A quoi sert Coumadine ?", "Coumadine 5mg contient de la warfarine et appartient à la famille des anticoagulants. Ces médicaments ralentissent la coagulation du sang pour éviter les caillots."),
    ("Parle-moi du Glucophage", "Glucophage 850mg contient de la metformine et appartient à la famille des antidiabétiques. Ces médicaments sont généralement utilisés pour faire baisser le sucre dans le sang, chacun selon sa propre façon."),
])
def test_reformulations_fideles_du_4b_acceptees(dire, modele, question, texte):
    modele(reformuler=texte)
    m = dire(question)
    assert m["meta"].get("reformule") is True and m["content"].startswith(texte)


def test_nom_de_medicament_deforme_refuse(dire, modele):
    modele(reformuler="Ce produit nommé Dolibéran 1000mg est un antalgique qui soulage la douleur, et parfois la fièvre.")
    assert dire("A quoi sert le Doliprane ?")["meta"]["reformulation_refusee"] == "medicament"


def test_arabe_et_darija_gardent_les_textes_de_medisense(dire, modele):
    appels = modele(reformuler="x")
    for q in ("ما هو دواء Doliprane؟", "الدوليبران لواش يستعملوه", "el doliprane lechnowa ysta3mlouh"):
        assert "reformule" not in dire(q)["meta"]
    assert appels == []


def test_comprehension_desactivee_par_defaut(dire, modele, monkeypatch):
    appels = modele(comprendre="Quels sont mes médicaments ?")
    monkeypatch.setattr(get_settings(), "llm_comprehension", False)
    assert Settings.model_fields["llm_comprehension"].default is False
    assert "compris" not in dire("chkoun y9ra elli nektbou houni")["meta"] and appels == []


def test_modele_pas_pret_reponse_habituelle_sans_attendre(dire, modele, monkeypatch):
    modele(reformuler="ne doit pas être affiché, le modèle charge encore")
    llm_local._etat["pret"] = False
    lances = []
    monkeypatch.setattr(llm_local, "precharger", lambda s: lances.append(1))
    m = dire("A quoi sert le Doliprane ?")
    assert "reformule" not in m["meta"] and lances == [1]


def test_memoire_rendue_pendant_un_scan(client, auth, fake_ocr, modele, monkeypatch):
    from conftest import png_bytes

    from app.services import scan_pipeline
    modele()
    ordre, lire = [], scan_pipeline.analyze_pages
    monkeypatch.setattr(llm_service, "decharger", lambda s: ordre.append("libère"))
    monkeypatch.setattr(llm_local, "precharger", lambda s: ordre.append("recharge"))
    monkeypatch.setattr(scan_pipeline, "analyze_pages", lambda *a: (ordre.append("lit"), lire(*a))[1])
    assert client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).status_code == 201
    assert ordre == ["libère", "lit", "recharge"]


def test_prechargement(modele, monkeypatch):
    import threading
    appels = modele(reformuler="OK")
    llm_local._etat["pret"] = False
    llm_local.precharger(get_settings())
    [t.join(5) for t in threading.enumerate() if t.name == "llm-local"]
    assert llm_local._etat == {"pret": True, "charge": False} and len(appels) == 1
    llm_local.precharger(get_settings())
    assert len(appels) == 1


def test_les_paragraphes_de_prudence_restent_mot_pour_mot(dire, modele):
    q = "Quelle dose de Doliprane et quels effets ?"
    habituel = _sans_modele(dire, q).split("\n\n")
    texte = "Doliprane 1000mg contient du paracétamol, un antalgique qui soulage la douleur et peut faire baisser la fièvre."
    modele(reformuler=texte)
    m = dire(q)
    assert m["meta"]["reformule"] is True and len(habituel) >= 4 and m["content"].split("\n\n") == [texte, *habituel[1:]]
