"""Zones de l'ordonnance : une LIGNE de texte = une zone, lue séparément ; les zones qui ne sont pas du texte de
prescription (signature, tampon, ombre de bord) sont repérées et exclues de la lecture.

Sans modèle : morphologie mathématique OpenCV. Sert (1) de détecteur de secours quand EasyOCR n'est pas là,
(2) à classer les zones trouvées par EasyOCR. Les règles sont des heuristiques (voir tests/test_zones.py) : elles ne
remplacent pas un vrai classifieur entraîné sur ordonnances annotées."""
import os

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


def split_double_lines(img, box, ref_h: float, tall=1.5, valley=0.5, min_part=0.25):
    """Coupe une boîte qui contient deux lignes d'écriture (détecteur qui les a fusionnées). La coupe se fait au creux le plus
    marqué du profil d'encre, dans le tiers central ; sans creux net, la boîte est laissée telle quelle (on ne coupe pas un mot).
    Renvoie une liste de boîtes (une seule si pas de coupe)."""
    x1, y1, x2, y2 = box
    h = y2 - y1
    if h < tall * ref_h or h < 24:
        return [box]
    g = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img[y1:y2, x1:x2]
    ink = (cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1] > 0).astype(np.float32)   # trait seul : le fond du papier ne comble pas le creux
    prof = np.convolve(ink.sum(axis=1), np.ones(5) / 5, mode="same")
    lo, hi = int(h * 0.33), int(h * 0.67)
    if hi - lo < 3:
        return [box]
    zone = prof[lo:hi]
    cut = lo + int(np.median(np.where(zone <= zone.min() * 1.05 + 1)[0]))      # milieu du creux (pas son bord)
    top_max, bot_max = float(prof[:cut].max()), float(prof[cut:].max())
    w = x2 - x1
    if min(top_max, bot_max) < 0.08 * w:          # une moitié sans écriture : ce n'est pas une double ligne
        return [box]
    if prof[cut] > valley * min(top_max, bot_max) or cut < min_part * h or h - cut < min_part * h:
        return [box]
    return split_double_lines(img, [x1, y1, x2, y1 + cut], ref_h, tall, valley, min_part) + \
        split_double_lines(img, [x1, y1 + cut, x2, y2], ref_h, tall, valley, min_part)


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


COLUMN_GAP = 2.5          # un vide horizontal de plus de 2,5 hauteurs de caractère = changement de colonne (un espace entre mots : ~0,3)


def split_columns(img, box, gap: float = COLUMN_GAP) -> list[list[int]]:
    """Découpe une ligne en colonnes séparées par un grand vide (ex. consigne à gauche, « QSP 8 jours » / « AR 3 fois » dans la
    marge de droite). Chaque colonne est lue séparément : un modèle entraîné sur des lignes continues lit mal ou abandonne
    après un grand vide. Renvoie [box] si la ligne est d'un seul tenant."""
    x1, y1, x2, y2 = box
    mask = _ink_mask(img[y1:y2, x1:x2])
    rows = np.flatnonzero((mask > 0).any(axis=1))
    if rows.size == 0:
        return [list(box)]
    hmed = max(0.8 * float(rows[-1] - rows[0] + 1), 4.0)     # hauteur de caractère ~ étendue verticale de l'encre de la ligne
    ink = (mask > 0).any(axis=0)
    segs, start, blank = [], None, 0
    for i, v in enumerate(ink):
        if v:
            if start is None:
                start = i
            blank = 0
        elif start is not None:
            blank += 1
            if blank > gap * hmed:
                segs.append((start, i - blank + 1))
                start, blank = None, 0
    if start is not None:
        segs.append((start, len(ink) - blank if blank else len(ink)))
    if len(segs) < 2:
        return [list(box)]
    m = 4
    return [[max(x1 + a - m, 0), y1, min(x1 + b + m, x2), y2] for a, b in segs]


# TrOCR redimensionne chaque ligne en carré : au-delà d'un certain rapport largeur/hauteur les caractères deviennent trop fins
# et la lecture se dégrade (« aside ascorbique : 30 mg : 1 fer, 1sulfate ferrex/j… » sur une ligne de ~110 caractères).
# Seuils HEURISTIQUES, non calibrés (variables d'environnement) : à régler avec tools/debug_zones.py sur de vraies lignes.
TROCR_MAX_RATIO = float(os.getenv("TROCR_MAX_RATIO", "32"))      # au-dessus : la ligne est découpée
TROCR_TARGET_RATIO = float(os.getenv("TROCR_TARGET_RATIO", "22"))  # rapport visé pour chaque morceau


# Le critère le plus fiable est le NOMBRE DE CARACTÈRES de la ligne (connu par l'autre moteur) : TrOCR a été entraîné sur des lignes
# de ~60 caractères ; au-delà il « décroche » (« aside ascorbique : 30 mg : 1 fer, 1sulfate ferrex/j… » sur 110 caractères), quel que
# soit le rapport largeur/hauteur (le cadre de détection a une marge qui fausse ce rapport).
TROCR_MAX_CHARS = int(os.getenv("TROCR_MAX_CHARS", "70"))        # au-dessus : la ligne est découpée
TROCR_CHUNK_CHARS = int(os.getenv("TROCR_CHUNK_CHARS", "50"))    # longueur visée par morceau


def split_wide(img, box, max_ratio: float | None = None, target: float | None = None, chars: int | None = None) -> list[list[int]]:
    """Découpe une ligne trop longue en morceaux, TOUJOURS dans un espace entre deux mots (jamais au milieu d'un mot, sauf
    s'il n'y a aucun espace à proximité). `chars` : nombre de caractères de la ligne si on le connaît (autre moteur) ; sinon le
    rapport largeur/hauteur décide. Renvoie [box] si la ligne n'est pas trop longue."""
    max_ratio = TROCR_MAX_RATIO if max_ratio is None else max_ratio
    target = TROCR_TARGET_RATIO if target is None else target
    x1, y1, x2, y2 = box
    w, h = x2 - x1, max(y2 - y1, 1)
    n = 1
    if chars is not None and chars > TROCR_MAX_CHARS:
        n = int(np.ceil(chars / TROCR_CHUNK_CHARS))
    if w / h > max_ratio:
        n = max(n, int(np.ceil(w / (h * target))))
    if n <= 1:
        return [list(box)]
    mask = _ink_mask(img[y1:y2, x1:x2]) > 0
    ink = mask.any(axis=0)
    rows = np.flatnonzero(mask.any(axis=1))
    h_ink = float(rows[-1] - rows[0] + 1) if rows.size else float(h)      # hauteur de l'encre : le cadre de détection a une marge
    gaps, start = [], None                                  # (centre, largeur) des espaces : vides >= 0,15 x hauteur de l'encre
    for i, v in enumerate(np.append(ink, True)):
        if not v and start is None:
            start = i
        elif v and start is not None:
            if i - start >= max(2, 0.15 * h_ink):                 # espace entre mots ~0,2-0,4 x hauteur ; entre lettres < 0,1
                gaps.append(((start + i) // 2, i - start))
            start = None
    cuts = []
    for k in range(1, n):
        t = k * w / n
        near = [g for g in gaps if abs(g[0] - t) <= w / (2 * n) and (not cuts or g[0] > cuts[-1] + h_ink)]
        # le plus proche de la cible, avec une préférence pour un grand espace (vraie frontière de mot) sur un petit
        cuts.append(min(near, key=lambda g: abs(g[0] - t) - 2 * g[1])[0] if near else int(t))
    edges = [0, *cuts, w]
    return [[x1 + a, y1, x1 + b, y2] for a, b in zip(edges, edges[1:]) if b - a > 4]
