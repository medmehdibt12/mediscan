import re
import unicodedata

import pandas as pd

d = pd.read_csv(r"C:\Users\hp\mediscan\results\ocr_lignes_detail.csv").fillna("")


def n(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


d["exact_norm"] = [n(a) == n(b) for a, b in zip(d["ref"], d["lu"])]
print(d.groupby(["moteur", "split"])["exact_norm"].mean().mul(100).round(1))