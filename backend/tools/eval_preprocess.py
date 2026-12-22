"""Le prétraitement améliore-t-il la lecture ? CER avant / après, par type de dégradation.

Protocole : des pages de 6 lignes (texte du dataset) sont rendues avec une police imprimée, DÉGRADÉES (ombre, contraste
faible, bruit, petit texte, flou, combiné), puis lues avec et sans `enhance.enhance`. Les lignes sont recoupées aux positions
connues puis lues une à une. CER = distance d'édition / longueur de la vérité terrain.

LIMITES, à lire avant de citer un chiffre :
- moteur par défaut = Tesseract (seul moteur installable ici) : un PROXY. Ni EasyOCR ni TrOCR : leur sensibilité au contraste, au bruit
  ou à la taille diffère. Pour la vraie mesure : `--engine easyocr` sur votre machine (EasyOCR installé), idéalement sur des
  photos réelles ;
- polices imprimées : aucune conclusion sur le manuscrit ;
- dégradations synthétiques : elles servent à vérifier que chaque correction fait ce qu'elle annonce, pas à prédire la prod.

    python -m tools.eval_preprocess MANIFEST.csv --pages 12 --engine tesseract
"""
import argparse
import os
import random
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
import cv2  # noqa: E402
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
from rapidfuzz.distance import Levenshtein

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.vision import enhance  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
LINES_PER_PAGE, LINE_H, PAD, PAGE_W = 6, 70, 40, 1400


def render(texts, size):
    font = ImageFont.truetype(FONT, size)
    im = Image.new("RGB", (PAGE_W, PAD * 2 + LINE_H * len(texts)), (246, 246, 244))
    d = ImageDraw.Draw(im)
    boxes = []
    for i, t in enumerate(texts):
        y = PAD + i * LINE_H
        d.text((PAD, y), t, fill=(25, 25, 30), font=font)
        boxes.append((max(y - 12, 0), y + LINE_H - 12))
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR), boxes


def degrade(img, kind, rng):
    f = img.astype(np.float32)
    h, w = img.shape[:2]
    if kind in ("ombre", "combiné"):
        f *= np.linspace(0.3, 1.0, w)[None, :, None] if kind == "ombre" else np.linspace(0.45, 1.0, w)[None, :, None]
    if kind in ("contraste faible", "combiné"):
        f = 128 + (f - 128) * (0.2 if kind == "contraste faible" else 0.35)
    if kind in ("bruit", "combiné"):
        f += np.random.default_rng(rng.randrange(1 << 30)).normal(0, 22 if kind == "bruit" else 14, f.shape)
    out = np.clip(f, 0, 255).astype(np.uint8)
    if kind == "flou":
        out = cv2.GaussianBlur(out, (0, 0), 1.6)
    return out


def ocr_tesseract(crop):
    import pytesseract
    if crop.shape[0] < 8 or crop.shape[1] < 8:
        return ""
    try:
        return pytesseract.image_to_string(crop, lang="fra", config="--psm 7").strip()
    except pytesseract.TesseractError:          # crash du moteur sur ce crop : lecture vide (comptée comme erreur totale)
        return ""


_reader = None


def ocr_easyocr(crop):
    global _reader
    if _reader is None:
        import easyocr
        _reader = easyocr.Reader(["fr"], gpu=False)
    return " ".join(r[1] for r in _reader.readtext(crop))


def cer(ref, hyp):
    return Levenshtein.distance(ref, hyp) / max(len(ref), 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--size", type=int, default=34, help="corps de police en px (le petit texte est réduit à 40 %%)")
    ap.add_argument("--engine", choices=["tesseract", "easyocr"], default="tesseract")
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    ocr = ocr_tesseract if a.engine == "tesseract" else ocr_easyocr
    df = pd.read_csv(a.manifest)
    texts = df[(df.split == "test") & (df.distractor != 1)].text.dropna().tolist()
    rng = random.Random(a.seed)
    pages = [[rng.choice(texts) for _ in range(LINES_PER_PAGE)] for _ in range(a.pages)]
    kinds = ["propre", "ombre", "contraste faible", "bruit", "petit texte", "flou", "combiné"]
    res = defaultdict(lambda: {"avant": [], "après": []})
    applied = defaultdict(lambda: defaultdict(int))
    jobs = []
    for kind in kinds:
        for lines in pages:
            img, boxes = render(lines, max(12, int(a.size * 0.4)) if kind == "petit texte" else a.size)
            if kind == "petit texte":
                boxes = [(int(y0 * 1.0), int(y1 * 1.0)) for y0, y1 in boxes]
            bad = degrade(img, kind, rng)
            good, steps = enhance.enhance(bad)
            for s in steps:
                applied[kind][s["step"]] += 1
            scale = good.shape[0] / bad.shape[0]
            for t, (y0, y1) in zip(lines, boxes):
                jobs.append((kind, "avant", t, bad[y0:y1]))
                jobs.append((kind, "après", t, good[int(y0 * scale):int(y1 * scale)]))
    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(lambda j: ocr(j[3]), jobs))
    for (kind, which, ref, _), hyp in zip(jobs, outs):
        res[kind][which].append(cer(ref, hyp))
    print(f"# Prétraitement — moteur {a.engine}{' (PROXY)' if a.engine == 'tesseract' else ''}, "
          f"{a.pages} pages x {LINES_PER_PAGE} lignes par condition, graine {a.seed}\n")
    print("| dégradation | CER sans prétraitement | CER avec | variation | corrections déclenchées |")
    print("|---|---|---|---|---|")
    for kind in kinds:
        b, c = np.mean(res[kind]["avant"]), np.mean(res[kind]["après"])
        st = ", ".join(f"{k} ({v}/{a.pages})" for k, v in applied[kind].items()) or "aucune"
        print(f"| {kind} | {b:.1%} | {c:.1%} | {c - b:+.1%} pt | {st} |")


if __name__ == "__main__":
    main()
