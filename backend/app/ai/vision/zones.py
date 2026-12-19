"""Zones de l'ordonnance : une LIGNE de texte = une zone, lue séparément ; les zones qui ne sont pas du texte de
prescription (signature, tampon, ombre de bord) sont repérées et exclues de la lecture.

Sans modèle : morphologie mathématique OpenCV. Sert (1) de détecteur de secours quand EasyOCR n'est pas là,
(2) à classer les zones trouvées par EasyOCR. Les règles sont des heuristiques (voir tests/test_zones.py) : elles ne
remplacent pas un vrai classifieur entraîné sur ordonnances annotées."""
import cv2
import numpy as np

NON_TEXT_KINDS = ("signature", "non_texte")


def _ink_mask(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    k = max(15, (min(gray.shape) // 12) | 1)
    bg = cv2.GaussianBlur(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))),
                          (k | 1, k | 1), 0).astype(np.float32)
    norm = np.clip(gray.astype(np.float32) / np.maximum(bg, 1) * 255, 0, 255).astype(np.uint8)
    return cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]


def _median_char_height(mask):
    n, _, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    hs = [st[i, cv2.CC_STAT_HEIGHT] for i in range(1, n)
          if st[i, cv2.CC_STAT_AREA] >= 6 and 3 <= st[i, cv2.CC_STAT_HEIGHT] <= mask.shape[0] / 6]
    return float(np.median(hs)) if hs else 10.0


def find_boxes(img) -> tuple[list[list[int]], list[list[int]]]:
    """(boîtes de lignes de texte, boîtes trop hautes pour une ligne). Les grandes formes (signature, bord d'ombre)
    sont mises à part AVANT la fusion par lignes, sinon elles « avalent » toutes les lignes qu'elles recouvrent."""
    mask = _ink_mask(img)
    hmed = _median_char_height(mask)
    kw = max(9, int(2.2 * hmed))
    smear = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1)))
    n, _, st, _ = cv2.connectedComponentsWithStats(smear, connectivity=8)
    lines, tall = [], []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 0.3 * hmed * hmed or w < 0.8 * hmed:
            continue
        (tall if h > 4.5 * hmed else lines).append([int(x), int(y), int(x + w), int(y + h)])
    return merge_rows(lines), tall


def find_lines(img) -> list[list[int]]:
    """Boîtes [x1, y1, x2, y2] des lignes de texte, de haut en bas. Une ligne = une zone."""
    return find_boxes(img)[0]


def merge_rows(boxes: list[list[int]]) -> list[list[int]]:
    """Fusionne les boîtes d'une même ligne (recouvrement vertical > 55 %), même très espacées horizontalement."""
    rows = []
    for b in sorted(boxes, key=lambda b: (b[1] + b[3]) / 2):
        for r in rows:
            ov = min(r[3], b[3]) - max(r[1], b[1])
            if ov > 0.55 * min(r[3] - r[1], b[3] - b[1]):
                r[0], r[1], r[2], r[3] = min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3])
                break
        else:
            rows.append(list(b))
    return sorted(rows, key=lambda r: r[1])


def blue_ink_ratio(img, box) -> float:
    """Part de pixels d'encre franchement bleus (signature au stylo bleu)."""
    x1, y1, x2, y2 = box
    crop = img[max(y1, 0):y2, max(x1, 0):x2]
    if crop.size == 0:
        return 0.0
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    ink = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) < 170
    if not ink.any():
        return 0.0
    blue = (hsv[:, :, 0] >= 100) & (hsv[:, :, 0] <= 130) & (hsv[:, :, 1] > 90)
    return float((blue & ink).sum() / ink.sum())


def reference_height(boxes) -> float:
    hs = sorted(b[3] - b[1] for b in boxes)
    return float(hs[len(hs) // 2]) if hs else 12.0


def classify(img, box, ref_h: float) -> dict:
    """Type de zone : 'texte', 'signature' ou 'non_texte' (bord sombre, tampon, logo). Heuristique documentée."""
    x1, y1, x2, y2 = box
    h, w = max(y2 - y1, 1), max(x2 - x1, 1)
    ratio = h / max(ref_h, 1.0)
    blue = blue_ink_ratio(img, box)
    if ratio > 2.2 and blue > 0.4:
        kind = "signature"                        # encre bleue, bien plus haute qu'une ligne de texte
    elif ratio > 3.5 or (h > 2 * w and h > 3 * ref_h):
        kind = "non_texte"                        # trop haut pour une ligne : ombre de bord, logo, paraphe
    else:
        kind = "texte"
    return {"kind": kind, "hauteur_relative": round(ratio, 2), "encre_bleue": round(blue, 2)}


def segment(img) -> list[dict]:
    """Zones de la page : [{box, kind, ...}]. Les zones non texte sont conservées (traçabilité) mais à ne pas lire."""
    lines, tall = find_boxes(img)
    ref = reference_height(lines)
    zs = [{"box": b, **classify(img, b, ref)} for b in lines + tall]
    return sorted(zs, key=lambda z: (z["box"][1], z["box"][0]))
