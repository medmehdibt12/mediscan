import base64

from fastapi import APIRouter, Depends, File, UploadFile

from .. import models
from ..ai.vision import document_classifier, document_compare, document_detector, image_quality
from ..extraction import match_drug
from ..services import ocr_engines, scan_pipeline, upload
from .deps import current_user

router = APIRouter(prefix="/vision", tags=["ai-vision"])


@router.post("/quality")
def quality(file: UploadFile = File(...), user: models.User = Depends(current_user)):
    """Qualité de l'image + détection de la feuille (utile pour le retour en direct de la caméra)."""
    img = upload.read_upload(file)[0]
    doc = document_detector.detect(img)
    return {**image_quality.assess(img), "document": {k: doc[k] for k in ("found", "corners", "area_ratio")}}


@router.post("/classify")
def classify(file: UploadFile = File(...), user: models.User = Depends(current_user)):
    img, _ = scan_pipeline.prepare(upload.read_upload(file)[0])
    lines, _ = ocr_engines.run_engines(img, "easyocr")
    return {**document_classifier.classify(lines), "lines_read": len(lines)}


@router.post("/packaging")
def packaging(file: UploadFile = File(...), user: models.User = Depends(current_user)):
    """Lit le texte visible d'une boîte et propose des médicaments de la base. Rien n'est confirmé."""
    img, _ = scan_pipeline.prepare(upload.read_upload(file)[0])
    lines, _ = ocr_engines.run_engines(img, "easyocr")
    candidates, seen = [], set()
    for l in lines:
        m = match_drug(l)
        if m and m[0] not in seen:
            seen.add(m[0])
            candidates.append({"name": m[0], "score": round(m[1], 1), "dosage_matches": m[2], "read_text": l})
    return {"visible_text": lines, "candidates": candidates, "requires_confirmation": True,
            "note": "Texte lu par OCR : marque, dosage et fabricant doivent être vérifiés sur la boîte."}


@router.post("/compare")
def compare(a: UploadFile = File(...), b: UploadFile = File(...), user: models.User = Depends(current_user)):
    res = document_compare.compare(upload.read_upload(a)[0], upload.read_upload(b)[0])
    png = res.pop("overlay_png")
    return {**res, "overlay_png_base64": base64.b64encode(png).decode("ascii")}
