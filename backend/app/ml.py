"""Modèles appris de MediScan : lecture des lignes (TrOCR affiné) + extraction (CamemBERT)."""
import logging
import os
import re
from pathlib import Path

import cv2
from PIL import Image

log = logging.getLogger(__name__)
MODELS = Path(__file__).resolve().parents[1] / "models"
SEUIL = float(os.getenv("OCR_CONF_MIN", "0.6"))   # en dessous : lecture à confirmer
_S = {}   # modèles chargés à la demande (torch/transformers sont importés paresseusement)


def _device():
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def ner_dir() -> Path:
    """Dossier du NER. `MEDISCAN_NER_DIR` permet d'évaluer un modèle candidat sans remplacer celui en place."""
    return Path(os.getenv("MEDISCAN_NER_DIR") or MODELS / "ner_mediscan")


def trocr_dir() -> Path:
    """Dossier du TrOCR. `MEDISCAN_TROCR_DIR` permet d'évaluer un modèle candidat sans remplacer celui en place."""
    return Path(os.getenv("MEDISCAN_TROCR_DIR") or MODELS / "trocr_mediscan")


def _has_weights(p: Path) -> bool:
    return any((p / f).exists() for f in ("model.safetensors", "pytorch_model.bin"))


def _load():
    """Charge les modèles présents sur disque. Poids absents ou torch/transformers non
    installés : le modèle est simplement indisponible (l'appelant retombe sur EasyOCR / les règles)."""
    if _S.get("done"):
        return
    _S["done"] = True
    try:
        _dev = _device()
        p = trocr_dir()
        if _has_weights(p):
            from transformers import TrOCRProcessor, VisionEncoderDecoderModel
            _S["proc"] = TrOCRProcessor.from_pretrained(p)
            _S["ocr"] = VisionEncoderDecoderModel.from_pretrained(p).to(_dev).eval()
        n = ner_dir()
        if _has_weights(n):
            from transformers import AutoModelForTokenClassification, AutoTokenizer
            _S["ner_tok"] = AutoTokenizer.from_pretrained(n)
            _S["ner"] = AutoModelForTokenClassification.from_pretrained(n).to(_dev).eval()
    except Exception as e:  # ImportError, OSError... : jamais bloquant pour l'API
        log.warning("Modèles appris indisponibles (%s : %s)", type(e).__name__, e)


def has_ocr():
    _load()
    return "ocr" in _S


def has_ner():
    _load()
    return "ner" in _S


def recognize(crop_bgr):
    """Texte d'une ligne + confiance moyenne (0 à 1)."""
    import torch
    _load()
    _dev = _device()
    img = Image.fromarray(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
    pv = _S["proc"](img, return_tensors="pt").pixel_values.to(_dev)
    with torch.no_grad():
        out = _S["ocr"].generate(pv, max_length=64, output_scores=True, return_dict_in_generate=True)
        sc = _S["ocr"].compute_transition_scores(out.sequences, out.scores, normalize_logits=True)
        conf = float(torch.exp(sc[0].mean()))
    text = _S["proc"].batch_decode(out.sequences, skip_special_tokens=True)[0].strip()
    return text, conf


def _merge_same_line(boxes):
    """EasyOCR coupe parfois une ligne en plusieurs boîtes : on les regroupe."""
    boxes = sorted(boxes, key=lambda b: (b[2] + b[3]) / 2)
    rows = []
    for x1, x2, y1, y2 in boxes:
        cy = (y1 + y2) / 2
        for r in rows:
            if abs(cy - r["cy"]) < 0.6 * (r["y2"] - r["y1"]):
                r["x1"], r["x2"] = min(r["x1"], x1), max(r["x2"], x2)
                r["y1"], r["y2"] = min(r["y1"], y1), max(r["y2"], y2)
                r["cy"] = (r["y1"] + r["y2"]) / 2
                break
        else:
            rows.append({"x1": x1, "x2": x2, "y1": y1, "y2": y2, "cy": cy})
    return [(r["x1"], r["x2"], r["y1"], r["y2"]) for r in rows]


def read_lines(img_bgr, reader):
    """reader = ton easyocr.Reader déjà chargé. Image en couleur, non binarisée."""
    horizontal, _ = reader.detect(img_bgr)
    H, W = img_bgr.shape[:2]
    lines = []
    for x1, x2, y1, y2 in _merge_same_line(horizontal[0]):
        m = 6
        x1, y1 = max(int(x1) - m, 0), max(int(y1) - m, 0)
        x2, y2 = min(int(x2) + m, W), min(int(y2) + m, H)
        if x2 - x1 < 20 or y2 - y1 < 10:
            continue
        text, conf = recognize(img_bgr[y1:y2, x1:x2])
        lines.append({"text": text, "conf": conf, "box": [x1, y1, x2, y2]})
    return lines


# ---------- extraction apprise (lecture mot par mot, comme à l'entraînement) ----------
def ner_words(text):
    """[(mot, étiquette, probabilité)] : un mot = le premier morceau de chaque mot."""
    import torch
    _load()
    _dev = _device()
    words = text.split()
    if not words:
        return []
    enc = _S["ner_tok"](words, is_split_into_words=True, truncation=True,
                        max_length=64, return_tensors="pt")
    word_ids = enc.word_ids(0)
    enc = {k: v.to(_dev) for k, v in enc.items()}
    with torch.no_grad():
        probs = _S["ner"](**enc).logits[0].softmax(-1).cpu()
    id2label = _S["ner"].config.id2label
    out, seen = [], set()
    for i, w in enumerate(word_ids):
        if w is None or w in seen:
            continue
        seen.add(w)
        p, k = probs[i].max(0)
        out.append((words[w], id2label[int(k)], float(p)))
    return out


# ---------- normalisation vers les formats acceptés par l'interface ----------
def norm_freq(s):
    t = s.lower().replace("&", "et")
    if re.search(r"matin.*midi.*soir", t):
        return "3 fois/jour"
    if re.search(r"matin.*soir", t):
        return "matin et soir"
    m = re.search(r"(\d)\s*(?:x|fois)", t) or re.search(r"x\s*(\d)", t) or re.search(r"^\s*(\d)\s*/\s*j", t)
    if m:
        return f"{m.group(1)} fois/jour"
    if "matin" in t or "réveil" in t or "reveil" in t:
        return "le matin"
    if "soir" in t or "coucher" in t:
        return "le soir"
    return "?"


def norm_duree(s):
    m = re.search(r"(\d+)\s*(sem|mois|j)", s.lower())
    if not m:
        return "? jours"
    n, u = m.groups()
    return f"{n} " + ("semaines" if u == "sem" else "mois" if u == "mois" else "jours")


def norm_dose(s):
    return s.strip() if re.search(r"\d", s) else "?"


def parse_line(text):
    """Texte d'une ligne -> champs. nom_lu vide = ligne sans médicament (à ignorer).
    conf_ner = plus petite probabilité parmi les mots retenus, pour chaque champ."""
    groups, probs = {}, {}
    for word, label, p in ner_words(text):
        if label == "O":
            continue
        g = label[2:]
        groups.setdefault(g, []).append(word)
        probs.setdefault(g, []).append(p)
    get = lambda g: " ".join(groups.get(g, [])).strip(" ,:;-")
    return {"nom_lu": get("DRUG"), "dose": norm_dose(get("DOSE")),
            "frequence": norm_freq(get("FREQ")), "duree": norm_duree(get("DUREE")),
            "conf_ner": {g: round(min(v), 3) for g, v in probs.items()}}