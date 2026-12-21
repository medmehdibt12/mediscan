"""Entraîne et évalue tous les modèles de MediScan, puis écrit les rapports et les modèles versionnés.

    cd backend && python -m medml.train_all

Sorties (toutes issues de cette exécution) :
  medml/runs/<id>/report.json          rapport complet (jeux de données, algorithmes comparés, métriques, matrices, courbes)
  medml/runs/index.json                historique des exécutions
  medml/models/intent/<version>/model.joblib + meta.json
  medml/models/resolver/<version>/config.json   (algorithme et seuil retenus pour l'extraction de médicaments)
  medml/models/current.json            versions actives
"""
import json
import platform
import sys
import time
from datetime import datetime, timezone

import joblib
import sklearn

from . import MODELS, RUNS, SEED, lexicon
from . import intent as intent_mod
from .manual_test import MANUAL
from .resolver import EntityResolver, evaluate as eval_resolver


def _key_lookup(entries):
    d = {}
    for e in entries:
        d.setdefault(lexicon.fold(e["surface"]), e["key"])
    return d


def eval_extractor(entries, algo: str, thr: float) -> dict:
    """Extraction de médicaments dans des phrases libres (jeu manuel) : précision / rappel / F1 au niveau entité."""
    look = _key_lookup(entries)
    ex = EntityResolver(entries, algo, thr)
    tp = fp = fn = 0
    skipped, errors = [], []
    for text, _, gold_names in MANUAL:
        gold = set()
        for g in gold_names:
            k = look.get(lexicon.fold(g))
            if k is None:
                skipped.append(g)
            else:
                gold.add(k)
        pred = {r["key"] for r in ex.extract(text)}
        # une marque et sa DCI sont deux clés distinctes : la phrase est bonne si la clé citée est retrouvée
        tp += len(gold & pred)
        fp += len(pred - gold)
        fn += len(gold - pred)
        if gold != pred:
            errors.append({"text": text, "expected": sorted(gold), "found": sorted(pred)})
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"sentences": len(MANUAL), "tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4),
            "gold_names_not_in_lexicon": sorted(set(skipped)), "errors": errors[:40],
            "note": "Jeu manuel de 144 phrases écrit pour ce test ; petit échantillon, à lire comme un ordre de grandeur."}


def main() -> None:
    t0 = time.time()
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%d-%H%M%S")
    version = now.strftime("v%Y%m%d%H%M")
    print("1/4 lexique…")
    entries = lexicon.build()
    surfaces = sorted({e["surface"] for e in entries})
    print(f"    {len(entries)} entrées, {len({e['key'] for e in entries})} entités")
    print("2/4 résolution de noms (5 algorithmes)…")
    res = eval_resolver(entries)
    sel = res["selected"]
    thr = res["algorithms"][sel]["threshold"]
    print(f"    retenu : {sel} (seuil {thr})")
    print("3/4 extraction dans des phrases libres…")
    ext = eval_extractor(entries, sel, thr)
    print(f"    P={ext['precision']} R={ext['recall']} F1={ext['f1']}")
    print("4/4 classification d'intention…")
    irep, model = intent_mod.train_eval(surfaces)
    ev = irep["evaluation"]
    print(f"    gabarits tenus à l'écart F1={ev['held_out_templates']['macro_f1']} · jeu manuel F1={ev['manual_test']['macro_f1']}")

    mdir = MODELS / "intent" / version
    mdir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, mdir / "model.joblib", compress=3)
    meta = {"version": version, "run_id": run_id, "family": irep["selected"]["family"], "params": irep["selected"]["params"],
            "classes": intent_mod.INTENTS, "trained_at": now.isoformat(), "sklearn": sklearn.__version__, "python": platform.python_version(),
            "train_data": "synthetic_templates", "seed": SEED}
    (mdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    rdir = MODELS / "resolver" / version
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "config.json").write_text(json.dumps({"version": version, "run_id": run_id, "algo": sel, "threshold": thr, "trained_at": now.isoformat()}, indent=2), encoding="utf-8")
    (MODELS / "current.json").write_text(json.dumps({"intent": version, "resolver": version, "run_id": run_id}, indent=2), encoding="utf-8")

    report = {"run_id": run_id, "version": version, "started_at": now.isoformat(), "duration_seconds": round(time.time() - t0, 1),
              "environment": {"python": platform.python_version(), "sklearn": sklearn.__version__, "platform": platform.platform(), "seed": SEED},
              "resolver": res, "extractor": ext, "intent": irep,
              "not_measured": [
                  {"name": "OCR TrOCR", "status": "non mesuré ici", "detail": "Poids absents de cet environnement ; la seule mesure existante (CER 0,0318, 300 lignes synthétiques) est dans docs/EVALUATION.md."},
                  {"name": "EasyOCR / CamemBERT", "status": "non mesuré ici", "detail": "Dépendances lourdes (torch) non exécutées dans cette session d'entraînement."}]}
    out = RUNS / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    idx_path = RUNS / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else []
    idx.append({"run_id": run_id, "version": version, "started_at": now.isoformat(), "duration_seconds": report["duration_seconds"],
                "resolver": {"algo": sel, "threshold": thr, "acc_at_1_test": res["algorithms"][sel]["test"]["acc_at_1"], "fpr": res["algorithms"][sel]["false_positive_rate_test"]},
                "extractor_f1": ext["f1"], "intent": {"family": irep["selected"]["family"], "held_out_macro_f1": ev["held_out_templates"]["macro_f1"], "manual_macro_f1": ev["manual_test"]["macro_f1"]}})
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK — rapport : {out / 'report.json'} ({report['duration_seconds']} s)")


if __name__ == "__main__":
    sys.exit(main())
