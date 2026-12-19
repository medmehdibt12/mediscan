"""Compare des moteurs OCR sur les lignes de dataset_v2 : CER, lignes exactes, nom retrouvé, courbe couverture/erreur."""
import argparse
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

ROOT = Path(__file__).resolve().parents[2]
DEV = "cuda" if torch.cuda.is_available() else "cpu"


def norm(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


def brand_key(name):
    toks = []
    for t in str(name).split():
        if t[0].isdigit():
            break
        toks.append(t)
    return " ".join(toks) if toks else str(name)


def load_trocr(path):
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel
    proc = TrOCRProcessor.from_pretrained(path)
    model = VisionEncoderDecoderModel.from_pretrained(path).to(DEV).eval()

    def run(img):
        pv = proc(img, return_tensors="pt").pixel_values.to(DEV)
        with torch.no_grad():
            out = model.generate(pv, max_length=64, output_scores=True, return_dict_in_generate=True)
        text = proc.batch_decode(out.sequences, skip_special_tokens=True)[0]
        sc = model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)[0]
        p = torch.exp(sc)
        return text, float(p.min()), float(p.mean())

    return run


def load_easy():
    import easyocr
    reader = easyocr.Reader(["fr"], gpu=torch.cuda.is_available())

    def run(img):
        res = reader.readtext(np.array(img), detail=1, paragraph=False)
        res.sort(key=lambda r: r[0][0][0])
        text = " ".join(r[1] for r in res)
        confs = [r[2] for r in res] or [0.0]
        return text, float(min(confs)), float(np.mean(confs))

    return run


def make_engine(spec):
    if spec == "easyocr":
        return load_easy()
    if spec.startswith("trocr:"):
        return load_trocr(spec.split(":", 1)[1])
    raise SystemExit(f"Moteur inconnu : {spec} (utilise easyocr ou trocr:<dossier ou id HuggingFace>)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "dataset_v2"))
    ap.add_argument("--engines", nargs="+", required=True,
                    help="ex. easyocr trocr:models/trocr_mediscan trocr:microsoft/trocr-small-printed")
    ap.add_argument("--names", nargs="+", help="noms affichés (même ordre que --engines)")
    ap.add_argument("--splits", nargs="+", default=["test", "test_unseen"])
    ap.add_argument("--limit", type=int, default=300, help="lignes par split")
    ap.add_argument("--out", default=str(ROOT / "results"))
    args = ap.parse_args()

    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    man = pd.read_csv(data / "manifest.csv", encoding="utf-8").fillna("")
    man = man[man.split.isin(args.splits)]
    man = man.groupby("split", group_keys=False).head(args.limit)
    names = args.names or args.engines

    rows = []
    for spec, label in zip(args.engines, names):
        print(f"\n=== Moteur : {label} ===")
        run = make_engine(spec)
        for i, r in enumerate(man.itertuples(), 1):
            img = Image.open(data / r.image).convert("RGB")
            text, pmin, pmean = run(img)
            ref = r.text
            dist = Levenshtein.distance(ref, text)
            name_ok = None
            if r.drug:
                key = norm(brand_key(r.drug))
                name_ok = len(key) >= 4 and fuzz.partial_ratio(key, norm(text)) >= 90
            rows.append({
                "moteur": label, "split": r.split, "style": r.style, "id": r.id,
                "ref": ref, "lu": text, "cer": dist / max(len(ref), 1),
                "exact": text == ref, "nom_ok": name_ok, "p_min": pmin, "p_moy": pmean,
            })
            if i % 100 == 0:
                print(f"  {i}/{len(man)}")

    d = pd.DataFrame(rows)
    d.to_csv(out / "ocr_lignes_detail.csv", index=False, encoding="utf-8")

    def agg(g):
        named = g[g.nom_ok.notna()]
        return pd.Series({
            "lignes": len(g),
            "cer_moyen": round(g.cer.mean(), 4),
            "lignes_exactes_%": round(100 * g.exact.mean(), 1),
            "nom_retrouve_%": round(100 * named.nom_ok.astype(float).mean(), 1) if len(named) else np.nan,
        })

    summary = d.groupby(["moteur", "split", "style"]).apply(agg).reset_index()
    total = d.groupby(["moteur", "split"]).apply(agg).reset_index().assign(style="tous")
    summary = pd.concat([summary, total]).sort_values(["split", "style", "moteur"])
    summary.to_csv(out / "ocr_lignes_resume.csv", index=False, encoding="utf-8")
    print("\n=== RÉSUMÉ ===")
    print(summary.to_string(index=False))

    # Courbe couverture / erreur : on n'accepte que les lignes dont la plus petite probabilité >= seuil
    curve = []
    for (eng, split), g in d.groupby(["moteur", "split"]):
        for t in np.arange(0.0, 1.0, 0.05):
            kept = g[g.p_min >= t]
            curve.append({
                "moteur": eng, "split": split, "seuil": round(float(t), 2),
                "couverture_%": round(100 * len(kept) / len(g), 1),
                "lignes_fausses_parmi_acceptees_%": round(100 * (1 - kept.exact.mean()), 1) if len(kept) else np.nan,
            })
    pd.DataFrame(curve).to_csv(out / "ocr_courbe_couverture.csv", index=False, encoding="utf-8")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        cv = pd.DataFrame(curve)
        for split, g in cv.groupby("split"):
            plt.figure(figsize=(6, 4))
            for eng, h in g.groupby("moteur"):
                plt.plot(h["couverture_%"], h["lignes_fausses_parmi_acceptees_%"], marker="o", label=eng)
            plt.xlabel("Lignes acceptées automatiquement (%)")
            plt.ylabel("Lignes fausses parmi les acceptées (%)")
            plt.title(f"Couverture et erreur : {split}")
            plt.legend()
            plt.grid(alpha=0.3)
            plt.tight_layout()
            plt.savefig(out / f"courbe_{split}.png", dpi=150)
            plt.close()
    except Exception as e:
        print("Courbe non tracée :", e)
    print("\nFichiers écrits dans", out)


if __name__ == "__main__":
    main()