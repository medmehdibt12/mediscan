"""Récupération (RAG) : BM25 en Python pur (index inversé en cache) sur la base interne MediScan.

Sources interrogées : médicaments, interactions documentées, médicaments CONFIRMÉS de l'utilisateur, et les fichiers
Markdown de data/reference/ (documents de référence approuvés, à fournir). Les embeddings / pgvector sont une
amélioration possible (voir docs/ROADMAP.md) : BM25 suffit pour ce corpus restreint et reste vérifiable."""
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from ... import models
from ...services.catalog import fold

REFERENCE_DIR = Path(__file__).resolve().parents[4] / "data" / "reference"
STOP = {"le", "la", "les", "un", "une", "des", "de", "du", "et", "ou", "en", "est", "que", "qui", "quoi", "pour", "par",
        "sur", "dans", "avec", "mon", "ma", "mes", "je", "il", "elle", "ce", "cet", "cette", "ces", "au", "aux", "d", "l",
        "qu", "a", "y", "ne", "pas", "plus", "se", "sa", "son", "ses", "the", "of", "is", "what", "and"}


def tokens(text: str) -> list[str]:
    out = []
    for w in re.split(r"[^a-z0-9]+", fold(text)):
        if len(w) < 2 or w in STOP:
            continue
        out.append(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


@dataclass
class Doc:
    id: str
    kind: str            # verified | drug | interaction | reference
    label: str           # nom lisible de la source, montré à l'utilisateur
    text: str
    meta: dict = field(default_factory=dict)


class BM25:
    """BM25 avec index inversé : une requête ne parcourt que les documents qui contiennent ses termes."""

    def __init__(self, docs: list[Doc], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.len: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for i, d in enumerate(docs):
            tf = Counter(tokens(d.text))
            self.len.append(sum(tf.values()))
            for t, f in tf.items():
                self.postings.setdefault(t, []).append((i, f))
        self.avg = (sum(self.len) / len(docs)) if docs else 0.0
        n = len(docs)
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def _term(self, t: str, f: int, length: int) -> float:
        idf = self.idf.get(t)
        if idf is None:                      # terme absent du corpus : poids d'un terme rare
            idf = math.log(1 + (len(self.docs) + 0.5) / 0.5)
        avg = self.avg or 1.0
        return idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / avg))

    def search(self, query: str, k: int = 6, extra: list[Doc] | None = None) -> list[tuple[float, Doc]]:
        """`extra` : documents propres à l'utilisateur, notés avec les statistiques (idf) du corpus partagé."""
        q = tokens(query)
        scores: dict[int, float] = {}
        for t in set(q):
            for i, f in self.postings.get(t, ()):
                scores[i] = scores.get(i, 0.0) + self._term(t, f, self.len[i])
        scored = [(s, self.docs[i]) for i, s in scores.items()]
        for d in extra or ():
            tf = Counter(tokens(d.text))
            length = sum(tf.values())
            s = sum(self._term(t, tf[t], length) for t in set(q) if t in tf)
            if s > 0:
                scored.append((s, d))
        scored.sort(key=lambda x: -x[0])
        return scored[:k]


def user_docs(db: Session, user: models.User) -> list[Doc]:
    docs: list[Doc] = []
    for m in db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all():
        txt = f"mon traitement confirmé ordonnance {m.drug_name} {m.dci} dose {m.dose or 'non précisée'} fréquence {m.frequence or 'non précisée'} durée {m.duree or 'non précisée'}"
        docs.append(Doc(f"verified:{m.id}", "verified", "Votre traitement confirmé", txt,
                        {"drug_name": m.drug_name, "dci": m.dci, "dose": m.dose, "frequence": m.frequence, "duree": m.duree}))
    return docs


def _shared_docs(db: Session) -> list[Doc]:
    docs: list[Doc] = []
    for d in db.query(models.Drug).all():
        txt = f"{d.brand_name} {d.dci} {d.strength or ''} {d.form or ''} classe {d.therapeutic_class or ''}"
        docs.append(Doc(f"drug:{d.id}", "drug", "Base médicaments MediScan", txt,
                        {"drug_name": d.brand_name, "dci": d.dci, "strength": d.strength, "form": d.form,
                         "therapeutic_class": d.therapeutic_class, "max_daily_mg": d.max_daily_mg}))
    for r in db.query(models.Interaction).all():
        src = "DDInter (via base MediScan)" if "DDInter" in r.message else "Base interactions MediScan"
        docs.append(Doc(f"interaction:{r.id}", "interaction", src,
                        f"interaction {r.dci_a} {r.dci_b} gravité {r.severity} {r.message}",
                        {"dci_a": r.dci_a, "dci_b": r.dci_b, "severity": r.severity, "message": r.message}))
    if REFERENCE_DIR.exists():
        for f in sorted(REFERENCE_DIR.glob("*.md")):
            for n, para in enumerate(p.strip() for p in f.read_text(encoding="utf-8").split("\n\n") if p.strip()):
                docs.append(Doc(f"reference:{f.stem}:{n}", "reference", f"Référence : {f.name}", para, {"file": f.name}))
    return docs


# --- index partagé (médicaments, interactions, références) : construit une fois, reconstruit si la base change ---
_lock = threading.Lock()
_cache: dict = {"key": None, "index": None}


def _fingerprint(db: Session) -> tuple:
    from sqlalchemy import func
    d = db.query(func.count(models.Drug.id), func.max(models.Drug.id)).one()
    i = db.query(func.count(models.Interaction.id), func.max(models.Interaction.id)).one()
    return (id(db.get_bind()), tuple(d), tuple(i))


def invalidate() -> None:
    with _lock:
        _cache["key"] = None


def shared_index(db: Session) -> BM25:
    key = _fingerprint(db)
    with _lock:
        if _cache["key"] == key and _cache["index"] is not None:
            return _cache["index"]
    index = BM25(_shared_docs(db))
    with _lock:
        _cache["key"], _cache["index"] = key, index
    return index


def interactions_among(db: Session, dcis: set[str], both: bool = True) -> list[Doc]:
    wanted = {d.strip().lower() for d in dcis}
    out = []
    for d in shared_index(db).docs:
        if d.kind != "interaction":
            continue
        a, b = d.meta["dci_a"].strip().lower(), d.meta["dci_b"].strip().lower()
        if (a in wanted and b in wanted) if both else (a in wanted or b in wanted):
            out.append(d)
    return out


def build_corpus(db: Session, user: models.User) -> list[Doc]:
    return user_docs(db, user) + list(shared_index(db).docs)


def retrieve(db: Session, user: models.User, query: str, k: int = 6, mine: list[Doc] | None = None) -> list[Doc]:
    extra = mine if mine is not None else user_docs(db, user)
    return [d for _, d in shared_index(db).search(query, k, extra=extra)]
