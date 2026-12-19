import json
import re
import sys
import unicodedata
from pathlib import Path
from app.imgprep import deskew

import cv2
import pandas as pd
from rapidfuzz import fuzz, process

from app.ocr_eval import to_lines

ROOT = Path(__file__).resolve().parents[2]
DRUGS = ROOT / "data" / "drugs" / "drugs_v1.csv"
LABELS = ROOT / "data" / "prescriptions" / "labels_synth.csv"
SYNTH_DIR = ROOT / "data" / "images" / "prescriptions" / "synthetic"
REAL_DIR = ROOT / "data" / "images" / "prescriptions" / "anon"
OUT_DIR = ROOT / "results"
CACHE = OUT_DIR / "ocr_cache_brut.json"

SEUIL = 88  # en dessous : le nom n'est pas reconnu, on demande confirmation
FIELDS = ("dose", "frequence", "duree")
OCR_DIGITS = str.maketrans("osl", "051")  # l'OCR lit souvent o/s/l à la place de 0/5/1


def norm(s):
    """Minuscules, sans accents, sans espaces : pour comparer sans se faire piéger par l'OCR."""
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", "", s)


def same(a, b):
    """Compare deux valeurs sans tenir compte des accents, des espaces et du pluriel."""
    return norm(a).rstrip("s") == norm(b).rstrip("s")


def brand_key(name):
    """'Doliprane 1000mg' -> 'Doliprane' (le nom de marque sans le dosage)."""
    toks = []
    for t in name.split():
        if t[0].isdigit():
            break
        toks.append(t)
    return " ".join(toks) if toks else name


NAMES = pd.read_csv(DRUGS, encoding="utf-8")["brand_name"].tolist()
KEY2NAMES = {}
for _n in NAMES:
    KEY2NAMES.setdefault(norm(brand_key(_n)), []).append(_n)
KEYS = list(KEY2NAMES)


def strength_digits(t, key):
    """Chiffres du dosage écrits juste après le nom de marque (ex. 'clamoxyl500mg' -> '500')."""
    pos = t.find(key)
    if pos < 0:
        return ""
    after = t[pos + len(key): pos + len(key) + 10]
    after = re.split(r"[mµu]?g", after)[0].translate(OCR_DIGITS)
    return re.sub(r"\D", "", after)


def match_drug(text):
    """Cherche une marque connue dans le texte, puis vérifie que le dosage lu correspond à la base."""
    t = norm(text)
    if len(t) < 5:
        return None
    best = process.extractOne(t, KEYS, scorer=fuzz.partial_ratio)
    if not best or best[1] < SEUIL:
        return None
    key, score = best[0], best[1]
    digits = strength_digits(t, key)
    names = KEY2NAMES[key]
    if len(names) > 1 and digits:
        pick = max(names, key=lambda n: fuzz.ratio(digits, re.sub(r"\D", "", n)))
    else:
        pick = names[0]
    dosage_ok = (not digits) or fuzz.ratio(digits, re.sub(r"\D", "", pick)) >= 70
    return pick, score, dosage_ok, digits

SUGG_MIN, SUGG_MARGIN = 68, 8   # similarité minimale, écart minimal avec le 2e candidat


def suggest_drug(cand):
    """Nom proche d'un médicament connu mais sous le seuil : proposition à confirmer.
    Seuls les candidats dont le dosage correspond à celui écrit sont retenus."""
    key = norm(brand_key(cand))
    t = re.sub(r"[^a-z]", "", key)
    if len(t) < 5:
        return None
    after = norm(cand)[len(key):][:10]
    digits = re.sub(r"\D", "", re.split(r"[mµu]?g", after)[0].translate(OCR_DIGITS))
    found = []
    for k, score, _ in process.extract(t, KEYS, scorer=fuzz.ratio, limit=5, score_cutoff=SUGG_MIN):
        for n in KEY2NAMES[k]:
            if not digits or fuzz.ratio(digits, re.sub(r"\D", "", n)) >= 70:
                found.append((score, n))
                break
    found.sort(reverse=True)
    if not found:
        return None
    if len(found) > 1 and found[0][0] - found[1][0] < SUGG_MARGIN:
        return None
    return found[0][1], found[0][0]

DOSE_RE = re.compile(
    r"(?:((?<![^\W\d_])\d+|(?<!\w)(?-i:[lI|]))\s*)?"
    r"(c\w{0,2}pri\w{1,3}|cp\b|g\w?lules?|sachets?|ampoules?|"
    r"cuill\w+\s+\w+\s+caf\w+|unit\w{1,2}s?)",
    re.I,
)
DUREE_RE = re.compile(r"(\d+)\s*(jo\w{2,3}s?|jc\w{2,3}|j\b|semaines?|mois)\b", re.I)
DUREE_SEULE_RE = re.compile(r"(?<![/\w])(jours|joury|jcurs|semaines|mois)\b", re.I)
CONT_RE = re.compile(
    r"^\W*(\d|(?-i:[lI|])\s|c\w{0,2}pri|cp\b|g\w?lule|sachet|ampoule|cuill|matin|soir|pendant|qsp)",
    re.I,
)


def canon_unit(u):
    u = u.lower()
    plural = "s" if u.endswith("s") else ""
    if re.match(r"c\w{0,2}pri|cp", u):
        return "comprimé" + plural
    if re.match(r"g\w?lule", u):
        return "gélule" + plural
    if u.startswith("sachet"):
        return "sachet" + plural
    if u.startswith("ampoule"):
        return "ampoule" + plural
    if u.startswith("cuill"):
        return "cuillère à café"
    return "unité" + plural


def parse_dose(t):
    m = DOSE_RE.search(t)
    if not m:
        return None
    qty = m.group(1)
    qty = "?" if qty is None else re.sub(r"[lI|]", "1", qty)  # '?' = chiffre illisible
    return f"{qty} {canon_unit(m.group(2))}"


def parse_freq(t):
    t = t.lower()
    if re.search(r"matin\W*\w{0,2}\W*so\w{1,3}", t):
        return "matin et soir"
    m = re.search(r"(\d)?\s*f\w{2}s\s*[/l|i\s]*\s*(?:par\s*)?j\w{2,3}r", t)
    if m:
        return f"{m.group(1) or '?'} fois/jour"
    m = re.search(r"x\s*(\d)\s*/\s*j", t)
    if m:
        return f"{m.group(1)} fois/jour"
    if "matin" in t:
        return "le matin"
    if re.search(r"so[iuf]r?\b", t):
        return "le soir"
    return None


def parse_duree(t):
    m = DUREE_RE.search(t)
    if m:
        unit = m.group(2).lower()
        if unit.startswith("j"):
            unit = "jours"
        elif unit.startswith("semaine"):
            unit = "semaines"
        return f"{m.group(1)} {unit}"
    m = DUREE_SEULE_RE.search(t)  # durée sans chiffre lisible
    if m:
        unit = m.group(1).lower()
        unit = "mois" if unit == "mois" else ("semaines" if unit.startswith("sem") else "jours")
        return f"? {unit}"
    return None


def extract_line(line):
    """Renvoie un dict (médicament, dose, fréquence, durée) ou None si la ligne n'est pas un médicament."""
    has_colon = ":" in line
    head, rest = line.split(":", 1) if has_colon else (line, line)
    cand = head.lstrip("-•* ").strip()
    m = match_drug(head if has_colon else line)

    dose, freq, duree = parse_dose(rest), parse_freq(rest), parse_duree(rest)
    has_info = any([dose, freq, duree])
    base = {"nom_lu": cand[:60], "dose": dose, "frequence": freq, "duree": duree, "seul": False}

    if m and (has_info or (has_colon and m[1] >= 95)):  # nom seul + « : » : il faut un nom quasi exact
        name, score, dosage_ok, lu = m
        e = {**base, "nom": name, "score": round(score, 1), "a_confirmer": not dosage_ok}
        if not dosage_ok:
            e["note"] = f"dosage lu '{lu}' différent de la base ({name})"
        return e
    if has_info:
        s = suggest_drug(cand)
        if s:
            name, score = s
            return {**base, "nom": name, "score": round(score, 1), "a_confirmer": True,
                    "note": f"Nom lu « {cand[:30]} » : proposition {name}, à confirmer"}
        return {**base, "nom": None, "score": 0, "a_confirmer": True}
    if m and not has_colon:
        # ligne qui ne contient que le nom (la consigne est sur la ligne suivante)
        name, score, dosage_ok, lu = m
        e = {**base, "nom": name, "score": round(score, 1), "a_confirmer": not dosage_ok, "seul": True}
        if not dosage_ok:
            e["note"] = f"dosage lu '{lu}' différent de la base ({name})"
        return e
    return None


def _missing(v):
    return v is None or str(v).startswith("?")


def extract_all(lines):
    out, last = [], None
    for line in lines:
        e = extract_line(line)
        if e is None:
            last = None
            continue
        can_merge = (
            e["nom"] is None
            and last is not None
            and CONT_RE.match(line.lstrip("-•* "))
            and any(_missing(last[f]) for f in FIELDS)
        )
        if can_merge:
            # consigne sur la ligne d'après : on la rattache au médicament précédent
            for f in FIELDS:
                if _missing(last[f]) and e[f] is not None:
                    last[f] = e[f]
        else:
            out.append(e)
            last = e
    return out


def evaluate(labels, extracted_map):
    tp = fp = fn = silent = flagged = 0
    ok = {f: 0 for f in FIELDS}
    a_confirmer = 0
    for img, gt in labels.groupby("image"):
        ext = extracted_map.get(img, [])
        a_confirmer += sum(1 for e in ext if e["a_confirmer"])
        by_name = {}
        for e in ext:
            if e["nom"] and e["nom"] not in by_name:
                by_name[e["nom"]] = e
        gt_names = set(gt.medicament)
        fp += len(set(by_name) - gt_names)
        for r in gt.itertuples():
            e = by_name.get(r.medicament)
            if e is None:
                fn += 1
                continue
            tp += 1
            for f in FIELDS:
                val = e[f]
                if val and same(val, getattr(r, f)):
                    ok[f] += 1
                elif _missing(val):
                    flagged += 1  # champ vide ou '?' : l'app demande au patient
                else:
                    silent += 1  # valeur fausse NON signalée : le cas dangereux
    prec = tp / (tp + fp) if tp + fp else 0
    rec = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0
    total = 3 * tp
    return {
        "meds": tp + fn,
        "precision_nom": round(prec, 3),
        "rappel_nom": round(rec, 3),
        "f1_nom": round(f1, 3),
        "dose_ok_%": round(100 * ok["dose"] / tp, 1) if tp else 0,
        "freq_ok_%": round(100 * ok["frequence"] / tp, 1) if tp else 0,
        "duree_ok_%": round(100 * ok["duree"] / tp, 1) if tp else 0,
        "champs_ok_%": round(100 * sum(ok.values()) / total, 1) if total else 0,
        "champs_signales_%": round(100 * flagged / total, 1) if total else 0,
        "erreurs_silencieuses": silent,
        "lignes_a_confirmer": a_confirmer,
    }


def debug(labels, cache, extracted, limit=25):
    """Affiche les erreurs une par une : attendu, texte lu par l'OCR, problème."""
    shown = 0
    for r in labels.itertuples():
        ext = {e["nom"]: e for e in extracted.get(r.image, []) if e["nom"]}
        e = ext.get(r.medicament)
        errors = []
        if e is None:
            errors.append("NOM NON TROUVÉ")
        else:
            for f in FIELDS:
                val = e[f]
                if val and same(val, getattr(r, f)):
                    continue
                if _missing(val):
                    continue  # signalé : pas une erreur silencieuse
                errors.append(f"{f}: attendu '{getattr(r, f)}' / obtenu '{val}' (NON SIGNALÉ)")
        if not errors:
            continue
        lines = cache.get(r.image, [])
        best = max(lines, key=lambda l: fuzz.ratio(r.ligne.lower(), l.lower()), default="")
        print(f"\n{r.image} | attendu : {r.ligne}")
        print(f"   OCR      : {best}")
        print(f"   problème : {' ; '.join(errors)}")
        shown += 1
        if shown >= limit:
            break


def main():
    OUT_DIR.mkdir(exist_ok=True)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    images = sorted(SYNTH_DIR.glob("synth_*.png")) + sorted(REAL_DIR.glob("presc_*.png"))
    missing = [p for p in images if p.name not in cache]

    if missing:
        import easyocr

        print(f"Lecture OCR de {len(missing)} images (une seule fois, résultat mis en cache)...")
        reader = easyocr.Reader(["fr"], gpu=False)
        for i, p in enumerate(missing, start=1):
            cache[p.name] = to_lines(reader.readtext(deskew(cv2.imread(str(p)))))
            print(f"  OCR [{i}/{len(missing)}] {p.name}")
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    extracted = {name: extract_all(lines) for name, lines in cache.items()}

    labels = pd.read_csv(LABELS, encoding="utf-8")
    rows = []
    for typ in ("imprimee", "manuscrite"):
        sub = labels[labels.type == typ]
        res = evaluate(sub, extracted)
        rows.append({"type": typ, "images": sub.image.nunique(), **res})
    res = evaluate(labels, extracted)
    rows.append({"type": "tous", "images": labels.image.nunique(), **res})

    summary = pd.DataFrame(rows)
    summary.to_csv(OUT_DIR / "extraction_summary.csv", index=False, encoding="utf-8")
    print("\n=== EXTRACTION sur images synthétiques ===")
    print(summary.to_string(index=False))

    real = {p.name: extracted.get(p.name, []) for p in sorted(REAL_DIR.glob("presc_*.png"))}
    (OUT_DIR / "extraction_real.json").write_text(
        json.dumps(real, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n=== Vraies ordonnances ===")
    for name, items in real.items():
        print(f"\n{name}")
        print("  --- extrait ---")
        if not items:
            print("  (rien extrait)")
        for e in items:
            flag = "  [À CONFIRMER]" if e["a_confirmer"] else ""
            note = f"  ({e['note']})" if e.get("note") else ""
            print(f"  {e['nom'] or e['nom_lu']} | {e['dose']} | {e['frequence']} | {e['duree']}{flag}{note}")

    if "debug" in sys.argv[1:]:
        print("\n=== DEBUG : erreurs silencieuses sur images synthétiques ===")
        debug(labels, cache, extracted)


if __name__ == "__main__":
    main()