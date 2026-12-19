"""Accord entre deux moteurs OCR : un champ qui diffère (ou manque d'un côté) devient '?'."""
import re

from .extraction import FIELDS, _missing, same

PLACEHOLDER = {"dose": "?", "frequence": "?", "duree": "? jours"}


def _qty(v):
    m = re.match(r"\s*(\d+)", str(v or ""))
    return m.group(1) if m else None


def _agree(field, a, b):
    if field == "dose":
        return _qty(a) is not None and _qty(a) == _qty(b)  # on compare la quantité
    return same(a, b)


def _unverified(e, note):
    o = dict(e)
    for f in FIELDS:
        o[f] = PLACEHOLDER[f]
    o["a_confirmer"] = True
    o["note"] = note
    return o


def consensus(a, b):
    """a, b = médicaments extraits des lectures de deux moteurs (ex. EasyOCR, TrOCR)."""
    by_b = {e["nom"]: e for e in b if e["nom"]}
    names_a = {e["nom"] for e in a if e["nom"]}
    out = []
    for e in a:
        if not e["nom"]:
            out.append(dict(e))
            continue
        t = by_b.get(e["nom"])
        if t is None:
            out.append(_unverified(e, "Lu par un seul moteur OCR : à confirmer"))
            continue
        o = dict(e)
        for f in FIELDS:
            if _missing(e[f]) or _missing(t[f]) or not _agree(f, e[f], t[f]):
                o[f] = PLACEHOLDER[f]
        out.append(o)
    for t in b:
        if t["nom"] and t["nom"] not in names_a:
            out.append(_unverified(t, "Lu par un seul moteur OCR : à confirmer"))
    return out

def veto(primary, secondary):
    """primary (TrOCR) fait foi ; si secondary (EasyOCR) lit autre chose, le champ devient '?'."""
    by_s = {e["nom"]: e for e in secondary if e["nom"]}
    names_p = {e["nom"] for e in primary if e["nom"]}
    out = []
    for e in primary:
        o = dict(e)
        s = by_s.get(e["nom"]) if e["nom"] else None
        if s:
            for f in FIELDS:
                if not _missing(e[f]) and not _missing(s[f]) and not _agree(f, e[f], s[f]):
                    o.setdefault("conflits", {})[f] = {"trocr": e[f], "easyocr": s[f]}
                    o[f] = PLACEHOLDER[f]
        out.append(o)
    for s in secondary:
        if s["nom"] and s["nom"] not in names_p:
            out.append(dict(s))   # médicament vu seulement par EasyOCR
    return out