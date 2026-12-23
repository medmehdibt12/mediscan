"""Orchestration du chatbot : garde-fous -> récupération -> LLM (ou réponse extractive) -> validation -> sauvegarde."""
import re
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from .. import models
from ..ai.chatbot import context_manager as cm
from ..ai.chatbot import intentions, langues, llm_service, rag_service, safety_guardrails as sg
from ..core.config import Settings
from . import dialogue_service, llm_local
from .catalog import fold

DISCLAIMER = "MediSense AI ne remplace ni un médecin ni un pharmacien."
CITE = re.compile(r"\[S(\d+)\]")


def _gather(db, user, text, scan_id) -> list[rag_service.Doc]:
    mine_docs = rag_service.user_docs(db, user)                       # une seule requête par message
    docs = rag_service.retrieve(db, user, text, k=6, mine=mine_docs)
    folded = fold(text)
    if re.search(r"\b(mon|ma|mes|moi)\b", folded):
        dcis = {d.meta["dci"].strip().lower() for d in mine_docs}
        # question sur « mes » médicaments : on ne garde de la base générale que ce qui les concerne
        related = [d for d in docs if d.kind == "reference"
                   or (d.kind == "drug" and d.meta["dci"].strip().lower() in dcis)
                   or (d.kind == "interaction" and {d.meta["dci_a"].strip().lower(), d.meta["dci_b"].strip().lower()} & dcis)]
        docs = mine_docs + [d for d in related if d.kind != "verified"]
        if dcis and re.search(r"interaction|associ|ensemble|melang", folded):
            docs += rag_service.interactions_among(db, dcis)
    if scan_id or re.search(r"scan|ordonnance|lecture|ocr|incertain|photo", folded):
        docs = cm.unverified_scan_docs(db, user, scan_id) + docs
    seen, out = set(), []
    for d in docs:
        if d.id not in seen:
            seen.add(d.id)
            out.append(d)
    return out[:10]


_PHRASES = {
    langues.FR: {"intro": "Voici ce que j'ai trouvé :", "verified": "Traitement confirmé : {drug_name} ({dci}), dose {dose}, fréquence {frequence}, durée {duree}.", "unverified": "NON CONFIRMÉ (lecture automatique à vérifier) : {texte}.",
                 "drug": "{drug_name} : substance active {dci}, {strength} {form}, classe {therapeutic_class}.", "interaction": "Interaction documentée entre {dci_a} et {dci_b}, gravité {severity} : {message}.",
                 "fin": "L'absence d'interaction documentée ne prouve pas l'absence de risque.", "vide": "non précisée", "gravites": {}},
    langues.AR: {"intro": "هذا ما وجدته:", "verified": "علاج مؤكد: {drug_name} ({dci})، الجرعة {dose}، التكرار {frequence}، المدة {duree}.", "unverified": "غير مؤكد (قراءة آلية يجب التحقق منها): {texte}.",
                 "drug": "{drug_name}: المادة الفعالة {dci}، {strength} {form}.", "interaction": "تفاعل موثق بين {dci_a} و {dci_b}، الخطورة: {severity}. اسأل الصيدلي.", "fin": "عدم وجود تفاعل موثق لا يعني عدم وجود خطر.", "vide": "غير محدد",
                 "gravites": {"majeure": "كبيرة", "modérée": "متوسطة", "mineure": "خفيفة"}},
    langues.TN_AR: {"intro": "هاذا اللي لقيتو:", "verified": "دواء مؤكّد: {drug_name} ({dci})، الدوزة {dose}، قدّاش من مرّة {frequence}، المدّة {duree}.", "unverified": "موش مؤكّد (قراية أوتوماتيك لازم تثبّت فيها): {texte}.",
                    "drug": "{drug_name}: المادة الفعّالة {dci}، {strength} {form}.", "interaction": "تفاعل معروف بين {dci_a} و {dci_b}، الخطورة: {severity}. اسأل الصيدلي.", "fin": "كي ما نلقاوش تفاعل، ما معناهاش ما فمّاش خطر.", "vide": "موش مذكور",
                    "gravites": {"majeure": "كبيرة", "modérée": "متوسّطة", "mineure": "خفيفة"}},
    langues.TN_LAT: {"intro": "Hedha elli l9itou :", "verified": "Dwa m2akked : {drug_name} ({dci}), dose {dose}, 9addech men marra {frequence}, el modda {duree}.", "unverified": "MOUCH M2AKKED (9raya automatique lezem tthabbet fiha) : {texte}.",
                     "drug": "{drug_name} : substance active {dci}, {strength} {form}.", "interaction": "Tafa3ol ma3rouf bin {dci_a} w {dci_b}, el khotoura : {severity}. Es2el el pharmacien.", "fin": "Ki ma nal9awech tafa3ol, ma ma3nehech ma fammech khatar.", "vide": "mouch madhkour",
                     "gravites": {"majeure": "kbira", "modérée": "motawassta", "mineure": "khfifa"}},
}


def _sentence(d: rag_service.Doc, langue: str = langues.FR) -> str:
    p = _PHRASES[langue]
    if d.kind not in p:
        return d.text
    champs = {k: (v if v not in (None, "") else p["vide"] if k in ("dose", "frequence", "duree", "therapeutic_class") else "") for k, v in d.meta.items()}
    if d.kind == "interaction":
        champs["severity"] = p["gravites"].get(d.meta["severity"], d.meta["severity"])
    return re.sub(r" {2,}", " ", p[d.kind].format(texte=d.text, **{k: v for k, v in champs.items() if k != "texte"}))


def extractive_answer(docs, langue: str = langues.FR) -> str:
    if not docs:
        return sg.RIEN_TROUVE[langue]
    p = _PHRASES[langue]
    return p["intro"] + "\n" + "\n".join(f"• {_sentence(d, langue)}" for d in docs) + "\n" + p["fin"]


def _sources_out(docs, ids):
    return [{"id": f"S{i}", "kind": d.kind, "label": d.label, "text": d.text, "ref": d.id}
            for i, d in enumerate(docs, 1) if i in ids]


def _refus(guard: sg.Guard, texte: str, langue: str) -> tuple[str, list, dict]:
    """Refus, complété par une information générale quand le sujet est connu : on n'abandonne pas l'utilisateur sur un « non »."""
    meta = {"mode": "garde-fou", "category": guard.category}
    if guard.category not in ("diagnostic", "prescription"):
        return guard.message, [], meta
    t = langues.normaliser(texte)
    mal, sym = dialogue_service.maladie(t), dialogue_service.symptomes(t)
    if sym and not mal:
        S, T = dialogue_service.sante()["symptomes"], dialogue_service.T
        k = sym[0]
        texte_s = "\n".join((T["sym_urgence"][langue].format(u=S[k]["urgence"][langue]), T["sym_medecin"][langue].format(m=S[k]["medecin"][langue]))).replace("si il", "s'il")
        return f"{guard.message}\n\n{texte_s}\n\n{T['sym_question'][langue]}", [dialogue_service._src(1, dialogue_service.SOURCE_SANTE, S[k]["nom"]["fr"], S[k]["url"], f"sante:symptome:{k}")], \
            {**meta, "sujet": {"type": "symptome", "ids": sym[:3]}, "attente": "duree", "suggestions": dialogue_service.CHIPS["duree"][langue], "langue": langue}
    if mal:
        nom = dialogue_service.sante()["maladies"][mal]["nom"][langue]
        return f"{guard.message}\n\n{dialogue_service.T['offre_maladie'][langue].format(n=nom)}", [], \
            {**meta, "sujet": {"type": "maladie", "id": mal}, "propose": "maladie", "suggestions": dialogue_service.CHIPS["ouinon"][langue], "langue": langue}
    return guard.message, [], meta


# Un geste sur un médicament NOMMÉ (« je peux doubler le Doliprane ? ») : les garde-fous généraux ne connaissent pas les noms de marque.
_GESTES = {"arret_traitement": re.compile(r"\b(?:arreter|stopper|cesser|interrompre|suspendre)\b|\bj'arrete\b"),
           "changement_dose": re.compile(r"\b(?:doubler|augmenter|diminuer|reduire|baisser|sauter|espacer|depasser)\b|(?:prendre|prends?) (?:deux|2|3|trois|plus|moins) .{0,25}(?:fois|comprimes?|au lieu)|\bplus de\b"),
           "remplacement": re.compile(r"\bremplac\w+|\ba la place\b|au lieu d")}


def _geste(dialogue, t: str) -> str | None:
    if not dialogue_service.medicaments(dialogue.cat, t) or re.search(r"\bmedecin (?:a|m'a)\b", t):
        return None
    return next((c for c, motif in _GESTES.items() if motif.search(t)), None)


# « Quelles familles de médicaments existent pour le diabète ? » : question générale, permise. « Que prendre pour… » reste refusé.
_FAMILLES = re.compile(r"\b(?:familles?|categories?|classes?|types?|sortes?)\b|anwe?3|(?<!\w)(?:انواع|عائل\w*|فئات|اصناف)")
_POUR_MOI = re.compile(r"dois-je|puis-je|faut-il|\bprendre\b|\bprends\b|pour moi|conseill|recommand|prescri|\bn[ae]?khou\b|nakhou|a3tini|ansa7|ناخ|اخذ|اتناول|انصح|اعطيني|اكتبلي")


_DOIS_JE = re.compile(r"\b(?:medicaments?|traitements?|que|quoi) (?:a )?prendre\b|dois-je|puis-je|je peux prendre|je dois prendre|faut-il (?:que je )?pren|pour moi|\bn[ae]?khou\b|nakhou|lezemni|(?<!\w)(?:ناخ[ذو]\w*|ااخذ|اخذ|لازمني)(?!\w)")


def _question_generale(texte: str) -> bool:
    t = langues.normaliser(texte)
    return bool(_FAMILLES.search(t) and not _POUR_MOI.search(t) and dialogue_service.maladie(t))


def _controler(text: str, dialogue, langue: str, settings: Settings) -> sg.Guard:
    """Tous les garde-fous d'entrée. Utilisés pour le message de l'utilisateur ET pour sa version réécrite par le modèle local."""
    guard = sg.check_input(text, settings.emergency_text, langue)
    if guard.blocked and guard.category == "prescription" and _question_generale(text):
        guard = sg.Guard(False)
    elif not guard.blocked and _DOIS_JE.search(langues.normaliser(text)) and dialogue_service.FAMILLES.search(langues.normaliser(text)) and dialogue_service.maladie(langues.normaliser(text)):
        guard = sg.Guard(True, "prescription", sg.message("prescription", langue, settings.emergency_text))      # « lesquels dois-je prendre ? »
    # signe grave dit pendant qu'on parle d'un symptôme (« oui, et la nuque raide ») : même réponse qu'une urgence
    t = langues.normaliser(text)
    if not guard.blocked and dialogue_service.signes_graves(t) and ((dialogue.ctx.get("sujet") or {}).get("type") == "symptome" or dialogue_service.symptomes(t) or dialogue_service.J_AI.search(t)):
        guard = sg.Guard(True, "urgence", sg.message("urgence", langue, settings.emergency_text))
    if guard.category not in sg.PRIORITAIRES and (dialogue_service.urgence_certaine(t) or dialogue_service.intoxication(t, bool(dialogue_service.medicaments(dialogue.cat, t)))):
        guard = sg.Guard(True, "urgence", sg.message("urgence", langue, settings.emergency_text))
    if not guard.blocked and re.search(r"\b(?:est-ce que c'est|c'est peut-etre|serait-ce|ca peut etre)\b", t) and dialogue_service.J_AI.search(t) and (dialogue_service.maladie(t) or dialogue_service.AUTRE_MALADIE.search(t)):
        guard = sg.Guard(True, "diagnostic", sg.message("diagnostic", langue, settings.emergency_text))
    if not guard.blocked and (cat := _geste(dialogue, t)):
        guard = sg.Guard(True, cat, sg.message(cat, langue, settings.emergency_text))
    return guard


def _documents(db, user, question: str, t: str, dialogue, scan_id: int | None = None, suite: bool = False) -> list[rag_service.Doc]:
    docs = _gather(db, user, question, scan_id)
    if not scan_id and not suite and not dialogue_service.INTERACTION.search(t) and not dialogue_service.medicaments(dialogue.cat, t):
        docs = [d for d in docs if d.kind in ("reference", "unverified")]        # aucun médicament nommé : ne pas montrer des interactions au hasard
    return docs


def _comprendre(db, user, text, dialogue, langue, settings, client):
    """(question réécrite, garde-fou si elle est bloquée, réponse). La question réécrite est contrôlée comme un message de l'utilisateur."""
    try:
        q = llm_local.comprendre(settings, text, dialogue.cat, client)
    except llm_service.LLMUnavailable:
        q = None
    if not q:
        return None, None, None
    garde = _controler(q, dialogue, langue, settings)
    if garde.blocked:
        return q, garde, None
    rep = dialogue.repondre(q)
    if rep is not None and rep.meta.get("intention") in (*dialogue_service.SANS_SUJET, "quoi"):
        return None, None, None                                    # politesse ou hors sujet : la réécriture n'a rien apporté
    if rep is None and not _documents(db, user, q, langues.normaliser(q), dialogue):
        return None, None, None                                    # toujours pas de réponse : ne pas prétendre avoir compris
    return q, None, rep


def _reformuler(settings, question, origine, docs, cat, langue, meta, client) -> tuple[str, dict]:
    try:
        texte, raison = llm_local.reformuler(settings, question, origine, docs, cat, langue, client)
    except llm_service.LLMUnavailable:
        return origine, meta
    if texte:
        return texte, {**meta, "reformule": True}
    return origine, {**meta, "reformulation_refusee": raison} if raison else meta


def respond(db: Session, user: models.User, conv: models.ChatConversation, text: str, settings: Settings,
            scan_id: int | None = None, client: httpx.Client | None = None, langue: str | None = None,
            maintenant: datetime | None = None) -> models.ChatMessage:
    langue = dialogue_service.langue_du_message(text, conv, langue)
    dialogue = dialogue_service.Dialogue(db, user, conv, langue, maintenant.replace(tzinfo=None) if maintenant else None)
    history = [{"role": m.role, "content": m.content} for m in conv.messages[-8:]] + [{"role": "user", "content": text}]
    db.add(models.ChatMessage(conversation_id=conv.id, role="user", content=text))
    # titre : le premier message, puis la première vraie question si la conversation a commencé par des politesses
    if conv.title == "Nouvelle conversation" or (conv.messages and all((m.meta or {}).get("intention") in dialogue_service.SANS_SUJET for m in conv.messages if m.role == "assistant")
                                                 and intentions.classer(text)[0] not in dialogue_service.SANS_SUJET):
        conv.title = text[:60]

    guard = _controler(text, dialogue, langue, settings)
    t = langues.normaliser(text)
    cards = []
    if guard.blocked:
        answer, sources, meta = _refus(guard, text, langue)
    else:
        rep, compris = (None, None) if scan_id else (dialogue.repondre(text), None)
        # Le modèle local n'aide à comprendre que si MediSense n'a rien trouvé (en français, une fiche trouvée suffit)
        if rep is None and not scan_id and not dialogue_service.INTERACTION.search(t) and settings.llm_comprehension and llm_local.actif(settings) \
                and (langue != langues.FR or not _documents(db, user, text, t, dialogue)):
            compris, garde2, rep = _comprendre(db, user, text, dialogue, langue, settings, client)
            if garde2 is not None:
                guard = garde2
        if guard.blocked:
            answer, sources, meta = _refus(guard, compris, langue)
        elif rep is not None and rep.direct:
            answer, sources, meta = rep.texte, rep.sources, {**rep.meta, "langue": langue}
            if rep.rappel:
                answer += "\n\n" + sg.rappel(langue, settings.emergency_text)
        else:
            sujet = dialogue.ctx.get("sujet") or {}
            question = f"{compris or text} {sujet['id']}" if sujet.get("type") == "medicament" and len(text.split()) <= 8 else compris or text      # « et ses interactions ? »
            docs = rep.docs if rep is not None else _documents(db, user, question, langues.normaliser(compris or text), dialogue, scan_id, sujet.get("type") == "medicament")
            cards = cm.medication_cards(docs)
            try:
                if settings.llm_provider.lower() == "ollama":
                    raise llm_service.LLMUnavailable("modèle local : reformulation contrôlée, plus bas")
                raw = llm_service.generate(settings, f"{cm.SYSTEM_PROMPT}\nLANGUE DE LA RÉPONSE : {cm.NOM_LANGUE[langue]}.\n\nSOURCES :\n{cm.render_sources(docs)}", history, client)
                valid = set(range(1, len(docs) + 1))
                cited = {int(n) for n in CITE.findall(raw)}
                answer = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", raw)   # pas de source inventée
                sources = _sources_out(docs, cited & valid)
                meta = {"mode": "llm", "invalid_citations_removed": sorted(cited - valid) or None, "langue": langue}
                if not sg.check_output(answer):
                    answer, sources, meta = sg.SAFE_FALLBACK, [], {"mode": "garde-fou", "category": "sortie_filtree"}
            except llm_service.LLMUnavailable:
                if rep is not None:
                    answer, sources, meta = rep.texte, rep.sources, {**rep.meta, "langue": langue}
                else:
                    answer, sources, meta = extractive_answer(docs, langue), _sources_out(docs, set(range(1, len(docs) + 1))), {"mode": "extractif", "langue": langue, "suggestions": [] if docs else dialogue_service.CHIPS["accueil"][langue]}
                if docs and llm_local.actif(settings):
                    answer, meta = _reformuler(settings, compris or text, answer, docs, dialogue.cat, langue, meta, client)
                answer += "\n\n" + sg.rappel(langue, settings.emergency_text)
        if compris:
            answer = f"{llm_local.COMPRIS[langue].format(q=compris)}\n\n{answer}"
            meta = {**meta, "compris": compris}

    if answer.endswith(fin := sg.rappel(langue, settings.emergency_text)):
        meta["rappel"] = fin                                   # l'écran l'affiche en petit, sous la réponse
    msg = models.ChatMessage(conversation_id=conv.id, role="assistant", content=answer, sources=sources,
                             meta={"cards": cards, **meta, "disclaimer": DISCLAIMER})
    db.add(msg)
    conv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(msg)
    return msg
