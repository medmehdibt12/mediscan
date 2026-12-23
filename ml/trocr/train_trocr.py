"""Entraînement du TrOCR MediScan (à lancer dans Colab avec GPU). Sans option supplémentaire il reprend EXACTEMENT les
réglages du notebook « Untitled1.ipynb » (base trocr-small-handwritten, 3 époques, lot 16, lr 4e-5, fp16, meilleur modèle
selon le CER de val), avec en plus : graine fixe, tirage fixe des lignes de val (le notebook prenait les 300 premières),
journal complet (`log_history.json`), configuration utilisée (`train_config.json`) et empreintes des données.

    !pip install -q transformers jiwer accelerate
    !python train_trocr.py --data /content/dataset_v2 --out /content/trocr_mediscan --epochs 3

AFFINAGE SUR ÉCRITURE RÉELLE (phase 2) : repart d'un modèle existant, mélange lignes réelles déformées + lignes
synthétiques « de rejeu » (préparées par `python -m tools.preparer_entrainement`), et choisit le meilleur point sur les
lignes réelles de validation SANS dégrader les lignes synthétiques :

    !python train_trocr.py --data /content/melange_trocr_v1 --init /content/trocr_mediscan_20261222 \\
        --out /content/trocr_candidat --work /content/trocr_out --lr 2e-5 --epochs 5 --augment \\
        --val-splits val_reel,val_synth --eval-steps 100 --smoke      # essai rapide d'abord, puis sans --smoke

  --init         dossier du modèle de départ (sinon : modèle de base Microsoft). Jamais modifié.
  --augment      déforme légèrement les lignes dont la colonne `origin` vaut « reel » (ml/trocr/augmentation.py)
  --val-splits   un ou plusieurs jeux de validation. Avec plusieurs : le PREMIER sert à choisir le meilleur point, le
                 SECOND est une garde : un point dont le CER dépasse celui du modèle de départ de plus de --garde est écarté.
  Tous les points de contrôle sont gardés ; le meilleur est choisi d'après le journal (selection.py), rechargé, re-mesuré.
  La colonne `repeat` du manifest (si présente) répète les lignes correspondantes à chaque époque.

Statut : ce script n'a PAS été exécuté dans l'environnement de rédaction (ni torch, ni GPU). Lancez-le d'abord avec
`--smoke` (50 pas) pour vérifier qu'il tourne. `--smoke` n'a aucune valeur de mesure."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from transformers import (Seq2SeqTrainer, Seq2SeqTrainingArguments, TrOCRProcessor, VisionEncoderDecoderModel,
                          default_data_collator, set_seed)

from augmentation import augmenter
from selection import choisir_point

BASE = "microsoft/trocr-small-handwritten"
MAX_LEN = 64


def file_md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Lines(torch.utils.data.Dataset):
    def __init__(self, df, data, processor, augment=False, seed=7):
        df = df.reset_index(drop=True)
        if "repeat" in df.columns:  # lignes réelles répétées : chaque passage reçoit une déformation différente
            rep = pd.to_numeric(df["repeat"], errors="coerce").fillna(1).clip(lower=1).astype(int)
            df = df.loc[df.index.repeat(rep)].reset_index(drop=True)
        self.df, self.data, self.proc, self.tk = df, data, processor, processor.tokenizer
        self.augment, self.seed, self.acces = augment, seed, {}

    def __len__(self):
        return len(self.df)

    def __getitem__(self, i):
        r = self.df.iloc[i]
        img = Image.open(self.data / r["image"]).convert("RGB")
        if self.augment and r.get("origin", "") == "reel":
            self.acces[i] = self.acces.get(i, 0) + 1
            img = augmenter(img, np.random.default_rng([torch.initial_seed() % (2 ** 32), i, self.acces[i]]))
        pv = self.proc(img, return_tensors="pt").pixel_values[0]
        ids = self.tk(r["text"], padding="max_length", max_length=MAX_LEN, truncation=True).input_ids
        return {"pixel_values": pv, "labels": torch.tensor([t if t != self.tk.pad_token_id else -100 for t in ids])}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default="/content/dataset_v2")
    ap.add_argument("--out", default="/content/trocr_mediscan")
    ap.add_argument("--work", default="/content/trocr_out")
    ap.add_argument("--init", help="dossier du modèle de départ (défaut : modèle de base Microsoft)")
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=4e-5)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--val-lines", type=int, default=300, help="plafond de lignes par jeu de val (tirage fixe au-delà)")
    ap.add_argument("--val-splits", default="val", help="ex. val_reel,val_synth (le 1er choisit, le 2e est la garde)")
    ap.add_argument("--garde", type=float, default=0.005, help="hausse de CER tolérée sur le jeu de garde")
    ap.add_argument("--eval-steps", type=int, default=300)
    ap.add_argument("--augment", action="store_true", help="déforme les lignes réelles (origin == reel)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--smoke", action="store_true", help="essai rapide : 50 pas, 100 lignes de val")
    a = ap.parse_args()
    set_seed(a.seed)
    data, out = Path(a.data), Path(a.out)
    if (out / "model.safetensors").exists() or (out / "pytorch_model.bin").exists():
        raise SystemExit(f"{out} contient déjà un modèle : choisissez un autre --out (rien n'est écrasé).")
    out.mkdir(parents=True, exist_ok=True)

    import jiwer
    init = a.init or BASE
    try:
        processor = TrOCRProcessor.from_pretrained(init)
    except Exception:  # dossier de modèle sans fichiers de prétraitement
        processor = TrOCRProcessor.from_pretrained(BASE)
    model = VisionEncoderDecoderModel.from_pretrained(init)
    tk = processor.tokenizer
    start = getattr(model.generation_config, "decoder_start_token_id", None)
    if start is None:
        start = getattr(model.config.decoder, "decoder_start_token_id", None)
    if start is None:
        start = tk.eos_token_id
    model.config.decoder_start_token_id = model.generation_config.decoder_start_token_id = start
    model.config.pad_token_id = model.generation_config.pad_token_id = tk.pad_token_id
    model.config.eos_token_id = model.generation_config.eos_token_id = tk.eos_token_id
    model.config.vocab_size = model.config.decoder.vocab_size
    model.generation_config.max_length = MAX_LEN

    man = pd.read_csv(data / "manifest.csv").fillna("")
    train = Lines(man[man.split == "train"], data, processor, augment=a.augment, seed=a.seed)
    cap = 100 if a.smoke else a.val_lines
    noms_val = [s.strip() for s in a.val_splits.split(",") if s.strip()]
    vals = {}
    for nom in noms_val:
        df = man[man.split == nom]
        if len(df) == 0:
            raise SystemExit(f"Aucune ligne « {nom} » dans {data / 'manifest.csv'}")
        # tirage fixe (le notebook prenait les PREMIÈRES lignes) : choix du meilleur modèle reproductible
        vals[nom] = Lines(df.sample(n=min(cap, len(df)), random_state=a.seed), data, processor)

    def metrics(p):
        pad = tk.pad_token_id
        pred = processor.batch_decode(np.where(p.predictions < 0, pad, p.predictions), skip_special_tokens=True)
        ref = processor.batch_decode(np.where(p.label_ids == -100, pad, p.label_ids), skip_special_tokens=True)
        return {"cer": jiwer.cer(ref, pred)}

    multi = len(vals) > 1
    # Tous les points de contrôle sont gardés (poids seuls, ~250 Mo chacun) : le meilleur est choisi APRÈS l'entraînement
    # par `selection.choisir_point` puis rechargé avec from_pretrained (voir selection.py : load_best_model_at_end
    # recharge mal l'encodeur avec la version récente de transformers).
    args = Seq2SeqTrainingArguments(
        a.work, per_device_train_batch_size=a.batch, per_device_eval_batch_size=a.batch,
        predict_with_generate=True, generation_max_length=MAX_LEN, eval_strategy="steps",
        eval_steps=a.eval_steps if not a.smoke else 25, save_steps=a.eval_steps if not a.smoke else 25,
        logging_steps=50 if not a.smoke else 5,
        num_train_epochs=a.epochs, max_steps=50 if a.smoke else -1, learning_rate=a.lr, fp16=torch.cuda.is_available(),
        load_best_model_at_end=False, save_total_limit=None, save_only_model=True,
        remove_unused_columns=False, dataloader_num_workers=2, report_to="none", seed=a.seed)
    trainer = Seq2SeqTrainer(model=model, args=args, train_dataset=train,
                             eval_dataset=vals if multi else vals[noms_val[0]],
                             compute_metrics=metrics, data_collator=default_data_collator)

    # Mesure du modèle de DÉPART sur chaque jeu de val (référence de la garde, et recoupement avec les mesures locales).
    depart = {}
    if multi:
        for nom, ds in vals.items():
            depart[nom] = trainer.evaluate(eval_dataset=ds, metric_key_prefix=f"depart_{nom}")[f"depart_{nom}_cer"]
        print("CER du modèle de départ :", depart)

    trainer.train()

    # Meilleur point d'après le journal, rechargé proprement, puis RE-MESURÉ : le CER du modèle écrit doit reproduire
    # celui du point de contrôle, sinon le modèle écrit n'est pas celui qu'on croit.
    if multi:
        cle_p, cle_g = f"eval_{noms_val[0]}_cer", f"eval_{noms_val[1]}_cer"
        meilleur, points = choisir_point(trainer.state.log_history, cle_p, cle_g, depart[noms_val[1]], a.garde)
    else:
        meilleur, points = choisir_point(trainer.state.log_history, "eval_cer")
    ckpt = Path(a.work) / f"checkpoint-{meilleur['step']}"
    if not ckpt.exists():
        raise SystemExit(f"Point de contrôle introuvable : {ckpt}")
    print("Points évalués :", json.dumps(points, ensure_ascii=False))
    print("Point retenu   :", meilleur)
    best = VisionEncoderDecoderModel.from_pretrained(ckpt)
    best.generation_config.max_length = MAX_LEN
    best.save_pretrained(out)
    processor.save_pretrained(out)
    # eval_dataset exigé par eval_strategy="steps" (le Trainer le valide à la construction) ; evaluate() reçoit chaque jeu explicitement.
    ev = Seq2SeqTrainer(model=best, args=args, eval_dataset=vals[noms_val[0]], data_collator=default_data_collator,
                        compute_metrics=metrics)
    final = {nom: ev.evaluate(eval_dataset=ds, metric_key_prefix="final")["final_cer"] for nom, ds in vals.items()}
    print("CER du modèle retenu (rechargé) :", final)
    coherent = abs(final[noms_val[0]] - meilleur["primaire"]) < 0.005
    if not coherent:
        print("ATTENTION : le modèle rechargé ne reproduit pas la mesure du point de contrôle",
              f"({final[noms_val[0]]:.4f} contre {meilleur['primaire']:.4f}) : ne pas utiliser ce modèle, signalez-le.")
    garde_ok = meilleur["garde_respectee"] if multi else None
    if multi and not garde_ok:
        print("ATTENTION : aucun point de contrôle ne respecte la garde sur", noms_val[1],
              "-> ce modèle dégrade les lignes synthétiques ; ne pas l'utiliser sans comparaison complète.")

    # Ce que le notebook d'origine ne gardait pas.
    (out / "log_history.json").write_text(json.dumps(trainer.state.log_history, ensure_ascii=False, indent=1), encoding="utf-8")
    weights = next((p for p in (out / "model.safetensors", out / "pytorch_model.bin") if p.exists()), None)
    init_w = next((p for p in (Path(init) / "model.safetensors", Path(init) / "pytorch_model.bin") if p.exists()), None) if a.init else None
    cfg = {"base": BASE, "init": a.init, "init_weights_md5": file_md5(init_w) if init_w else None,
           "seed": a.seed, "epochs": a.epochs, "lr": a.lr, "batch": a.batch, "augment": a.augment,
           "val_splits": noms_val, "val_lines": {k: len(v) for k, v in vals.items()}, "garde": a.garde if multi else None,
           "train_lines": len(train), "best_step": meilleur["step"], "best_metric": meilleur["selection"],
           "best_cer": meilleur["primaire"],  # nom historique de la clé : CER du jeu principal au point retenu
           "points": points, "recharge_coherent": coherent,
           "cer_depart": depart or None, "cer_final": final, "garde_respectee": garde_ok,
           "manifest_md5": file_md5(data / "manifest.csv"), "weights_md5": file_md5(weights) if weights else None,
           "smoke": a.smoke}
    (out / "train_config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Journal :", out / "log_history.json", "\nConfig  :", out / "train_config.json")
    print("Courbes : python -m tools.plot_training", out / "log_history.json")


if __name__ == "__main__":
    main()
