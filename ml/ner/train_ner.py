"""Réentraînement du NER MediScan (CamemBERT, étiquettes DRUG / DOSE / FREQ / DUREE) sur `ner.jsonl` du dataset v2.

Pourquoi : la mesure `python -m tools.eval_ner` donne, pour l'ancien modèle, un rappel de 99 à 100 % mais une précision de
71 à 79 % pour FREQ et DRUG (consignes de fin de ligne étiquetées FREQ, numéros de liste étiquetés DRUG).

ATTENTION, limite constatée à la première utilisation (22/12/2026) : les numéros de liste (« 3. ») et la formule « : prendre »
n'existent que dans les modèles de phrase 4 et 5, RÉSERVÉS AU TEST par `make_dataset_v2.py`. Un modèle entraîné sur `train`
ne les a donc jamais vus et les étiquette DOSE (F1 DOSE 0,785 contre 0,950 pour l'ancien modèle), alors qu'il gagne ailleurs
(FREQ et DUREE à 1,0). Ce script est conservé pour la reproductibilité, mais ne remplace PAS le modèle en place : il faut
d'abord un jeu de phrases plus varié (voir docs/AUDIT_ML_OCR_DONNEES.md, section 6).

À lancer dans Colab (GPU), jamais en remplacement direct : le modèle sort dans un NOUVEAU dossier, l'ancien reste intact.

    !pip install -q transformers accelerate
    !python train_ner.py --data /content/dataset_v2 --out /content/ner_mediscan_v2

Réglages : camembert-base, 3 époques, lot 32, lr 5e-5, longueur 64, graine 7. Les réglages du modèle d'origine sont inconnus
(`training_args.bin` n'est pas lisible sans le notebook) : ceux-ci sont des valeurs courantes, pas une reproduction.
Les étiquettes gardent l'ordre exact du modèle en place (O, B-DRUG, I-DRUG, B-DOSE, I-DOSE, B-FREQ, I-FREQ, B-DUREE, I-DUREE),
et une étiquette par MOT portée par son premier morceau, comme dans `app/ml.py::ner_words`.

Statut : non exécuté dans l'environnement de rédaction (ni torch ni GPU). Essayez d'abord `--smoke` (quelques minutes)."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from transformers import (AutoModelForTokenClassification, AutoTokenizer, DataCollatorForTokenClassification, Trainer,
                          TrainingArguments, set_seed)

BASE = "camembert-base"
LABELS = ["O", "B-DRUG", "I-DRUG", "B-DOSE", "I-DOSE", "B-FREQ", "I-FREQ", "B-DUREE", "I-DUREE"]
L2I = {l: i for i, l in enumerate(LABELS)}
MAX_LEN = 64


def entities(labels):
    out, cur = [], None
    for i, lab in enumerate(list(labels) + ["O"]):
        kind = lab[2:] if lab[:2] in ("B-", "I-") else None
        if cur and (kind != cur[0] or lab.startswith("B-")):
            out.append((cur[0], cur[1], i))
            cur = None
        if kind and cur is None:
            cur = [kind, i]
    return out


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Sents(torch.utils.data.Dataset):
    def __init__(self, rows, tok):
        self.items = []
        for r in rows:
            enc = tok(r["tokens"], is_split_into_words=True, truncation=True, max_length=MAX_LEN)
            lab, seen = [], set()
            for w in enc.word_ids(0):
                lab.append(-100 if w is None or w in seen else L2I[r["labels"][w]])
                if w is not None:
                    seen.add(w)
            self.items.append({"input_ids": enc["input_ids"], "attention_mask": enc["attention_mask"], "labels": lab,
                               "n_words": len(r["tokens"])})

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        d = self.items[i]
        return {k: d[k] for k in ("input_ids", "attention_mask", "labels")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default="/content/dataset_v2")
    ap.add_argument("--out", default="/content/ner_mediscan_v2")
    ap.add_argument("--file", default="ner.jsonl", help="fichier de phrases dans --data (ex. ner_v3.jsonl)")
    ap.add_argument("--work", default="/content/ner_out")
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--smoke", action="store_true", help="essai rapide : 40 pas")
    a = ap.parse_args()
    set_seed(a.seed)
    data, out = Path(a.data), Path(a.out)
    rows = [json.loads(l) for l in open(data / a.file, encoding="utf-8") if l.strip()]
    tr = [r for r in rows if r["split"] == "train"]
    va = [r for r in rows if r["split"] == "val"]
    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForTokenClassification.from_pretrained(
        BASE, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id=L2I)
    train, val = Sents(tr, tok), Sents(va, tok)

    def metrics(p):
        pred = p.predictions.argmax(-1)
        tp = fp = fn = 0
        for pr, lb in zip(pred, p.label_ids):
            keep = lb != -100
            g = [LABELS[x] for x in lb[keep]]
            q = [LABELS[x] for x in pr[keep]]
            eg, eq = set(entities(g)), set(entities(q))
            tp += len(eg & eq)
            fp += len(eq - eg)
            fn += len(eg - eq)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        return {"precision": prec, "recall": rec, "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0}

    args = TrainingArguments(
        a.work, per_device_train_batch_size=a.batch, per_device_eval_batch_size=a.batch, num_train_epochs=a.epochs,
        max_steps=40 if a.smoke else -1, learning_rate=a.lr, weight_decay=0.01, eval_strategy="steps",
        eval_steps=25 if a.smoke else 100, save_steps=25 if a.smoke else 100, logging_steps=10 if a.smoke else 25,
        load_best_model_at_end=True, metric_for_best_model="f1", greater_is_better=True, save_total_limit=1,
        fp16=torch.cuda.is_available(), report_to="none", seed=a.seed)
    trainer = Trainer(model=model, args=args, train_dataset=train, eval_dataset=val, compute_metrics=metrics,
                      data_collator=DataCollatorForTokenClassification(tok))
    trainer.train()
    out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out)
    tok.save_pretrained(out)
    (out / "log_history.json").write_text(json.dumps(trainer.state.log_history, ensure_ascii=False, indent=1), encoding="utf-8")
    w = out / "model.safetensors"
    cfg = {"base": BASE, "seed": a.seed, "epochs": a.epochs, "lr": a.lr, "batch": a.batch, "train_sentences": len(tr),
           "val_sentences": len(va), "best_step": trainer.state.best_global_step, "best_val_f1": trainer.state.best_metric,
           "phrases_file": a.file, "phrases_md5": md5(data / a.file), "weights_md5": md5(w) if w.exists() else None, "smoke": a.smoke}
    (out / "train_config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Modèle :", out, "\nJournal :", out / "log_history.json")


if __name__ == "__main__":
    main()
