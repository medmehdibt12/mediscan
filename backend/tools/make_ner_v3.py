"""Jeu de phrases NER (texte seulement, sans images) avec 14 modèles de phrase, dont 4 réservés au test.

Pourquoi : dans le dataset v2 il n'y a que 7 modèles de phrase, et les numéros de liste (« 3. ») et « : prendre » n'existent
que dans les 2 modèles réservés au test. Un NER réentraîné sur `train` les étiquette n'importe comment (mesuré le 22/12/2026,
F1 DOSE 0,785). Ici chaque élément (numérotation, « prendre », tiret, « de », « QSP »…) apparaît dans l'entraînement sous
plusieurs formes ; les modèles de test sont de NOUVELLES COMBINAISONS de ces éléments. On mesure donc la généralisation
compositionnelle, sans jamais montrer au modèle un mot inconnu étiqueté arbitrairement.

    python -m tools.make_ner_v3 --out ../data/ner_v3 --seed 7

Sortie : `ner_v3.jsonl` (id, split, tokens, labels BIO, template) et un rapport de couverture. Limites : phrases synthétiques
(vocabulaire de `drugs_v1.csv` + lexique OCR), un seul médicament par ligne, dosages du lexique tirés au hasard
(inoffensif ici : le NER n'apprend que la structure, pas la validité médicale). Ne remplace pas des ordonnances réelles."""
import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import make_dataset_v2 as M  # noqa: E402  (vocabulaire : doses, fréquences, durées, distracteurs)

ROOT = Path(__file__).resolve().parents[2]
LEXIQUE = ROOT / "data" / "lexique" / "ocr_v2.csv"
ent, o = M.ent, M.o

NUMS = ("{n}.", "{n})", "{n}-")


def num(rng):
    return rng.choice(NUMS).format(n=rng.randint(1, 6))


# Chaque modèle : f(s, rng) -> [(mot, étiquette)], s = {drug, dose, freq, dur}
def a0(s, r): return ent("DRUG", s["drug"]) + o(":") + ent("DOSE", s["dose"], ",") + ent("FREQ", s["freq"], ",") + ent("DUREE", s["dur"])
def a1(s, r): return o("-") + ent("DRUG", s["drug"]) + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])
def a2(s, r): return ent("DRUG", s["drug"]) + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("QSP") + ent("DUREE", s["dur"])
def a3(s, r): return ent("DRUG", s["drug"], ",") + ent("DOSE", s["dose"], ",") + ent("FREQ", s["freq"], ",") + o("pendant") + ent("DUREE", s["dur"])
def a4(s, r): return ent("DOSE", s["dose"]) + o("de") + ent("DRUG", s["drug"]) + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])
def a5(s, r): return o(num(r)) + ent("DRUG", s["drug"]) + o(":") + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])
def a6(s, r): return o("Prendre") + ent("DOSE", s["dose"]) + o("de") + ent("DRUG", s["drug"]) + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])
def a7(s, r): return o("•") + ent("DRUG", s["drug"]) + o("-") + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("durant") + ent("DUREE", s["dur"])
def a8(s, r): return o(num(r)) + ent("DRUG", s["drug"]) + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("QSP") + ent("DUREE", s["dur"])
def a9(s, r): return o("Traitement :") + ent("DRUG", s["drug"]) + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + ent("DUREE", s["dur"])
def a10(s, r): return ent("DRUG", s["drug"]) + o("; prendre") + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("durant") + ent("DUREE", s["dur"])
def a11(s, r): return ent("DRUG", s["drug"]) + o("-") + ent("DOSE", s["dose"]) + o("-") + ent("FREQ", s["freq"]) + o("-") + ent("DUREE", s["dur"])
def a12(s, r): return o("Rp/") + ent("DRUG", s["drug"]) + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])
def a13(s, r): return o("Prendre") + ent("DRUG", s["drug"]) + o(":") + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + ent("DUREE", s["dur"])


# Modèles réservés au test : nouvelles combinaisons d'éléments déjà vus à l'entraînement
def h0(s, r): return o(num(r)) + ent("DRUG", s["drug"]) + o("-") + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + ent("DUREE", s["dur"])
def h1(s, r): return ent("DRUG", s["drug"]) + o(": prendre") + ent("DOSE", s["dose"]) + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])
def h2(s, r): return o(num(r)) + o("Prendre") + ent("DOSE", s["dose"]) + o("de") + ent("DRUG", s["drug"]) + ent("FREQ", s["freq"]) + o("QSP") + ent("DUREE", s["dur"])
def h3(s, r): return o("•") + ent("DRUG", s["drug"]) + ent("DOSE", s["dose"]) + o("-") + ent("FREQ", s["freq"]) + o("pendant") + ent("DUREE", s["dur"])


TRAIN = {i: f for i, f in enumerate([a0, a1, a2, a3, a4, a5, a6, a7, a8, a9, a10, a11, a12, a13])}
HELD = {100 + i: f for i, f in enumerate([h0, h1, h2, h3])}
DISTRACTOR_RATIO = 0.15
EXTRA_RATIO = 0.35
FORMS = ["comprimé", "comprimé", "gélule", "sachet"]


def load_names(rng):
    cat = pd.read_csv(M.DRUGS, encoding="utf-8")["brand_name"].tolist()
    lex = pd.read_csv(LEXIQUE, encoding="utf-8")["brand_name"].tolist() if LEXIQUE.exists() else []
    cat_forms = dict(zip(cat, pd.read_csv(M.DRUGS, encoding="utf-8")["form"].tolist()))
    rng.shuffle(cat)
    rng.shuffle(lex)
    held_c, seen_c = cat[:10], cat[10:]
    held_l, seen_l = lex[:80], lex[80:]
    return (held_c, held_l), (seen_c, seen_l), cat_forms


def pick(pool, forms, rng):
    cat, lex = pool
    if lex and rng.random() < 0.5:
        n = rng.choice(lex)
        return n, rng.choice(FORMS)
    n = rng.choice(cat)
    return n, forms.get(n, "comprimé")


def record(pool, forms, templates, rng):
    name, form = pick(pool, forms, rng)
    dose, _ = M.make_dose(form)
    freq, _ = M.make_freq()
    dur, _ = M.make_duree()
    s = {"drug": M.name_variant(name), "dose": dose, "freq": freq, "dur": dur}
    tid = rng.choice(list(templates))
    pairs = templates[tid](s, rng)
    if rng.random() < EXTRA_RATIO:
        pairs += o(rng.choice(M.EXTRAS))
    return tid, [p[0] for p in pairs], [p[1] for p in pairs]


def build(seed=7, n_train=12000, n_val=1000, n_test=1000, n_unseen=800):
    rng = random.Random(seed)
    M.rng.seed(seed)                     # les aides de make_dataset_v2 tirent dans leur propre générateur
    held, seen, forms = load_names(rng)
    plan = [("train", n_train, seen, TRAIN), ("val", n_val, seen, TRAIN),
            ("test", n_test, seen, HELD), ("test_unseen", n_unseen, held, HELD)]
    rows = []
    for split, n, pool, tpls in plan:
        for i in range(n):
            if rng.random() < DISTRACTOR_RATIO:
                text = M.free_text()
                toks = text.split()
                rows.append({"id": f"{split}_{i:05d}", "split": split, "tokens": toks, "labels": ["O"] * len(toks), "template": -1})
            else:
                tid, toks, labs = record(pool, forms, tpls, rng)
                rows.append({"id": f"{split}_{i:05d}", "split": split, "tokens": toks, "labels": labs, "template": tid})
    return rows


def coverage(rows):
    """Mots « rien » (O) des phrases d'ordonnance du test jamais vus comme « rien » à l'entraînement : doit rester à 0.
    Les lignes sans médicament (dates, âges, noms) sont exclues : leurs nombres varient à l'infini."""
    seen = {t for r in rows if r["split"] == "train" and r["template"] != -1 for t, l in zip(r["tokens"], r["labels"]) if l == "O"}
    out = {}
    for sp in ("val", "test", "test_unseen"):
        toks = [t for r in rows if r["split"] == sp and r["template"] != -1 for t, l in zip(r["tokens"], r["labels"]) if l == "O"]
        unk = [t for t in toks if t not in seen]
        out[sp] = {"mots_O": len(toks), "jamais_vus_a_l_entrainement": len(unk), "exemples": Counter(unk).most_common(5)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="../data/ner_v3")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rows = build(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "ner_v3.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    rep = {"seed": a.seed, "phrases": dict(Counter(r["split"] for r in rows)),
           "modeles_train": sorted(TRAIN), "modeles_test": sorted(HELD), "couverture_mots_O": coverage(rows)}
    (out / "rapport.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    print("Écrit :", out / "ner_v3.jsonl")


if __name__ == "__main__":
    main()
