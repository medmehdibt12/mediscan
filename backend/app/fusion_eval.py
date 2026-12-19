"""Compare règles seules et règles + modèle, sur les images synthétiques (cache EasyOCR)."""
import json

import pandas as pd

from .extraction import CACHE, LABELS, evaluate, extract_all
from .fusion import verify

cache = json.loads(CACHE.read_text(encoding="utf-8"))
labels = pd.read_csv(LABELS, encoding="utf-8")
methodes = {
    "règles": {n: extract_all(l) for n, l in cache.items()},
    "règles + modèle": {n: verify(extract_all(l), l) for n, l in cache.items()},
}
rows = []
for nom, ext in methodes.items():
    for typ in ("imprimee", "manuscrite", None):
        sub = labels if typ is None else labels[labels.type == typ]
        rows.append({"méthode": nom, "type": typ or "tous", **evaluate(sub, ext)})
cols = ["méthode", "type", "champs_ok_%", "champs_signales_%", "erreurs_silencieuses"]
res = pd.DataFrame(rows)[cols]
print(res.to_string(index=False))
res.to_csv("../results/fusion_comparison.csv", index=False, encoding="utf-8")