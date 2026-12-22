"""Second avis du modèle appris : si règles et NER divergent sur un champ, il devient '?'."""
import re

from . import ml
from .extraction import FIELDS, _missing, same

PLACEHOLDER = {"dose": "?", "frequence": "?", "duree": "? jours"}


def _qty(v):
    m = re.match(r"\s*(\d+)", str(v or ""))
    return m.group(1) if m else None


def _agree(field, a, b):
    if _missing(a) or _missing(b):
        return True  # rien à comparer : un champ déjà vide est déjà orange
    if field == "dose":
        return _qty(a) == _qty(b)  # on compare la quantité, pas l'écriture de l'unité
    return same(a, b)


def verify(meds, lines):
    """meds = sortie de extract_all(lines). Ajoute 'divergence' (liste de champs) et une note."""
    if not meds or not ml.has_ner():
        return meds
    parsed = [(l.lstrip("-•* ").strip(), ml.parse_line(l)) for l in lines]
    for e in meds:
        nom = (e.get("nom_lu") or "").strip()
        if not nom:
            continue
        ner = next((p for l, p in parsed if l.startswith(nom)), None)
        if ner is None:
            continue
        diverge = []
        for f in FIELDS:
            a, b = e.get(f), ner[f]
            if not _agree(f, a, b):
                diverge.append(f"{f} : règles « {a} », modèle « {b} »")
                e.setdefault("conflits", {})[f] = {"regles": a, "ner": b}
                e[f] = PLACEHOLDER[f]
        if diverge:
            e["divergence"] = [d.split(" :")[0] for d in diverge]
            msg = "Lectures divergentes (" + " ; ".join(diverge) + ") : à confirmer"
            e["note"] = f"{e['note']} ; {msg}" if e.get("note") else msg
    return meds