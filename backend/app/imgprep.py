"""Redressement d'une image inclinée avant l'OCR (méthode du profil horizontal)."""
import cv2
import numpy as np


def estimate_skew(img, max_angle=5.0, step=0.25):
    """Angle (en degrés) qui aligne le mieux les lignes de texte à l'horizontale."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    s = 600 / max(g.shape)
    if s < 1:
        g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    th = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    h, w = th.shape
    best, best_score = 0.0, -1.0
    for a in np.arange(-max_angle, max_angle + step, step):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), float(a), 1.0)
        r = cv2.warpAffine(th, M, (w, h), flags=cv2.INTER_NEAREST)
        score = float(np.var(r.sum(axis=1)))   # lignes bien alignées = profil très contrasté
        if score > best_score:
            best, best_score = float(a), score
    return best


def deskew(img):
    a = estimate_skew(img)
    if abs(a) < 0.3:
        return img
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)