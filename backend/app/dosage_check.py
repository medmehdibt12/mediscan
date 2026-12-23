"""Contrôle du dosage (force : « 850 mg ») lu par l'OCR, indépendant du modèle.

Pourquoi : la confiance d'un moteur OCR ne distingue pas les dosages faux des dosages justes (mesuré sur les
résultats Colab : pour attraper 7 doses fausses sur 389 lignes, il fallait signaler 89 % des lignes). Ici on compare
le dosage lu aux dosages CONNUS du médicament, issus de sources officielles ou curées :

  - le catalogue MediScan (`data/drugs/drugs_v1.csv`, curé) ;
  - le répertoire ANMPS (`data/tunisia/anmps_generiques_2024.csv`, officiel).

Les noms du lexique OCR (`data/lexique/ocr_v2.csv`) ne servent PAS de référence : leurs dosages sont tirés au hasard par
`build_extra_drugs.py` (utile pour apprendre à lire, faux médicalement).

Le résultat ne confirme jamais une dose : il dit seulement « cohérente avec un dosage connu », « incohérente » (à faire
vérifier, avec la correction probable) ou « non vérifiable » (aucune référence). Rien n'est corrigé automatiquement."""
import csv
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from rapidfuzz.distance import Levenshtein

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "data" / "drugs" / "drugs_v1.csv"
ANMPS = ROOT / "data" / "tunisia" / "anmps_generiques_2024.csv"

COHERENTE, INCOHERENTE, NON_VERIFIABLE = "coherente", "incoherente", "non_verifiable"

# nombre + unité de force. Le nombre peut contenir un séparateur décimal ; « 3 50mg » (espace parasite) donne 50.
# Un signe collé devant le nombre (« &75 mg » pour 875 mg) est un chiffre mal lu : le nombre est incomplet, on ne le retient pas.
# « m9 » et « mq » sont des « mg » mal lus, sans ambiguïté ; « 3 9 » pour « 3 g » reste non lu (9 peut être un chiffre).
STRENGTH_RE = re.compile(r"(?<![\d.,&§$€£#@%*?~])(\d+(?:[.,]\d+)?)\s*(m[g9q]|µg|μg|mcg|ug|g|ui|u\.i\.?)(?!\w)", re.I)
_TO_MG = {"mg": 1.0, "m9": 1.0, "mq": 1.0, "g": 1000.0, "µg": 0.001, "μg": 0.001, "mcg": 0.001, "ug": 0.001}


def _fold(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


def _key(name) -> str:
    """Nom de marque sans dosage : « Glucophage 850mg » -> « glucophage »."""
    toks = []
    for t in str(name or "").split():
        if t[:1].isdigit():
            break
        toks.append(t)
    return _fold(" ".join(toks) if toks else name)


def _canon(value: str, unit: str) -> tuple[str, float]:
    """(famille, valeur) : les masses sont ramenées en mg, les UI restent à part."""
    v = float(value.replace(",", "."))
    u = unit.lower().replace(".", "")
    if u in _TO_MG:
        return "mg", round(v * _TO_MG[u], 6)
    return "ui", round(v, 6)


def parse_strengths(text) -> list[tuple[str, float]]:
    """Tous les dosages écrits dans un texte, dans l'ordre. Le mu grec (Μ, μ) vaut « micro » : 100 μg n'est pas 100 mg."""
    t = str(text or "").replace("Μ", "µ").replace("μ", "µ")
    return [_canon(m.group(1), m.group(2)) for m in STRENGTH_RE.finditer(t)]


def _fmt(s: tuple[str, float]) -> str:
    fam, v = s
    if fam == "ui":
        return f"{v:g} UI"
    return f"{v / 1000:g} g" if v >= 1000 and v % 1000 == 0 else f"{v:g} mg"


@dataclass
class DoseCheck:
    status: str
    lu: str | None = None
    connus: list[str] = field(default_factory=list)
    suggestion: str | None = None
    reference: str | None = None       # d'où viennent les dosages connus : produit ou substance
    note: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class StrengthIndex:
    """Dosages connus par nom de marque et par substance."""

    def __init__(self):
        self.brand: dict[str, set] = {}
        self.dci: dict[str, set] = {}

    def add(self, brand, dci, strength_text):
        found = set(parse_strengths(strength_text))
        if not found:
            return
        for idx, k in ((self.brand, _key(brand)), (self.dci, _fold(dci))):
            if k:
                idx.setdefault(k, set()).update(found)

    @classmethod
    def load(cls, catalogue: Path = CATALOGUE, anmps: Path = ANMPS) -> "StrengthIndex":
        ix = cls()
        for path, brand_col, dci_col, str_col in ((catalogue, "brand_name", "dci", "strength"),
                                                  (anmps, "brand", "dci", "strength")):
            if not path.exists():
                continue
            with open(path, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    ix.add(r.get(brand_col), r.get(dci_col), r.get(str_col))
        return ix

    def known(self, name, dci=None):
        """(dosages connus, référence). Le niveau produit prime ; à défaut, la substance (donc moins précis)."""
        k = _key(name)
        if k in self.brand:
            # un « produit » nommé comme sa substance (Prednisolone, Paracétamol) : tous les dosages de la substance comptent
            return self.brand[k] | self.dci.get(k, set()), "produit"
        for cand in (dci, k, _fold(name)):
            c = _fold(cand)
            if c and c in self.dci:
                return self.dci[c], "substance"
        return set(), None


_INDEX: StrengthIndex | None = None


def index() -> StrengthIndex:
    global _INDEX
    if _INDEX is None:
        _INDEX = StrengthIndex.load()
    return _INDEX


def reset_index():
    """Pour les tests, ou après un import de nouvelles sources."""
    global _INDEX
    _INDEX = None


def _nearest(lu: tuple[str, float], connus: set) -> tuple[str, float] | None:
    """Dosage connu à une seule erreur de lecture près (un chiffre lu en trop, en moins ou changé), s'il est unique."""
    digits = lambda s: re.sub(r"\D", "", f"{s[1]:g}")
    cands = [c for c in connus if c[0] == lu[0] and Levenshtein.distance(digits(lu), digits(c)) <= 1]
    return cands[0] if len(cands) == 1 else None


def _unite_confondue(lu: tuple[str, float], connus: set) -> tuple[str, float] | None:
    """Même nombre, unité mille fois trop grande : « 100 mg » lu alors que le produit existe à 100 µg."""
    if lu[0] != "mg":
        return None
    return next((c for c in connus if c[0] == "mg" and abs(c[1] * 1000 - lu[1]) < 1e-6), None)


def check(name, text, dci=None, ix: StrengthIndex | None = None) -> DoseCheck:
    """`name` : nom reconnu (ou lu) ; `text` : texte OCR de la ligne ; `dci` : substance si on la connaît."""
    ix = ix or index()
    lus = parse_strengths(text)
    if not lus:
        return DoseCheck(NON_VERIFIABLE, note="Aucun dosage lu sur la ligne.")
    connus, ref = ix.known(name, dci)
    lu = lus[0]
    if not connus:
        return DoseCheck(NON_VERIFIABLE, lu=_fmt(lu), note="Aucun dosage de référence pour ce médicament : à vérifier à la main.")
    liste = sorted(connus, key=lambda s: s[1])
    base = dict(lu=_fmt(lu), connus=[_fmt(s) for s in liste], reference=ref)
    if lu in connus:
        return DoseCheck(COHERENTE, **base)
    micro = _unite_confondue(lu, connus)
    proche = None if micro else _nearest(lu, connus)
    sugg = f"{lu[1]:g} µg" if micro else _fmt(proche) if proche else None
    ou = "ce produit" if ref == "produit" else "cette substance"
    note = f"Dosage lu {base['lu']} absent des dosages connus pour {ou} ({', '.join(base['connus'])})."
    if sugg:
        note += f" Lecture probable : {sugg}."
    if micro:
        note += " Attention, mg et µg : une erreur d'unité multiplie la dose par 1000."
    return DoseCheck(INCOHERENTE, suggestion=sugg, note=note + " Vérifiez sur l'ordonnance.", **base)


def check_readings(name, texts, dci=None, ix: StrengthIndex | None = None) -> DoseCheck:
    """Plusieurs lectures de la même ligne (deux moteurs OCR). Prudent : si UNE lecture est incohérente, le résultat est
    « incohérente » (deux moteurs qui ne lisent pas le même dosage, c'est à vérifier) ; sinon « cohérente » si une lecture
    l'est ; sinon « non vérifiable »."""
    res = [check(name, t, dci, ix) for t in texts if t]
    for status in (INCOHERENTE, COHERENTE):
        for r in res:
            if r.status == status:
                return r
    return res[0] if res else DoseCheck(NON_VERIFIABLE, note="Aucun texte lu.")
