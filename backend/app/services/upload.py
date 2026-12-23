"""Validation et décodage des fichiers envoyés (JPG, PNG, PDF) : type vérifié sur le contenu, pas sur l'extension."""
import io
import warnings

import cv2
import numpy as np
from fastapi import HTTPException, UploadFile
from PIL import Image

from ..core.config import get_settings


def sniff_kind(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:5] == b"%PDF-":
        return "pdf"
    return None


def _trop_grande(max_pixels: int) -> HTTPException:
    return HTTPException(413, f"Image trop grande ({max_pixels // 1_000_000} millions de pixels maximum). Réduisez sa taille.")


def _check_pixels(data: bytes, max_pixels: int) -> None:
    """Lit les dimensions dans l'en-tête, SANS décoder l'image : quelques Ko compressés peuvent donner des Go en mémoire."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as im:
                w, h = im.size
    except Image.DecompressionBombError:
        raise _trop_grande(max_pixels)
    except Exception:
        raise HTTPException(400, "Fichier illisible : image corrompue.")
    if w * h > max_pixels:
        raise _trop_grande(max_pixels)


PDF_DPI = 200


def _pdf_pages(data: bytes, max_pages: int, max_pixels: int) -> list[np.ndarray]:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        raise HTTPException(415, "Lecture des PDF indisponible sur ce serveur (PyMuPDF non installé).")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise HTTPException(400, "PDF illisible.")
    if doc.page_count == 0:
        raise HTTPException(400, "PDF vide.")
    if doc.page_count > max_pages:
        raise HTTPException(413, f"PDF trop long ({max_pages} pages maximum).")
    pages = []
    for page in doc:
        # taille annoncée de la page une fois dessinée, et des images qu'elle contient
        aire = abs(page.rect.width * page.rect.height) * (PDF_DPI / 72) ** 2
        if aire > max_pixels or any(im[2] * im[3] > max_pixels for im in page.get_images(full=True)):
            raise _trop_grande(max_pixels)
        pix = page.get_pixmap(dpi=PDF_DPI)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        pages.append(cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR if pix.n == 4 else cv2.COLOR_RGB2BGR))
    return pages


def read_upload(file: UploadFile) -> list[np.ndarray]:
    """Renvoie la liste des pages (images BGR). Lève HTTPException 400 / 413 / 415."""
    s = get_settings()
    data = file.file.read(s.max_upload_bytes + 1)
    if len(data) > s.max_upload_bytes:
        raise HTTPException(413, f"Fichier trop volumineux ({s.max_upload_bytes // (1024 * 1024)} Mo maximum).")
    kind = sniff_kind(data)
    if kind is None:
        raise HTTPException(400, "Fichier illisible : envoyez une image JPG, PNG ou un PDF.")
    if kind == "pdf":
        return _pdf_pages(data, s.max_pdf_pages, s.max_image_pixels)
    _check_pixels(data, s.max_image_pixels)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Fichier illisible : image corrompue.")
    return [img]
