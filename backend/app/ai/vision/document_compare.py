"""Comparaison visuelle de deux images de document : différences visibles, rien d'autre.

Limite assumée : la comparaison est pixel à pixel après redimensionnement ; une photo prise sous un autre
angle produira beaucoup de fausses différences. Les originaux ne sont jamais modifiés ni conservés."""
import cv2
import numpy as np


def compare(a_bgr: np.ndarray, b_bgr: np.ndarray, threshold: int = 40, min_area: int = 150) -> dict:
    h, w = a_bgr.shape[:2]
    b = cv2.resize(b_bgr, (w, h), interpolation=cv2.INTER_AREA)
    ga = cv2.GaussianBlur(cv2.cvtColor(a_bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    gb = cv2.GaussianBlur(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    diff = cv2.absdiff(ga, gb)
    mask = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)[1]
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)), iterations=2)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    regions, overlay = [], b.copy()
    for c in cnts:
        if cv2.contourArea(c) < min_area:
            continue
        x, y, rw, rh = cv2.boundingRect(c)
        regions.append({"x": x, "y": y, "w": rw, "h": rh})
        cv2.rectangle(overlay, (x, y), (x + rw, y + rh), (0, 0, 255), 2)

    ok, png = cv2.imencode(".png", overlay)
    return {
        "different_ratio": round(float((mask > 0).mean()), 4),
        "regions": sorted(regions, key=lambda r: (r["y"], r["x"])),
        "overlay_png": png.tobytes() if ok else b"",
        "limits": "Comparaison pixel à pixel : une prise de vue différente (angle, éclairage) crée de fausses différences.",
    }
