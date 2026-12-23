"""Diagnostic : que voit le pipeline sur UNE image ? Prétraitement, zones, colonnes, lecture de chaque moteur, fusion.

    python -m tools.debug_zones ordonnance.jpg            # écrit ordonnance.debug.png (zones annotées) et affiche le détail
    python -m tools.debug_zones ordonnance.jpg --moteur easyocr

Vert = ligne de texte, rouge = signature, magenta = zone non texte, bleu clair = colonnes d'une ligne découpée (marge).
Le texte des lectures est affiché dans le terminal (il peut contenir des données de l'ordonnance : ne le partagez pas telle quelle
si elle est réelle)."""
import argparse
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.vision import enhance, zones as zn  # noqa: E402
from app.services import ocr_engines, ocr_fusion, scan_pipeline  # noqa: E402

COLORS = {"texte": (0, 160, 0), "signature": (0, 0, 255), "non_texte": (255, 0, 255)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--moteur", default="auto", choices=["auto", "easyocr"])
    a = ap.parse_args()
    img = cv2.imread(a.image)
    if img is None:
        sys.exit("Image illisible.")
    from app.services import catalog
    catalog.reload_matcher_from_db()    # même reconnaissance que l'application
    img, doc = scan_pipeline.prepare(img)
    img, steps = enhance.enhance(img)
    print("Document :", doc)
    print("Prétraitement :", steps or "aucune correction nécessaire", "| diagnostic :", enhance.diagnose(img))
    zs = ocr_engines.run_zones(img, a.moteur)
    vis = img.copy()
    for i, z in enumerate(zs):
        x1, y1, x2, y2 = z["box"]
        cv2.rectangle(vis, (x1, y1), (x2, y2), COLORS.get(z["kind"], (0, 0, 0)), 2)
        cv2.putText(vis, str(i), (x1, max(y1 - 4, 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, COLORS.get(z["kind"], (0, 0, 0)), 2)
        if z["kind"] == "texte" and z.get("colonnes", 1) > 1:
            for c in zn.split_columns(img, z["box"]):
                cv2.rectangle(vis, (c[0], c[1] + 2), (c[2], c[3] - 2), (255, 160, 0), 1)
        print(f"\n[{i}] {z['kind']}  boîte {z['box']}  colonnes : {z.get('colonnes', '-')}  "
              f"rapport l/h : {(z['box'][2] - z['box'][0]) / max(z['box'][3] - z['box'][1], 1):.1f}  morceaux TrOCR : {z.get('morceaux_trocr', '-')}")
        for eng in ("trocr", "easyocr"):
            r = z.get(eng)
            print(f"    {eng:8s} : {r['text']!r} (confiance {r['conf']})" if r else f"    {eng:8s} : -")
        if z.get("marge"):
            print("    marge écartée :", z["marge"])
    out = Path(a.image).with_suffix(".debug.png")
    cv2.imwrite(str(out), vis)
    print("\n--- Fusion ---")
    for it in ocr_fusion.fuse(zs):
        print(f"{it['nom'] or '(nom à choisir)'} | " + " | ".join(
            f"{k}: {v['value']!r} [{v['status']} {v['confidence']}]" for k, v in it["fields"].items()))
        if it["note"]:
            print("   note :", it["note"])
    print("\nImage annotée :", out)


if __name__ == "__main__":
    main()
