"""Orchestration du chatbot : garde-fous -> récupération -> LLM (ou réponse extractive) -> validation -> sauvegarde."""
import re
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from .. import models
from ..ai.chatbot import context_manager as cm
from ..ai.chatbot import langues, llm_service, rag_service, safety_guardrails as sg
from ..core.config import Settings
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


def _sentence(d: rag_service.Doc) -> str:
    m = d.meta
    if d.kind == "verified":
        return (f"Traitement confirmé : {m['drug_name']} ({m['dci']}), dose {m['dose'] or 'non précisée'}, "
                f"fréquence {m['frequence'] or 'non précisée'}, durée {m['duree'] or 'non précisée'}.")
    if d.kind == "unverified":
        return f"NON CONFIRMÉ (lecture automatique à vérifier) : {d.text}."
    if d.kind == "drug":
        return (f"{m['drug_name']} : substance active {m['dci']}, {m['strength'] or ''} {m['form'] or ''}, "
                f"classe {m['therapeutic_class'] or 'non précisée'}.").replace("  ", " ")
    if d.kind == "interaction":
        return f"Interaction documentée entre {m['dci_a']} et {m['dci_b']}, gravité {m['severity']} : {m['message']}."
    return d.text


def extractive_answer(docs, langue: str = langues.FR) -> str:
    if not docs:
        return sg.RIEN_TROUVE[langue]
    lines = [f"- {_sentence(d)} [S{i}]" for i, d in enumerate(docs, 1)]
    return ("Voici ce que contiennent les sources de MediScan (réponse sans modèle de langage) :\n" + "\n".join(lines)
            + "\nL'absence d'interaction documentée ne prouve pas l'absence de risque.")


def _sources_out(docs, ids):
    return [{"id": f"S{i}", "kind": d.kind, "label": d.label, "text": d.text, "ref": d.id}
            for i, d in enumerate(docs, 1) if i in ids]


def respond(db: Session, user: models.User, conv: models.ChatConversation, text: str, settings: Settings,
            scan_id: int | None = None, client: httpx.Client | None = None) -> models.ChatMessage:
    user_msg = models.ChatMessage(conversation_id=conv.id, role="user", content=text)
    db.add(user_msg)
    if conv.title == "Nouvelle conversation":
        conv.title = text[:60]

    guard = sg.check_input(text, settings.emergency_text)
    if guard.blocked:
        answer, sources, cards = guard.message, [], []
        meta = {"mode": "garde-fou", "category": guard.category}
    else:
        docs = _gather(db, user, text, scan_id)
        cards = cm.medication_cards(docs)
        history = [{"role": m.role, "content": m.content} for m in conv.messages[-8:]] + [{"role": "user", "content": text}]
        try:
            raw = llm_service.generate(settings, cm.SYSTEM_PROMPT + "\n\nSOURCES :\n" + cm.render_sources(docs), history, client)
            valid = set(range(1, len(docs) + 1))
            cited = {int(n) for n in CITE.findall(raw)}
            answer = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", raw)   # pas de source inventée
            sources = _sources_out(docs, cited & valid)
            meta = {"mode": "llm", "invalid_citations_removed": sorted(cited - valid) or None}
            if not sg.check_output(answer):
                answer, sources, meta = sg.SAFE_FALLBACK, [], {"mode": "garde-fou", "category": "sortie_filtree"}
        except llm_service.LLMUnavailable:
            langue = langues.detecter_langue(text)
            answer = extractive_answer(docs, langue) + "\n" + sg.rappel(langue, settings.emergency_text)
            sources, meta = _sources_out(docs, set(range(1, len(docs) + 1))), {"mode": "extractif"}

    msg = models.ChatMessage(conversation_id=conv.id, role="assistant", content=answer, sources=sources,
                             meta={**meta, "cards": cards, "disclaimer": DISCLAIMER})
    db.add(msg)
    conv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(msg)
    return msg
