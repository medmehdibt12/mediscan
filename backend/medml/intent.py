"""Classification d'intention : entraînement, comparaison d'algorithmes, évaluation, sauvegarde.

Méthode : découpage PAR GABARIT (aucune fuite entre apprentissage et test), validation croisée en groupes sur l'apprentissage pour
comparer algorithmes et hyperparamètres (F1 macro), mesure finale sur (a) des gabarits tenus à l'écart et (b) un jeu MANUEL
indépendant, matrices de confusion, précision/rappel/F1 par classe, courbe d'apprentissage. Le modèle déployé est ré-entraîné sur
toutes les données après la mesure."""
import hashlib
import random
import time

import numpy as np
from sklearn.base import clone
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import GroupKFold
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from . import SEED
from .intent_data import INTENTS, build
from .manual_test import MANUAL


def char_tfidf(): return TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, lowercase=True, strip_accents="unicode")
def word_tfidf(): return TfidfVectorizer(analyzer="word", ngram_range=(1, 2), sublinear_tf=True, lowercase=True, strip_accents="unicode", token_pattern=r"(?u)\b\w+\b")


def candidates():
    """(famille, paramètres, pipeline). Chaque famille est testée sur une petite grille d'hyperparamètres."""
    out = []
    for c in (1, 10, 30):
        out.append(("tfidf_char + LogisticRegression", {"C": c}, Pipeline([("v", char_tfidf()), ("m", LogisticRegression(C=c, max_iter=2000, random_state=SEED))])))
    for c in (0.1, 1, 3):
        out.append(("tfidf_char + LinearSVC", {"C": c}, Pipeline([("v", char_tfidf()), ("m", LinearSVC(C=c, random_state=SEED))])))
        out.append(("tfidf_word + LinearSVC", {"C": c}, Pipeline([("v", word_tfidf()), ("m", LinearSVC(C=c, random_state=SEED))])))
        out.append(("tfidf_char+word + LinearSVC", {"C": c}, Pipeline([("v", FeatureUnion([("c", char_tfidf()), ("w", word_tfidf())])), ("m", LinearSVC(C=c, random_state=SEED))])))
    for a in (0.1, 0.3, 1.0):
        out.append(("tfidf_char + ComplementNB", {"alpha": a}, Pipeline([("v", char_tfidf()), ("m", ComplementNB(alpha=a))])))
    for a in (1e-5, 1e-4):
        out.append(("tfidf_char + SGD(modified_huber)", {"alpha": a}, Pipeline([("v", char_tfidf()), ("m", SGDClassifier(loss="modified_huber", alpha=a, random_state=SEED, max_iter=50))])))
    return out


def _split_templates(rows, frac=0.2):
    """Tient à l'écart ~20 % des gabarits de chaque intention (au moins 2)."""
    rng = random.Random(SEED)
    by: dict[str, list[str]] = {}
    for g in sorted({r["group"] for r in rows}):
        by.setdefault(g.split(":")[0], []).append(g)
    test_groups = set()
    for it, gs in by.items():
        rng.shuffle(gs)
        test_groups.update(gs[:max(2, round(len(gs) * frac))])
    return [r for r in rows if r["group"] not in test_groups], [r for r in rows if r["group"] in test_groups]


def _metrics(y_true, y_pred):
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=INTENTS, zero_division=0)
    return {"accuracy": round(accuracy_score(y_true, y_pred), 4), "macro_f1": round(f1_score(y_true, y_pred, labels=INTENTS, average="macro", zero_division=0), 4),
            "per_class": {c: {"precision": round(p[i], 3), "recall": round(r[i], 3), "f1": round(f[i], 3), "support": int(s[i])} for i, c in enumerate(INTENTS)},
            "confusion_matrix": {"labels": INTENTS, "matrix": confusion_matrix(y_true, y_pred, labels=INTENTS).tolist()}}


def dataset_card(rows, manual):
    def count(rs, key): 
        d: dict = {}
        for r in rs:
            d[r[key]] = d.get(r[key], 0) + 1
        return dict(sorted(d.items()))
    h = hashlib.sha256("\n".join(sorted(r["text"] + "|" + r["intent"] for r in rows)).encode()).hexdigest()[:16]
    return {"origin": "synthetic_templates", "description": "Phrases générées à partir de gabarits écrits à la main (fr/en/arabizi tunisien) avec de vrais noms de médicaments (catalogue MediScan + ANMPS). Ce ne sont PAS des questions d'utilisateurs réels.",
            "rows": len(rows), "templates": len({r["group"] for r in rows}), "by_intent": count(rows, "intent"), "by_language": count(rows, "lang"),
            "sha256_16": h, "manual_test": {"rows": len(manual), "description": "Phrases écrites une à une, indépendamment des gabarits ; non utilisées pour l'entraînement ni le choix du modèle.",
                                           "by_intent": count([{"i": i} for _, i, _ in manual], "i")}}


def train_eval(drug_surfaces: list[str]) -> tuple[dict, Pipeline]:
    manual_names = {x.lower() for _, _, ds in MANUAL for x in ds}
    fillers = [d for d in drug_surfaces if d.lower() not in manual_names]            # noms du jeu manuel exclus des gabarits
    rows = build(fillers)
    train, test = _split_templates(rows)
    Xtr, ytr, gtr = [r["text"] for r in train], [r["intent"] for r in train], [r["group"] for r in train]
    Xte, yte = [r["text"] for r in test], [r["intent"] for r in test]
    Xm, ym = [t for t, _, _ in MANUAL], [i for _, i, _ in MANUAL]
    gkf = GroupKFold(n_splits=5)
    folds = list(gkf.split(Xtr, ytr, gtr))
    comp = []
    for fam, params, pipe in candidates():
        t0 = time.time()
        sc = []
        for tr, va in folds:
            m = clone(pipe).fit([Xtr[i] for i in tr], [ytr[i] for i in tr])
            sc.append(f1_score([ytr[i] for i in va], m.predict([Xtr[i] for i in va]), labels=INTENTS, average="macro", zero_division=0))
        comp.append({"family": fam, "params": params, "cv_macro_f1_mean": round(float(np.mean(sc)), 4), "cv_macro_f1_std": round(float(np.std(sc)), 4),
                     "cv_folds": [round(float(x), 4) for x in sc], "seconds": round(time.time() - t0, 2)})
    best = max(range(len(comp)), key=lambda i: comp[i]["cv_macro_f1_mean"])
    fam, params, pipe = candidates()[best]
    model = clone(pipe).fit(Xtr, ytr)
    rep_test, rep_manual = _metrics(yte, model.predict(Xte)), _metrics(ym, model.predict(Xm))
    # courbe d'apprentissage : sous-ensembles de GABARITS d'apprentissage
    groups = sorted(set(gtr))
    rng = random.Random(SEED)
    rng.shuffle(groups)
    curve = []
    for frac in (0.1, 0.2, 0.4, 0.6, 0.8, 1.0):
        keep = set(groups[:max(len(INTENTS), round(len(groups) * frac))])
        idx = [i for i, g in enumerate(gtr) if g in keep]
        m = clone(pipe).fit([Xtr[i] for i in idx], [ytr[i] for i in idx])
        curve.append({"train_fraction": frac, "train_rows": len(idx), "templates": len(keep),
                      "test_macro_f1": round(f1_score(yte, m.predict(Xte), labels=INTENTS, average="macro", zero_division=0), 4),
                      "manual_macro_f1": round(f1_score(ym, m.predict(Xm), labels=INTENTS, average="macro", zero_division=0), 4)})
    final = clone(pipe).fit(Xtr + Xte, ytr + yte)                                    # modèle déployé : toutes les données synthétiques
    errors = [{"text": t, "expected": y, "predicted": p} for t, y, p in zip(Xm, ym, model.predict(Xm)) if y != p]
    report = {"dataset": dataset_card(rows, MANUAL), "split": {"method": "par gabarit (aucun gabarit commun entre apprentissage et test)",
              "train_rows": len(train), "test_rows": len(test), "train_templates": len(set(gtr)), "test_templates": len({r["group"] for r in test}),
              "cv": "GroupKFold(5) sur l'apprentissage, métrique F1 macro", "excluded_slot_names": "noms de médicaments du jeu manuel retirés des gabarits"},
              "algorithms_compared": comp, "selected": {"family": fam, "params": params, "cv_macro_f1": comp[best]["cv_macro_f1_mean"]},
              "evaluation": {"held_out_templates": rep_test, "manual_test": rep_manual}, "learning_curve": curve,
              "manual_errors": errors, "deployed_model": "ré-entraîné sur toutes les données synthétiques après la mesure",
              "limits": ["Données d'entraînement synthétiques : les scores sont optimistes par rapport à de vraies questions d'utilisateurs.",
                         "Le jeu manuel (144 phrases) est petit ; un écart de 1 à 2 points n'est pas significatif.",
                         "La confiance affichée n'est pas calibrée : elle sert à orienter vers « reformulez » et non à décider d'un acte médical."]}
    return report, final


def predict(model, text: str) -> dict:
    """Intention + confiance (marge normalisée du classifieur, non calibrée)."""
    m = model.named_steps["m"]
    X = model.named_steps["v"].transform([text])
    if hasattr(m, "predict_proba"):
        p = m.predict_proba(X)[0]
    else:
        d = m.decision_function(X)[0]
        e = np.exp(d - d.max())
        p = e / e.sum()
    order = np.argsort(-p)
    cls = list(m.classes_)
    return {"intent": cls[order[0]], "confidence": round(float(p[order[0]]), 3), "alternatives": [{"intent": cls[i], "score": round(float(p[i]), 3)} for i in order[1:3]]}
