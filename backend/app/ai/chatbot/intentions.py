"""Intention d'un message de conversation (saluer, demander de l'aide, retrouver une ordonnance…), en français, arabe et darija.

Petit classifieur local (n-grammes de lettres + régression logistique) entraîné en mémoire au premier message sur les exemples de
`intentions.tsv`. Les n-grammes de lettres absorbent les variantes d'écriture (« nal9a », « nalka », « nel9a »). Sous le seuil de confiance,
l'intention est None et l'assistant le dit au lieu de deviner. Les exemples ont été rédigés pour MediScan, pas recueillis auprès d'utilisateurs."""
import re
import threading
from pathlib import Path

from . import langues

EXEMPLES = Path(__file__).with_name("intentions.tsv")
SEUIL, SEUIL_COURT = 0.34, 0.45      # réglés sur tests/data/chat_intentions_reglage.tsv
_verrou, _modele = threading.Lock(), {}


def exemples() -> list[tuple[str, str]]:
    out = []
    for ligne in EXEMPLES.read_text(encoding="utf-8").splitlines():
        if ligne.strip():
            intention, phrases = ligne.split("\t")
            out += [(intention, preparer(p)) for p in phrases.split("|")]
    return out


def preparer(texte: str) -> str:
    """Texte normalisé, ponctuation retirée ; chiffres-lettres de la darija ramenés à une lettre (« 9 » et « k » se valent)."""
    t = re.sub(r"[^\w\s]", " ", langues.normaliser(texte))
    t = re.sub(r"(?<=[a-z])[9q](?=\w|$)|(?<!\w)[9q](?=[a-z])", "k", t)
    t = re.sub(r"(?<=[a-z])7(?=\w|$)|(?<!\w)7(?=[a-z])", "h", t).replace("5", "kh") if re.search(r"[a-z]", t) else t
    return re.sub(r"\s+", " ", t).strip()


def _charger():
    with _verrou:
        if "clf" not in _modele:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import FeatureUnion, make_pipeline
            y, x = zip(*exemples())
            _modele["clf"] = make_pipeline(
                FeatureUnion([("lettres", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
                              ("mots", TfidfVectorizer(token_pattern=r"\w+", ngram_range=(1, 2), sublinear_tf=True))]),
                LogisticRegression(C=30, class_weight="balanced", max_iter=2000)).fit(x, y)
        return _modele["clf"]


def classer(texte: str) -> tuple[str | None, float]:
    """(intention ou None, confiance)."""
    t = preparer(texte)
    if not t:
        return None, 0.0
    try:
        clf = _charger()
    except ImportError:                     # scikit-learn absent : les règles et la recherche documentaire continuent de répondre
        return None, 0.0
    p = clf.predict_proba([t])[0]
    i = int(p.argmax())
    seuil = SEUIL_COURT if len(t.split()) <= 2 else SEUIL
    return (str(clf.classes_[i]) if p[i] >= seuil else None), float(p[i])
