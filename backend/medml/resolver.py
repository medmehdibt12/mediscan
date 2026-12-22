"""Résolveur de noms de médicaments : retrouve une marque ou une substance dans un texte libre, même avec fautes ou accents manquants.

Ce n'est PAS un modèle supervisé : c'est un index de similarité de caractères (TF-IDF de n-grammes) construit sur le lexique réel,
dont le seuil d'acceptation est CHOISI sur des données de validation et MESURÉ sur des données de test distinctes. Les requêtes
d'évaluation sont fabriquées en dégradant de vrais noms (fautes de frappe, accents, casse, confusions d'OCR) : c'est une
simulation de bruit, pas des saisies réelles d'utilisateurs, et les rapports le disent."""
import random
import re
import time

import numpy as np
from rapidfuzz import fuzz, process
from sklearn.feature_extraction.text import TfidfVectorizer

from . import SEED
from .lexicon import fold

STOP = set("""le la les un une des du de d l et ou a au aux en dans pour par sur avec sans je tu il elle nous vous ils mon ma mes
ton ta tes son sa ses ce cet cette ces qui que quoi quel quelle est suis puis peut peux dois doit faut ai as y pas ne se si
the of and or to in on for is are can i my with what which how do does it this that me you
chnowa edwa eli fih fil mta3 mta3i ya3ni kifech win 3la 3and andi nheb najem nجم nakhou men m3a w el les un ou bech
medicament medicaments comprime comprimes gelule gelules sirop dose dosage effet effets secondaires allergie allergique prendre
prise traitement ordonnance scanner photo application contient contenant substance interaction interactions
allergies allergies allergisants allergique allergiques exactement demain hier aujourd est-ce est ce risque risques risky declared allergies""".split())

QWERTY = {"a": "qzs", "e": "rzd", "i": "uok", "o": "ipl", "u": "yij", "n": "bm", "m": "n", "l": "k", "r": "et", "t": "ry",
          "s": "adz", "c": "xv", "p": "ol", "d": "sf", "f": "dg", "g": "fh", "b": "vn", "v": "cb", "x": "zc", "z": "as", "y": "tu",
          "h": "gj", "j": "hk", "k": "jl", "q": "wa", "w": "qe"}
OCR = {"l": "1", "i": "1", "o": "0", "e": "c", "m": "rn", "u": "v", "b": "6", "s": "5", "a": "o"}

NEGATIVES = """douleur fievre toux tension diabete rhume grippe migraine fatigue allergie ordonnance pharmacie pharmacien medecin docteur
hopital clinique urgence ambulance analyse prise de sang radio scanner echographie vaccin regime sport marche sommeil stress
anxiete depression asthme eczema acne arthrose anemie cholesterol glycemie infection bacterie virus champignon
bonjour merci salut aide question reponse application photo flou lumiere dossier compte mot de passe connexion
football match meteo voyage recette cuisine musique film travail ecole universite examen projet rapport presentation
chnowa edwa eli fih kifech winou ya3ni behi barcha chwaya mrid sa7a labes marhba yaatik saha tounes sfax sousse bizerte nabeul
comprime gelule sirop pommade collyre ampoule sachet flacon boite plaquette dosage posologie interaction substance
tablet capsule syrup headache pain fever cough doctor hospital emergency weather football recipe music movie
lundi mardi mercredi jeudi vendredi samedi dimanche matin soir midi janvier fevrier mars avril juin juillet aout septembre
table chaise fenetre porte maison voiture telephone ordinateur clavier souris ecran internet reseau
rouge bleu vert jaune noir blanc grand petit rapide lent facile difficile""".replace("\n", " ").split()
NEG_PHRASES = ["prise de sang", "mot de passe", "boite aux lettres", "service client", "carte bancaire", "plan de travail", "code postal"]


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9\-]*", text)]


# ---------- Bruit réaliste appliqué à de vrais noms ----------

def corrupt(name: str, rng: random.Random, edits: int) -> str:
    s = list(fold(name).replace(" ", " "))
    for _ in range(edits):
        if len(s) < 4:
            break
        i = rng.randrange(1, len(s))
        op = rng.choice(["del", "swap", "sub", "ocr", "dup"])
        if op == "del":
            del s[i]
        elif op == "swap" and i + 1 < len(s):
            s[i], s[i + 1] = s[i + 1], s[i]
        elif op == "sub":
            s[i] = rng.choice(QWERTY.get(s[i], s[i]))
        elif op == "ocr" and s[i] in OCR:
            s[i] = OCR[s[i]]
        elif op == "dup":
            s.insert(i, s[i])
    return "".join(s)


def make_queries(surface: str, rng: random.Random) -> list[tuple[str, str]]:
    """Requêtes dégradées d'un nom : (texte, niveau de bruit). Niveaux : propre, 1 faute, 2 fautes."""
    f = fold(surface)
    out = [(surface.upper(), "propre"), (f, "propre")]
    if len(f) >= 5:
        out += [(corrupt(surface, rng, 1), "1 faute") for _ in range(3)]
    if len(f) >= 8:
        out += [(corrupt(surface, rng, 2), "2 fautes") for _ in range(2)]
    return out


# ---------- Algorithmes de correspondance ----------

class Matcher:
    def __init__(self, entries: list[dict], algo: str):
        self.entries, self.algo = entries, algo
        self.norms = [e["norm"] for e in entries]
        if algo.startswith(("tfidf", "hybrid")):
            two_four = "char_2_4" in algo
            self.vec = TfidfVectorizer(analyzer="char" if two_four else "char_wb", ngram_range=(2, 4) if two_four else (3, 5), sublinear_tf=True)
            self.mat = self.vec.fit_transform(self.norms)

    def top(self, text: str, k: int = 3) -> list[tuple[int, float]]:
        q = fold(text)
        if not q:
            return []
        if self.algo == "exact":
            return [(i, 1.0) for i, n in enumerate(self.norms) if n == q][:k]
        if self.algo == "rapidfuzz_ratio":
            return [(i, s / 100) for _, s, i in process.extract(q, self.norms, scorer=fuzz.ratio, limit=k)]
        sims = (self.mat @ self.vec.transform([q]).T).toarray().ravel()
        if self.algo.startswith("hybrid"):                # 10 candidats par n-grammes, reclassés par la moyenne cosinus / ratio de Levenshtein
            cand = np.argsort(-sims)[:10]
            sc = sorted(((int(i), 0.5 * float(sims[i]) + 0.5 * fuzz.ratio(q, self.norms[i]) / 100) for i in cand), key=lambda t: -t[1])
            return sc[:k]
        idx = np.argsort(-sims)[:k]
        return [(int(i), float(sims[i])) for i in idx if sims[i] > 0]


ALGOS = ["exact", "rapidfuzz_ratio", "tfidf_char_2_4", "tfidf_charwb_3_5", "hybrid_tfidf_rapidfuzz"]


def _split_keys(keys: list[str]):
    ks = sorted(set(keys))
    random.Random(SEED).shuffle(ks)
    h = len(ks) // 2
    return set(ks[:h]), set(ks[h:])                 # validation (choix du seuil), test (mesure finale)


def evaluate(entries: list[dict]) -> dict:
    """Compare les algorithmes. Seuil choisi sur la validation (taux de faux positifs sur non-médicaments ≤ 3 %), mesuré sur le test."""
    rng = random.Random(SEED)
    val_keys, test_keys = _split_keys([e["key"] for e in entries])
    by_key: dict[str, list[dict]] = {}
    for e in entries:
        by_key.setdefault(e["key"], []).append(e)
    sets = {}
    for name, keys in (("validation", val_keys), ("test", test_keys)):
        qs = []
        for k in sorted(keys):
            surf = rng.choice(by_key[k])["surface"]
            for q, lvl in make_queries(surf, rng):
                qs.append((q, k, lvl))
        sets[name] = qs
    negs = NEGATIVES + NEG_PHRASES
    rng.shuffle(negs)
    neg_sets = {"validation": negs[: len(negs) // 2], "test": negs[len(negs) // 2:]}

    def top1(m, qs):
        out = []
        for q in qs:
            t = m.top(q, 1)
            out.append((t[0][0], t[0][1]) if t else (-1, 0.0))
        return out

    def score_set(cache, qs, thr):
        ok = acc = 0
        by_lvl: dict[str, list[int]] = {}
        for (i, sc), (_, k, lvl) in zip(cache, qs):
            hit = i >= 0 and sc >= thr
            good = hit and entries[i]["key"] == k
            ok += good
            acc += hit
            by_lvl.setdefault(lvl, []).append(int(good))
        return {"n": len(qs), "acc_at_1": ok / len(qs), "accepted": acc / len(qs),
                "acc_by_noise": {l: round(sum(v) / len(v), 4) for l, v in by_lvl.items()}}

    results = {}
    for algo in ALGOS:
        t0 = time.time()
        m = Matcher(entries, algo)
        c_val, c_te = top1(m, [q for q, _, _ in sets["validation"]]), top1(m, [q for q, _, _ in sets["test"]])
        n_val, n_te = top1(m, neg_sets["validation"]), top1(m, neg_sets["test"])
        best = None
        for thr in [round(x, 2) for x in np.arange(0.40, 1.0001, 0.02)]:
            f = sum(1 for i, sc in n_val if i >= 0 and sc >= thr) / len(n_val)
            if f > 0.03:
                continue
            r = score_set(c_val, sets["validation"], thr)
            if best is None or r["acc_at_1"] > best[1]["acc_at_1"]:
                best = (thr, r, f)
        thr = best[0] if best else 1.01
        te = score_set(c_te, sets["test"], thr)
        bad = [w for w, (i, sc) in zip(neg_sets["test"], n_te) if i >= 0 and sc >= thr]
        t1 = time.time()
        for q, _, _ in sets["test"][:200]:
            m.top(q, 1)
        results[algo] = {"threshold": thr, "validation": best[1] if best else None, "test": te,
                         "false_positive_rate_test": round(len(bad) / len(neg_sets["test"]), 4), "false_positives_test": bad[:10],
                         "ms_per_query": round((time.time() - t1) / 200 * 1000, 2), "fit_seconds": round(t1 - t0, 2)}
    best_algo = max(ALGOS, key=lambda a: results[a]["test"]["acc_at_1"] * (results[a]["false_positive_rate_test"] <= 0.05))
    return {"entities_total": len(by_key), "entries_total": len(entries), "val_entities": len(val_keys), "test_entities": len(test_keys),
            "queries": {k: len(v) for k, v in sets.items()}, "negatives": {k: len(v) for k, v in neg_sets.items()},
            "noise_note": "Requêtes fabriquées par dégradation de vrais noms (fautes, accents, OCR) : simulation, pas des saisies d'utilisateurs.",
            "algorithms": results, "selected": best_algo}


# ---------- Extraction dans un texte libre ----------

class EntityResolver:
    def __init__(self, entries: list[dict], algo: str = "tfidf_charwb_3_5", threshold: float = 0.8):
        self.entries, self.threshold, self.matcher = entries, threshold, Matcher(entries, algo)

    def extract(self, text: str) -> list[dict]:
        toks = tokens(text)
        cands = []
        for n in (3, 2, 1):
            for i in range(len(toks) - n + 1):
                win = toks[i:i + n]
                if all(fold(w) in STOP or len(fold(w)) < 4 for w in win):
                    continue
                if n > 1 and (fold(win[0]) in STOP or fold(win[-1]) in STOP):
                    continue
                phrase = " ".join(win)
                t = self.matcher.top(phrase, 1)
                # mot court approximatif (« demain » ≈ « DERMATIN ») : seuil relevé, car trop de faux positifs sinon
                short = len(fold(phrase).replace(" ", "")) <= 7 and fold(phrase) != fold(self.entries[t[0][0]]["surface"]) if t else False
                if t and t[0][1] >= self.threshold + (0.09 if short else 0.0):
                    e = self.entries[t[0][0]]
                    cands.append((t[0][1], n, i, i + n, e, phrase))
        cands.sort(key=lambda c: (-c[0], -c[1]))
        taken, out = set(), []
        for score, n, a, b, e, phrase in cands:
            if any(j in taken for j in range(a, b)):
                continue
            taken.update(range(a, b))
            out.append({"text": phrase, "key": e["key"], "name": e["surface"], "kind": e["kind"], "score": round(score, 3)})
        seen, uniq = set(), []
        for o in out:
            if o["key"] not in seen:
                seen.add(o["key"])
                uniq.append(o)
        return uniq
