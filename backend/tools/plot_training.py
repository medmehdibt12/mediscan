"""Courbes d'entraînement du TrOCR à partir de `log_history.json` (écrit par `ml/trocr/train_trocr.py`).

    python -m tools.plot_training CHEMIN/log_history.json --out ../results/courbes_entrainement

Produit un PNG (perte d'entraînement, perte de validation, CER) et un résumé JSON : meilleur pas, écart
entraînement/validation (signe de surapprentissage), CER final. Sans `log_history.json`, rien à tracer : le notebook
d'origine ne l'enregistrait pas."""
import argparse
import json
from pathlib import Path


def summarize(history):
    train = [(h["step"], h["loss"]) for h in history if "loss" in h and "eval_loss" not in h]
    evals = [(h["step"], h.get("eval_loss"), h.get("eval_cer")) for h in history if "eval_loss" in h or "eval_cer" in h]
    s = {"pas_total": max((h.get("step", 0) for h in history), default=0), "points_entrainement": len(train),
         "points_validation": len(evals)}
    cers = [(st, c) for st, _, c in evals if c is not None]
    if cers:
        best = min(cers, key=lambda x: x[1])
        s.update(meilleur_pas=best[0], meilleur_cer=round(best[1], 5), cer_final=round(cers[-1][1], 5),
                 cer_plus_bas_en_fin_d_entrainement=best[0] == cers[-1][0])
    if train and evals and evals[-1][1] is not None:
        tl, vl = train[-1][1], evals[-1][1]
        s.update(perte_entrainement_finale=round(tl, 5), perte_validation_finale=round(vl, 5),
                 ecart_validation_moins_entrainement=round(vl - tl, 5))
    return s


def plot(history, out_png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    train = [(h["step"], h["loss"]) for h in history if "loss" in h and "eval_loss" not in h]
    ev = [(h["step"], h["eval_loss"]) for h in history if "eval_loss" in h]
    cer = [(h["step"], h["eval_cer"]) for h in history if "eval_cer" in h]
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    if train:
        ax[0].plot(*zip(*train), label="perte entraînement")
    if ev:
        ax[0].plot(*zip(*ev), marker="o", label="perte validation")
    ax[0].set(xlabel="pas", ylabel="perte", title="Perte")
    ax[0].legend()
    if cer:
        ax[1].plot(*zip(*cer), marker="o", color="tab:red")
    ax[1].set(xlabel="pas", ylabel="CER (validation)", title="Taux d'erreur de caractères")
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_png, dpi=130)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("log_history")
    ap.add_argument("--out", default="courbes_entrainement")
    a = ap.parse_args()
    hist = json.loads(Path(a.log_history).read_text(encoding="utf-8"))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    plot(hist, str(out) + ".png")
    s = summarize(hist)
    Path(str(out) + ".json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(s, ensure_ascii=False, indent=2))
    print("Courbes :", str(out) + ".png")


if __name__ == "__main__":
    main()
