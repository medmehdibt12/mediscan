import argparse
import io
import json
import random
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DRUGS = ROOT / "data" / "drugs" / "drugs_v1.csv"
EXTRA = ROOT / "data" / "drugs" / "drugs_extra.csv"
OUT = ROOT / "data" / "dataset_v2"
FONT_DIR = Path("C:/Windows/Fonts")

TYPED = ["arial.ttf", "times.ttf", "calibri.ttf", "cour.ttf", "verdana.ttf",
         "tahoma.ttf", "georgia.ttf", "trebuc.ttf", "consola.ttf", "segoeui.ttf"]
HAND = ["Inkfree.ttf", "segoepr.ttf", "segoesc.ttf", "LHANDW.TTF", "BRADHITC.TTF", "comic.ttf"]

HAND_RATIO = 0.35
DISTRACTOR_RATIO = 0.20
TRAIN_TEMPLATES = [0, 1, 2, 3, 6]
HELD_TEMPLATES = [4, 5]          # modèles de phrase réservés aux tests
N_HELD_DRUGS = 10                # médicaments réservés à test_unseen
N_HELD_EXTRA = 80                # noms supplémentaires réservés à test_unseen
MIX_EXTRA = 0.5  

rng = random.Random(7)
NPRNG = np.random.default_rng(7)


# ---------- Vocabulaire ----------
def brand_key(name):
    toks = []
    for t in name.split():
        if t[0].isdigit():
            break
        toks.append(t)
    return " ".join(toks) if toks else name


def unit(form):
    f = str(form).lower()
    if "gélule" in f or "gelule" in f:
        return "gélule", "gélules", "gél."
    if "comprim" in f:
        return "comprimé", "comprimés", "cp"
    if "sachet" in f:
        return "sachet", "sachets", "sach."
    if "aérosol" in f:
        return "bouffée", "bouffées", "bouff."
    return "unité", "unités", "u"


def make_dose(form):
    q = rng.choice([1, 1, 1, 2, 2, 3])
    s, p, short = unit(form)
    canon = f"{q} {s if q == 1 else p}"
    surface = rng.choice([canon, canon, f"{q} {short}"])
    return surface, canon


FREQS = [
    ("1 fois/jour", ["1 fois/jour", "1 fois par jour", "1x/jour", "x1/j", "1/j"]),
    ("2 fois/jour", ["2 fois/jour", "2 fois par jour", "2x/jour", "x2/j", "2/j"]),
    ("3 fois/jour", ["3 fois/jour", "3 fois par jour", "3x/j", "x3/j", "3/j",
                     "matin, midi et soir", "matin midi soir"]),
    ("matin et soir", ["matin et soir", "matin & soir", "le matin et le soir", "matin/soir"]),
    ("le matin", ["le matin", "matin", "au réveil"]),
    ("le soir", ["le soir", "soir", "au coucher"]),
]


def make_freq():
    canon, surfaces = rng.choice(FREQS)
    return rng.choice(surfaces), canon


def make_duree():
    kind = rng.choice(["jours", "jours", "jours", "semaines", "mois"])
    if kind == "jours":
        n = rng.randint(1, 45)
        return rng.choice([f"{n} jours", f"{n} jours", f"{n} j", f"{n}j", f"{n} jrs"]), f"{n} jours"
    if kind == "semaines":
        n = rng.randint(1, 12)
        return rng.choice([f"{n} semaines", f"{n} sem."]), f"{n} semaines"
    n = rng.randint(1, 12)
    return f"{n} mois", f"{n} mois"


def name_variant(name):
    r = rng.random()
    if r < 0.45:
        return name
    if r < 0.60:
        return name.upper()
    if r < 0.80:
        return re.sub(r"(\d)(mg|g|µg)\b", r"\1 \2", name)
    return brand_key(name)


DISTRACTORS = [
    "Rp/", "Docteur Trabelsi, médecin généraliste", "Date : 12/03/2026", "Le 04/11/2026",
    "Patient : Ali Ben Ahmed, 45 ans", "Madame Karray Salma, 59 ans, 64 kg", "NR", "AR 3 fois",
    "Bon rétablissement", "Ordonnance valable 3 mois", "Cabinet médical, Tunis", "Dr Mejri Haddad",
]

EXTRAS = ["dans un verre d'eau", "avant les repas", "après les repas", "au coucher", "à jeun",
          "en cas de douleur", "pendant les repas", "à avaler sans croquer"]
CITIES = ["Tunis", "Sfax", "Sousse", "Lyon", "Paris", "Bizerte", "Nabeul", "Monastir", "Gabès", "Ariana", "Kairouan"]
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
SURNAMES = ["Ben Ali", "Trabelsi", "Karray", "Haddad", "Mejri", "Bouzid", "Gharbi", "Dupont", "Martin", "Mansouri"]
FIRSTNAMES = ["Salma", "Ali", "Rania", "Mohamed", "Sarra", "Karim", "Nour", "Youssef", "Amel", "Marie"]


def free_text():
    r = rng.random()
    if r < 0.30:
        return f"{rng.choice(CITIES)}, le {rng.randint(1, 28)} {rng.choice(MONTHS)} {rng.randint(2018, 2026)}"
    if r < 0.55:
        return f"{rng.choice(FIRSTNAMES)} {rng.choice(SURNAMES)}, {rng.randint(3, 95)} ans, {rng.randint(8, 120)} kg"
    if r < 0.75:
        spec = rng.choice(["médecin généraliste", "pédiatre", "cardiologue", "médecin de famille"])
        return f"Dr {rng.choice(FIRSTNAMES)} {rng.choice(SURNAMES)}, {spec}"
    return rng.choice(DISTRACTORS)

# ---------- Modèles de phrase (étiquettes BIO) ----------
def ent(label, text, suffix=""):
    toks = text.split()
    out = []
    for i, t in enumerate(toks):
        if i == len(toks) - 1:
            t += suffix
        out.append((t, ("B-" if i == 0 else "I-") + label))
    return out


def o(text):
    return [(t, "O") for t in text.split()]


def t0(f): return ent("DRUG", f["drug"]) + o(":") + ent("DOSE", f["dose"], ",") + ent("FREQ", f["freq"], ",") + ent("DUREE", f["dur"])
def t1(f): return o("-") + ent("DRUG", f["drug"]) + ent("DOSE", f["dose"]) + ent("FREQ", f["freq"]) + o("pendant") + ent("DUREE", f["dur"])
def t2(f): return ent("DRUG", f["drug"]) + ent("DOSE", f["dose"]) + ent("FREQ", f["freq"]) + o("QSP") + ent("DUREE", f["dur"])
def t3(f): return ent("DRUG", f["drug"], ",") + ent("DOSE", f["dose"], ",") + ent("FREQ", f["freq"], ",") + o("pendant") + ent("DUREE", f["dur"])
def t4(f): return o(f"{rng.randint(1, 4)}.") + ent("DRUG", f["drug"]) + o("-") + ent("DOSE", f["dose"]) + ent("FREQ", f["freq"]) + ent("DUREE", f["dur"])
def t5(f): return ent("DRUG", f["drug"]) + o(": prendre") + ent("DOSE", f["dose"]) + ent("FREQ", f["freq"]) + o("pendant") + ent("DUREE", f["dur"])
def t6(f): return ent("DOSE", f["dose"]) + o("de") + ent("DRUG", f["drug"]) + ent("FREQ", f["freq"]) + o("pendant") + ent("DUREE", f["dur"])


TEMPLATES = {0: t0, 1: t1, 2: t2, 3: t3, 4: t4, 5: t5, 6: t6}


def make_record(drug_row, template_id):
    dose_s, dose_c = make_dose(drug_row["form"])
    freq_s, freq_c = make_freq()
    dur_s, dur_c = make_duree()
    surf = {"drug": name_variant(drug_row["brand_name"]), "dose": dose_s, "freq": freq_s, "dur": dur_s}
    pairs = TEMPLATES[template_id](surf)
    if rng.random() < 0.35:
        pairs = pairs + o(rng.choice(EXTRAS))
        
    return {
        "tokens": [p[0] for p in pairs], "labels": [p[1] for p in pairs],
        "drug": drug_row["brand_name"], "dose": dose_c, "frequence": freq_c, "duree": dur_c,
    }


def pick(pool):
    """pool = (médicaments de drugs_v1, noms supplémentaires). Moitié-moitié, pour ne pas noyer les noms français."""
    a, b = pool
    if b and rng.random() < MIX_EXTRA:
        return rng.choice(b)
    return rng.choice(a)

# ---------- Rendu de l'image ----------
def render(text, font_path, hand):
    size = rng.randint(28, 46)
    font = ImageFont.truetype(str(font_path), size)
    pad_x, pad_y = rng.randint(14, 40), rng.randint(10, 20)
    base = rng.randint(225, 255)
    bg = (base, base - rng.randint(0, 6), base - rng.randint(0, 12))
    ink = rng.choice([(15, 15, 15), (30, 30, 30), (20, 30, 110), (40, 40, 60)])

    if hand:
        chars = list(text)
        advances = [font.getlength(c) + rng.uniform(-1.2, 1.8) for c in chars]
        width = int(sum(advances)) + 2 * pad_x
    else:
        width = int(font.getlength(text)) + 2 * pad_x
    height = int(size * 1.5) + 2 * pad_y

    img = Image.new("RGB", (max(width, 60), height), bg)
    d = ImageDraw.Draw(img)
    if hand:
        x = pad_x
        for c, adv in zip(chars, advances):
            d.text((x, pad_y + rng.uniform(-2.5, 2.5)), c, font=font, fill=ink)
            x += adv
    else:
        d.text((pad_x, pad_y), text, font=font, fill=ink)

    if rng.random() < 0.15:  # trait de tableau ou de soulignement
        y = height - rng.randint(3, 8)
        d.line([(0, y), (img.width, y)], fill=(150, 150, 150), width=1)
    return degrade(img)


def degrade(img):
    fill = img.getpixel((0, 0))
    img = img.rotate(rng.uniform(-2.5, 2.5), expand=True, fillcolor=fill, resample=Image.BICUBIC)
    if rng.random() < 0.5:
        sh = rng.uniform(-0.06, 0.06)
        img = img.transform(img.size, Image.AFFINE, (1, sh, 0, 0, 1, 0), resample=Image.BICUBIC, fillcolor=fill)
    if rng.random() < 0.3:  # basse résolution
        w, h = img.size
        s = rng.uniform(0.45, 0.8)
        img = img.resize((max(int(w * s), 20), max(int(h * s), 10)), Image.BILINEAR).resize((w, h), Image.BILINEAR)
    if rng.random() < 0.7:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 1.3)))
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.75, 1.1))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.7, 1.15))

    arr = np.array(img).astype(np.float32)
    if rng.random() < 0.3:  # ombre
        grad = np.linspace(rng.uniform(0.75, 1.0), rng.uniform(0.85, 1.0), arr.shape[1])[None, :, None]
        arr = arr * grad
    arr += NPRNG.normal(0, rng.uniform(1, 9), arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    if rng.random() < 0.7:  # compression JPEG
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=rng.randint(35, 92))
        buf.seek(0)
        img = Image.open(buf).convert("RGB")
    return img


# ---------- Polices et découpes ----------
def available(names):
    return [FONT_DIR / n for n in names if (FONT_DIR / n).exists()]


def split_fonts(paths):
    paths = list(paths)
    rng.shuffle(paths)
    if len(paths) >= 4:
        return {"train": paths[:-2], "val": [paths[-2]], "test": [paths[-1]]}, False
    return {"train": paths, "val": paths, "test": paths}, True  # peu de polices : chevauchement


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-train", type=int, default=6000)
    ap.add_argument("--n-val", type=int, default=800)
    ap.add_argument("--n-test", type=int, default=800)
    ap.add_argument("--n-unseen", type=int, default=400)
    args = ap.parse_args()

    drugs = pd.read_csv(DRUGS, encoding="utf-8").to_dict("records")
    extra = pd.read_csv(EXTRA, encoding="utf-8").to_dict("records") if EXTRA.exists() else []
    if len(drugs) < N_HELD_DRUGS + 10:
        raise SystemExit("Pas assez de médicaments dans drugs_v1.csv")
    v1_names = {d["brand_name"] for d in drugs}
    rng.shuffle(drugs)
    rng.shuffle(extra)
    held_v1, seen_v1 = drugs[:N_HELD_DRUGS], drugs[N_HELD_DRUGS:]
    held_x, seen_x = extra[:N_HELD_EXTRA], extra[N_HELD_EXTRA:]
    held_drugs = held_v1 + held_x
    print("Médicaments : entraînement", len(seen_v1), "+", len(seen_x),
          "| réservés au test", len(held_v1), "+", len(held_x))

    typed, hand = available(TYPED), available(HAND)
    if not typed:
        raise SystemExit("Aucune police trouvée dans C:/Windows/Fonts")
    fonts = {"imprimee": split_fonts(typed)}
    fonts["manuscrite"] = split_fonts(hand) if hand else None
    print("Polices tapées      :", len(typed), "| chevauchement :", fonts["imprimee"][1])
    print("Polices manuscrites :", len(hand), "| chevauchement :", fonts["manuscrite"][1] if hand else "n/a")

    plan = [
        ("train", args.n_train, "train", (seen_v1, seen_x), TRAIN_TEMPLATES),
        ("val", args.n_val, "val", (seen_v1, seen_x), TRAIN_TEMPLATES),
        ("test", args.n_test, "test", (seen_v1, seen_x), HELD_TEMPLATES),
        ("test_unseen", args.n_unseen, "test", (held_v1, held_x), HELD_TEMPLATES),
    ]

    manifest, ner = [], []
    for split, n, font_key, pool, tpls in plan:
        (OUT / "lines" / split).mkdir(parents=True, exist_ok=True)
        for i in range(n):
            style = "manuscrite" if (hand and rng.random() < HAND_RATIO) else "imprimee"
            font_path = rng.choice(fonts[style][0][font_key])
            rid = f"{split}_{i:05d}"
            distractor = rng.random() < DISTRACTOR_RATIO
            if distractor:
                text = rng.choice(DISTRACTORS)
                rec = {"tokens": text.split(), "labels": ["O"] * len(text.split()),
                       "drug": "", "dose": "", "frequence": "", "duree": ""}
                tpl = -1
            else:
                tpl = rng.choice(tpls)
                rec = make_record(pick(pool), tpl)
                text = " ".join(rec["tokens"])
            img = render(text, font_path, style == "manuscrite")
            rel = f"lines/{split}/{rid}.png"
            img.save(OUT / rel)
            manifest.append({
                "id": rid, "split": split, "image": rel, "text": text, "drug": rec["drug"],
                "dose": rec["dose"], "frequence": rec["frequence"], "duree": rec["duree"],
                "style": style, "font": font_path.name, "template": tpl, "distractor": distractor,"source": "" if distractor else ("v1" if rec["drug"] in v1_names else "extra"),
            })
            ner.append({"id": rid, "split": split, "tokens": rec["tokens"], "labels": rec["labels"]})
        print(f"{split:12} : {n} lignes générées")

    df = pd.DataFrame(manifest)
    df.to_csv(OUT / "manifest.csv", index=False, encoding="utf-8")
    with open(OUT / "ner.jsonl", "w", encoding="utf-8") as f:
        for r in ner:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    write_card(df, held_drugs, fonts)
    print("\nTerminé :", OUT)


def write_card(df, held_drugs, fonts):
    def counts(col):
        return "\n".join(f"- {k} : {v}" for k, v in Counter(df[col]).most_common())

    per_split = df.groupby("split").size().to_dict()
    lines = [
        "# Fiche de données : MediScan dataset v2",
        "",
        "Lignes d'ordonnances synthétiques (image + texte exact + étiquettes BIO), générées par `app/make_dataset_v2.py`.",
        "",
        "## Taille",
        "\n".join(f"- {k} : {v} lignes" for k, v in per_split.items()),
        "",
        "## Règles de découpe (anti-fuite)",
        "- `train` : polices et modèles de phrase d'entraînement, médicaments connus.",
        "- `val` : une police absente de `train`.",
        "- `test` : police absente de `train` et `val`, modèles de phrase jamais vus.",
        f"- `test_unseen` : comme `test`, avec {len(held_drugs)} médicaments jamais vus à l'entraînement : "
        + ", ".join(d["brand_name"] for d in held_drugs) + ".",
        "",
        "## Répartition par style",
        counts("style"),
        "",
        "## Polices utilisées",
        counts("font"),
        "",
        "## Limites",
        "- Les polices « manuscrites » imitent l'écriture mais ne remplacent pas de vraies écritures de médecins.",
        "- Vocabulaire limité aux médicaments de `drugs_v1.csv`.",
        "- Les dégradations (flou, bruit, JPEG, ombre, rotation) sont simulées.",
        "- Toute conclusion doit être confirmée sur des images réelles (photos d'ordonnances imprimées, images publiques).",
        "",
        "## Licence et données personnelles",
        "- Aucune donnée personnelle réelle : les noms de patients et de médecins sont fictifs.",
    ]
    (OUT / "DATASET_CARD.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()