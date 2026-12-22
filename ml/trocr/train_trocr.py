"""Entraînement du TrOCR MediScan (à lancer dans Colab avec GPU). Reprend EXACTEMENT les réglages du notebook
« Untitled1.ipynb » (base trocr-small-handwritten, 3 époques, lot 16, lr 4e-5, fp16, meilleur modèle selon le CER de val),
et ajoute ce qui manquait : graine fixe, tirage fixe des lignes de val (le notebook prenait les 300 premières), journal complet de l'entraînement (`log_history.json`), configuration utilisée
(`train_config.json`) et empreinte du jeu de données. NE MODIFIE PAS les réglages sans mesure préalable.

    !pip install -q transformers jiwer accelerate
    !python train_trocr.py --data /content/dataset_v2 --out /content/trocr_mediscan --epochs 3

Statut : ce script n'a PAS été exécuté dans l'environnement de rédaction (ni torch, ni GPU). Il reprend le code du
notebook fourni ; lancez-le d'abord avec `--smoke` (50 pas, ~2 min) pour vérifier qu'il tourne."""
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

BASE = "microsoft/trocr-small-handwritten"
MAX_LEN = 64


def file_md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Lines(torch.utils.data.Dataset):
    def __init__(self, df, data, processor):
        self.df, self.data, self.proc, self.tk = df.reset_index(drop=True), data, processor, processor.tokenizer

    def __len__(self):
        return len(self.df)

    def __getitem__(self, i):
        r = self.df.iloc[i]
        img = Image.open(self.data / r["image"]).convert("RGB")
        pv = self.proc(img, return_tensors="pt").pixel_values[0]
        ids = self.tk(r["text"], padding="max_length", max_length=MAX_LEN, truncation=True).input_ids
        return {"pixel_values": pv, "labels": torch.tensor([t if t != self.tk.pad_token_id else -100 for t in ids])}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default="/content/dataset_v2")
    ap.add_argument("--out", default="/content/trocr_mediscan")
    ap.add_argument("--work", default="/content/trocr_out")
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=4e-5)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--val-lines", type=int, default=300, help="lignes de val utilisées pour choisir le meilleur modèle")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--smoke", action="store_true", help="essai rapide : 50 pas, 100 lignes de val")
    a = ap.parse_args()
    set_seed(a.seed)
    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    import jiwer
    processor = TrOCRProcessor.from_pretrained(BASE)
    model = VisionEncoderDecoderModel.from_pretrained(BASE)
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
    train = Lines(man[man.split == "train"], data, processor)
    # Le notebook prenait les PREMIÈRES lignes de val : tirage fixe ici, pour que le choix du meilleur modèle soit reproductible.
    val_df = man[man.split == "val"].sample(n=min(a.val_lines if not a.smoke else 100, (man.split == "val").sum()), random_state=a.seed)
    val = Lines(val_df, data, processor)

    def metrics(p):
        pad = tk.pad_token_id
        pred = processor.batch_decode(np.where(p.predictions < 0, pad, p.predictions), skip_special_tokens=True)
        ref = processor.batch_decode(np.where(p.label_ids == -100, pad, p.label_ids), skip_special_tokens=True)
        return {"cer": jiwer.cer(ref, pred)}

    args = Seq2SeqTrainingArguments(
        a.work, per_device_train_batch_size=a.batch, per_device_eval_batch_size=a.batch,
        predict_with_generate=True, generation_max_length=MAX_LEN, eval_strategy="steps",
        eval_steps=300 if not a.smoke else 25, save_steps=300 if not a.smoke else 25, logging_steps=50 if not a.smoke else 5,
        num_train_epochs=a.epochs, max_steps=50 if a.smoke else -1, learning_rate=a.lr, fp16=torch.cuda.is_available(),
        load_best_model_at_end=True, metric_for_best_model="cer", greater_is_better=False, save_total_limit=1,
        remove_unused_columns=False, dataloader_num_workers=2, report_to="none", seed=a.seed)
    trainer = Seq2SeqTrainer(model=model, args=args, train_dataset=train, eval_dataset=val,
                             compute_metrics=metrics, data_collator=default_data_collator)
    trainer.train()
    model.save_pretrained(out)
    processor.save_pretrained(out)

    # Ce que le notebook d'origine ne gardait pas.
    (out / "log_history.json").write_text(json.dumps(trainer.state.log_history, ensure_ascii=False, indent=1), encoding="utf-8")
    weights = next((p for p in (out / "model.safetensors", out / "pytorch_model.bin") if p.exists()), None)
    cfg = {"base": BASE, "seed": a.seed, "epochs": a.epochs, "lr": a.lr, "batch": a.batch, "val_lines": len(val_df),
           "train_lines": len(train), "best_step": trainer.state.best_global_step, "best_cer": trainer.state.best_metric,
           "manifest_md5": file_md5(data / "manifest.csv"), "weights_md5": file_md5(weights) if weights else None,
           "smoke": a.smoke}
    (out / "train_config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Journal :", out / "log_history.json", "\nConfig  :", out / "train_config.json")
    print("Courbes : python -m tools.plot_training", out / "log_history.json")


if __name__ == "__main__":
    main()
