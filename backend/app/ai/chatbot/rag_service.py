"""Récupération (RAG) : BM25 en Python pur sur la base interne MediScan.

Sources interrogées : médicaments, interactions documentées, médicaments CONFIRMÉS de l'utilisateur, et les fichiers
Markdown de data/reference/ (documents de référence approuvés, à fournir). Les embeddings / pgvector sont une
amélioration possible (voir docs/ROADMAP.md) : BM25 suffit pour ce corpus restreint et reste vérifiable."""
import math
import re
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
    def __init__(self, docs: list[Doc], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.tf = [Counter(tokens(d.text)) for d in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(docs)) if docs else 0.0
        df = Counter(t for c in self.tf for t in c)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 6) -> list[tuple[float, Doc]]:
        q = tokens(query)
        scored = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in q:
                f = self.tf[i].get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s > 0:
                scored.append((s, d))
        scored.sort(key=lambda x: -x[0])
        return scored[:k]


def build_corpus(db: Session, user: models.User) -> list[Doc]:
    docs: list[Doc] = []
    for m in db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all():
        txt = f"mon traitement confirmé ordonnance {m.drug_name} {m.dci} dose {m.dose or 'non précisée'} fréquence {m.frequence or 'non précisée'} durée {m.duree or 'non précisée'}"
        docs.append(Doc(f"verified:{m.id}", "verified", "Votre traitement confirmé", txt,
                        {"drug_name": m.drug_name, "dci": m.dci, "dose": m.dose, "frequence": m.frequence, "duree": m.duree}))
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


def retrieve(db: Session, user: models.User, query: str, k: int = 6) -> list[Doc]:
    docs = build_corpus(db, user)
    return [d for _, d in BM25(docs).search(query, k)]
