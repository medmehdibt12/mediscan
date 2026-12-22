"""Extraction du « Répertoire des médicaments génériques » de l'ANMPS (Tunisie) : PDF -> CSV.

Le PDF est un tableau Word : pour chaque groupe générique, une ligne par spécialité (R = référence, G = générique) avec
le nom, le laboratoire et les excipients à effet notoire. Les lignes horizontales du tableau délimitent les lignes ;
les trois colonnes sont délimitées par les segments de ces traits. Rien n'est déduit : un champ absent reste vide.

Usage : python -m app.connectors.anmps_pdf <répertoire.pdf> <sortie.csv>"""
import csv
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

COLUMNS = ["page", "row", "dci", "route", "group", "role", "name_full", "brand", "strength", "form", "pack",
           "manufacturer", "excipients", "flags"]

_FOOT = re.compile(r"Répertoire des médicaments génériques", re.I)
_UNIT = r"(?:mg|g|µg|mcg|ug|ml|l|ui|u\.i\.|iu|mmol|meq|%|mui|ku)"
_END = r"(?![A-Za-zµ])"
_STRENGTH = re.compile(rf"\d[\d\s.,]*\s*{_UNIT}{_END}(?:\s*/\s*[\d\s.,]*\s*{_UNIT}{_END})*(?:\s*\+\s*[\d\s.,]*\s*{_UNIT}{_END})*", re.I)
_PACK = re.compile(r"\b(?:B|FL|F|T|Tube|Flacon|Fl|Tb|Amp|Sachets?)\s*/\s*\d.*$|\bB\s*\d+\b.*$", re.I)


def _hrules(page):
    """Segments horizontaux du tableau : [(y, x0, x1)]. Les deux traits du haut de page (en-tête) sont ignorés."""
    out = []
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.6 and abs(a.x - b.x) > 20:
                    out.append((round(a.y, 1), min(a.x, b.x), max(a.x, b.x)))
            elif it[0] == "re":
                r = it[1]
                if r.height < 1.6 and r.width > 20:
                    out.append((round(r.y0, 1), r.x0, r.x1))
    return [s for s in out if s[0] > 40]


def _columns(rules):
    """Frontières des colonnes : débuts des segments (nom | laboratoire | excipients), valeur la plus fréquente."""
    xs = Counter(round(x0) for _, x0, _ in rules)
    starts = sorted(x for x, n in xs.items() if n >= 3 and x > 40)
    merged = []
    for x in starts:
        if not merged or x - merged[-1] > 8:
            merged.append(x)
    return merged


def _lines(words):
    """Regroupe des mots en lignes (même ordonnée) ; renvoie une liste de textes."""
    words = sorted(words, key=lambda w: (round(w[1]), w[0]))
    lines, cur, y = [], [], None
    for w in words:
        if y is None or abs(w[1] - y) > 3.5:
            if cur:
                lines.append(cur)
            cur, y = [w], w[1]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return [" ".join(x[4] for x in sorted(l, key=lambda w: w[0])) for l in lines]


def _clean(s: str) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return re.sub(r"(?<=[a-zéèêàùûîôç])(?=B/\d)", " ", s)       # « CompriméB/120 » -> « Comprimé B/120 »


def _split_name(full: str):
    """Sépare la marque, le dosage, la forme et le conditionnement. `full` reste la valeur de référence."""
    pack = ""
    m = _PACK.search(full)
    body = full
    if m:
        pack, body = m.group(0).strip(), full[:m.start()].strip()
    s = _STRENGTH.search(body)
    if not s:
        return body, "", "", pack
    brand = body[:s.start()].strip()
    # le dosage va jusqu'à la dernière unité consécutive ; le reste est la forme
    end = s.end()
    while True:
        n = re.match(rf"\s*(?:/|\+|et)\s*[\d\s.,]*\s*{_UNIT}{_END}", body[end:], re.I)
        if not n:
            break
        end += n.end()
    return brand, body[s.start():end].strip(), body[end:].strip(" ,-"), pack


def _last(keyword: str, pattern: str, text: str):
    """Capture `pattern` à partir de la DERNIÈRE occurrence de `keyword` (la préface contient les mêmes mots)."""
    found = list(re.finditer(keyword, text, re.I))
    return re.match(pattern, text[found[-1].start():], re.I) if found else None


def _context(text: str, state: dict):
    """Met à jour la DCI, la voie et le groupe à partir du texte situé entre deux tableaux."""
    t = re.sub(r"\s+", " ", text).strip()
    m = _last(r"D[ée]nomination commune", r"D[ée]nomination commune\s*:?\s*(.*?)(?=\bVoie\b|\bGroupe g[ée]n[ée]rique\b|$)", t)
    if m:
        state["dci"] = m.group(1).strip(" :")
        state["route"] = ""
    m = _last(r"\bVoie\b", r"Voie\s*:?\s*(.*?)(?=\bGroupe g[ée]n[ée]rique\b|$)", t)
    if m:
        state["route"] = m.group(1).strip(" :").lower()
    m = _last(r"Groupe g[ée]n[ée]rique", r"Groupe g[ée]n[ée]rique\s*:?\s*(.*)$", t)
    if m:
        state["group"] = m.group(1).strip(" :")


def _segments(rules, y):
    """Segments (colonnes) du tableau sur le trait d'ordonnée `y` : liste triée de (x0, x1)."""
    seg = sorted({(round(x0), round(x1)) for ry, x0, x1 in rules if abs(ry - y) < 1.2 and x0 > 40})
    out = []
    for x0, x1 in seg:
        if not out or x0 - out[-1][0] > 6:
            out.append((x0, x1))
    return out


def _cols(ws, left, b1, b2):
    body = [w for w in ws if w[0] >= left]
    return (_clean(" ".join(_lines([w for w in body if w[0] < b1]))),
            _clean(" ".join(_lines([w for w in body if b1 <= w[0] < b2]))),
            [_clean(x) for x in _lines([w for w in body if w[0] >= b2])])


def _finish(r: dict) -> dict:
    name, lab, exc = r.pop("_raw")
    name = _clean(name)
    brand, strength, form, pack = _split_name(name)
    flags = []
    head = re.sub(r"[^a-z]", "", _fold(r["dci"].split("(")[0].split("+")[0]))[:6]
    if not r["dci"] or (head and head not in re.sub(r"[^a-z]", "", _fold(r["group"]))):
        flags.append("dci_a_verifier")
    if not strength:
        flags.append("dosage_non_extrait")
    if not lab:
        flags.append("laboratoire_non_extrait")
    r.update({"name_full": name, "brand": brand, "strength": strength, "form": form, "pack": pack,
              "manufacturer": _clean(lab), "excipients": "|".join(e for e in exc if e), "flags": ",".join(flags)})
    return r


def extract(pdf_path: str) -> tuple[list[dict], dict]:
    import pymupdf
    doc = pymupdf.open(pdf_path)
    rows: list[dict] = []
    stats = {"pages": len(doc), "orphan_bands": 0, "split_rows_merged": 0}
    state = {"dci": "", "route": "", "group": ""}
    pending: list[str] = []
    carry = None                                       # morceau de ligne en bas de page, sans marqueur R/G
    kw = re.compile(r"D[ée]nomination|\bVoie\b|Groupe g[ée]n", re.I)
    for pno, page in enumerate(doc, start=1):
        rules = _hrules(page)
        ys = sorted({y for y, _, _ in rules})
        words = [(*w[:4], unicodedata.normalize("NFC", w[4])) for w in page.get_text("words")]
        foot = [w[1] for w in words if w[4] == "Répertoire"]
        bottom = (min(foot) - 2) if foot else 800
        if foot:                                      # pied de page : « Répertoire des médicaments… » et numéro de page
            words = [w for w in words if w[1] < bottom]
        if not ys:
            continue
        edges = list(ys)
        if any(w[1] < ys[0] - 2 for w in words):
            edges.insert(0, 40.0)                     # haut de page : ligne coupée par le saut de page
        if bottom > ys[-1] + 3:
            edges.append(bottom)                      # bas de page : ligne qui continue sur la page suivante
        used, items = set(), []                       # items : (y, ordre, genre, contenu) dans l'ordre vertical
        bands = list(zip(edges, edges[1:]))
        for k, (y0, y1) in enumerate(bands):
            inside = [i for i, w in enumerate(words) if y0 - 0.5 <= (w[1] + w[3]) / 2 <= y1 + 0.5]
            ws = [words[i] for i in inside]
            seg = _segments(rules, y0) or _segments(rules, y1)
            if len(seg) < 3:
                continue                              # zone sans tableau : ses mots restent du contexte
            used.update(inside)
            if any(w[4] == "Spécialités" for w in ws):
                items.append((y0, 1, "header", None))
                continue
            if len(seg) >= 4 and seg[0][1] - seg[0][0] < 45:      # colonne R/G tracée séparément du nom
                seg = seg[1:]
            left, b1, b2 = seg[0][0] - 1, seg[1][0] - 2, seg[2][0] - 2
            mk = [w for w in ws if w[4] in ("R", "G") and w[0] < left]
            if mk:
                items.append((y0, 1, "row", (mk[0][4], ws, left, b1, b2, k == 0)))
            elif ws:
                if kw.search(" ".join(w[4] for w in ws)):
                    items.extend((w[1], 0, "ctx", w) for w in ws)
                else:
                    items.append((y0, 1, "orphan", (ws, left, b1, b2, k == 0, k == len(bands) - 1)))
        for i, w in enumerate(words):
            if i not in used:
                items.append((w[1], 0, "ctx", w))
        items.sort(key=lambda it: (it[0], it[1]))
        ctx_words: list = []
        prev = "start_of_page"
        for idx, (_, _, kind, pl) in enumerate(items):
            if kind == "ctx":
                ctx_words.append(pl)
                continue
            if ctx_words:
                pending.append(" ".join(_lines(ctx_words)))
                ctx_words = []
            if pending:
                _context(" ".join(pending), state)
                pending = []
            if kind == "orphan":
                ws, left, b1, b2, first, last = pl
                nxt = items[idx + 1][2] if idx + 1 < len(items) else None
                nm, lab, exc = _cols(ws, left, b1, b2)
                if nxt == "header":
                    state["group"] = _clean(" ".join(_lines(ws)))   # libellé de groupe sans mot-clé, juste avant son tableau
                elif first and rows and rows[-1]["page"] == pno - 1:  # suite d'une ligne coupée par le saut de page
                    r = rows[-1]["_raw"]
                    rows[-1]["_raw"] = (r[0] + " " + nm, (r[1] + " " + lab).strip(), r[2] + exc)
                    stats["split_rows_merged"] += 1
                elif prev == "row" and last:
                    carry = (nm, lab, exc)                           # début d'une ligne qui continue page suivante
                else:
                    stats["orphan_bands"] += 1
                prev = "orphan"
                continue
            prev = kind
            if kind != "row":
                continue
            role, ws, left, b1, b2, first = pl
            nm, lab, exc = _cols(ws, left, b1, b2)
            if carry and first:
                nm, lab, exc = carry[0] + " " + nm, (carry[1] + " " + lab).strip(), carry[2] + exc
                stats["split_rows_merged"] += 1
            carry = None
            rows.append({"page": pno, "row": len(rows) + 1, "dci": state["dci"], "route": state["route"],
                         "group": state["group"], "role": role, "_raw": (nm, lab, exc)})
        if ctx_words:                                  # contexte en bas de page, avant le tableau de la page suivante
            pending.append(" ".join(_lines(ctx_words)))
    return [_finish(r) for r in rows], stats


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if unicodedata.category(c) != "Mn")


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    rows, stats = extract(argv[1])
    out = Path(argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} lignes, {len({r['dci'] for r in rows})} DCI, {len({(r['dci'], r['group']) for r in rows})} groupes ; {stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
