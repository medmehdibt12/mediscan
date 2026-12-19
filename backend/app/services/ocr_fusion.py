"""Fusion des deux lectures OCR (TrOCR + EasyOCR), zone par zone, avec une confiance PAR CHAMP.

Les deux moteurs lisent les mêmes zones (une zone = une ligne). Chaque lecture est extraite séparément, puis alignée sur
les zones communes. Règles, par champ (nom, dose, fréquence, durée) :
- deux lectures identiques         -> « ok »
- une seule lecture exploitable    -> « uncertain » (valeur proposée, à vérifier)
- deux valeurs différentes         -> « conflict » : AUCUNE n'est retenue, les deux sont montrées
- rien                             -> « missing »

Nom : jamais choisi sur une ressemblance approximative. Il n'est présélectionné que si le nom du catalogue est lu TEL
QUEL dans le texte (occurrence exacte). Sinon « to_choose » : propositions classées, l'utilisateur choisit.

Les confiances sont des scores heuristiques à seuils (pas des probabilités calibrées) ; leur fiabilité est mesurée par
simulation dans tools/eval_fusion.py (voir docs/ETUDE_FUSION.md)."""
import re

from rapidfuzz import fuzz, process

from .. import ml
from ..extraction import FIELDS, KEY2NAMES, KEYS, LEXIQUE_SEUL, _missing, brand_key, extract_all, norm, same

ENGINES = ("trocr", "easyocr")
AGREE_CONF = 0.93          # deux moteurs d'accord
SINGLE_BASE, SINGLE_SPAN = 0.45, 0.30   # un seul moteur : 0.45 à 0.75 selon sa confiance de ligne
CONFLICT_CONF = 0.15
NAME_BOTH, NAME_SINGLE = 0.97, 0.60
OK_MIN = 0.85              # en dessous : jamais « ok »
NEIGHBOR_MIN, MAX_CANDIDATES = 60, 5


def looks_hallucinated(text: str) -> bool:
    """Texte typique d'un TrOCR qui « lit » une signature : mots répétés (« par jours par jours »)."""
    toks = re.findall(r"[^\W\d_]{3,}|\d+|\w+", (text or "").lower())
    bigrams = [(a, b) for a, b in zip(toks, toks[1:]) if a.isalpha() and b.isalpha() and len(a) > 2 and len(b) > 2]
    return len(bigrams) != len(set(bigrams)) or any(toks.count(t) >= 3 and t.isalpha() and len(t) > 2 for t in set(toks))


def _text(z, eng):
    return ((z.get(eng) or {}).get("text") or "").strip()


def _mean_conf(zones, idxs, eng):
    cs = [zones[i][eng]["conf"] for i in idxs if zones[i].get(eng) and zones[i][eng].get("conf") is not None]
    return sum(cs) / len(cs) if cs else None


def tier(r) -> str | None:
    """exact (nom du catalogue lu tel quel) / approx / hors_base (nom du vocabulaire OCR, absent du catalogue)."""
    if r is None or not r.get("nom"):
        return None
    if r["nom"] in LEXIQUE_SEUL:
        return "hors_base"
    return "exact" if r.get("score", 0) >= 99.9 and not r.get("a_confirmer") else "approx"


def neighbors(nom_lu: str, limit: int = 3) -> list[dict]:
    t = norm(brand_key(nom_lu or ""))
    if len(t) < 3:
        return []
    out = []
    for key, score, _ in process.extract(t, KEYS, scorer=fuzz.ratio, limit=limit, score_cutoff=NEIGHBOR_MIN):
        out += [{"name": n, "score": round(float(score), 1)} for n in KEY2NAMES[key]]
    return out


def _candidates(readings: dict, nom_lu: str) -> list[dict]:
    cand: dict[str, dict] = {}
    for eng, r in readings.items():
        if r and r.get("nom") and r["nom"] not in LEXIQUE_SEUL:
            for n in KEY2NAMES.get(norm(brand_key(r["nom"])), [r["nom"]]):     # tous les dosages de la marque
                c = cand.setdefault(n, {"name": n, "score": round(float(r.get("score") or 0), 1), "engines": []})
                c["engines"].append(eng)
    for n in neighbors(nom_lu):
        cand.setdefault(n["name"], {**n, "engines": []})
    return sorted(cand.values(), key=lambda c: (-len(c["engines"]), -c["score"]))[:MAX_CANDIDATES]


def _fuse_name(readings, engines_ran, nom_lu, suspect, conf):
    tiers = {e: tier(r) for e, r in readings.items()}
    exact = {e: readings[e]["nom"] for e, t in tiers.items() if t == "exact"}
    hors = next((readings[e]["nom"] for e, t in tiers.items() if t == "hors_base"), None)
    cands = _candidates(readings, nom_lu)
    base = {"normalized": None, "readings": {e: (readings[e] or {}).get("nom") for e in ENGINES if e in readings},
            "conflicts": None}
    if len(set(exact.values())) > 1:
        return {**base, "value": None, "status": "conflict", "confidence": CONFLICT_CONF, "conflicts": exact,
                "source": "trocr+easyocr"}, cands, "Les deux moteurs lisent deux médicaments différents : choisissez."
    if exact:
        name = next(iter(exact.values()))
        both = len(exact) == 2
        single_ok = len(engines_ran) == 1          # un seul moteur disponible : rien à comparer, l'occurrence exacte suffit
        ok = (both or single_ok) and not suspect and not (conf.get("trocr") is not None and conf["trocr"] < ml.SEUIL)
        c = NAME_BOTH if both else NAME_SINGLE + (0.2 if single_ok else 0)
        return {**base, "value": name, "normalized": name, "status": "ok" if ok else "uncertain",
                "confidence": round(min(c, 0.97) if ok else min(c, 0.8), 2), "source": "+".join(exact)}, cands, None
    if hors:
        return {**base, "value": None, "status": "hors_base", "confidence": 0.0, "source": "vocabulaire OCR"}, [], (
            f"Nom reconnu : « {hors} », mais absent de la base de médicaments : aucune vérification d'interactions "
            "possible. Ajoutez-le au catalogue pour pouvoir le confirmer.")
    best = max((r.get("score") or 0 for r in readings.values() if r and r.get("nom")), default=0)
    if cands:
        return {**base, "value": None, "status": "to_choose", "confidence": round(0.4 * best / 100, 2),
                "source": "ressemblance"}, cands, "Nom non reconnu avec certitude : choisissez dans les propositions."
    return {**base, "value": None, "status": "missing", "confidence": 0.0, "source": None}, [], (
        "Médicament non reconnu : choisissez-le dans la base avant de confirmer.")


def _fuse_field(f, ra, rb, ca, cb, text_a, text_b, suspect):
    va = None if ra is None or _missing(ra.get(f)) else ra[f]
    vb = None if rb is None or _missing(rb.get(f)) else rb[f]
    out = {"value": None, "normalized": None, "readings": {"trocr": va, "easyocr": vb}, "conflicts": None,
           "original_ocr": text_a or text_b or None,
           "engine_conf": {"trocr": None if ca is None else round(ca, 3), "easyocr": None if cb is None else round(cb, 3)}}
    if va is not None and vb is not None:
        if same(va, vb):
            known = [c for c in (ca, cb) if c is not None]
            low = ca is not None and ca < ml.SEUIL
            conf = AGREE_CONF + 0.05 * (sum(known) / len(known) if known else 0)
            ok = not suspect and not low
            return {**out, "value": va, "normalized": va, "status": "ok" if ok else "uncertain",
                    "confidence": round(conf if ok else min(conf, 0.7), 2), "source": "trocr+easyocr"}
        return {**out, "status": "conflict", "confidence": CONFLICT_CONF, "source": "trocr+easyocr",
                "conflicts": {"trocr": va, "easyocr": vb}}
    v, eng, c = (va, "trocr", ca) if va is not None else (vb, "easyocr", cb) if vb is not None else (None, None, None)
    if v is None:
        return {**out, "status": "missing", "confidence": 0.0, "source": None}
    conf = SINGLE_BASE + SINGLE_SPAN * (c if c is not None else 0.5)
    return {**out, "value": v, "normalized": v, "status": "uncertain", "confidence": round(min(conf, 0.75) * (0.6 if suspect else 1), 2),
            "source": eng}


def _align(A, B, to_zone):
    """Associe les entrées des deux moteurs qui partagent au moins une zone (meilleur recouvrement d'abord)."""
    zs_a = [set(to_zone[i] for i in a["idx"]) for a in A]
    zs_b = [set(to_zone[i] for i in b["idx"]) for b in B]
    pairs = sorted(((len(sa & sb), ia, ib) for ia, sa in enumerate(zs_a) for ib, sb in enumerate(zs_b) if sa & sb),
                   reverse=True)
    used_a, used_b, out = set(), set(), []
    for _, ia, ib in pairs:
        if ia in used_a or ib in used_b:
            continue
        used_a.add(ia)
        used_b.add(ib)
        out.append((A[ia], B[ib], zs_a[ia] | zs_b[ib]))
    out += [(a, None, zs_a[i]) for i, a in enumerate(A) if i not in used_a]
    out += [(None, b, zs_b[i]) for i, b in enumerate(B) if i not in used_b]
    return out


def fuse(zones: list[dict]) -> list[dict]:
    """zones : [{box, kind, trocr: {text, conf}|None, easyocr: {text, conf}|None}]. Renvoie les médicaments fusionnés."""
    text_idx = [i for i, z in enumerate(zones) if z.get("kind", "texte") == "texte"]
    ran = tuple(e for e in ENGINES if any(zones[i].get(e) for i in text_idx))
    lines = {e: [_text(zones[i], e) for i in text_idx] for e in ENGINES}
    ext = {e: extract_all(lines[e]) if e in ran else [] for e in ENGINES}
    items = []
    for a, b, zset in _align(ext["trocr"], ext["easyocr"], text_idx):
        zl = sorted(zset)
        readings = {"trocr": a, "easyocr": b}
        text = {e: " ".join(_text(zones[i], e) for i in zl).strip() for e in ENGINES}
        conf = {e: _mean_conf(zones, zl, e) for e in ENGINES}
        suspect = looks_hallucinated(text["trocr"])
        nom_lu = ((a or b) or {}).get("nom_lu") or ""
        name_f, cands, name_note = _fuse_name(readings, ran, nom_lu, suspect, conf)
        fields = {"nom": {**name_f, "original_ocr": text["trocr"] or text["easyocr"] or None}}
        notes = [name_note] if name_note else []
        for f in FIELDS:
            fields[f] = _fuse_field(f, a, b, conf["trocr"], conf["easyocr"], text["trocr"], text["easyocr"], suspect)
            if fields[f]["status"] == "conflict":
                c = fields[f]["conflicts"]
                notes.append(f"Désaccord TrOCR / EasyOCR sur {f} : « {c['trocr']} » ou « {c['easyocr']} ».")
        for r in (a, b):
            if r and r.get("note") and r.get("nom") and tier(r) != "exact" and r["note"] not in notes:
                notes.append(r["note"])
        if suspect:
            notes.append("Lecture suspecte (texte répété) : ce n'est peut-être pas du texte d'ordonnance.")
        low = [e for e in ENGINES if conf[e] is not None and conf[e] < ml.SEUIL]
        if low:
            notes.append(f"Lecture peu fiable ({'/'.join(low)}) : à vérifier.")
        statuses = [v["status"] for v in fields.values()]
        boxes = [zones[i]["box"] for i in zl if zones[i].get("box")]
        items.append({
            "nom_lu": nom_lu or None,
            "nom": name_f["value"],
            "score": next((r["score"] for r in (a, b) if r and r.get("nom") == name_f["value"] and name_f["value"]), None),
            "a_confirmer": any(s != "ok" for s in statuses),
            "note": " ".join(dict.fromkeys(notes)) or None,
            "fields": fields,
            "candidates": cands,
            "ocr_text": {"trocr": text["trocr"] or None, "easyocr": text["easyocr"] or None},
            "zones": zl,
            "box": [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
            if boxes else None,
            "moteurs": [e for e in ENGINES if e in ran],
        })
    return sorted(items, key=lambda it: it["zones"][0] if it["zones"] else 0)
