"""Erreurs de TrOCR sur les images synthétiques : noms ratés, faux médicaments, erreurs silencieuses."""
import json

import pandas as pd
from rapidfuzz import fuzz

from .extraction import CACHE, LABELS, debug, extract_all

tr = json.loads((CACHE.parent / "ocr_cache_trocr.json").read_text(encoding="utf-8"))
cache = {n: [t for t, _ in l] for n, l in tr.items()}
extracted = {n: extract_all(l) for n, l in cache.items()}
labels = pd.read_csv(LABELS, encoding="utf-8")

print("=== Médicaments ratés ou erreurs silencieuses ===")
debug(labels, cache, extracted, limit=40)

print("\n=== Faux médicaments (trouvés mais absents de l'ordonnance) ===")
for img, gt in labels.groupby("image"):
    extra = {e["nom"] for e in extracted.get(img, []) if e["nom"]} - set(gt.medicament)
    for nom in extra:
        ligne = max(cache.get(img, []), key=lambda l: fuzz.partial_ratio(nom.lower(), l.lower()), default="")
        print(f"{img} | trouvé : {nom} | à partir de : {ligne}")