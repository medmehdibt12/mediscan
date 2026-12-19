"""Compare EasyOCR, TrOCR et leur accord, avec les mêmes règles d'extraction."""
import json

import cv2
import pandas as pd

from . import ml
from .consensus import consensus, veto
from .extraction import CACHE, LABELS, REAL_DIR, SYNTH_DIR, evaluate, extract_all
from .imgprep import deskew

TCACHE = CACHE.parent / "ocr_cache_trocr.json"


def main():
    easy = json.loads(CACHE.read_text(encoding="utf-8"))
    tr = json.loads(TCACHE.read_text(encoding="utf-8")) if TCACHE.exists() else {}
    todo = [n for n in easy if n not in tr]
    if todo:
        import easyocr
        reader = easyocr.Reader(["fr"], gpu=False)
        for i, n in enumerate(todo, 1):
            path = (SYNTH_DIR if n.startswith("synth_") else REAL_DIR) / n
            img = deskew(cv2.imread(str(path)))
            tr[n] = [[l["text"], round(l["conf"], 3)] for l in ml.read_lines(img, reader) if l["text"]]
            print(f"  TrOCR [{i}/{len(todo)}] {n}")
        TCACHE.write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")

    ext_easy = {n: extract_all(l) for n, l in easy.items()}
    ext_tr = {n: extract_all([t for t, _ in l]) for n, l in tr.items()}
    methods = {
        "EasyOCR": ext_easy,
        "TrOCR": ext_tr,
        "Accord EasyOCR+TrOCR": {n: consensus(ext_easy[n], ext_tr.get(n, [])) for n in ext_easy},
        "TrOCR + veto EasyOCR": {n: veto(ext_tr.get(n, []), ext_easy[n]) for n in ext_easy},
    }

    labels = pd.read_csv(LABELS, encoding="utf-8")
    rows = []
    for name, ext in methods.items():
        for typ in ("imprimee", "manuscrite", None):
            sub = labels if typ is None else labels[labels.type == typ]
            rows.append({"moteur": name, "type": typ or "tous", **evaluate(sub, ext)})
    res = pd.DataFrame(rows)
    # champs corrects sur TOUS les médicaments attendus (un médicament raté compte comme faux)
    res["champs_ok_sur_tous_%"] = (res["champs_ok_%"] * res["rappel_nom"]).round(1)
    cols = ["moteur", "type", "precision_nom", "rappel_nom", "champs_ok_%",
            "champs_ok_sur_tous_%", "champs_signales_%", "erreurs_silencieuses"]
    print(res[cols].to_string(index=False))
    res[cols].to_csv(CACHE.parent / "trocr_vs_easyocr.csv", index=False, encoding="utf-8")


if __name__ == "__main__":
    main()