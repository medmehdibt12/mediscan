"""Pipeline de scan : image -> qualité -> feuille redressée -> OCR (TrOCR + EasyOCR) -> extraction -> médicaments.

Chaque médicament sort avec la provenance de chaque champ (valeur lue, texte OCR d'origine, source, confiance,
lectures en conflit, statut). Rien n'est confirmé ici : la confirmation est toujours faite par l'utilisateur."""
import os
import time

import cv2

from ..ai.vision import document_detector, enhance, image_quality, orientation
from ..imgprep import deskew
from . import ocr_engines, ocr_fusion

MAX_SIDE = 2000


def prepare(img):
    """Réduit, remet droite une page couchée, redresse la feuille (perspective) puis corrige l'inclinaison. Renvoie (image, infos)."""
    h, w = img.shape[:2]
    if max(h, w) > MAX_SIDE:
        s = MAX_SIDE / max(h, w)
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    img, rotation = orientation.redresser(img, ocr_engines.lettres_lues)
    doc = document_detector.detect(img)
    warped = False
    if doc["should_warp"]:
        img, warped = document_detector.warp(img, doc["corners"]), True
    img = deskew(img)
    return img, {"document_found": doc["found"], "perspective_corrected": warped, "area_ratio": doc["area_ratio"],
                 "rotation": rotation}


def _legacy_med(it: dict) -> dict:
    """Forme historique (route /prescriptions/scan, démo anonyme) : valeurs seules + drapeau à confirmer."""
    f = it["fields"]
    return {"nom_lu": it["nom_lu"], "nom": it["nom"], "score": it["score"], "dose": f["dose"]["value"],
            "frequence": f["frequence"]["value"], "duree": f["duree"]["value"],
            "a_confirmer": it["a_confirmer"], "note": it["note"]}


def analyze_page(img, moteur: str = "auto") -> dict:
    logs = []

    def timed(stage, engine, fn):
        t0, ok = time.perf_counter(), True
        try:
            return fn()
        except Exception:
            ok = False
            raise
        finally:
            logs.append({"stage": stage, "engine": engine, "duration_ms": int((time.perf_counter() - t0) * 1000), "ok": ok})

    quality = timed("quality", "opencv", lambda: image_quality.assess(img))
    img, doc_info = timed("prepare", "opencv", lambda: prepare(img))
    img, steps = timed("enhance", "opencv", lambda: enhance.enhance(img, os.getenv("MEDISCAN_PREPROCESS", "auto")))
    zones = timed("ocr", "easyocr+trocr", lambda: ocr_engines.run_zones(img, moteur))
    if timed("sens", "easyocr", lambda: ocr_engines.page_a_l_envers(img, zones)):
        img = cv2.rotate(img, cv2.ROTATE_180)
        doc_info["rotation"] = (doc_info["rotation"] + 180) % 360
        zones = timed("ocr", "easyocr+trocr", lambda: ocr_engines.run_zones(img, moteur))
    items = timed("extraction", "regles", lambda: ocr_fusion.fuse(zones))

    unread = ocr_fusion.unused_lines(zones, items)
    ran = [e for e in ocr_fusion.ENGINES if any(z.get(e) for z in zones)]
    trocr_lines = [{"text": z["trocr"]["text"], "conf": z["trocr"]["conf"], "box": z["box"]} for z in zones if z.get("trocr")]
    easy_lines = [z["easyocr"]["text"] for z in zones if z.get("easyocr")]
    return {
        "engine": "+".join(ran) if ran else "aucun",
        "items": items,
        "ocr": {"trocr": trocr_lines or None, "easyocr": easy_lines},
        "zones": [{"box": z["box"], "kind": z["kind"]} for z in zones],
        "quality": {**quality, "document": doc_info, "pretraitement": steps, "lignes_non_utilisees": unread},
        "logs": logs,
        "raw_meds": [_legacy_med(it) for it in items],
    }


def analyze_pages(pages, moteur: str = "auto") -> dict:
    """Plusieurs pages : les médicaments sont concaténés dans l'ordre des pages."""
    results = [analyze_page(p, moteur) for p in pages]
    engines = {r["engine"] for r in results}
    items = []
    for n, r in enumerate(results, 1):
        for it in r["items"]:
            items.append({**it, "page": n})
    return {
        "engine": engines.pop() if len(engines) == 1 else "mixte",
        "items": items,
        "ocr": {
            "trocr": [d for r in results for d in (r["ocr"]["trocr"] or [])] or None,
            "easyocr": [l for r in results for l in r["ocr"]["easyocr"]],
        },
        "zones": [{**z, "page": n} for n, r in enumerate(results, 1) for z in r["zones"]],
        "quality": [r["quality"] for r in results],
        "logs": [l for r in results for l in r["logs"]],
        "raw_meds": [m for r in results for m in r["raw_meds"]],
    }
