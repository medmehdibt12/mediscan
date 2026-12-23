"""Déformations légères pour les lignes MANUSCRITES RÉELLES pendant l'entraînement de TrOCR (PIL + numpy seulement).

Pourquoi : on dispose de peu de lignes réelles (quelques dizaines, répétées plusieurs fois). Sans déformation, le modèle
apprendrait ces images par cœur au lieu d'apprendre l'écriture. Les déformations restent petites : le texte doit rester
lisible et AUCUN trait ne doit être coupé (une marge de fond est ajoutée avant toute transformation).

Pas de retournement, pas de gros recadrage, pas de bruit fort : un « 5 » déformé en « 6 » donnerait un faux dosage.
Les limites sont dans PARAMS ; le test `backend/tests/test_augmentation_trocr.py` vérifie qu'aucun trait n'est coupé."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

PARAMS = {
    "rotation_deg": 1.5,      # ± degrés
    "echelle": 0.07,          # ± 7 % (horizontal et vertical indépendants)
    "cisaillement": 0.04,     # ± (inclinaison de l'écriture)
    "decalage_x": 0.02,       # ± fraction de la largeur
    "decalage_y": 0.04,       # ± fraction de la hauteur
    "contraste": 0.15,        # ± 15 %
    "luminosite": 0.10,       # ± 10 %
    "p_flou": 0.30, "flou_max": 0.8,
    "p_bruit": 0.30, "bruit_max": 6.0,
    "marge_x": 0.05, "marge_y": 0.15,  # fond ajouté autour AVANT la transformation (fraction de la largeur / hauteur)
}


def _fond(a: np.ndarray) -> tuple:
    """Couleur médiane du bord de l'image (le papier)."""
    bord = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]], axis=0)
    return tuple(int(x) for x in np.median(bord, axis=0))


def augmenter(img: Image.Image, rng: np.random.Generator, params: dict | None = None) -> Image.Image:
    """Renvoie une copie déformée de `img` (RGB). Déterministe pour un `rng` donné."""
    p = {**PARAMS, **(params or {})}
    img = img.convert("RGB")
    w0, h0 = img.size
    fond = _fond(np.asarray(img))
    mx, my = int(round(p["marge_x"] * w0)), int(round(p["marge_y"] * h0))
    grand = Image.new("RGB", (w0 + 2 * mx, h0 + 2 * my), fond)
    grand.paste(img, (mx, my))
    w, h = grand.size

    ang = np.deg2rad(rng.uniform(-p["rotation_deg"], p["rotation_deg"]))
    sx = 1 + rng.uniform(-p["echelle"], p["echelle"])
    sy = 1 + rng.uniform(-p["echelle"], p["echelle"])
    sh = rng.uniform(-p["cisaillement"], p["cisaillement"])
    tx = rng.uniform(-p["decalage_x"], p["decalage_x"]) * w0
    ty = rng.uniform(-p["decalage_y"], p["decalage_y"]) * h0
    # matrice directe autour du centre : rotation x cisaillement x échelle ; PIL veut la matrice INVERSE (sortie -> entrée)
    c, s = np.cos(ang), np.sin(ang)
    directe = np.array([[c, -s], [s, c]]) @ np.array([[1, sh], [0, 1]]) @ np.array([[sx, 0], [0, sy]])
    inv = np.linalg.inv(directe)
    cx, cy = w / 2, h / 2
    dec = np.array([cx, cy]) - inv @ np.array([cx + tx, cy + ty])
    out = grand.transform((w, h), Image.AFFINE, (inv[0, 0], inv[0, 1], dec[0], inv[1, 0], inv[1, 1], dec[1]),
                          resample=Image.BICUBIC, fillcolor=fond)

    out = ImageEnhance.Contrast(out).enhance(1 + rng.uniform(-p["contraste"], p["contraste"]))
    out = ImageEnhance.Brightness(out).enhance(1 + rng.uniform(-p["luminosite"], p["luminosite"]))
    if rng.random() < p["p_flou"]:
        out = out.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, p["flou_max"])))
    if rng.random() < p["p_bruit"]:
        a = np.asarray(out).astype(np.float32)
        a += rng.normal(0, rng.uniform(2.0, p["bruit_max"]), a.shape)
        out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return out
