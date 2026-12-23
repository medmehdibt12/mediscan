"""Modèle de langage LOCAL (Ollama) : il aide à comprendre et à reformuler, il ne décide de rien.

1. Comprendre : quand MediSense ne reconnaît pas la question (darija, fautes…), le modèle la réécrit en français simple. La question réécrite
   repasse par TOUS les garde-fous, puis MediSense y répond avec ses propres textes. L'utilisateur voit comment sa question a été comprise.
2. Reformuler : pour une question générale, le modèle rend la réponse plus naturelle. Le résultat est comparé aux sources par des règles ;
   au moindre écart (nombre, médicament, maladie, moment de prise, promesse), la réponse d'origine est affichée.
Jamais envoyé au modèle pour reformulation : traitement personnel, ordonnance, interactions. Un petit modèle peut inventer : les contrôles
ci-dessous réduisent ce risque, ils ne remplacent pas une relecture humaine."""
import json
import logging
import re
import threading
import time

import httpx

from ..ai.chatbot import langues, llm_service
from ..ai.chatbot import safety_guardrails as sg
from ..core.config import Settings
from . import dialogue_service as ds

log = logging.getLogger(__name__)
PAUSE_S = 60                       # après une panne, on n'attend pas le modèle à chaque message
CITE = re.compile(r"\[S(\d+)\]")
_pause = {"jusqua": 0.0}
GENERALES = {"drug", "reference"}  # sources qu'il peut reformuler


def actif(s: Settings) -> bool:
    return s.llm_provider.lower() == "ollama" and bool(s.llm_model) and time.monotonic() >= _pause["jusqua"]


def _demander(s: Settings, systeme: str, question: str, client: httpx.Client | None, **options) -> str:
    try:
        return llm_service.ollama(s, systeme, [{"role": "user", "content": question}], client, **options)
    except llm_service.LLMUnavailable as e:
        _pause["jusqua"] = time.monotonic() + PAUSE_S
        log.warning("Modèle local en pause %s s : %s", PAUSE_S, e)
        raise


# ---------- contrôles ----------
_CHIFFRES = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_ETRANGER = re.compile(r"[\u0400-\u04ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0900-\u097f]")
_ARABE = re.compile(r"[\u0600-\u06ff]")
_LATIN = re.compile(r"[a-zA-ZÀ-ÿ]")
_QUANTITE = re.compile(r"\b(?:une?|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|double|moitie|demi\w*)\s+(?:comprimes?|gelules?|fois|prises?|doses?|sachets?|gouttes?|cuilleres?|heures?|jours?|semaines?|mois|injections?)\b")
_MOMENT = re.compile(r"\b(?:matin|midi|soir|coucher|nuit|jeun|repas|manger)\b|(?<!\w)(?:الصباح|صباحا|المساء|مساء|الليل|الظهر|الاكل|الطعام)(?!\w)")
_PROMESSE = re.compile(r"sans (?:aucun )?(?:danger|risque)|aucun (?:danger|risque|effet)|\bsurs?\b et|tres efficace|\bvous (?:pouvez|devez) (?:le |la |l')?(?:prendre|utiliser|arreter|donner)|\bje (?:vous |te )?(?:conseille|recommande)|\bprenez\b|\barretez\b|\bguerit\b|autorise|"
                       r"grossesse|enceinte|allait|\benfants?\b|\bbebes?\b|alcool|امن تماما|بدون خطر|لا خطر|يمكنك تناول|انصحك|الحامل|حمل")


def _nombres(t: str) -> set[str]:
    return {n.replace(",", ".").rstrip("0").rstrip(".") if re.search(r"[.,]", n) else n for n in re.findall(r"\d+(?:[.,]\d+)?", t.translate(_CHIFFRES))}


def ecart(reponse: str, sources: str, cat, langue: str) -> str | None:
    """Raison de refuser la reformulation, ou None. `sources` : tout ce que le modèle avait le droit de dire (sources, réponse d'origine, question)."""
    nue = CITE.sub(" ", reponse)
    r, src = langues.normaliser(nue), langues.normaliser(sources)
    if not 20 <= len(nue.strip()) <= 1200:
        return "longueur"
    if _ETRANGER.search(nue):
        return "langue"
    arabe, latin = len(_ARABE.findall(nue)), len(_LATIN.findall(nue))
    if (langue == langues.FR and arabe > 0) or (langue != langues.FR and arabe <= latin):
        return "langue"
    if _nombres(nue) - _nombres(sources):
        return "nombre"
    for nom, motif in (("quantite", _QUANTITE), ("moment", _MOMENT), ("promesse", _PROMESSE)):
        if {m.group(0) for m in motif.finditer(r)} - {m.group(0) for m in motif.finditer(src)}:
            return nom
    if {d.dci for d in ds.medicaments(cat, r)} - {d.dci for d in ds.medicaments(cat, src)}:
        return "medicament"
    if set(ds.symptomes(r)) - set(ds.symptomes(src)) or any(f["re"].search(r) and not f["re"].search(src) for f in ds.sante()["maladies"].values()):
        return "sante"
    return None if sg.check_output(nue) else "garde-fou"


# ---------- reformuler ----------
_REFORMULER = """Tu réécris une réponse de l'application MediScan pour la rendre plus naturelle et plus facile à lire.
- Garde exactement le même sens. N'ajoute AUCUNE information, même si tu la connais. N'ajoute aucun chiffre, aucun conseil, aucun usage.
- 2 à 4 phrases courtes, avec des mots simples. Pas de titre, pas de liste, pas de salutation.
- Garde les noms des médicaments et des substances tels quels.
- Écris en {langue}."""


def reformuler(s: Settings, question: str, origine: str, docs, cat, langue: str, client=None) -> tuple[str | None, str | None]:
    """(texte, None) si la reformulation est fidèle ; (None, raison) sinon. Darija : les textes relus de MediSense sont gardés."""
    if langue not in (langues.FR, langues.AR) or not docs or any(d.kind not in GENERALES for d in docs):
        return None, None
    sources = "\n".join(d.text for d in docs)
    brut = _demander(s, _REFORMULER.format(langue="français" if langue == langues.FR else "arabe littéral simple"),
                     f"QUESTION : {question}\n\nINFORMATIONS :\n{sources}\n\nRÉPONSE À RÉÉCRIRE :\n{origine}", client, temperature=0.2, max_tokens=320)
    texte = re.sub(r"[*#`]+", "", CITE.sub("", brut)).strip()
    raison = ecart(texte, f"{sources}\n{origine}\n{question}", cat, langue)
    return (None, raison) if raison else (texte, None)


# ---------- comprendre ----------
_COMPRENDRE = """Tu traduis en français simple la question d'un utilisateur tunisien d'une application de médicaments.
Il écrit en darija tunisienne (lettres arabes ou latines : 3=ع, 7=ح, 9=ق, 5=خ), en arabe, ou en français avec des fautes.
- Écris UNE seule phrase courte en français, à la première personne si l'utilisateur parle de lui.
- Ne réponds pas à la question. N'ajoute rien. Garde les noms de médicaments tels quels.
- Si tu ne comprends pas, écris une phrase vide.
Réponds en JSON : {"question": "..."}"""
_SCHEMA = {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}


def comprendre(s: Settings, texte: str, cat, client=None) -> str | None:
    """La question réécrite en français simple, ou None si le résultat n'est pas sûr."""
    if len(texte) > 400 or len(texte.split()) < 2:
        return None
    brut = _demander(s, _COMPRENDRE, texte, client, temperature=0.0, max_tokens=90, schema=_SCHEMA)
    try:
        q = json.loads(brut).get("question")
    except (ValueError, AttributeError):
        return None
    q = re.sub(r"\s+", " ", q).strip() if isinstance(q, str) else ""
    if not 5 <= len(q) <= 220 or _ARABE.search(q) or _ETRANGER.search(q) or not _LATIN.search(q):
        return None
    t, o = langues.normaliser(q), langues.normaliser(texte)
    if t == o or {d.dci for d in ds.medicaments(cat, t)} != {d.dci for d in ds.medicaments(cat, o)}:
        return None                                   # un médicament ajouté, perdu ou remplacé : on n'y touche pas
    # 3, 5, 7 et 9 sont aussi des lettres en darija latine (« wa9t ») : seuls les nombres isolés comptent
    isoles = lambda x: set(re.findall(r"(?<!\w)\d+(?!\w)", x.translate(_CHIFFRES)))
    return q if isoles(q) <= isoles(texte) else None


COMPRIS = {langues.FR: "J'ai compris : « {q} »", langues.AR: "فهمت سؤالك هكذا: « {q} »", langues.TN_AR: "فهمت سؤالك هكّا: « {q} »", langues.TN_LAT: "Fhemt sou2elek hakka : « {q} »"}


def precharger(s: Settings) -> None:
    """Charge le modèle au démarrage : la première réponse n'attend pas. Un échec n'empêche rien."""
    if not actif(s):
        return

    def charger():
        try:
            llm_service.ollama(s, "Réponds OK.", [{"role": "user", "content": "OK"}], None, max_tokens=2, attente=180)
            log.info("Modèle local prêt : %s", s.llm_model)
        except llm_service.LLMUnavailable as e:
            log.warning("Modèle local indisponible, MediSense répond sans lui : %s", e)
    threading.Thread(target=charger, name="llm-local", daemon=True).start()
