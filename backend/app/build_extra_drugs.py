"""Crée data/drugs/drugs_extra.csv : noms supplémentaires (DDInter) pour l'entraînement de l'OCR uniquement."""
import random
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
N_MAX = 600
rng = random.Random(7)

names = set()
for f in (ROOT / "data" / "interactions" / "ddinter").glob("ddinter_downloads_code_*.csv"):
    d = pd.read_csv(f, encoding="utf-8")
    names.update(d["Drug_A"].dropna().astype(str))
    names.update(d["Drug_B"].dropna().astype(str))

v1 = pd.read_csv(ROOT / "data" / "drugs" / "drugs_v1.csv", encoding="utf-8")
cmap = pd.read_csv(ROOT / "data" / "interactions" / "dci_map.csv", encoding="utf-8")
known = ({x.lower() for x in cmap["dci_en"].dropna()}
         | {x.lower() for x in v1["dci"].dropna()}
         | {x.split()[0].lower() for x in v1["brand_name"]})

ok = sorted(n.strip() for n in names
            if re.fullmatch(r"[A-Za-z][A-Za-z\- ]{3,24}", n.strip()) and n.strip().lower() not in known)
rng.shuffle(ok)
ok = ok[:N_MAX]

FORMS = ["comprimé", "gélule", "sachet"]
STRENGTHS = [5, 10, 20, 25, 40, 50, 100, 200, 250, 500, 1000]
rows = []
for n in ok:
    mg = rng.choice(STRENGTHS)
    rows.append({"brand_name": f"{n} {mg}mg", "dci": n.lower(), "strength": f"{mg} mg",
                 "form": rng.choice(FORMS), "therapeutic_class": "", "max_daily_mg": ""})

out = ROOT / "data" / "drugs" / "drugs_extra.csv"
pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8")
print(len(names), "noms DDInter ->", len(rows), "retenus :", out)
print(*[r["brand_name"] for r in rows[:10]], sep="\n")