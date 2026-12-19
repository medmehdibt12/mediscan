import re
import unicodedata

import pandas as pd

R = r"C:\Users\hp\mediscan\results"
d = pd.read_csv(R + r"\ocr_lignes_detail.csv").fillna("")
m = pd.read_csv(r"C:\Users\hp\mediscan\data\dataset_v2\manifest.csv").fillna("")[["id", "split", "source"]]
d = d.merge(m, on=["id", "split"], how="left")


def n(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


d["exact_norm"] = [n(a) == n(b) for a, b in zip(d["ref"], d["lu"])]
d = d[d.nom_ok.astype(str) != ""]
d["nom_ok"] = d["nom_ok"].astype(str) == "True"
print(d.groupby(["moteur", "split", "source"])[["nom_ok", "exact_norm"]].mean().mul(100).round(1))