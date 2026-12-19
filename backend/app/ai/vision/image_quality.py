"""Évaluation de la qualité d'une photo avant l'OCR (flou, éclairage, ombre, résolution).

Les seuils sont des heuristiques de départ : à calibrer sur de vraies photos d'ordonnances
(voir docs/EVALUATION.md). Ils servent à prévenir l'utilisateur, jamais à rejeter silencieusement.
"""
import cv2
import numpy as np

BLUR_MIN = 60.0        # variance du Laplacien (image réduite à 1000 px) en dessous : flou
DARK_MAX = 100.0       # niveau du papier (90e percentile) en dessous : photo trop sombre
INK_MAX = 150.0        # niveau de l'encre (2e percentile) au-dessus : texte délavé = surexposition (un papier blanc est normal)
CONTRAST_MIN = 35.0    # écart-type des niveaux de gris
SHADOW_MAX = 0.35      # écart relatif entre blocs les plus clairs / les plus sombres
RES_MIN = 600          # plus petit côté, en pixels

MESSAGES = {
    "flou": "Image floue : tenez l'appareil stable et refaites la mise au point.",
    "sombre": "Image trop sombre : ajoutez de la lumière.",
    "surexpose": "Image surexposée : évitez le flash direct ou les reflets.",
    "contraste_faible": "Contraste faible : placez l'ordonnance sur un fond uni.",
    "ombre": "Ombre marquée sur le document : changez l'éclairage ou l'angle.",
    "resolution_faible": "Résolution faible : rapprochez-vous de l'ordonnance.",
}


def _shadow_spread(gray: np.ndarray, grid: int = 4) -> float:
    """Écart relatif de fond entre les zones de l'image (90e percentile = papier, pas l'encre)."""
    h, w = gray.shape
    levels = []
    for i in range(grid):
        for j in range(grid):
            block = gray[i * h // grid:(i + 1) * h // grid, j * w // grid:(j + 1) * w // grid]
            levels.append(float(np.percentile(block, 90)))
    hi, lo = max(levels), min(levels)
    return (hi - lo) / hi if hi > 0 else 0.0


def assess(img_bgr: np.ndarray) -> dict:
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    s = 1000 / max(h, w)
    small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray

    blur = float(cv2.Laplacian(small, cv2.CV_64F).var())
    brightness = float(gray.mean())
    paper = float(np.percentile(small, 90))
    ink = float(np.percentile(small, 2))
    contrast = float(gray.std())
    shadow = _shadow_spread(small)

    issues = []
    if blur < BLUR_MIN:
        issues.append("flou")
    if paper < DARK_MAX:
        issues.append("sombre")
    if ink > INK_MAX:
        issues.append("surexpose")
    if contrast < CONTRAST_MIN:
        issues.append("contraste_faible")
    if shadow > SHADOW_MAX:
        issues.append("ombre")
    if min(h, w) < RES_MIN:
        issues.append("resolution_faible")

    return {
        "ok": not issues,
        "score": round(max(0.0, 1.0 - 0.2 * len(issues)), 2),
        "issues": issues,
        "messages": [MESSAGES[i] for i in issues],
        "metrics": {
            "blur_variance": round(blur, 1), "brightness": round(brightness, 1), "paper_level": round(paper, 1), "ink_level": round(ink, 1),
            "contrast": round(contrast, 1), "shadow_spread": round(shadow, 3),
            "width": w, "height": h,
        },
    }
