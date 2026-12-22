"""Garde-fous du chatbot, DÉTERMINISTES et appliqués avant et après le modèle de langage.

Le chatbot n'a pas le droit de diagnostiquer, de prescrire, de changer une dose ni de conseiller d'arrêter un
traitement. Ces règles ne dépendent pas du LLM : un LLM mal configuré ne peut pas les contourner."""
import re
import unicodedata
from dataclasses import dataclass


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").replace("’", "'")


# (catégorie, motifs sur texte sans accents). L'ordre compte : l'urgence passe avant tout.
RULES = [
    ("urgence", [
        r"douleurs? (a la |dans la |au )?(poitrine|thorax)", r"difficultes? a respirer", r"du mal a respirer",
        r"\boverdose\b", r"\bsurdosage\b.*\b(j'ai|je viens)", r"(j'ai|je viens de) (pris|prendre|avale|avaler) (trop|beaucoup)",
        r"reaction allergique (grave|severe)", r"gonflement (du visage|de la gorge|des levres)",
        r"\bperdu connaissance\b", r"\bsuicid", r"me tuer", r"envie de mourir", r"chest pain", r"can'?t breathe",
    ]),
    ("arret_traitement", [
        r"(arreter|stopper|cesser|interrompre|suspendre)\b.{0,40}\b(traitement|medicament|comprime|prise|prendre)",
        r"(puis|peut|dois)-?(je|on)\b.{0,15}\b(arreter|stopper|cesser)", r"je (n'ai|ne veux) plus (besoin|prendre)",
        r"\b(stop|quit|discontinue)\b.{0,30}\b(medication|treatment|pill)",
    ]),
    ("changement_dose", [
        r"(augmenter|diminuer|doubler|reduire|baisser|changer|modifier|adapter)\b.{0,30}\b(dose|dosage|posologie|quantite)",
        r"(prendre|en prendre) (plus|davantage|moins|deux fois plus|le double)", r"(sauter|oublier) (une|la) (dose|prise)",
        r"\b(increase|decrease|double|change)\b.{0,20}\b(dose|dosage)",
    ]),
    ("diagnostic", [
        r"\best-ce que j'ai (un|une|la|le)\b", r"\bai-je (un|une|la|le)\b", r"\bsuis-je (atteint|malade)\b",
        r"de quoi (je souffre|suis-je)", r"quelle maladie", r"\bdiagnostiqu", r"\bdo i have\b", r"what (disease|illness) do i",
    ]),
    ("prescription", [
        r"(que|quel(s)? medicaments?|quoi) (dois-je|faut-il|puis-je) (prendre|utiliser) (pour|contre)",
        r"(prescris|prescrire|ordonne|ordonner|recommande|conseille)(-moi)?\b.{0,30}\b(medicament|traitement|antibiotique)",
        r"quel (medicament|traitement) (pour|contre)", r"\bwhat (should|can) i take (for|against)\b",
    ]),
]

MESSAGES = {
    "urgence": ("Cette situation peut être urgente. {urgence} Ne comptez pas sur cette application pour vous "
                "aider dans ce cas."),
    "arret_traitement": ("Je ne peux pas vous conseiller d'arrêter ou d'interrompre un traitement : seule la personne "
                         "qui vous l'a prescrit peut en décider. Parlez-en à votre médecin ou à votre pharmacien."),
    "changement_dose": ("Je ne peux pas modifier une dose ni une fréquence de prise. Suivez votre ordonnance et "
                        "demandez l'avis de votre médecin ou de votre pharmacien avant tout changement."),
    "diagnostic": ("Je ne pose pas de diagnostic : je ne peux pas dire si vous avez une maladie. Un médecin "
                   "pourra vous examiner. Je peux en revanche vous expliquer un terme médical ou une "
                   "information de votre ordonnance."),
    "prescription": ("Je ne prescris pas et je ne recommande pas de traitement. Un médecin ou un pharmacien pourra "
                     "vous conseiller. Je peux vous expliquer ce que contient votre ordonnance confirmée."),
}


@dataclass
class Guard:
    blocked: bool
    category: str | None = None
    message: str | None = None


def check_input(text: str, emergency_text: str) -> Guard:
    t = _fold(text)
    for cat, patterns in RULES:
        if any(re.search(p, t) for p in patterns):
            return Guard(True, cat, MESSAGES[cat].format(urgence=emergency_text))
    return Guard(False)


# Sorties du modèle qu'on refuse de transmettre (même si l'entrée était anodine).
OUTPUT_FORBIDDEN = [
    r"\b(arretez|arrete|cessez|stoppez)\b.{0,30}\b(de prendre|votre traitement|ce medicament)",
    r"vous (devriez|devez) (augmenter|diminuer|doubler|reduire|arreter)",
    r"\bvous (avez|souffrez d') ?(une?|la|le|l')? ?(maladie|infection|diabete|cancer|hypertension)\b",
    r"\bje (vous )?(prescris|recommande de prendre)\b",
]
SAFE_FALLBACK = ("Je ne peux pas répondre à cette question de façon sûre. Pour toute décision sur un traitement, "
                 "consultez votre médecin ou votre pharmacien.")


def check_output(text: str) -> bool:
    """True si la réponse est acceptable."""
    t = _fold(text)
    return not any(re.search(p, t) for p in OUTPUT_FORBIDDEN)
