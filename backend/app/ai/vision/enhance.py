"""Prétraitement conditionnel avant l'OCR : luminosité, contraste, bruit, taille du texte.

Principe : on MESURE d'abord (`diagnose`), puis on n'applique que les corrections nécessaires. Une image propre sort
inchangée (aucune retouche gratuite). On reste en couleur et non binarisé (le TrOCR est entraîné sur des lignes en
couleur ; la binarisation dégrade souvent la lecture). Chaque étape appliquée est renvoyée avec ses mesures avant/après.

Seuils : valeurs de départ raisonnables, à régler avec `tools/eval_preprocess.py` sur vos propres images (CER mesuré)."""
import cv2
import numpy as np

# seuils de déclenchement
BG_SPREAD_MAX = 0.15      # écart relatif (p95-p5)/médiane de l'éclairage de fond, au-delà duquel on corrige la luminosité
INK_CONTRAST_MIN = 100    # papier - encre ; en dessous : contraste faible
NOISE_MAX = 5.0           # écart-type du bruit estimé (niveaux de gris)
TEXT_H_MIN = 14           # hauteur de caractère (px) en dessous de laquelle on agrandit
TEXT_H_TARGET = 24
HIGHLIGHT_MIN = 0.004    # part de pixels surlignés au-delà de laquelle on neutralise le surlignage
MAX_SCALE = 3.0
MAX_SIDE_OUT = 3200


def _gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


def _background(gray):
    """Éclairage de fond : fermeture morphologique (efface l'encre) puis flou large."""
    h, w = gray.shape
    k = max(15, (min(h, w) // 12) | 1)
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return cv2.GaussianBlur(bg, (k | 1, k | 1), 0)


def noise_sigma(gray):
    """Écart-type du bruit (méthode d'Immerkaer, version médiane : le texte, minoritaire, ne la fausse pas).
    Pour un bruit gaussien, la réponse du filtre a pour écart-type 6*sigma, et sa médiane en valeur absolue 0.6745 fois cela."""
    g = gray.astype(np.float32)
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
    return float(np.median(np.abs(cv2.filter2D(g, -1, k))) / (0.6745 * 6))


def text_height(gray):
    """Hauteur médiane des caractères (px), par composantes connexes de l'encre. None si introuvable."""
    th = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    n, _, st, _ = cv2.connectedComponentsWithStats(th, connectivity=8)
    hs = [st[i, cv2.CC_STAT_HEIGHT] for i in range(1, n)
          if 3 <= st[i, cv2.CC_STAT_HEIGHT] <= gray.shape[0] / 4 and 0.15 < st[i, cv2.CC_STAT_WIDTH] / st[i, cv2.CC_STAT_HEIGHT] < 4
          and st[i, cv2.CC_STAT_AREA] >= 6]
    return float(np.median(hs)) if len(hs) >= 8 else None


def _center_crop(gray, side=1000):
    h, w = gray.shape
    y0, x0 = max((h - side) // 2, 0), max((w - side) // 2, 0)
    return gray[y0:y0 + side, x0:x0 + side]


def highlight_mask(img):
    """Pixels de surligneur (jaune / vert / rose vifs et clairs). L'encre est sombre : elle n'en fait pas partie."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, sat, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    return ((h >= 18) & (h <= 85) & (sat > 70) & (v > 150)) | ((h >= 150) & (h <= 175) & (sat > 60) & (v > 170))


def remove_highlight(img):
    """Neutralise le surlignage. Zone = pixels de surligneur, bouchée pour inclure les traits d'encre qu'elle entoure ; dans cette zone
    on divise la luminosité par celle du surligneur (aplatissement du fond) et on passe en gris : le fond devient du papier, l'encre
    garde ses nuances (anti-crénelage inclus). Renvoie (image, part de pixels concernée)."""
    m = highlight_mask(img)
    frac = float(m.mean())
    if frac < HIGHLIGHT_MIN:
        return img, frac
    region = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    region = cv2.dilate(region, np.ones((3, 3), np.uint8)).astype(bool)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    bg = float(np.median(gray[m]))                                # luminosité du surligneur
    paper = float(np.clip(np.percentile(gray[~region], 90) if (~region).any() else 245, 200, 255))
    flat = np.clip(gray / max(bg, 1.0) * paper, 0, 255).astype(np.uint8)
    out = img.copy()
    out[region] = np.repeat(flat[region][:, None], 3, axis=1)
    return out, frac


def diagnose(img) -> dict:
    gray = _gray(img)
    s = 900 / max(gray.shape)
    small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    bg = _background(small)
    # page = pixels assez clairs ; on ignore les bords sombres (ombres, table)
    page = bg > np.percentile(bg, 30)
    bgv = bg[page] if page.any() else bg.ravel()
    vals = small[page] if page.any() else small.ravel()
    # contraste = moyenne papier - moyenne encre, séparés par Otsu (stable quel que soit le volume de texte)
    t, _ = cv2.threshold(vals.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    paper_px, ink_px = vals[vals > t], vals[vals <= t]
    paper = float(paper_px.mean()) if paper_px.size else float(vals.mean())
    ink = float(ink_px.mean()) if ink_px.size else paper
    th = text_height(gray)
    return {
        "bg_spread": round(float((np.percentile(bgv, 95) - np.percentile(bgv, 5)) / max(np.median(bgv), 1.0)), 3),
        "ink_contrast": round(paper - ink, 1),
        "noise": round(noise_sigma(_center_crop(gray)), 2),      # à la résolution d'origine (le réduire masquerait le bruit)
        "text_height": round(th, 1) if th else None,
    }


def enhance(img, mode: str = "auto"):
    """Renvoie (image, steps). mode : 'auto' (conditionnel), 'off' (aucune retouche)."""
    if mode == "off":
        return img, []
    steps, out = [], img
    out, frac = remove_highlight(out)                            # 0. surlignage : fond coloré qui perturbe surtout le TrOCR
    if out is not img:
        steps.append({"step": "surlignage", "avant": round(frac, 3), "apres": round(float(highlight_mask(out).mean()), 3)})
    d0 = diagnose(out)

    if d0["bg_spread"] > BG_SPREAD_MAX:                         # 1. luminosité : ombre, éclairage inégal
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        L = lab[:, :, 0]
        bg = np.maximum(_background(L).astype(np.float32), 1.0)
        lab[:, :, 0] = np.clip(L.astype(np.float32) / bg * 235.0, 0, 255).astype(np.uint8)
        out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
        steps.append({"step": "luminosite", "avant": d0["bg_spread"], "apres": diagnose(out)["bg_spread"]})

    if d0["noise"] > NOISE_MAX:                                  # 2. bruit (léger : on garde les traits fins)
        h = float(min(max(d0["noise"] * 0.9, 4), 10))                # force du filtre proportionnelle au bruit mesuré
        out = cv2.fastNlMeansDenoisingColored(out, None, h, h, 5, 15)
        steps.append({"step": "bruit", "avant": d0["noise"], "apres": diagnose(out)["noise"]})

    d1 = diagnose(out)
    if d1["ink_contrast"] < INK_CONTRAST_MIN:                    # 3. contraste faible
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        L = lab[:, :, 0]
        lo, hi = np.percentile(L, 1), np.percentile(L, 90)          # étirement : encre -> ~15, papier -> ~240
        if hi - lo > 8:
            L = np.clip((L.astype(np.float32) - lo) * 225.0 / (hi - lo) + 15, 0, 255).astype(np.uint8)
        lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(L)
        out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
        steps.append({"step": "contraste", "avant": d1["ink_contrast"], "apres": diagnose(out)["ink_contrast"]})

    d2 = diagnose(out)                                           # 4. texte trop petit : agrandissement. Mesuré APRÈS débruitage ;
    th = d2["text_height"] if d2["noise"] < NOISE_MAX else None  #    si du bruit reste, la hauteur des caractères n'est pas fiable : on n'agrandit pas
    if th and th < TEXT_H_MIN:                                   #    le bruit fabrique de faux « petits caractères »)
        f = min(MAX_SCALE, TEXT_H_TARGET / th, MAX_SIDE_OUT / max(out.shape[:2]))
        if f > 1.15:
            out = cv2.resize(out, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
            steps.append({"step": "agrandissement", "avant": th, "apres": round(th * f, 1), "facteur": round(f, 2)})
    return out, steps
