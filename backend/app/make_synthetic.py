from pathlib import Path
import random

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DRUGS = ROOT / "data" / "drugs" / "drugs_v1.csv"
INTER = ROOT / "data" / "interactions" / "interactions_v1.csv"
OUT_IMG = ROOT / "data" / "images" / "prescriptions" / "synthetic"
OUT_CSV = ROOT / "data" / "prescriptions" / "labels_synth.csv"

FONT_DIR = Path("C:/Windows/Fonts")
TYPED_FONTS = ["arial.ttf", "times.ttf", "calibri.ttf", "cour.ttf"]
HAND_FONTS = ["Inkfree.ttf", "segoesc.ttf", "BRADHITC.TTF", "LHANDW.TTF"]

N_TYPED = 28
N_HAND = 12
SEED = 42

W, H = 1000, 1300
FREQUENCES = ["1 fois/jour", "2 fois/jour", "3 fois/jour", "matin et soir", "le matin", "le soir"]
DUREES = ["3 jours", "5 jours", "7 jours", "10 jours", "14 jours", "1 mois"]
MEDECINS = ["Ben Salah", "Trabelsi", "Gharbi", "Mejri", "Jlassi", "Haddad"]
PATIENTS = ["Ali Ben Ahmed", "Salma Karray", "Youssef Dridi", "Ines Mansouri", "Omar Chaabane", "Rania Bouzid"]

rng = random.Random(SEED)
NPRNG = np.random.default_rng(SEED)


def available_fonts(names):
    return [FONT_DIR / n for n in names if (FONT_DIR / n).exists()]


def unit_for(form):
    f = str(form).lower()
    if "gélule" in f or "gelule" in f:
        return "gélule"
    if "comprim" in f:
        return "comprimé"
    if "sachet" in f:
        return "sachet"
    if "sirop" in f or "suspension" in f:
        return "cuillère à café"
    return "unité"


def fit_font(path, text, max_width, start=36):
    size = start
    font = ImageFont.truetype(str(path), size)
    while font.getlength(text) > max_width and size > 14:
        size -= 2
        font = ImageFont.truetype(str(path), size)
    return font


def pick_meds(drugs, pairs):
    n = rng.choice([1, 2, 2, 3, 3, 4])
    rows = drugs.sample(n=n, random_state=rng.randint(0, 10**6)).to_dict("records")

    # 30 % : on force un couple d'interactions majeures
    if pairs and rng.random() < 0.3:
        a, b = rng.choice(pairs)
        for dci in (a, b):
            cand = drugs[drugs.dci == dci]
            if not cand.empty:
                rows.append(cand.sample(n=1, random_state=rng.randint(0, 10**6)).iloc[0].to_dict())

    # 10 % : on ajoute un doublon (même DCI, autre nom commercial)
    if rng.random() < 0.1:
        base = rng.choice(rows)
        cand = drugs[(drugs.dci == base["dci"]) & (drugs.brand_name != base["brand_name"])]
        if not cand.empty:
            rows.append(cand.sample(n=1, random_state=rng.randint(0, 10**6)).iloc[0].to_dict())

    seen, out = set(), []
    for r in rows:
        if r["brand_name"] not in seen:
            seen.add(r["brand_name"])
            out.append(r)
    return out[:5]


def make_lines(meds):
    lines = []
    for m in meds:
        qte = rng.choice([1, 1, 1, 2])
        unit = unit_for(m["form"])
        dose = f"{qte} {unit}" if qte == 1 else f"{qte} {unit}s"
        freq = rng.choice(FREQUENCES)
        duree = rng.choice(DUREES)
        text = f"{m['brand_name']} : {dose}, {freq}, {duree}"
        lines.append((m["brand_name"], dose, freq, duree, text))
    return lines


def degrade(img):
    img = img.rotate(rng.uniform(-3, 3), expand=True, fillcolor=(235, 235, 235))
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0, 1.2)))
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.8, 1.1))
    arr = np.array(img).astype(np.int16)
    arr += NPRNG.normal(0, rng.uniform(2, 10), arr.shape).astype(np.int16)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def draw_prescription(lines, font_path, handwritten):
    img = Image.new("RGB", (W, H), (250, 250, 250))
    d = ImageDraw.Draw(img)
    color = (25, 25, 90) if handwritten else (20, 20, 20)

    head = ImageFont.truetype(str(font_path), 34)
    d.text((60, 50), f"Dr {rng.choice(MEDECINS)}", font=head, fill=color)
    d.text((60, 100), f"Date : {rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/2026", font=head, fill=color)
    d.text((60, 170), f"Patient : {rng.choice(PATIENTS)}, {rng.randint(8, 85)} ans", font=head, fill=color)
    d.text((60, 260), "Rp/", font=head, fill=color)

    y = 340
    for _, _, _, _, text in lines:
        font = fit_font(font_path, "- " + text, W - 120)
        d.text((80, y), "- " + text, font=font, fill=color)
        y += rng.randint(95, 130)

    return degrade(img)


def main():
    drugs = pd.read_csv(DRUGS, encoding="utf-8")
    inter = pd.read_csv(INTER, encoding="utf-8")
    pairs = list(inter[inter.severity == "majeure"][["dci_a", "dci_b"]].itertuples(index=False, name=None))

    typed = available_fonts(TYPED_FONTS)
    hand = available_fonts(HAND_FONTS)
    print("Polices tapées trouvées      :", [p.name for p in typed])
    print("Polices manuscrites trouvées :", [p.name for p in hand])
    if not typed:
        raise SystemExit("Aucune police trouvée dans C:/Windows/Fonts")
    if not hand:
        print("Aucune police manuscrite : toutes les images seront tapées.")

    OUT_IMG.mkdir(parents=True, exist_ok=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)

    plan = [False] * N_TYPED + ([True] * N_HAND if hand else [False] * N_HAND)
    rng.shuffle(plan)

    rows = []
    for i, is_hand in enumerate(plan, start=1):
        name = f"synth_{i:03d}.png"
        meds = pick_meds(drugs, pairs)
        lines = make_lines(meds)
        font_path = rng.choice(hand if is_hand else typed)
        img = draw_prescription(lines, font_path, is_hand)
        img.save(OUT_IMG / name)
        for brand, dose, freq, duree, text in lines:
            rows.append({
                "image": name,
                "type": "manuscrite" if is_hand else "imprimee",
                "medicament": brand,
                "dose": dose,
                "frequence": freq,
                "duree": duree,
                "ligne": text,
            })

    pd.DataFrame(rows).to_csv(OUT_CSV, index=False, encoding="utf-8")
    print(f"\nImages créées : {len(plan)} dans {OUT_IMG}")
    print(f"Lignes de médicaments : {len(rows)} dans {OUT_CSV}")


if __name__ == "__main__":
    main()