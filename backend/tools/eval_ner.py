"""Évaluation du NER CamemBERT (DRUG / DOSE / FREQ / DUREE) sur `ner.jsonl` du dataset v2.

Le NER n'avait jamais été mesuré dans les notebooks fournis. Ce script calcule, par ENTITÉ (une entité est juste si son
type et ses bornes sont exactes, comme seqeval) : précision, rappel, F1 par type et global, par split, plus les erreurs
les plus fréquentes. Il lit les poids dans `backend/models/ner_mediscan/` (absents du dépôt : copiez-les depuis Drive).

    python -m tools.eval_ner CHEMIN/dataset_v2/ner.jsonl --splits test test_unseen --out ../results/ner_eval.json

Limite : le texte d'évaluation est du texte EXACT (vérité terrain), pas la sortie de l'OCR. La performance sur du texte lu
par l'OCR est plus basse ; mesurez-la avec `tools.eval_real` sur des ordonnances réelles."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def entities(labels):
    """[(type, début, fin)] à partir d'étiquettes BIO. Un I- sans B- ouvre une entité (comportement seqeval « défaut »)."""
    out, cur = [], None
    for i, lab in enumerate(list(labels) + ["O"]):
        kind = lab[2:] if lab[:2] in ("B-", "I-") else None
        if cur and (kind != cur[0] or lab.startswith("B-")):
            out.append((cur[0], cur[1], i))
            cur = None
        if kind and cur is None:
            cur = [kind, i]
    return out


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
            "support": tp + fn}


def entity_metrics(gold, pred):
    """gold, pred : listes de séquences d'étiquettes BIO (une par phrase). Renvoie les métriques par type et globales."""
    c = defaultdict(lambda: [0, 0, 0])
    errors = Counter()
    for g, p in zip(gold, pred):
        eg, ep = set(entities(g)), set(entities(p))
        for e in eg & ep:
            c[e[0]][0] += 1
        for e in ep - eg:
            c[e[0]][1] += 1
            errors[f"faux positif {e[0]}"] += 1
        for e in eg - ep:
            c[e[0]][2] += 1
            same_span = [x for x in ep if x[1:] == e[1:]]
            errors[f"{e[0]} lu {same_span[0][0]}" if same_span else f"{e[0]} manqué ou bornes fausses"] += 1
    per = {k: prf(*v) for k, v in sorted(c.items())}
    tot = [sum(v[i] for v in c.values()) for i in range(3)]
    return {"par_type": per, "global": prf(*tot), "erreurs": errors.most_common(8),
            "phrases": len(gold), "phrases_parfaites": sum(1 for g, p in zip(gold, pred) if list(g) == list(p))}


def predict(tokens):
    from app import ml
    if not ml.has_ner():
        raise SystemExit("Poids du NER introuvables dans backend/models/ner_mediscan/ (model.safetensors). "
                         "Copiez-les depuis Drive, puis relancez.")
    out = [lab for _, lab, _ in ml.ner_words(" ".join(tokens))]
    return (out + ["O"] * len(tokens))[:len(tokens)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ner_jsonl")
    ap.add_argument("--splits", nargs="+", default=["test", "test_unseen"])
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.ner_jsonl, encoding="utf-8") if l.strip()]
    report = {}
    for sp in a.splits:
        sub = [r for r in rows if r["split"] == sp]
        if not sub:
            print(f"{sp} : aucune ligne")
            continue
        gold = [r["labels"] for r in sub]
        pred = [predict(r["tokens"]) for r in sub]
        report[sp] = entity_metrics(gold, pred)
        g = report[sp]["global"]
        print(f"\n== {sp} ({len(sub)} phrases) : P {g['precision']:.3f}  R {g['recall']:.3f}  F1 {g['f1']:.3f}  "
              f"| phrases parfaites {report[sp]['phrases_parfaites']}/{len(sub)}")
        for k, v in report[sp]["par_type"].items():
            print(f"   {k:6} P {v['precision']:.3f}  R {v['recall']:.3f}  F1 {v['f1']:.3f}  (n={v['support']})")
        for e, n in report[sp]["erreurs"][:5]:
            print(f"   erreur : {e} x{n}")
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\nRapport :", a.out)


if __name__ == "__main__":
    main()
