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


LEXIQUE = ROOT / "data" / "lexique" / "ocr_v2.csv"   # noms vus à l'entraînement du TrOCR, hors catalogue

_cat = pd.read_csv(DRUGS, encoding="utf-8")
NAMES = _cat["brand_name"].tolist()
DCI_OF = {r.brand_name: str(r.dci).strip().lower() for r in _cat.itertuples()}
KEY2NAMES = {}
for _n in NAMES:
    KEY2NAMES.setdefault(norm(brand_key(_n)), []).append(_n)
KEYS = list(KEY2NAMES)

# Lexique de reconnaissance seule : ces noms sont lisibles par l'OCR mais n'ont ni DCI ni interactions dans la base.
LEX_KEY2NAMES = {}
if LEXIQUE.exists():
    for _n in pd.read_csv(LEXIQUE, encoding="utf-8")["brand_name"].tolist():
        if _n not in DCI_OF:
            LEX_KEY2NAMES.setdefault(norm(brand_key(_n)), []).append(_n)
LEX_KEYS = list(LEX_KEY2NAMES)
LEXIQUE_SEUL = {n for v in LEX_KEY2NAMES.values() for n in v}
_LEX_ALL = sorted(LEXIQUE_SEUL)


def set_catalog(rows):
    """Recharge le catalogue de reconnaissance depuis la base : [(nom de marque, DCI)].
    Modifie les structures EN PLACE (d'autres modules les importent par référence). Un nom du lexique qui entre au
    catalogue (proposition validée) cesse d'être « hors base »."""
    NAMES[:] = [n for n, _ in rows]
    DCI_OF.clear()
    DCI_OF.update({n: str(d or "").strip().lower() for n, d in rows})
    KEY2NAMES.clear()
    for n in NAMES:
        KEY2NAMES.setdefault(norm(brand_key(n)), []).append(n)
    KEYS[:] = list(KEY2NAMES)
    _rebuild_lexicon()


# Noms de marque des produits importés (ANMPS, BDPM) : l'OCR sait les lire, mais ils n'ont ni DCI ni interactions dans
# la base de médicaments. Ils passent par le même niveau « reconnu, hors base » que le lexique d'entraînement.
_PRODUCT_ALL: list[str] = []


def set_product_names(names):
    """Charge les noms de marque des produits importés. Les marques déjà au catalogue sont ignorées (le catalogue gagne)."""
    seen = {}
    for n in names:
        b = brand_key(str(n or "").strip()).strip()
        k = norm(b)
        if len(k) >= 5 and k not in KEY2NAMES and k not in seen:
            seen[k] = b.capitalize()
    _PRODUCT_ALL[:] = sorted(seen.values())
    _rebuild_lexicon()


def _rebuild_lexicon():
    LEX_KEY2NAMES.clear()
    for n in _LEX_ALL:
        if n not in DCI_OF:
            LEX_KEY2NAMES.setdefault(norm(brand_key(n)), []).append(n)
    for n in _PRODUCT_ALL:                      # un produit déjà connu du catalogue ou du lexique n'ajoute rien
        k = norm(brand_key(n))
        if k not in KEY2NAMES and k not in LEX_KEY2NAMES:
            LEX_KEY2NAMES[k] = [n]
    LEX_KEYS[:] = list(LEX_KEY2NAMES)
    LEXIQUE_SEUL.clear()
    LEXIQUE_SEUL.update(n for v in LEX_KEY2NAMES.values() for n in v)


def _leading_number(after):
    """Nombre collé au nom ('500maoalulos' -> '500'), 'o/s/l' lus comme 0/5/1. Vide si aucun vrai chiffre."""
    after = re.split(r"[mµu]?g", after)[0]
    m = re.match(r"[0-9osl]{1,5}", after)
    if not m or not any(c.isdigit() for c in m.group()):
        return ""
    return re.sub(r"\D", "", m.group().translate(OCR_DIGITS))


def strength_digits(t, key):
    """Chiffres du dosage écrits juste après le nom de marque (ex. 'clamoxyl500mg' -> '500')."""
    pos = t.find(key)
    if pos < 0:
        return ""
    after = t[pos + len(key): pos + len(key) + 10]
    return _leading_number(after)   # '500 ma oalulos' -> '500', pas '500011'


def _fold_with_breaks(text):
    """Comme norm(), mais renvoie aussi les positions où un mot commence (là où des espaces ont été retirés)."""
    s = unicodedata.normalize("NFD", str(text).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    out, starts, pending = [], set(), False
    for c in s:
        if c.isspace():
            pending = True
            continue
        if pending:
            starts.add(len(out))
            pending = False
        out.append(c)
    return "".join(out), starts


COURT_HORS_BASE, COURT_MIN = 5, 95   # nom hors base de 5 lettres : une seule lettre d'écart suffit à en inventer un (« Gé Tapres » -> « Genta »)
EMBED_MIN = 3   # lettres collées devant un nom connu, dans le même mot : c'est un autre mot, pas un nom bruité


def _embedded(t, starts, a):
    """Vrai si le nom trouvé en position a est la fin d'un mot plus long (ex. 'prednisolone' dans 'methylprednisolone')."""
    n, i = 0, a
    while i > 0 and i not in starts and t[i - 1].isalpha():
        n, i = n + 1, i - 1
    return n >= EMBED_MIN


def _candidates(t, starts, keys, key2names, lexicon):
    out = []
    for key, score, _ in process.extract(t, keys, scorer=fuzz.partial_ratio, limit=6, score_cutoff=SEUIL):
        if len(key) <= 4 or (lexicon and len(key) <= COURT_HORS_BASE and score < COURT_MIN):
            continue
        if len(key) > len(t):                 # texte plus court que le nom : comparaison complète, pas « contenu dans »
            score = fuzz.ratio(key, t)
            if score < SEUIL:
                continue
        elif _embedded(t, starts, fuzz.partial_ratio_alignment(key, t).dest_start):
            continue   # « Levamlodipine » n'est pas « Amlodipine » : deux médicaments différents
        out.append((score, len(key), key, key2names[key], lexicon))
    return out


def match_drug(text):
    """Cherche une marque connue dans le texte, puis vérifie que le dosage lu correspond à la base.
    Garde-fous : un nom contenu dans un mot plus long est écarté ; entre deux noms quasi aussi bien lus,
    le plus long (le plus spécifique) l'emporte ; le lexique (hors catalogue) ne passe que s'il colle au moins aussi bien."""
    t, starts = _fold_with_breaks(text)
    if len(t) < 5:
        return None
    cands = _candidates(t, starts, KEYS, KEY2NAMES, False)
    if LEX_KEYS:
        cands += _candidates(t, starts, LEX_KEYS, LEX_KEY2NAMES, True)
    if not cands:
        return None
    top = max(c[0] for c in cands)
    score, _, key, names, _lex = max((c for c in cands if c[0] >= top - 2), key=lambda c: (c[1], c[0], not c[4]))
    digits = strength_digits(t, key)
    if len(names) > 1 and digits:
        pick = max(names, key=lambda n: fuzz.ratio(digits, re.sub(r"\D", "", n)))
    else:
        pick = names[0]
    # plusieurs dosages possibles et aucun lu : on ne choisit pas en silence
    dosage_ok = (not digits and len(names) == 1) or (bool(digits) and fuzz.ratio(digits, re.sub(r"\D", "", pick)) >= 70)
    return pick, score, dosage_ok, digits


def _dosage_note(name, lu):
    if lu:
        return f"dosage lu '{lu}' différent de la base ({name})"
    key = norm(brand_key(name))
    others = [n for n in KEY2NAMES.get(key, []) if n != name]
    return f"dosage non lu, plusieurs possibles ({', '.join([name] + others)}) : choisissez celui de l'ordonnance"


def co_listed(text):
    """Noms de médicaments cités dans une même ligne ('AMOXICILLINE 500 mg, CLAMOXYL 500 mg, 2 gélules...').
    Renvoie [(nom, score, dosage_ok)] pour chaque segment séparé par , ; + ou « ou », en gardant 1 entrée par nom."""
    out, seen = [], set()
    for seg in re.split(r"\s*[,;]\s*|\s+\+\s+|\s+ou\s+", text):
        m = match_drug(seg)
        if m and m[0] not in seen:
            seen.add(m[0])
            out.append((m[0], m[1], m[2]))
    return out


SUGG_MIN, SUGG_MARGIN = 68, 8   # similarité minimale, écart minimal avec le 2e candidat


def suggest_drug(cand):
    """Nom proche d'un médicament connu mais sous le seuil : proposition à confirmer.
    Seuls les candidats dont le dosage correspond à celui écrit sont retenus."""
    key = norm(brand_key(cand))
    t = re.sub(r"[^a-z]", "", key)
    if len(t) < 5:
        return None
    after = norm(cand)[len(key):][:10]
    digits = _leading_number(after)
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
    r"(c\w{0,2}pri\w{1,3}|cp\b|g\w?lules?|g[eé\w]l\.|sach\w{0,3}\.?|ampoules?|bouff\w{0,4}\.?|"
    r"cuill\w+\s+\w+\s+(?:caf\w+|soupe)|c\.\s*[àa]\s*(?:soupe|caf\w+)|unit\w{1,2}s?)",
    re.I,
)
DUREE_RE = re.compile(r"(\d+)\s*(jo\w{2,3}s?|jc\w{2,3}|jrs?\b|j\b|sem(?:aines?\b|\.|\b)|mois)", re.I)
DUREE_SEULE_RE = re.compile(r"(?<![/\w])(jours|joury|jcurs|semaines|mois)\b", re.I)
CONT_RE = re.compile(
    r"^\W*(\d|(?-i:[lI|])\s|ap{1,2}li\w{2,5}\s|c\w{0,2}pri|cp\b|g\w?lule|sachet|ampoule|cuill|matin|soir|pendant|qsp|[(c]?max\b|toutes\b|chaque\b|si\s)",
    re.I,
)


def canon_unit(u):
    """Unité au singulier ; parse_dose met le pluriel selon la quantité ('2 gél.' -> '2 gélules')."""
    u = u.lower()
    if re.match(r"c\w{0,2}pri|cp", u):
        return "comprimé"
    if re.match(r"g\w?lule|g[eé\w]l\.", u):
        return "gélule"
    if u.startswith("sach"):
        return "sachet"
    if u.startswith("ampoule"):
        return "ampoule"
    if u.startswith("bouff"):
        return "bouffée"
    if "soupe" in u:
        return "cuillère à soupe"
    if u.startswith("cuill") or u.startswith("c."):
        return "cuillère à café"
    return "unité"


def parse_dose(t):
    # « cp (TIMOFEROL 50) 1 comprimé matin » : la forme galénique « cp » précède la prise « 1 comprimé » ; on préfère
    # l'occurrence qui porte une quantité chiffrée, sinon la première.
    found = list(DOSE_RE.finditer(t))
    if not found:
        return None
    m = next((x for x in found if x.group(1) and x.group(1).isdigit()), found[0])
    qty = m.group(1)
    qty = "?" if qty is None else re.sub(r"[lI|]", "1", qty)  # '?' = chiffre illisible
    unit = canon_unit(m.group(2))
    plural = (qty.isdigit() and int(qty) > 1) or (qty == "?" and m.group(2).lower().endswith("s"))
    if plural and unit not in ("cuillère à café", "cuillère à soupe"):
        unit += "s"
    return f"{qty} {unit}"


MOTIF_RE = re.compile(r"\bsi\s+(?:besoin|douleurs?|fi[eè]vre|toux|naus[eé]es?|vomissements?)\b")
MAX_RE = re.compile(r"(?<![a-z])[(c]?\s*max(?:imum)?\.?\s*(\d{1,2})\s*(?:fois\s*)?/\s*j\w*", re.I)
CHAQUE_RE = re.compile(r"(?:[tr][a-zéè]{3,5}s?\s*les|chaque)\s*(\d{1,2})\s*t?h(?:eures?)?\b", re.I)


# « 1 cp par jour » = 1 fois/jour. « 2 cp par jour » ne dit pas en combien de prises : on ne devine pas.
UN_PAR_JOUR_RE = re.compile(r"(?<![\d,.])1\s*(?:cp|comprim\w*|g[eé]l\w*\.?|sach\w*\.?|ampoules?)\s*(?:par\s+|/\s*)jo\w{1,2}r\b")
# « Tapres » : la lettre d'avant collée au mot.
REPAS_RE = re.compile(r"\b[a-zé]?(avant|apr[eèé]s|pendant)\s+(chaque\s+|les?\s+)?repas\b", re.I)


def parse_freq(t):
    """Rythme de prise. « si douleur (max 3/jour) » est une prise À LA DEMANDE avec un plafond, pas un rythme régulier :
    le plafond n'est jamais lu comme « 3 fois/jour »."""
    t = t.lower()
    m = CHAQUE_RE.search(t)
    if m and 1 <= int(m.group(1)) <= 24:
        return f"toutes les {int(m.group(1))} h"
    motif = MOTIF_RE.search(t)
    mx = MAX_RE.search(t)
    if mx:
        plafond = f"max {mx.group(1)}/jour"
        return f"{motif.group(0)} ({plafond})" if motif else plafond
    if motif:
        return motif.group(0)
    if re.search(r"matin\W*(?:\w{1,2}\W+){0,2}midi\W*(?:\w{1,2}\W+){0,2}so\w{1,3}", t):
        return "3 fois/jour"
    if re.search(r"matin\W*(?:\w{1,2}\W+){0,2}so\w{1,3}", t):    # « matin et soir », « le matin et le soir », « matin/soir »
        return "matin et soir"
    m = re.search(r"(\d)?\s*[ft]\w{2}s\s*[/l|i\s]*\s*(?:par\s*)?j\w{2,3}r", t)   # « tois » : f lu t
    if m:
        return f"{m.group(1) or '?'} fois/jour"
    m = re.search(r"x\s*(\d)\s*/\s*j", t) or re.search(r"(?<![\d/])(\d)\s*x?\s*/\s*j", t)   # x2/j, 2x/jour, 1/j
    if m:
        return f"{m.group(1)} fois/jour"
    if re.search(r"r[eé]v\w?[il1]l", t):
        return "le matin"
    if "matin" in t:
        return "le matin"
    if re.search(r"couch\w{1,3}", t) or re.search(r"so[iuf]r?\b", t):
        return "le soir"
    if UN_PAR_JOUR_RE.search(t):
        return "1 fois/jour"
    m = REPAS_RE.search(t)                       # en dernier : un rythme chiffré (« 3 fois/jour après les repas ») passe avant
    if m:
        art = (m.group(2) or "").strip()
        return " ".join(x for x in ("après" if m.group(1).startswith("apr") else m.group(1), "les" if art == "le" else art, "repas") if x)
    return None


def parse_duree(t):
    t = re.sub(r"(?<![A-Za-zÀ-ÿ'’])[lI|]\s?(?=(?:mois|semaines?|jours?)\b)", "1", t)    # « Imois » : le « 1 » lu comme un I
    m = DUREE_RE.search(t)
    if m:
        unit = m.group(2).lower()
        if unit.startswith("j"):
            unit = "jours"
        elif unit.startswith("sem"):
            unit = "semaines"
        return f"{m.group(1)} {unit}"
    m = DUREE_SEULE_RE.search(t)  # durée sans chiffre lisible
    if m:
        unit = m.group(1).lower()
        unit = "mois" if unit == "mois" else ("semaines" if unit.startswith("sem") else "jours")
        return f"? {unit}"
    return None


def _apply_colist(e, text):
    """Plusieurs noms sur la même ligne : même substance -> un seul médicament ; sinon on garde les autres à part."""
    cl = co_listed(text)
    if len(cl) < 2:
        return
    dcis = {DCI_OF.get(n) for n, _, _ in cl}
    dci = next(iter(dcis)) if len(dcis) == 1 else None
    generic = [c for c in cl if dci and norm(brand_key(c[0])) == norm(dci)]
    brand = [c for c in cl if c not in generic]
    # Fusion seulement pour « DCI + une marque » (même produit écrit deux fois). Deux marques de la même substance
    # (ex. Doliprane + Efferalgan) restent deux lignes : double prise de paracétamol à signaler, jamais à masquer.
    if dci and generic and len(brand) <= 1:
        name, score, ok = (brand or generic)[0]
        autres = [c[0] for c in cl if c[0] != name]
        e.update(nom=name, score=round(score, 1), a_confirmer=not ok, dosage_ok=ok)
        e["note"] = (f"Même substance citée sous plusieurs noms ({name}, {', '.join(autres)}) : une seule prise à confirmer."
                     if ok else f"dosage lu différent de la base ({name})")
    else:
        e["coligne"] = [c for c in cl if c[0] != e["nom"]]
        e["a_confirmer"] = True
        e["note"] = "Plusieurs médicaments sur la même ligne : vérifiez chacun (même consigne recopiée)."


FIN_DU_NOM = {"si", "pendant", "matin", "soir", "midi", "toutes", "chaque", "max", "avant", "apres", "par", "avec", "en", "au"}
# Numéro de liste en début de ligne : « 2) Oméprazole 20 mg », « 1) Flagyl », « 2/ Oméprazole » (TrOCR lit souvent « ) » comme « / »).
# Sans cela, le chiffre arrête la lecture du nom et la ligne entière devient le nom lu. « 2 bouffées » et « 1/j » ne sont pas touchés.
LIST_MARK_RE = re.compile(r"^\s*[\(\[]?\d{1,2}\s*(?:\)|\]|/\s|\.\s)\s*")


# « 2) Gaviscon 250 mg » souvent lu « 2j Gaviscon 250 mg » : sans correction, le numéro devient une durée de « 2 jours ». On ne corrige
# que devant un mot suivi d'un dosage, ou un mot à majuscule qui n'est pas une consigne (« 7j Toutes les 8 h » reste une durée).
LIST_J_RE = re.compile(
    r"^(\W*\d{1,2})[jJ]\s+(?=[A-Za-zÀ-ÿ\-]{4,}\s+\d+(?:[.,]\d+)?\s*(?:m[g9q]|mcg|[µu]g|g\b|%)"
    r"|(?!Tou[ts]|Matin|Soir|Midi|Pendant|Avant|Apr|Chaque|Puis|Appl)[A-ZÀ-Ý][a-zà-ÿ]{3,})")


def strip_list_mark(line):
    return LIST_MARK_RE.sub("", line, count=1)


# Dosage écrit juste après le nom (« Gaviscon 250 m9 », « Flagyl 500 mq ») : preuve que la ligne nomme un médicament, même inconnu.
_AVANT_DUREE_RE = re.compile(r"^\W*((?:[A-Za-zÀ-ÿ\d]{1,3}\W+){0,3}?)([A-Za-zÀ-ÿ]{5,8})\W+[\dIl/]{1,3}[\s_]*(?:jo|j\b|sem|mois)", re.I)


def is_duration_line(line):
    """Ligne de consigne : « pendant 7 jours », même mal lue (« bendant », « sindant », « endant », « Le 8h pendont ») : jamais un nom de
    médicament, toujours la suite du précédent. Seuls des mots très courts peuvent la précéder : « Xyzal pendant 7 jours » n'en est pas une."""
    r = REPAS_RE.search(line)                          # « U CD après chaque repas » (« 1 cp » mal lu) : même raisonnement
    if r and all(len(w) <= 3 for w in re.findall(r"[^\W_]+", line[:r.start()])):
        return True
    m = _AVANT_DUREE_RE.match(line)
    return bool(m) and fuzz.ratio(norm(m.group(2)), "pendant") >= 70


FORCE_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:m[g9q]|mcg|[µu]g|g|ml|%)(?![A-Za-zÀ-ÿ])", re.I)


def unknown_name(line):
    """Ligne qui nomme un médicament ABSENT de la base : « 2) Gaviscon 250 mg », « 1) Flagyl ». Renvoie (nom lu, dosage écrit ?) ou None.
    Il faut une preuve : un dosage après le nom, ou un numéro de liste (alors confirmé seulement si une consigne suit, cf. extract_all)."""
    if HEADER_RE.search(line) or ":" in line:
        return None
    nu = strip_list_mark(line).lstrip("-–—•*. ")
    m = re.match(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'\-]{3,}(?:\s+[A-Za-zÀ-ÿ'\-]+){0,2}", nu)
    if not m or norm(m.group().split()[0]) in STOP_LEAD | STOP_HINTS | CONSIGNES:
        return None
    force = bool(FORCE_RE.match(nu[m.end():].lstrip(" ,")))
    if not force and not LIST_MARK_RE.match(line):
        return None
    return m.group().strip(), force


CONSIGNES = {"appliquer", "prendre", "mettre", "instiller", "toutes", "chaque", "jusqu", "avant", "apres", "renouveler", "faire"}


STOP_HINTS = {"voie", "orale", "sol", "buv", "comprime", "comprimes", "gelule", "gelules", "sirop", "ampoule", "poudre"}
MARQUE_RE = re.compile(r"\(\s*([A-ZÉÈÀÇÂÊÎÔÛ][A-ZÉÈÀÇÂÊÎÔÛ'\-]{3,}(?:\s+[A-ZÉÈÀÇÂÊÎÔÛ][A-ZÉÈÀÇÂÊÎÔÛ'\-]{2,})*)")


def name_hints(line):
    """Indices de nom pour un médicament ABSENT du catalogue, à chercher dans la base officielle : marque en MAJUSCULES entre
    parenthèses (« … cp (TIMOFEROL 50) ») puis substances écrites avant le premier « ; » (« acide ascorbique * 30 mg + fer … »).
    Ce ne sont que des pistes de recherche : rien n'en est retenu comme nom de médicament."""
    out = []
    for m in MARQUE_RE.finditer(line):
        if norm(m.group(1)) not in STOP_HINTS and m.group(1).strip() not in out:
            out.append(m.group(1).strip())
    if ";" in line:
        for part in re.split(r"\s\+\s", line.split(";", 1)[0]):
            sub = re.split(r"[*\d]", part, 1)[0].strip(" -•*")
            inner = re.search(r"\(([^)]+)\)?", sub)
            sub = re.sub(r"\s*\([^)]*\)?", "", sub).strip()
            if len(sub) < 5 and inner:                                      # « fer (sulfate ferreux) » -> « sulfate ferreux »
                sub = inner.group(1).strip()
            if len(re.sub(r"[^A-Za-zÀ-ÿ]", "", sub)) >= 5 and sub.lower() not in [h.lower() for h in out]:
                out.append(sub)
    # « – LACTIBIANE, 1 sachet… » / « Lactibiane 1 sachet… » : les premiers mots, avant la virgule, les deux-points ou le premier chiffre
    lead = re.split(r"[,:;*()\[\]|{}\d]", strip_list_mark(line).lstrip("-–—•* ").strip(), 1)[0].strip()
    words = [w for w in lead.split() if re.sub(r"[^A-Za-zÀ-ÿ]", "", w)]
    for i, w in enumerate(words):
        if i >= 1 and norm(w) in FIN_DU_NOM:                           # « Toplexil si toux » : le nom s'arrête où la consigne commence
            words = words[:i]
            break
    if len(words) > 3:
        words = words[:1]                                              # pas de séparateur lisible : on garde le premier mot
    lead = " ".join(words)
    if (len(re.sub(r"[^A-Za-zÀ-ÿ]", "", lead)) >= 5 and norm(lead) not in STOP_LEAD
            and not any(fuzz.ratio(norm(lead), norm(h)) >= 80 for h in out)):
        out.append(lead)
    return out[:4]


STOP_LEAD = {"prendre", "traitement", "ordonnance", "posologie", "matin", "soir", "pendant", "voie orale", "dose", "duree",
             "renouvelable", "comprime", "comprimes", "gelule", "gelules", "sachet", "sachets"}


HEADER_RE = re.compile(
    r"\b(patient(?:e)?|madame|monsieur|mme|mlle|docteur|dr|n[ée]\(?e?\)?\s+le|ordonnance|adeli|rpps|cabinet|m[ée]decin)\b"
    r"|\b\d{1,2}\s+(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+\d{4}\b"
    r"|\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+\d{1,2}\b|\b\d+\s*ans\b|\b\d+\s*kg\b",
    re.I,
)


def is_header(text):
    """Ligne d'en-tête (patient, médecin, date) : jamais un médicament, sauf si un nom de médicament y est lu."""
    return bool(text and HEADER_RE.search(text)) and match_drug(text) is None


def extract_line(line):
    """Renvoie un dict (médicament, dose, fréquence, durée) ou None si la ligne n'est pas un médicament."""
    line = LIST_J_RE.sub(r"\1) ", line)
    has_colon = ":" in line
    head, rest = line.split(":", 1) if has_colon else (line, line)
    cand = strip_list_mark(head).lstrip("-•* ").strip()
    m = match_drug(head if has_colon else line)
    if m and m[1] < 100 and is_duration_line(line):
        m = None                                        # « sindant 14 jours » ressemble à une marque : c'est « pendant »

    dose, freq, duree = parse_dose(rest), parse_freq(rest), parse_duree(rest)
    has_info = any([dose, freq, duree])
    hints = name_hints(line)
    nom_lu = hints[0] if (hints and not has_colon) else cand[:60]      # ligne « DCI ; voie ; forme (MARQUE) » : la marque, pas 60 caractères
    base = {"nom_lu": nom_lu, "hints": hints, "dose": dose, "frequence": freq, "duree": duree, "seul": False}

    if m and (has_info or (has_colon and m[1] >= 95)):  # nom seul + « : » : il faut un nom quasi exact
        name, score, dosage_ok, lu = m
        e = {**base, "nom": name, "score": round(score, 1), "a_confirmer": not dosage_ok, "dosage_ok": dosage_ok}
        if not dosage_ok:
            e["note"] = _dosage_note(name, lu)
        _apply_colist(e, head if has_colon else line)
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
        e = {**base, "nom": name, "score": round(score, 1), "a_confirmer": not dosage_ok, "seul": True, "dosage_ok": dosage_ok}
        if not dosage_ok:
            e["note"] = _dosage_note(name, lu)
        _apply_colist(e, line)          # « AMOXICILLINE 500 mg, CLAMOXYL 500 mg » : plusieurs noms même si la consigne est illisible
        return e
    if not m and (u := unknown_name(line)):
        # nom absent de la base, consigne sur la ligne suivante : sans cette entrée, la consigne prenait la place du nom
        nom, force = u
        return {**base, "nom_lu": nom, "hints": hints or [nom], "seul": True, "nom": None, "score": 0, "a_confirmer": True,
                "inconnu": True, "force": force}
    return None


def _missing(v):
    return v is None or str(v).startswith("?")


def _complete_plafond(last, e):
    """Ligne « (max 3/jour) » qui complète un « si douleur » déjà lu, même si tous les champs sont remplis."""
    return bool((e.get("frequence") or "").startswith("max ") and (last.get("frequence") or "").startswith("si "))


def extract_all(lines):
    """Médicaments d'une liste de lignes. Chaque entrée porte `idx` : positions des lignes d'origine (traçabilité,
    et alignement entre deux moteurs OCR qui lisent les mêmes zones)."""
    out, last = [], None
    for i, line in enumerate(lines):
        e = extract_line(line)
        if e is None:
            last = None
            continue
        can_merge = (
            e["nom"] is None
            and not e.get("inconnu")
            and last is not None
            and (CONT_RE.match(line.lstrip("-•* ")) or is_duration_line(line))
            and (any(_missing(last[f]) for f in FIELDS) or _complete_plafond(last, e))
        )
        if can_merge:
            # consigne sur la ligne d'après : on la rattache au médicament précédent
            for f in FIELDS:
                if _missing(last[f]) and e[f] is not None:
                    last[f] = e[f]
            fr = e.get("frequence")
            if fr and fr.startswith("max ") and last.get("frequence", "") and last["frequence"].startswith("si ") \
                    and "(max" not in last["frequence"]:
                last["frequence"] = f"{last['frequence']} ({fr})"       # « 1 cp si douleur » + « (max 3/jour) »
            last["idx"].append(i)
        else:
            e["idx"] = [i]
            out.append(e)
            last = e
            for name, score, ok in e.pop("coligne", []):   # même consigne, autre médicament : entrée séparée
                out.append({**e, "idx": [i], "nom": name, "score": round(score, 1), "a_confirmer": True, "dosage_ok": ok,
                            "note": "Même ligne que le médicament précédent : vérifiez ce nom et le dosage."})
    # nom inconnu sans dosage écrit ni consigne à la suite (« 12. Rue Habib ») : rien ne prouve que c'est un médicament
    return [e for e in out if not e.get("inconnu") or e["force"] or any(e[f] is not None for f in FIELDS)]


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