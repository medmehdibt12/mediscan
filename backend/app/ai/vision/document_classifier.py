"""Classification du type de document à partir des lignes OCR.

Méthode : comptage de mots-clés (heuristique de référence, PAS un modèle appris). Elle sert de base de comparaison ;
un classifieur appris ne se justifie que si on dispose d'images réelles annotées (voir docs/ROADMAP.md)."""
import re
import unicodedata

KEYWORDS = {
    "prescription": ["ordonnance", "rp/", "comprime", "gelule", "sachet", "matin", "soir", "pendant", "qsp", "docteur",
                     "dr ", "cabinet", "posologie", "jours", "semaines"],
    "lab_report": ["resultat", "analyse", "g/dl", "mg/dl", "mmol", "valeurs de reference", "hemoglobine", "glycemie",
                   "laboratoire", "creatinine", "cholesterol", "numeration", "g/l", "ui/l"],
    "medication_list": ["liste des medicaments", "liste de medicaments", "traitement en cours", "mes medicaments",
                        "traitement habituel", "medicaments actuels"],
    "medical_instructions": ["notice", "contre-indication", "conseils", "a conserver", "precautions", "effets indesirables",
                             "mode d'emploi", "recommandations", "regime", "a jeun"],
}
LABELS = {"prescription": "Ordonnance", "lab_report": "Compte rendu de laboratoire",
          "medication_list": "Liste de médicaments", "medical_instructions": "Instructions médicales",
          "other": "Autre / non reconnu"}
MIN_HITS = 2


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def classify(lines: list[str]) -> dict:
    text = _fold(" \n ".join(lines))
    hits = {cat: sum(1 for k in kws if re.search(r"(?<![a-z])" + re.escape(k), text)) for cat, kws in KEYWORDS.items()}
    best = max(hits, key=hits.get)
    total = sum(hits.values())
    if hits[best] < MIN_HITS:
        best = "other"
    return {"category": best, "label": LABELS[best], "method": "keywords-heuristic",
            "confidence": round(hits.get(best, 0) / total, 2) if total and best != "other" else 0.0,
            "keyword_hits": hits}
