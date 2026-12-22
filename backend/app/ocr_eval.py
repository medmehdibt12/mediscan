import sys
from pathlib import Path

import cv2
import pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

ROOT = Path(__file__).resolve().parents[2]
SYNTH_DIR = ROOT / "data" / "images" / "prescriptions" / "synthetic"
REAL_DIR = ROOT / "data" / "images" / "prescriptions" / "anon"
LABELS = ROOT / "data" / "prescriptions" / "labels_synth.csv"
OUT_DIR = ROOT / "results"
TEXT_DIR = OUT_DIR / "ocr_text"

MODES = ("brut", "pretraite")


def preprocess(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.fastNlMeansDenoising(gray, h=10)
    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15
    )


def to_lines(results):
    """Regroupe les morceaux de texte de EasyOCR en lignes (par position verticale)."""
    items = []
    for box, text, conf in results:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append((sum(ys) / 4, min(xs), max(ys) - min(ys), text))
    items.sort()

    lines = []
    for yc, x, h, t in items:
        if lines and abs(yc - lines[-1]["y"]) < 0.6 * max(h, lines[-1]["h"]):
            lines[-1]["parts"].append((x, t))
        else:
            lines.append({"y": yc, "h": h, "parts": [(x, t)]})
    return [" ".join(t for _, t in sorted(l["parts"])) for l in lines]


def run_ocr(reader, img, mode):
    src = preprocess(img) if mode == "pretraite" else img
    return to_lines(reader.readtext(src))


def evaluate_image(ocr_lines, labels):
    """CER moyen par ligne + part des noms de médicaments retrouvés."""
    full_text = " ".join(ocr_lines).lower()
    cers, hits = [], 0
    for r in labels.itertuples():
        ref = r.ligne.lower()
        best = max(ocr_lines, key=lambda l: fuzz.ratio(ref, l.lower()), default="")
        cers.append(Levenshtein.distance(ref, best.lower()) / max(len(ref), 1))
        if fuzz.partial_ratio(r.medicament.lower(), full_text) >= 85:
            hits += 1
        else:
            print(f"   non trouvé : {r.medicament}  |  OCR : {best}")
    return sum(cers) / len(cers), hits, len(labels)


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    OUT_DIR.mkdir(exist_ok=True)
    TEXT_DIR.mkdir(exist_ok=True)

    labels = pd.read_csv(LABELS, encoding="utf-8")
    images = sorted(SYNTH_DIR.glob("synth_*.png"))[:limit]
    if not images:
        raise SystemExit(f"Aucune image dans {SYNTH_DIR}")

    print("Chargement d'EasyOCR (premier lancement : téléchargement des modèles)...")
    import easyocr  # import paresseux : lourd, inutile pour les tests de l'API
    reader = easyocr.Reader(["fr"], gpu=False)

    rows = []
    for i, path in enumerate(images, start=1):
        img = cv2.imread(str(path))
        sub = labels[labels.image == path.name]
        typ = sub.type.iloc[0]
        for mode in MODES:
            lines = run_ocr(reader, img, mode)
            cer, hits, total = evaluate_image(lines, sub)
            rows.append({"image": path.name, "type": typ, "mode": mode,
                         "cer": cer, "noms_trouves": hits, "nb_meds": total})
        print(f"[{i}/{len(images)}] {path.name} ({typ}) terminé")

    res = pd.DataFrame(rows)
    res.to_csv(OUT_DIR / "ocr_synth_detail.csv", index=False, encoding="utf-8")

    summary = res.groupby(["type", "mode"]).agg(
        images=("image", "count"),
        cer_moyen=("cer", "mean"),
        noms_trouves=("noms_trouves", "sum"),
        nb_meds=("nb_meds", "sum"),
    ).reset_index()
    summary["noms_trouves_%"] = (100 * summary.noms_trouves / summary.nb_meds).round(1)
    summary["cer_moyen"] = summary.cer_moyen.round(3)
    summary.to_csv(OUT_DIR / "ocr_summary.csv", index=False, encoding="utf-8")

    print("\n=== RÉSUMÉ (CER plus bas = mieux, noms trouvés plus haut = mieux) ===")
    print(summary.to_string(index=False))

    # Vraies images : on sauvegarde le texte lu pour le lire à l'œil
    for path in sorted(REAL_DIR.glob("presc_*.png")):
        img = cv2.imread(str(path))
        for mode in MODES:
            lines = run_ocr(reader, img, mode)
            (TEXT_DIR / f"{path.stem}_{mode}.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\nTexte lu sur tes vraies images : dossier", TEXT_DIR)


if __name__ == "__main__":
    main()