"""Accès aux moteurs OCR (EasyOCR + TrOCR affiné). Isolé ici pour pouvoir le remplacer dans les tests."""
import logging

from .. import ml
from ..ocr_eval import to_lines

log = logging.getLogger(__name__)
_reader = None


def get_reader():
    """Charge EasyOCR une seule fois, au premier scan (10 à 30 secondes)."""
    global _reader
    if _reader is None:
        import easyocr
        _reader = easyocr.Reader(["fr"], gpu=False)
    return _reader


def run_engines(img_bgr, moteur: str = "auto"):
    """Renvoie (lignes EasyOCR, détails TrOCR ou None). Le TrOCR est facultatif : poids absents = EasyOCR seul."""
    reader = get_reader()
    lines_easy = to_lines(reader.readtext(img_bgr))
    details = None
    if moteur != "easyocr":
        try:
            if ml.has_ocr():
                details = ml.read_lines(img_bgr, reader)
        except Exception as e:  # modèle absent ou erreur : retour à EasyOCR seul
            log.warning("TrOCR indisponible : %s", type(e).__name__)
    return lines_easy, details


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
    from ..ai.vision import zones as zn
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
    out = []
    for b in boxes:
        kind = zn.classify(img_bgr, b, ref)["kind"]
        for s in shapes:                                # boîte incluse dans une grande forme non texte
            if s["kind"] != "texte" and _inside(b, s["box"]):
                kind = s["kind"]
        out.append({"box": b, "kind": kind, "trocr": None, "easyocr": None})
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
    for z in out:
        if z["kind"] != "texte":
            continue
        x1, y1, x2, y2 = z["box"]
        if reader is not None:
            z["easyocr"] = _read_easy_zone(reader, img_bgr, z["box"])
        if tr_ok:
            try:
                text, conf = ml.recognize(img_bgr[y1:y2, x1:x2])
                z["trocr"] = {"text": text, "conf": round(float(conf), 3)} if (text or "").strip() else None
            except Exception as e:
                log.warning("TrOCR (zone) en erreur : %s", type(e).__name__)
    return out


def _inside(a, b, tol=0.6):
    """Part de la boîte a contenue dans b >= tol."""
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max((a[2] - a[0]) * (a[3] - a[1]), 1)
    return ix * iy / area >= tol
