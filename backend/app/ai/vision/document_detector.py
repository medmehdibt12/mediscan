"""Détection des bords d'une feuille photographiée et correction de perspective (OpenCV)."""
import cv2
import numpy as np

MIN_AREA, MAX_AREA = 0.25, 0.97   # part de l'image occupée par la feuille ; hors de cet intervalle : on ne touche à rien


def order_corners(pts: np.ndarray) -> np.ndarray:
    """Ordre haut-gauche, haut-droit, bas-droit, bas-gauche."""
    pts = np.asarray(pts, dtype="float32").reshape(4, 2)
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def detect(img_bgr: np.ndarray) -> dict:
    """Cherche le plus grand quadrilatère convexe de l'image.
    Renvoie {found, corners (coordonnées de l'image d'origine), area_ratio, should_warp}."""
    h, w = img_bgr.shape[:2]
    s = min(1.0, 800 / max(h, w))                                  # jamais d'agrandissement : s > 1 décalait les coins (image < 800 px)
    small = cv2.resize(img_bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img_bgr
    sh, sw = small.shape[:2]

    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    # la feuille est plus claire que son support : Otsu isole le papier, Canny en complément
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    best, best_area = None, 0.0
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:5]:
        area = cv2.contourArea(c)
        if area < MIN_AREA * sh * sw:
            break
        hull = cv2.convexHull(c)
        approx = cv2.approxPolyDP(hull, 0.02 * cv2.arcLength(hull, True), True)
        if len(approx) == 4:
            best, best_area = approx, area
            break

    if best is None:
        return {"found": False, "corners": None, "area_ratio": 0.0, "should_warp": False}

    corners = order_corners(best.reshape(4, 2) / s)
    ratio = best_area / float(sh * sw)
    return {"found": True, "corners": corners.tolist(), "area_ratio": round(ratio, 3),
            "should_warp": MIN_AREA <= ratio <= MAX_AREA}


def warp(img_bgr: np.ndarray, corners) -> np.ndarray:
    """Redresse la feuille délimitée par les 4 coins en un rectangle de face."""
    tl, tr, br, bl = order_corners(np.array(corners))
    width = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    height = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    if width < 50 or height < 50:
        return img_bgr
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
    M = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], dtype="float32"), dst)
    return cv2.warpPerspective(img_bgr, M, (width, height), flags=cv2.INTER_CUBIC)
