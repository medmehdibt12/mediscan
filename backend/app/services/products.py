"""Produits personnels : tout ce qui est lu sur une ordonnance mais absent du catalogue (médicament non référencé, complément
alimentaire, parapharmacie). Enregistrés PAR UTILISATEUR, jamais partagés avec les autres, jamais présentés comme vérifiés."""
import re
import unicodedata

from fastapi import HTTPException
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from .. import models

CATEGORIES = {"medicament": "Médicament", "complement_alimentaire": "Complément alimentaire",
              "parapharmacie": "Parapharmacie", "autre": "Autre"}
MAX_PER_USER = 300
NOT_VERIFIED = ("Produit personnel : absent de la base de MediScan, ses interactions et ses doses maximales n'ont PAS été vérifiées. "
                "Demandez conseil à un pharmacien.")


NOT_VERIFIED_OFFICIAL = ("Composition reprise de la déclaration officielle. Seuls quelques ingrédients sont contrôlés avec vos médicaments ; "
                         "les doses n'ont PAS été vérifiées. Demandez conseil à un pharmacien.")


def make_key(name: str) -> str:
    s = unicodedata.normalize("NFD", (name or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def clean_name(name: str | None) -> str:
    n = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f<>]", " ", name or "")).strip()
    if len(n) < 2 or len(make_key(n)) < 2:
        raise HTTPException(422, "Nom de produit trop court.")
    if len(n) > 120:
        raise HTTPException(422, "Nom de produit trop long (120 caractères au plus).")
    return n


def _opt(v, n):
    v = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f<>]", " ", v or "")).strip()
    return v[:n] or None


def list_products(db: Session, user: models.User) -> list[models.UserProduct]:
    return db.query(models.UserProduct).filter_by(user_id=user.id).order_by(models.UserProduct.name).all()


def get_product(db: Session, user: models.User, name: str | None) -> models.UserProduct | None:
    key = make_key(name or "")
    if not key:
        return None
    return db.query(models.UserProduct).filter_by(user_id=user.id, key=key).first()


def create_product(db: Session, user: models.User, name: str, category: str = "autre", composition: str | None = None,
                   form: str | None = None, source: str = "saisie") -> models.UserProduct:
    """Crée le produit, ou renvoie celui qui existe déjà sous ce nom (sans rien modifier)."""
    name = clean_name(name)
    if category not in CATEGORIES:
        raise HTTPException(422, f"Catégorie inconnue : {', '.join(CATEGORIES)}.")
    existing = get_product(db, user, name)
    if existing:
        return existing
    if db.query(models.UserProduct).filter_by(user_id=user.id).count() >= MAX_PER_USER:
        raise HTTPException(409, f"Limite de {MAX_PER_USER} produits personnels atteinte.")
    p = models.UserProduct(user_id=user.id, name=name, key=make_key(name), category=category,
                           composition=_opt(composition, 255), form=_opt(form, 100), source=source)
    db.add(p)
    db.flush()
    return p


def serialize(p: models.UserProduct) -> dict:
    officiel = p.source.startswith("complalim:")
    return {"id": p.id, "officiel": officiel, "name": p.name, "category": p.category, "category_label": CATEGORIES.get(p.category, "Autre"),
            "composition": p.composition, "form": p.form, "source": p.source, "verifie": False,
            "avertissement": NOT_VERIFIED_OFFICIAL if officiel else NOT_VERIFIED}


def annotate_items(db: Session, user: models.User, items: list[dict]) -> None:
    """Rapproche les médicaments non reconnus d'un scan des produits déjà enregistrés par l'utilisateur.
    Nom lu IDENTIQUE (accents/casse près) à un produit enregistré -> proposé comme valeur « incertaine » (à valider d'un clic) ;
    nom proche (>= 85 %) -> simple proposition. Rien n'est jamais confirmé ici."""
    mine = list_products(db, user)
    if not mine:
        return
    for it in items:
        nom = it["fields"]["nom"]
        if nom["status"] not in ("missing", "to_choose", "hors_base") or it.get("nom"):
            continue
        reads = [h for h in [*(it.get("hints") or []), it.get("nom_lu")] if h]
        exact, near = None, []
        for p in mine:
            best = max((fuzz.ratio(p.key, make_key(h)) for h in reads), default=0)
            if best >= 99.9:
                exact = p
            elif best >= 85:
                near.append((best, p))
        cands = [{"name": p.name, "score": round(float(b), 1), "engines": [], "perso": True}
                 for b, p in sorted(near, key=lambda x: -x[0])]
        if exact is not None:
            it["nom"], it["score"] = exact.name, 100.0
            it["fields"]["nom"] = {**nom, "value": exact.name, "normalized": exact.name, "status": "uncertain", "confidence": 0.7,
                                   "source": "mes produits"}
            it["note"] = " ".join(x for x in (f"« {exact.name} » est dans vos produits personnels (non vérifié).", it.get("note")) if x)
            cands.insert(0, {"name": exact.name, "score": 100.0, "engines": [], "perso": True})
        if cands:
            it["candidates"] = (cands + [c for c in it.get("candidates", []) if c["name"] not in {x["name"] for x in cands}])[:6]
