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
import os
import re

from rapidfuzz import fuzz, process

from .. import ml
from .. import dosage_check
from ..extraction import DCI_OF, FIELDS, is_header, KEY2NAMES, KEYS, LEX_KEY2NAMES, LEX_KEYS, LEXIQUE_SEUL, _missing, brand_key, extract_all, match_drug, norm, same

ENGINES = ("trocr", "easyocr")
AGREE_CONF = 0.93          # deux moteurs d'accord
SINGLE_BASE, SINGLE_SPAN = 0.45, 0.30   # un seul moteur : 0.45 à 0.75 selon sa confiance de ligne
CONFLICT_CONF = 0.15
UN_QUATRE_CONF = 0.6       # « 1 » proposé face à un « 4 » d'EasyOCR : toujours à valider
NAME_BOTH, NAME_SINGLE = 0.97, 0.60
OK_MIN = 0.85              # en dessous : jamais « ok »
NEIGHBOR_MIN, MAX_CANDIDATES = 70, 5   # propositions de noms : en dessous de 70 % de ressemblance, ce serait du bruit
EASY_MIN = float(os.getenv("EASYOCR_CONF_MIN", "0.3"))   # seuil « lecture peu fiable » d'EasyOCR (échelle différente du TrOCR ; non calibré)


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
    return "exact" if r.get("score", 0) >= 99.9 and r.get("dosage_ok", False) else "approx"


def neighbors(nom_lu: str, limit: int = 3) -> list[dict]:
    """Noms proches du nom lu : catalogue d'abord, puis marques reconnues hors base (ANMPS, BDPM). Une proposition « hors base »
    est marquée `hors_base` : la choisir enregistre un produit personnel, sans données d'interactions."""
    t = norm(brand_key(nom_lu or ""))
    if len(t) < 3:
        return []
    out = []
    for key, score, _ in process.extract(t, KEYS, scorer=fuzz.ratio, limit=limit, score_cutoff=NEIGHBOR_MIN):
        out += [{"name": n, "score": round(float(score), 1)} for n in KEY2NAMES[key]]
    seen = {c["name"] for c in out}
    for key, score, _ in process.extract(t, LEX_KEYS, scorer=fuzz.ratio, limit=limit, score_cutoff=NEIGHBOR_MIN):
        out += [{"name": n, "score": round(float(score), 1), "hors_base": True} for n in LEX_KEY2NAMES[key] if n not in seen]
    return sorted(out, key=lambda c: (-c["score"], bool(c.get("hors_base"))))[:limit + 2]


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


def _same_substance(names) -> str | None:
    """Deux noms exacts lus par les deux moteurs pour la MÊME ligne (« AMOXICILLINE 500 mg, CLAMOXYL 500 mg » : l'un lit la
    marque, l'autre la substance) ne sont pas un désaccord s'ils désignent la même substance au même dosage. Renvoie le nom à
    retenir (la marque si elle est parmi eux), sinon None : le désaccord reste un désaccord (substances ou dosages différents)."""
    names = sorted(set(names))
    dcis = {DCI_OF.get(n) for n in names}
    doses = {re.sub(r"\D", "", n) for n in names}
    if len(dcis) != 1 or None in dcis or len(doses) != 1:
        return None
    dci = next(iter(dcis))
    brands = [n for n in names if norm(brand_key(n)) != norm(dci)]
    return (brands or names)[0]


def _fuse_name(readings, engines_ran, nom_lu, suspect, conf):
    tiers = {e: tier(r) for e, r in readings.items()}
    exact = {e: readings[e]["nom"] for e, t in tiers.items() if t == "exact"}
    hors = next((readings[e]["nom"] for e, t in tiers.items() if t == "hors_base"), None)
    cands = _candidates(readings, nom_lu)
    base = {"normalized": None, "readings": {e: (readings[e] or {}).get("nom") for e in ENGINES if e in readings},
            "conflicts": None}
    if len(set(exact.values())) > 1 and (unified := _same_substance(exact.values())):
        exact = {e: unified for e in exact}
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
            f"Nom reconnu : « {brand_key(hors)} » (dosage à vérifier sur l'ordonnance), mais absent de la base de médicaments : aucune vérification d'interactions "
            "possible. Vous pouvez le retenir comme produit personnel (non vérifié) pour le confirmer.")
    best = max((r.get("score") or 0 for r in readings.values() if r and r.get("nom")), default=0)
    if cands:
        return {**base, "value": None, "status": "to_choose", "confidence": round(0.4 * best / 100, 2),
                "source": "ressemblance"}, cands, "Nom non reconnu avec certitude : choisissez dans les propositions."
    return {**base, "value": None, "status": "missing", "confidence": 0.0, "source": None}, [], (
        "Médicament non reconnu : choisissez-le dans la base, ou retenez le nom lu comme produit personnel (non vérifié).")


def un_lu_quatre(trocr, easyocr) -> bool:
    """Les deux lectures ne diffèrent que par des « 1 » (TrOCR) lus « 4 » par EasyOCR : « 1 comprimé » / « 4 comprimés », « 10 jours » /
    « 40 jours ». Sur l'écriture manuscrite, EasyOCR lit « 4 » pour un « 1 » à long trait presque à chaque fois (mesuré : 11 lignes de
    prise sur 13, jamais « 1 ») : son « 4 » n'y apporte donc pas d'information. Le cas inverse (TrOCR 4, EasyOCR 1) reste un désaccord."""
    a, b = (re.sub(r"s\b", "", norm_espaces(v)) for v in (trocr, easyocr))
    return len(a) == len(b) and a != b and all(x == y or (x, y) == ("1", "4") for x, y in zip(a, b))


def norm_espaces(v) -> str:
    return re.sub(r"\s+", " ", str(v or "").lower()).strip()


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
        if un_lu_quatre(va, vb) and ca is not None and ca >= ml.SEUIL and not suspect:
            # valeur proposée, jamais acceptée seule : « uncertain » oblige l'utilisateur à valider d'un clic, l'autre lecture reste offerte
            return {**out, "value": va, "normalized": va, "status": "uncertain", "confidence": UN_QUATRE_CONF, "source": "trocr",
                    "conflicts": {"trocr": va, "easyocr": vb}, "motif": "un_ou_quatre"}
        return {**out, "status": "conflict", "confidence": CONFLICT_CONF, "source": "trocr+easyocr",
                "conflicts": {"trocr": va, "easyocr": vb}}
    v, eng, c = (va, "trocr", ca) if va is not None else (vb, "easyocr", cb) if vb is not None else (None, None, None)
    if v is None:
        return {**out, "status": "missing", "confidence": 0.0, "source": None}
    conf = SINGLE_BASE + SINGLE_SPAN * (c if c is not None else 0.5)
    return {**out, "value": v, "normalized": v, "status": "uncertain", "confidence": round(min(conf, 0.75) * (0.6 if suspect else 1), 2),
            "source": eng}


PRISE_INHABITUELLE = 4      # à partir de 4 comprimés, sachets, gélules... en une prise
_PRISE_RE = re.compile(r"^(\d+)\s+(?:comprim|g[eé]lule|sachet|ampoule|cuill)", re.I)


def unusual_intake(valeur) -> bool:
    """« 4 comprimés », « 7 sachets » en UNE prise : possible mais rare, alors qu'un « 1 » manuscrit est souvent lu 4 ou 7, parfois
    par les deux moteurs à la fois. Leur accord ne suffit donc pas : l'utilisateur doit vérifier. Rien n'est remplacé par « 1 »."""
    m = _PRISE_RE.match(str(valeur or ""))
    return bool(m) and int(m.group(1)) >= PRISE_INHABITUELLE


def _align(A, B, to_zone):
    """Associe les entrées des deux moteurs qui partagent au moins une zone (meilleur recouvrement d'abord ; à recouvrement
    égal, on préfère associer des entrées qui portent un nom, pour ne pas laisser un médicament nommé en double).
    Une entrée sans nom dont toutes les zones sont déjà dans un médicament emporté ne crée pas d'élément à part : sa ligne
    est déjà présentée avec ce médicament (ex. TrOCR lit « Klax 3/jour » là où EasyOCR lit « (max 3 / jour) »)."""
    zs_a = [set(to_zone[i] for i in a["idx"]) for a in A]
    zs_b = [set(to_zone[i] for i in b["idx"]) for b in B]
    pairs = sorted(((len(sa & sb), bool(A[ia].get("nom")) + bool(B[ib].get("nom")), -ia, -ib)
                    for ia, sa in enumerate(zs_a) for ib, sb in enumerate(zs_b) if sa & sb), reverse=True)
    used_a, used_b, out = set(), set(), []
    for _, _, nia, nib in pairs:
        ia, ib = -nia, -nib
        if ia in used_a or ib in used_b:
            continue
        used_a.add(ia)
        used_b.add(ib)
        out.append((A[ia], B[ib], zs_a[ia] | zs_b[ib]))
    covered = set().union(*(z for _, _, z in out)) if out else set()
    for i, a in enumerate(A):
        if i not in used_a and not (not a.get("nom") and zs_a[i] <= covered):
            out.append((a, None, zs_a[i]))
    for i, b in enumerate(B):
        if i not in used_b and not (not b.get("nom") and zs_b[i] <= covered):
            out.append((None, b, zs_b[i]))
    return out


def _recoller(A, B, to_zone):
    """Un moteur lit mal le début d'une ligne de consigne (« ~A cP 3 fois/jour » au lieu de « 1 cp 3 fois/jour ») : elle n'est plus
    reconnue comme la suite du médicament et devient une entrée à part, alors que l'autre moteur lit tout d'un bloc. Une entrée
    sans nom qui suit DIRECTEMENT une entrée nommée, et dont les deux zones sont couvertes par UNE seule entrée de l'autre moteur,
    est rattachée à l'entrée nommée (les champs encore vides sont complétés)."""
    zs = lambda e: {to_zone[i] for i in e["idx"]}
    other = [zs(e) for e in B]
    out = []
    for e in A:
        prev = out[-1] if out else None
        if (prev is not None and prev.get("nom") and not e.get("nom") and prev["idx"][-1] + 1 == e["idx"][0]
                and any((zs(prev) | zs(e)) <= o for o in other)):
            for f in FIELDS:
                if _missing(prev.get(f)) and e.get(f) is not None:
                    prev[f] = e[f]
            prev["idx"] = prev["idx"] + e["idx"]
        else:
            out.append(e)
    return out


def mark_headers(zones: list[dict]) -> None:
    """Les lignes patient / médecin / date ne sont pas des médicaments : kind -> « entete » (jamais présentées comme telles).
    Une seule lecture suffit à la reconnaître, mais seulement si aucun nom de médicament n'y est lu."""
    for z in zones:
        if z.get("kind", "texte") == "texte":
            texts = [_text(z, e) for e in ENGINES]
            if any(is_header(t) for t in texts) and not any(t and match_drug(t) for t in texts):
                z["kind"] = "entete"


def fuse(zones: list[dict]) -> list[dict]:
    """zones : [{box, kind, trocr: {text, conf}|None, easyocr: {text, conf}|None}]. Renvoie les médicaments fusionnés."""
    mark_headers(zones)
    text_idx = [i for i, z in enumerate(zones) if z.get("kind", "texte") == "texte"]
    ran = tuple(e for e in ENGINES if any(zones[i].get(e) for i in text_idx))
    lines = {e: [_text(zones[i], e) for i in text_idx] for e in ENGINES}
    ext = {e: extract_all(lines[e]) if e in ran else [] for e in ENGINES}
    if len(ran) == 2:
        ext = {"trocr": _recoller(ext["trocr"], ext["easyocr"], text_idx), "easyocr": _recoller(ext["easyocr"], ext["trocr"], text_idx)}
    items = []
    for a, b, zset in _align(ext["trocr"], ext["easyocr"], text_idx):
        zl = sorted(zset)
        readings = {"trocr": a, "easyocr": b}
        text = {e: " ".join(_text(zones[i], e) for i in zl).strip() for e in ENGINES}
        conf = {e: _mean_conf(zones, zl, e) for e in ENGINES}
        floor = {"trocr": ml.SEUIL, "easyocr": EASY_MIN}
        dropped = []
        # Lecture illisible : ni nom reconnu, confiance basse, alors que l'autre moteur lit un nom exact -> ses valeurs (dose...)
        # seraient celles d'un autre texte (ex. TrOCR perdu sur un surlignage) : on ne les rattache pas au médicament.
        for eng, other in (("trocr", "easyocr"), ("easyocr", "trocr")):
            r, o = readings[eng], readings[other]
            if r is not None and not r.get("nom") and o is not None and tier(o) == "exact" \
                    and conf[eng] is not None and conf[eng] < floor[eng]:
                readings[eng] = None
                dropped.append(eng)
        a, b = readings["trocr"], readings["easyocr"]
        suspect = looks_hallucinated(text["trocr"]) and "trocr" not in dropped
        nom_lu = ((b or a) or {}).get("nom_lu") or ""            # EasyOCR d'abord : meilleur sur les lignes longues
        hints = []
        for r in (b, a):
            for h in (r or {}).get("hints") or []:
                if not any(fuzz.ratio(norm(h), norm(x)) >= 80 for x in hints):
                    hints.append(h)
        name_f, cands, name_note = _fuse_name(readings, ran, nom_lu, suspect, conf)
        if name_f["status"] == "hors_base":                      # nom reconnu par UN moteur (« Flagyl ») : c'est lui qu'on montre, pas la
            hors = next(r["nom"] for r in (a, b) if tier(r) == "hors_base")      # lecture déformée de l'autre (« Flaqul »)
            nom_lu = brand_key(hors)
        fields = {"nom": {**name_f, "original_ocr": text["trocr"] or text["easyocr"] or None}}
        notes = [name_note] if name_note else []
        for f in FIELDS:
            fields[f] = _fuse_field(f, a, b, conf["trocr"], conf["easyocr"], text["trocr"], text["easyocr"], suspect)
            if fields[f].get("motif") == "un_ou_quatre":
                notes.append("Un « 1 » manuscrit ressemble souvent à un « 4 » : regardez l'ordonnance, puis touchez la bonne valeur.")
            elif f == "dose" and any(unusual_intake(v) for v in fields[f]["readings"].values()):
                if fields[f]["status"] == "ok":
                    fields[f].update(status="uncertain", confidence=min(fields[f]["confidence"], 0.6))
                notes.append("Quantité par prise inhabituelle : un « 1 » manuscrit est souvent lu « 4 » ou « 7 ». Vérifiez sur l'ordonnance.")
            if fields[f]["status"] == "conflict":
                c = fields[f]["conflicts"]
                notes.append(f"Désaccord TrOCR / EasyOCR sur {f} : « {c['trocr']} » ou « {c['easyocr']} ».")
        for r in (a, b):
            if r and r.get("note") and r.get("nom") and (tier(r) != "exact" or r["note"].startswith("Même substance")) \
                    and r["note"] not in notes:
                notes.append(r["note"])
        if suspect:
            notes.append("Lecture suspecte (texte répété) : ce n'est peut-être pas du texte d'ordonnance.")
        for eng in dropped:
            notes.append(f"Lecture {eng} illisible sur cette ligne : écartée (ses valeurs ne sont pas utilisées).")
        low = [e for e in ENGINES if e not in dropped and conf[e] is not None and conf[e] < floor[e]]
        if low:
            notes.append(f"Lecture peu fiable ({'/'.join(low)}) : à vérifier.")
        dose_chk = dosage_check.check_readings(name_f["value"] or nom_lu, [text["trocr"], text["easyocr"]],
                                               DCI_OF.get(name_f["value"] or ""))
        if dose_chk.status == dosage_check.INCOHERENTE:
            notes.append(dose_chk.note)
        statuses = [v["status"] for v in fields.values()]
        boxes = [zones[i]["box"] for i in zl if zones[i].get("box")]
        items.append({
            "nom_lu": nom_lu or None,
            "hints": hints[:4],
            "nom": name_f["value"],
            "score": next((r["score"] for r in (a, b) if r and r.get("nom") == name_f["value"] and name_f["value"]), None),
            "a_confirmer": any(s != "ok" for s in statuses) or dose_chk.status == dosage_check.INCOHERENTE,
            "note": " ".join(dict.fromkeys(notes)) or None,
            "fields": fields,
            "dosage_check": dose_chk.to_dict(),
            "candidates": cands,
            "ocr_text": {"trocr": text["trocr"] or None, "easyocr": text["easyocr"] or None},
            "zones": zl,
            "box": [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
            if boxes else None,
            "moteurs": [e for e in ENGINES if e in ran],
        })
    return sorted(items, key=lambda it: it["zones"][0] if it["zones"] else 0)


# Un chiffre seul ne suffit pas (dates, numéros de téléphone, numéros d'ordre) : il faut une unité, un rythme ou une durée.
_SIGNE_DE_PRESCRIPTION = re.compile(
    r"\d\s*(?:mg|mcg|[µu]g|g\b|ml|ui\b|cp\b|c\.|x\b|h\b|/\s*j)"
    r"|\b(?:fois|jours?|semaines?|mois|matin|soir|midi|comprim\w*|g[eé]lules?|sachets?|cuill\w*|ampoules?|"
    r"si\s+(?:besoin|douleur|fi[eè]vre|toux)|pendant|chaque|toutes)\b", re.I)


def unused_lines(zones: list[dict], items: list[dict]) -> list[dict]:
    """Lignes de texte lues mais rattachées à AUCUN médicament, et qui ressemblent à une prescription (chiffre, dose, durée, rythme).
    Sans ce signal, une ligne illisible disparaît : l'utilisateur ne sait pas qu'elle existe. Les en-têtes (patient, médecin, date)
    et les zones non texte (tampon, signature) ne sont jamais signalées."""
    used = {i for it in items for i in it.get("zones", [])}
    out = []
    for i, z in enumerate(zones):
        if i in used or z.get("kind", "texte") != "texte":
            continue
        texts = [t for t in (_text(z, e) for e in ENGINES) if t and t.strip()]
        if not texts or not any(_SIGNE_DE_PRESCRIPTION.search(t) for t in texts):
            continue
        out.append({"box": z.get("box"), "text": max(texts, key=len)[:120]})
    return out
