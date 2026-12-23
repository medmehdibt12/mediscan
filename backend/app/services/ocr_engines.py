"""Accès aux moteurs OCR (EasyOCR + TrOCR affiné). Isolé ici pour pouvoir le remplacer dans les tests."""
import logging
import re

import cv2

from .. import ml
from ..ai.vision import orientation
from ..ai.vision import zones as zn
from ..extraction import CONT_RE, is_duration_line, match_drug
from ..ocr_eval import to_lines

log = logging.getLogger(__name__)
_reader = None


class OcrIndisponible(RuntimeError):
    """Aucun moteur OCR utilisable : à ne pas confondre avec une page lue où rien n'est trouvé."""


def get_reader():
    """Charge EasyOCR une seule fois, au premier scan (10 à 30 secondes)."""
    global _reader
    if _reader is None:
        import easyocr
        _reader = easyocr.Reader(["fr"], gpu=False)
    return _reader


# état du préchargement, exposé par /health : "disabled" | "loading" | "ready" | "partial"
warmup = {"state": "disabled", "easyocr": False, "trocr": False, "ner": False, "seconds": None}


def warm_up() -> None:
    """Charge les moteurs une fois, hors requête. Chaque échec est isolé : l'API reste utilisable (repli sur les règles)."""
    import time
    t0 = time.perf_counter()
    warmup["state"] = "loading"
    try:
        get_reader()
        warmup["easyocr"] = True
    except Exception as e:
        log.warning("Préchargement EasyOCR impossible : %s", type(e).__name__)
    try:
        warmup["trocr"], warmup["ner"] = bool(ml.has_ocr()), bool(ml.has_ner())
    except Exception as e:
        log.warning("Préchargement des modèles appris impossible : %s", type(e).__name__)
    warmup["seconds"] = round(time.perf_counter() - t0, 1)
    warmup["state"] = "ready" if warmup["easyocr"] else "partial"


def run_engines(img_bgr, moteur: str = "auto"):
    """Renvoie (lignes EasyOCR, détails TrOCR ou None). Le TrOCR est facultatif : poids absents = EasyOCR seul."""
    try:
        reader = get_reader()
    except Exception as e:
        raise OcrIndisponible("EasyOCR indisponible") from e
    lines_easy = to_lines(reader.readtext(img_bgr))
    details = None
    if moteur != "easyocr":
        try:
            if ml.has_ocr():
                details = ml.read_lines(img_bgr, reader)
        except Exception as e:  # modèle absent ou erreur : retour à EasyOCR seul
            log.warning("TrOCR indisponible : %s", type(e).__name__)
    return lines_easy, details


def lettres_lues(img_bgr, cote: int = 1200) -> float | None:
    """Quantité de lettres reconnues par EasyOCR, pondérée par sa confiance (choix du sens d'une page couchée). None si indisponible."""
    s = cote / max(img_bgr.shape[:2])
    if s < 1:
        img_bgr = cv2.resize(img_bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    try:
        return float(sum(c * sum(x.isalpha() for x in t) for _, t, c in get_reader().readtext(img_bgr)))
    except Exception as e:
        log.warning("EasyOCR (sens de la page) indisponible : %s", type(e).__name__)
        return None


LIGNES_SENS = 8          # lignes comparées (les plus larges)
CONFIANCE_SENS = 0.6     # page déjà bien lue : inutile de vérifier son sens


def _lettres_ligne(reader, ligne) -> float:
    lu = reader.recognize(ligne, horizontal_list=[[0, ligne.shape[1], 0, ligne.shape[0]]], free_list=[])
    return float(sum(c * sum(x.isalpha() for x in t) for _, t, c in lu))


def page_a_l_envers(img_bgr, zones) -> bool:
    """La page est-elle à l'envers (180°) ? Question posée seulement si la première lecture est mauvaise : une page bien lue ne coûte rien.
    Les lignes les plus larges sont relues dans les deux sens ; dans le doute, la réponse est non."""
    lignes = [z for z in zones if z["kind"] == "texte" and z["box"][2] - z["box"][0] > 2 * (z["box"][3] - z["box"][1])]
    lignes = sorted(lignes, key=lambda z: z["box"][0] - z["box"][2])[:LIGNES_SENS]
    lues = [(sum(x.isalpha() for x in z["easyocr"]["text"]), z["easyocr"]["conf"]) for z in lignes if z.get("easyocr")]
    total = sum(n for n, _ in lues)
    if len(lignes) < 2 or (total and sum(n * c for n, c in lues) / total >= CONFIANCE_SENS):
        return False
    try:
        reader, mesures = get_reader(), []
        for z in lignes:
            x1, y1, x2, y2 = z["box"]
            ligne = img_bgr[y1:y2, x1:x2]
            if ligne.size:
                mesures.append((_lettres_ligne(reader, ligne), _lettres_ligne(reader, cv2.rotate(ligne, cv2.ROTATE_180))))
        return orientation.a_l_envers(mesures)
    except Exception as e:
        log.warning("Sens de la page non vérifié : %s", type(e).__name__)
        return False


def _read_easy_zone(reader, img, box):
    """EasyOCR sur UNE zone (recognize seul, sans re-détection). Renvoie {text, conf} ou None."""
    x1, y1, x2, y2 = box
    try:
        res = reader.recognize(img, horizontal_list=[[x1, x2, y1, y2]], free_list=[])
    except Exception as e:
        log.warning("EasyOCR (zone) indisponible : %s", type(e).__name__)
        return None
    res = [r for r in res if (r[1] or "").strip()]
    if not res:
        return None
    res.sort(key=lambda r: min(p[0] for p in r[0]))
    return {"text": " ".join(r[1].strip() for r in res), "conf": round(float(sum(r[2] for r in res) / len(res)), 3)}


def run_zones(img_bgr, moteur: str = "auto") -> list[dict]:
    """OCR PAR ZONES : une ligne de texte = une zone, lue séparément par chaque moteur.

    Renvoie [{box, kind, trocr: {text, conf}|None, easyocr: {text, conf}|None}]. Les zones qui ne sont pas du texte
    (signature, bord d'ombre) sont listées mais NON lues : le TrOCR y « hallucinerait » du texte. Zones : détecteur
    d'EasyOCR s'il est là (meilleur sur le manuscrit), sinon morphologie OpenCV."""
    shapes = zn.segment(img_bgr)                       # zones OpenCV : sert au classement (signature, ombre)
    reader = None
    try:
        reader = get_reader()
    except Exception as e:
        log.warning("EasyOCR indisponible : %s", type(e).__name__)
    boxes = None
    if reader is not None:
        try:
            horizontal, _ = reader.detect(img_bgr)
            H, W = img_bgr.shape[:2]
            boxes = []
            for x1, x2, y1, y2 in ml._merge_same_line(horizontal[0]):
                b = [max(int(x1) - 6, 0), max(int(y1) - 6, 0), min(int(x2) + 6, W), min(int(y2) + 6, H)]
                if b[2] - b[0] >= 20 and b[3] - b[1] >= 10:
                    boxes.append(b)
        except Exception as e:
            log.warning("Détection EasyOCR indisponible : %s", type(e).__name__)
    if not boxes:
        boxes = [s["box"] for s in shapes if s["kind"] == "texte"]
    ref = zn.reference_height(boxes)
    boxes = [part for b in boxes for part in zn.split_double_lines(img_bgr, b, ref)]   # deux lignes fusionnées -> deux zones
    out = []
    for b in boxes:
        kind = zn.classify(img_bgr, b, ref)["kind"]
        for s in shapes:                                # boîte incluse dans une grande forme non texte
            if s["kind"] != "texte" and _inside(b, s["box"]) and not _cadre_englobant(s, shapes, img_bgr.shape):
                kind = s["kind"]
        out.append({"box": b, "kind": kind, "trocr": None, "easyocr": None})
    lignes = [z for z in out if z["kind"] == "texte"]
    for z, b in zip(lignes, zn.etendre_zones(img_bgr, [z["box"] for z in lignes])):      # lettres laissées dehors par le détecteur
        if b != z["box"]:
            z["box_detectee"], z["box"] = z["box"], b
    for s in shapes:                                    # grandes formes non texte sans boîte de détection : à tracer
        if s["kind"] != "texte" and not any(_inside(z["box"], s["box"]) for z in out):
            out.append({"box": s["box"], "kind": s["kind"], "trocr": None, "easyocr": None})
    out.sort(key=lambda z: (z["box"][1], z["box"][0]))
    use_tr = moteur != "easyocr"
    tr_ok = False
    if use_tr:
        try:
            tr_ok = ml.has_ocr()
        except Exception as e:
            log.warning("TrOCR indisponible : %s", type(e).__name__)
    if reader is None and not tr_ok:
        raise OcrIndisponible("EasyOCR et TrOCR indisponibles" if use_tr else "EasyOCR indisponible")
    for z in out:
        if z["kind"] != "texte":
            continue
        segs = zn.split_columns(img_bgr, z["box"])
        parts = []
        for sb in segs:
            easy = _read_easy_zone(reader, img_bgr, sb) if reader is not None else None
            n = len(easy["text"]) if easy else None
            parts.append((easy, _read_trocr(img_bgr, sb, n) if tr_ok else None))
        z["easyocr"], z["trocr"] = assemble(parts, 0), assemble(parts, 1)
        if z.get("box_detectee"):
            _relire_nom_perdu(z, reader, img_bgr, tr_ok)
        z["colonnes"] = len(segs)
        z["morceaux_trocr"] = sum(len(zn.split_wide(img_bgr, sb, chars=len(p[0]["text"]) if p[0] else None))
                                  for sb, p in zip(segs, parts))
        z["marge"] = [t for t in (_marge(parts, i) for i in range(1, len(parts))) if t]
    return out


def _relire_nom_perdu(z, reader, img, tr_ok) -> None:
    """Une zone prolongée se lit en général mieux, mais pas toujours : le TrOCR ramène chaque ligne à un carré, quelques lettres de
    plus changent sa lecture. Si la ligne prolongée ne donne ni nom reconnu ni consigne, on relit la zone d'origine et on ne garde cette
    lecture QUE si un nom de médicament y est reconnu."""
    for eng in ("easyocr", "trocr"):
        lu = (z[eng] or {}).get("text") or ""
        if not lu or match_drug(lu) or CONT_RE.match(lu) or is_duration_line(lu):
            continue
        b = z["box_detectee"]
        avant = (_read_easy_zone(reader, img, b) if reader is not None else None) if eng == "easyocr" else (_read_trocr(img, b) if tr_ok else None)
        if avant and match_drug(avant["text"]):
            z[eng] = avant


def _read_trocr(img, box, chars=None):
    """TrOCR sur une zone ; une ligne trop longue est lue morceau par morceau (zn.split_wide) puis recollée.
    `chars` : longueur de la ligne lue par EasyOCR (critère principal de découpe)."""
    texts, confs = [], []
    for x1, y1, x2, y2 in zn.split_wide(img, box, chars=chars):
        try:
            text, conf = ml.recognize(img[y1:y2, x1:x2])
        except Exception as e:
            log.warning("TrOCR (zone) en erreur : %s", type(e).__name__)
            return None
        if (text or "").strip():
            texts.append(text.strip())
            confs.append(float(conf))
    if not texts:
        return None
    return {"text": " ".join(texts), "conf": round(min(confs), 3)}      # minimum : un morceau illisible doit se voir


# Texte de marge à rattacher à la ligne : une durée (« QSP 8 jours », « pendant 1 mois »). Le reste (« AR 3 fois » = à renouveler 3 fois,
# « NS » = non substituable, « NR »...) n'est PAS une posologie : « 3 fois » y serait lu à tort comme « 3 fois par jour ».
DUREE_MARGE = re.compile(r"\bqsp\b|\bpendant\b|\bdur[ée]e\b|\d+\s*(jours?|j\b|semaines?|sem\b|mois)", re.I)


def _keep(i: int, text: str) -> bool:
    return i == 0 or bool(DUREE_MARGE.search(text or ""))


def assemble(parts, which: int):
    """Texte d'une zone = colonne principale + colonnes de marge utiles (durées). {text, conf} ou None."""
    kept = [p[which] for i, p in enumerate(parts) if p[which] and _keep(i, p[which]["text"])]
    if not parts[0][which]:
        return None                                   # colonne principale illisible pour ce moteur : pas de lecture partielle
    return {"text": " ".join(k["text"] for k in kept), "conf": round(sum(k["conf"] for k in kept) / len(kept), 3)}


def _marge(parts, i):
    """Texte de marge écarté (pour la trace) : lecture du premier moteur disponible."""
    for which in (1, 0):
        r = parts[i][which]
        if r and not _keep(i, r["text"]):
            return r["text"]
    return None


def _cadre_englobant(shape, shapes, img_shape, part_page=0.5, min_lignes=2) -> bool:
    """Vrai si une forme « non texte » est en fait le cadre de la page (bord de table, ombre, filet qui relie tout) :
    elle couvre plus de la moitié de la page ou contient au moins deux lignes de texte. Un vrai tampon, logo ou paraphe
    ne contient aucune ligne de texte ; sans cette garde, toutes les lignes du cadre étaient écartées sans être lues."""
    H, W = img_shape[:2]
    x1, y1, x2, y2 = shape["box"]
    if (x2 - x1) * (y2 - y1) > part_page * H * W:
        return True
    return sum(1 for z in shapes if z["kind"] == "texte" and _inside(z["box"], shape["box"])) >= min_lignes


def _inside(a, b, tol=0.6):
    """Part de la boîte a contenue dans b >= tol."""
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max((a[2] - a[0]) * (a[3] - a[1]), 1)
    return ix * iy / area >= tol
