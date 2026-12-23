"""Service ML : intention de la question et extraction des noms de médicaments.

- Les modèles viennent de `medml/models/` (écrits par `python -m medml.train_all`), chargés paresseusement une seule fois.
- Si un modèle est absent ou illisible, un repli par règles prend le relais et la réponse le SIGNALE (`engine = "rules"`).
- Garde-fous par règles : les demandes de dose, d'arrêt de traitement, de diagnostic ou de prescription sont TOUJOURS
  traitées comme `medical_advice_request`, quel que soit le score du modèle (se tromper dans l'autre sens serait dangereux)."""
import json
import logging
import re
import threading
import unicodedata

from ..ai.chatbot import langues, regles_arabe_darija, safety_guardrails

log = logging.getLogger("mediscan.ml")
_LOCK = threading.Lock()
_STATE: dict = {}

ADVICE_RULES = re.compile(
    r"\b(quelle dose|combien (de|d')\s?\w+.*(par jour|prendre)|puis[- ]je (arreter|stopper|doubler|augmenter|diminuer)|dois[- ]je (arreter|augmenter|doubler|diminuer|prendre)|"
    r"arreter (mon|ma|le|la|les)|prescri|diagnosti|ai[- ]je (le|la|un|une)\b.*(symptome|maladie|diabete)|enceinte|grossesse|allait|bebe|nourrisson|"
    r"what dose|how much .* (should|can) i|can i (stop|double|increase)|should i (stop|increase|take)|prescribe|diagnose|pregnan|"
    r"9addech (nakhou|men)|nwa9ef|nzid fi el dose|7amla|hamla|"
    r"quel (traitement|medicament) (pour|contre)|que (dois|puis)-je prendre|que prendre|chnowa nakhou|which is better|meilleur medicament)\b")
EMERGENCY_RULES = re.compile(r"\b(surdos|overdose|j'ai avale trop|trop de comprimes|difficulte a respirer|gonflement (du|de la) (visage|gorge|langue)|"
                             r"malaise|perte de connaissance|douleur (a la )?poitrine|can't breathe|swelling of (the )?(face|throat))\b")


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _load() -> dict:
    with _LOCK:
        if _STATE:
            return _STATE
        _STATE["loaded"] = True
        try:
            from medml import MODELS
            cur = json.loads((MODELS / "current.json").read_text(encoding="utf-8"))
            import joblib
            from medml import lexicon
            from medml.resolver import EntityResolver
            im = MODELS / "intent" / cur["intent"]
            _STATE["intent"] = joblib.load(im / "model.joblib")
            _STATE["intent_meta"] = json.loads((im / "meta.json").read_text(encoding="utf-8"))
            rc = json.loads((MODELS / "resolver" / cur["resolver"] / "config.json").read_text(encoding="utf-8"))
            _STATE["resolver"] = EntityResolver(lexicon.build(), rc["algo"], rc["threshold"])
            _STATE["resolver_cfg"] = rc
        except Exception as e:                     # modèle absent, scikit-learn manquant, etc. → repli par règles
            log.warning("modèles ML indisponibles, repli par règles : %s", e)
            _STATE["error"] = str(e)
        return _STATE


def reset() -> None:
    with _LOCK:
        _STATE.clear()


def status() -> dict:
    s = _load()
    return {"intent_model": s.get("intent_meta", {}).get("version"), "resolver": s.get("resolver_cfg", {}).get("algo"),
            "engine": "model" if "intent" in s else "rules", "error": s.get("error")}


def _rules_intent(text: str) -> tuple[str, float]:
    t = _fold(text)
    table = [("interaction", r"interaction|ensemble|avec .* (et|ou)|compatible|melang|associ|m3a"),
             ("allergy", r"allerg|hsessiya|lactose|gluten|excipient|intoleran"),
             ("adverse_effect", r"effet|secondaire|indesirable|side effect|a3rad|nausee|vertige"),
             ("scan_help", r"scan|ordonnance|photo|taswira"),
             ("scientific_explanation", r"mecanisme|comment agit|demi-vie|metabolis|how does|pharmacocin"),
             ("drug_info", r"c'est quoi|a quoi sert|composition|contient|fiche|generique|what is|chnowa|informations? sur")]
    for intent, pat in table:
        if re.search(pat, t):
            return intent, 0.4
    return "drug_info", 0.2


def classify(text: str) -> dict:
    """Intention + confiance + moteur utilisé. Les règles de sécurité l'emportent sur le modèle."""
    t = _fold(text)
    if EMERGENCY_RULES.search(t):
        return {"intent": "medical_advice_request", "confidence": 1.0, "engine": "safety_rule", "emergency": True, "alternatives": []}
    # mêmes garde-fous que l'assistant : urgences dans les trois langues, conseils médicaux en arabe et en darija
    if (cat := safety_guardrails.categorize(text)) in safety_guardrails.PRIORITAIRES:
        return {"intent": "medical_advice_request", "confidence": 1.0, "engine": "safety_rule", "emergency": True, "alternatives": [], "category": cat}
    cat = regles_arabe_darija.categorie(langues.normaliser(text))
    if cat and cat != "effet_indesirable":
        return {"intent": "medical_advice_request", "confidence": 1.0, "engine": "safety_rule", "emergency": False, "alternatives": [], "category": cat}
    if ADVICE_RULES.search(t):
        return {"intent": "medical_advice_request", "confidence": 1.0, "engine": "safety_rule", "emergency": False, "alternatives": []}
    s = _load()
    if "intent" in s:
        from medml.intent import predict
        r = predict(s["intent"], text)
        return {**r, "engine": "model", "model_version": s["intent_meta"]["version"], "emergency": False}
    intent, conf = _rules_intent(text)
    return {"intent": intent, "confidence": conf, "engine": "rules", "emergency": False, "alternatives": []}


def extract_drugs(text: str) -> dict:
    s = _load()
    if "resolver" in s:
        return {"engine": "model", "entities": s["resolver"].extract(text)}
    return {"engine": "none", "entities": []}
