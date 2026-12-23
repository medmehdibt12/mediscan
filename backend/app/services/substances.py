"""Retrouver les substances d'un produit absent du catalogue vérifié (BDPM, ANMPS, compléments déclarés, composition saisie).

But : contrôler les interactions PAR SUBSTANCE, sans rien inventer.
- `canonique` ne renvoie une substance que si, une fois le sel retiré, le nom est EXACTEMENT celui d'une substance connue ;
- « clavulanate de potassium » ou « losartan potassique » ne deviennent jamais « potassium » : ce sont des sels ;
- si une même marque a plusieurs compositions officielles et que le dosage ne tranche pas, le produit reste non vérifié."""
import re

from sqlalchemy.orm import Session

from .. import models
from ..extraction import brand_key, norm
from ..models_knowledge import USABLE
from ..rules import load_complements, load_data
from . import products
from .catalog import fold

_SELS = ("chlorhydrate|dichlorhydrate|bromhydrate|bromohydrate|maleate|fumarate|tartrate|besilate|mesilate|sulfate|hydrogenosulfate|phosphate|acetate|"
         "citrate|lactate|nitrate|succinate|dipropionate|propionate|gluconate|metasulfobenzoate|metasulphobenzoate")
_AVANT = re.compile(rf"^(?:{_SELS})\s+(?:de\s+|d\s*['’]\s*|d\s+)")
_FINS = {"sodique", "disodique", "monosodique", "potassique", "magnesique", "calcique", "sodium", "potassium", "magnesium", "calcium", "arginine", "anhydre",
         "monohydrate", "monohydratee", "dihydrate", "dihydratee", "trihydrate", "trihydratee", "hemihydrate", "hemihydratee", "pentahydrate", "base",
         "erbumine", "cilexetil", "medoxomil", "axetil", "tert-butylamine", "micronise", "micronisee", "poatassique", "soqidue", *_SELS.split("|")}
# fautes présentes telles quelles dans le répertoire officiel tunisien
_ORTHO = {"esomeprasole": "esomeprazole", "glimeperide": "glimepiride", "diclofenacsodique": "diclofenac"}
_ANIONS = (r"chlorure|gluconate|carbonate|hydrogenocarbonate|sulfate|citrate|glycerophosphate|gluconolactate|lactate|pidolate|fumarate|bisglycinate|"
           r"picolinate|aspartate|glutamate|ascorbate|phosphate|malate|succinate|hydroxyde|tartrate|saccharate")
_MINERAUX = {"calcium": "calcium", "zinc": "zinc", "potassium": "potassium", "fer": "fer", "ferreux": "fer", "ferrique": "fer"}
_VITA_A = {"vitamine a", "retinol", "palmitate de retinol", "acetate de retinol", "acetate de retinyle", "palmitate de retinyle"}


def _plat(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[()\[\].]", " ", fold(s).replace("’", "'"))).strip(" ,;:-")


def connues() -> dict[str, str]:
    """{nom sans accents: nom} des substances du catalogue et de la table d'interactions."""
    by_name, _, avec = load_data()
    return {fold(d): d for d in {r["dci"] for r in by_name.values()} | set(avec) | {s for p in load_complements() for s in p}}


def canonique(nom: str, table: dict[str, str] | None = None) -> str | None:
    table = table or connues()
    brut = _plat(nom)
    if not brut:
        return None
    if brut in _VITA_A:
        return "vitamine a"
    m = re.fullmatch(rf"(?:(?:{_ANIONS})\s+(?:de\s+)?)?({'|'.join(_MINERAUX)})(?:\s+(?:{_ANIONS})(?:\s+de)?)?(?:\s+(?:anhydre|\w+hydrate))?", brut)
    if m:
        return _MINERAUX[m.group(1)]
    # sel écrit entre parenthèses : « AMLODIPINE (BÉSILATE D') »
    n = _plat(re.sub(r"\(.*?\)", " ", fold(nom))) or brut
    n = _AVANT.sub("", n)
    mots = n.split()
    while mots:
        cle = " ".join(mots)
        cle = _ORTHO.get(cle, cle)
        if cle in table:
            return table[cle]
        if mots[-1] not in _FINS:
            return None
        mots.pop()
    return None


def decouper(composition: str | None) -> list[str]:
    """Composition écrite -> noms séparés (« + », « / », « ; », virgule, retour à la ligne ; pas la virgule décimale)."""
    s = re.sub(r"\([^)]*\d[^)]*\)", " ", str(composition or ""))                 # « (500 mg) »
    parts = re.split(r"\s*(?:\+|/|;|\n|,(?!\d)|\s[–-]\s)\s*", s)
    parts = [re.sub(r"\s*\d+(?:[.,]\d+)?\s*(?:mg|g|µg|mcg|ug|ml|ui|%)\b.*$", "", p, flags=re.I).strip(" .:") for p in parts]
    return [p for p in parts if len(p) >= 3]


def _bilan(noms: list[str], origine: str) -> dict:
    table, ok, ko = connues(), [], []
    for n in noms:
        c = canonique(n, table)
        if c and c not in ok:
            ok.append(c)
        elif not c and n.lower() not in ko:
            ko.append(n.lower())
    return {"substances": ok, "sans_donnees": ko, "origine": origine}


def _officiel(db: Session, nom: str) -> dict | None:
    """Composition d'une marque dans les répertoires officiels importés. None si la marque est absente ou ambiguë."""
    k = norm(brand_key(nom))
    premier = fold(nom).split()[0] if fold(nom).split() else ""
    if len(k) < 4 or len(premier) < 3:
        return None
    rows = (db.query(models.Product.id, models.Product.name, models.RefSource.code)
            .join(models.RefSource, models.RefSource.id == models.Product.source_id)
            .filter(models.Product.key.like(premier.replace("%", "").replace("_", "") + "%"), models.Product.validation_status.in_(USABLE),
                    models.RefSource.code != "mediscan_catalog").all())
    rows = [r for r in rows if norm(brand_key(r.name)) == k]
    if not rows:
        return None
    comps: dict[int, set] = {}
    for pid, n in db.query(models.ProductComponent.product_id, models.ProductComponent.name).filter(
            models.ProductComponent.product_id.in_([r.id for r in rows][:900]), models.ProductComponent.role == "active"):
        comps.setdefault(pid, set()).add(n)
    chiffres = re.findall(r"\d+(?:[.,]\d+)?", nom)
    for choix in (rows, [r for r in rows if chiffres and chiffres[0] in re.findall(r"\d+(?:[.,]\d+)?", r.name)]):
        listes = {}
        for r in choix:
            if comps.get(r.id):
                b = _bilan(sorted(comps[r.id]), "répertoire tunisien ANMPS" if r.code.startswith("anmps") else "base officielle française BDPM")
                # deux sels d'une même substance = même composition ; une substance inconnue compte aussi (associations différentes)
                listes.setdefault((frozenset(b["substances"]), len(b["sans_donnees"])), b)
        if len(listes) == 1:
            return next(iter(listes.values()))
    return None


def du_medicament(db: Session, med: models.UserMedication) -> dict | None:
    """Substances d'un médicament personnel, avec leur origine. None = composition inconnue : produit non vérifié."""
    prod = db.query(models.UserProduct).filter_by(user_id=med.user_id, key=products.make_key(med.drug_name)).first()
    if prod is not None and prod.source.startswith("complalim:"):
        s = db.query(models.Supplement).filter_by(ref=prod.source).first()
        if s is not None and s.actives:
            return {"substances": list(s.substances or []), "sans_donnees": [], "origine": "déclaration officielle du complément (Compl'Alim)",
                    "complement": True}
    compo = prod.composition if prod is not None else None
    if not compo and fold(med.dci) != fold(med.drug_name):
        compo = med.dci
    if compo:
        return _bilan(decouper(compo), "composition enregistrée avec ce produit")
    return _officiel(db, med.drug_name)


def etat(info: dict | None) -> str:
    """substance = toutes les substances ont des données ; partiel = une partie ; aucun = rien n'a pu être contrôlé."""
    avec = load_data()[2]
    if not info or not (info["substances"] if info.get("complement") else any(s in avec for s in info["substances"])):
        return "aucun"
    return "partiel" if info["sans_donnees"] or info.get("complement") or any(s not in avec for s in info["substances"]) else "substance"


# ---------- Compléments alimentaires : ingrédients suivis ----------

_SUIVIS = {
    "millepertuis": re.compile(r"\bhypericum perforatum\b|\bmillepertuis\b"),
    "potassium": re.compile(r"\bpotassium\b"), "calcium": re.compile(r"\bcalcium\b"), "zinc": re.compile(r"\bzinc\b"),
    "fer": re.compile(r"\bfer\b|\bferreux\b|\bferrique\b"),
    "vitamine a": re.compile(r"\bvitamine a\b|\bretinol\b|\bretinyle?\b"),
}
# présence négligeable du minéral : il ne sert qu'à porter la vitamine, l'iode ou le folate
_IGNORES = re.compile(r"\biodure\b|\bpantothenate\b|\bfolate\b|\bfolinate\b|\bmethylfolate\b|\bselenate\b|\bbeta.?carotene\b")


def suivis_dans(noms: list[str]) -> list[str]:
    """Ingrédients d'un complément pour lesquels une interaction officielle est connue (voir rules.SUIVIS_COMPLEMENTS)."""
    plats = [_plat(n) for n in noms]
    return [s for s, motif in _SUIVIS.items() if any(motif.search(p) and not _IGNORES.search(p) for p in plats)]
