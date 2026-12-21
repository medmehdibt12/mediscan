"""Lexique de noms de médicaments construit UNIQUEMENT à partir de données réelles du dépôt :
catalogue MediScan (marques, DCI), table DCI français/anglais, répertoire ANMPS Tunisie (marques, DCI)."""
import csv
import re
import unicodedata

import pandas as pd

from . import ROOT


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+ ]", " ", s)).strip()


def _base_dci(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)", " ", s)).strip()


def build() -> list[dict]:
    """Une entrée par surface : {surface, key, kind (brand|substance), origin}. `key` = identité canonique."""
    out, seen = [], set()

    def add(surface, key, kind, origin):
        s = re.sub(r"\s+", " ", str(surface)).strip()
        f = fold(s)
        if len(f) < 4 or (f, key) in seen:
            return
        seen.add((f, key))
        out.append({"surface": s, "norm": f, "key": key, "kind": kind, "origin": origin})

    cat = pd.read_csv(ROOT / "data" / "drugs" / "drugs_v1.csv", dtype=str).fillna("")
    for r in cat.itertuples():
        brand = re.sub(r"\s*\d.*$", "", r.brand_name).strip()
        add(brand, "brand:" + fold(brand), "brand", "catalogue")
        add(r.dci, "dci:" + fold(r.dci), "substance", "catalogue")
    for r in pd.read_csv(ROOT / "data" / "interactions" / "dci_map.csv", dtype=str).fillna("").itertuples():
        add(r.dci_en, "dci:" + fold(r.dci), "substance", "alias_en")
    tn = pd.read_csv(ROOT / "data" / "tunisia" / "anmps_generiques_2024.csv", dtype=str).fillna("")
    for b in sorted(set(tn.brand)):
        b = re.sub(r"\s*\d.*$", "", b).strip(" .,-")
        if b:
            add(b, "brand:" + fold(b), "brand", "anmps")
    for d in sorted(set(tn.dci)):
        base = _base_dci(d.split("+")[0]) if "+" not in d else d
        if len(d) < 60 and "," not in d:
            add(base, "dci:" + fold(base), "substance", "anmps")
    return out
