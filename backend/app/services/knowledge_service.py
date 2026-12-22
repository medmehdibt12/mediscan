"""Base de connaissances : sources, substances, produits, familles. Rien n'y est inventé.

`sync_from_catalog` reprend les données DÉJÀ présentes dans MediScan (catalogue de médicaments, classes, interactions DDInter,
table de correspondance DCI français / anglais) vers le schéma avec provenance. Elle ne crée aucune information nouvelle :
le pays n'est pas renseigné (le dépôt n'en documente pas), les excipients et les indications sont absents."""
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from .. import models
from ..models_knowledge import IMPORTED, USABLE
from .catalog import fold

ROOT = Path(__file__).resolve().parents[3]

# Sources connues. La fiabilité décrit la nature de la source, pas une garantie sur chaque donnée.
SOURCES = {
    "mediscan_catalog": dict(name="Catalogue MediScan (drugs_v1.csv)", reliability="curated", country=None,
                             notes="Catalogue constitué dans le projet ; l'origine ligne par ligne n'est pas documentée."),
    "ddinter": dict(name="DDInter (base ouverte d'interactions médicamenteuses)", reliability="curated", country=None,
                    url="https://ddinter.scbdd.com/", notes="Niveaux de gravité repris tels quels (major, moderate, minor)."),
    "bdpm": dict(name="BDPM (Base de Données Publique des Médicaments, France)", reliability="official", country="FR",
                 url="https://base-donnees-publique.medicaments.gouv.fr/"),
    "anmps_generiques_2024": dict(name="ANMPS Tunisie — Répertoire des médicaments génériques (janvier 2024)", reliability="official", country="TN",
                                  notes="Spécialités génériques enregistrées en Tunisie jusqu'au 31/12/2023. Seuls les excipients à effet notoire sont listés."),
    "user_proposal": dict(name="Proposition d'un utilisateur validée par un relecteur", reliability="community", country=None),
}


# Sources qui ne listent qu'une partie des excipients (par ex. « à effet notoire ») : l'absence d'un excipient n'y prouve rien.
EXCIPIENTS_PARTIAL: set[str] = {"anmps_generiques_2024"}


def key(s) -> str:
    """Clé de comparaison : sans accents, minuscules, espaces simplifiés."""
    return re.sub(r"\s+", " ", fold(s)).strip()


def ensure_source(db: Session, code: str, **fields) -> models.RefSource:
    src = db.query(models.RefSource).filter_by(code=code).one_or_none()
    if src:
        return src
    spec = {**SOURCES.get(code, {"name": code}), **fields}
    src = models.RefSource(code=code, **spec)
    db.add(src)
    db.flush()
    return src


def source_dict(db: Session, source_id: int | None, cache: dict | None = None) -> dict | None:
    if source_id is None:
        return None
    cache = cache if cache is not None else {}
    if source_id not in cache:
        s = db.get(models.RefSource, source_id)
        cache[source_id] = {"code": s.code, "name": s.name, "url": s.url, "reliability": s.reliability, "country": s.country} if s else None
    return cache[source_id]


def provenance(db: Session, row, cache: dict | None = None) -> dict:
    """Provenance d'une ligne, telle qu'affichée à l'utilisateur."""
    return {"source": source_dict(db, row.source_id, cache), "external_id": row.external_id,
            "fetched_at": row.fetched_at.isoformat(timespec="seconds") if row.fetched_at else None,
            "source_updated_at": row.source_updated_at.isoformat(timespec="seconds") if row.source_updated_at else None,
            "country": row.country, "reliability": row.reliability, "validation_status": row.validation_status}


def get_or_create_substance(db: Session, name: str, source: models.RefSource, name_en: str | None = None) -> models.Substance:
    k = key(name)
    sub = db.query(models.Substance).filter_by(key=k).one_or_none()
    if sub:
        if name_en and not sub.name_en:
            sub.name_en = name_en
        return sub
    sub = models.Substance(key=k, name=name.strip(), name_en=name_en, source_id=source.id, reliability=source.reliability,
                           validation_status=IMPORTED, fetched_at=datetime.now())
    db.add(sub)
    db.flush()
    return sub


def add_alias(db: Session, sub: models.Substance, alias: str, lang: str | None, source: models.RefSource) -> None:
    ak = key(alias)
    if ak == sub.key or db.query(models.SubstanceAlias).filter_by(substance_id=sub.id, alias_key=ak).first():
        return
    db.add(models.SubstanceAlias(substance_id=sub.id, alias=alias.strip(), alias_key=ak, lang=lang, source_id=source.id))


def _family(db: Session, name: str, kind: str, source: models.RefSource) -> models.SubstanceFamily:
    k = key(name)
    fam = db.query(models.SubstanceFamily).filter_by(key=k).one_or_none()
    if not fam:
        fam = models.SubstanceFamily(key=k, name=name.strip(), kind=kind, source_id=source.id, reliability=source.reliability,
                                     validation_status=IMPORTED, fetched_at=datetime.now())
        db.add(fam)
        db.flush()
    return fam


def _level(sev: str) -> str:
    return {"majeure": "major", "modérée": "moderate", "mineure": "minor"}.get(sev, "insufficient")


def sync_from_catalog(db: Session) -> dict:
    """Idempotente : relancer ne crée aucun doublon. Retourne les compteurs créés."""
    created = {"substances": 0, "products": 0, "families": 0, "interactions": 0, "aliases": 0}
    cat = ensure_source(db, "mediscan_catalog")
    dd = ensure_source(db, "ddinter")
    n_sub0 = db.query(models.Substance).count()

    # substances et familles thérapeutiques à partir du catalogue
    drugs = db.query(models.Drug).all()
    members = {(f, s_) for f, s_ in db.query(models.FamilyMember.family_id, models.FamilyMember.substance_id).all()}
    for d in drugs:
        sub = get_or_create_substance(db, d.dci, cat)
        if d.therapeutic_class:
            fam = _family(db, d.therapeutic_class, "therapeutic_class", cat)
            if (fam.id, sub.id) not in members:
                members.add((fam.id, sub.id))
                db.add(models.FamilyMember(family_id=fam.id, substance_id=sub.id, source_id=cat.id))
    db.flush()

    # noms anglais (table de correspondance du projet)
    dci_map = ROOT / "data" / "interactions" / "dci_map.csv"
    if dci_map.is_file():
        n_alias0 = db.query(models.SubstanceAlias).count()
        for r in pd.read_csv(dci_map, encoding="utf-8").itertuples():
            sub = db.query(models.Substance).filter_by(key=key(r.dci)).one_or_none()
            if sub and isinstance(r.dci_en, str) and r.dci_en.strip():
                sub.name_en = sub.name_en or r.dci_en.strip()
                add_alias(db, sub, r.dci_en, "en", cat)
        db.flush()
        created["aliases"] = db.query(models.SubstanceAlias).count() - n_alias0

    # produits (une ligne par médicament du catalogue)
    n_prod0 = db.query(models.Product).count()
    have = {e for (e,) in db.query(models.Product.external_id).filter_by(source_id=cat.id).all()}
    for d in drugs:
        ext = f"drug:{d.id}"
        if ext in have:
            continue
        p = models.Product(name=d.brand_name, key=key(d.brand_name), form=d.form, strength=d.strength, source_id=cat.id,
                           external_id=ext, country=None, reliability=cat.reliability, validation_status=IMPORTED,
                           fetched_at=datetime.now(), legacy_drug_id=d.id)
        db.add(p)
        db.flush()
        sub = db.query(models.Substance).filter_by(key=key(d.dci)).one()
        db.add(models.ProductComponent(product_id=p.id, role="active", substance_id=sub.id, name=sub.name, name_key=sub.key,
                                       amount=d.strength, source_id=cat.id))
    db.flush()
    created["products"] = db.query(models.Product).count() - n_prod0

    # interactions DDInter déjà importées dans la table historique
    n_int0 = db.query(models.InteractionRecord).count()
    subs = {s.key: s.id for s in db.query(models.Substance).all()}
    have_pairs = {(a, b) for a, b in db.query(models.InteractionRecord.substance_a_id, models.InteractionRecord.substance_b_id)
                  .filter_by(source_id=dd.id).all()}
    for it in db.query(models.Interaction).all():
        a, b = subs.get(key(it.dci_a)), subs.get(key(it.dci_b))
        if a is None or b is None or a == b:
            continue
        a, b = sorted((a, b))
        if (a, b) in have_pairs:
            continue
        have_pairs.add((a, b))
        db.add(models.InteractionRecord(substance_a_id=a, substance_b_id=b, level=_level(it.severity), source_level=it.severity,
                                        description=it.message, source_id=dd.id, external_id=f"legacy:{it.id}",
                                        reliability=dd.reliability, validation_status=IMPORTED, fetched_at=datetime.now()))
    db.commit()
    created["interactions"] = db.query(models.InteractionRecord).count() - n_int0
    created["substances"] = db.query(models.Substance).count() - n_sub0
    created["families"] = db.query(models.SubstanceFamily).count()
    return created


# ---------- Lecture ----------

def resolve(db: Session, text: str) -> dict | None:
    """Identifie un nom saisi : produit (nom exact, accents et casse ignorés), sinon substance (nom ou alias).
    Pas de correspondance approximative : un nom ambigu ou inconnu retourne None plutôt qu'un mauvais médicament."""
    k = key(text)
    if not k:
        return None
    prods = db.query(models.Product).filter(models.Product.key == k, models.Product.validation_status.in_(USABLE)).all()
    if len(prods) == 1:
        return {"type": "product", "id": prods[0].id, "name": prods[0].name}
    if len(prods) > 1:
        return {"type": "ambiguous", "candidates": [{"type": "product", "id": p.id, "name": p.name, "country": p.country} for p in prods]}
    sub = db.query(models.Substance).filter(models.Substance.key == k, models.Substance.validation_status.in_(USABLE)).one_or_none()
    if sub is None:
        al = db.query(models.SubstanceAlias).filter_by(alias_key=k).all()
        ids = {a.substance_id for a in al}
        if len(ids) == 1:
            sub = db.get(models.Substance, ids.pop())
    if sub:
        return {"type": "substance", "id": sub.id, "name": sub.name}
    if len(k) >= 3:                                  # début de nom : accepté seulement s'il désigne un seul produit
        starts = (db.query(models.Product).filter(models.Product.key.like(k.replace("%", "").replace("_", "") + "%"),
                                                  models.Product.validation_status.in_(USABLE)).limit(13).all())
        if len(starts) == 1:
            return {"type": "product", "id": starts[0].id, "name": starts[0].name}
        if len(starts) > 1:
            return {"type": "ambiguous", "candidates": [{"type": "product", "id": p.id, "name": p.name, "country": p.country} for p in starts[:12]]}
    return None


def active_substances(db: Session, product_id: int) -> list[models.Substance]:
    return (db.query(models.Substance).join(models.ProductComponent, models.ProductComponent.substance_id == models.Substance.id)
            .filter(models.ProductComponent.product_id == product_id, models.ProductComponent.role == "active").all())


def product_card(db: Session, p: models.Product, cache: dict | None = None) -> dict:
    """Fiche d'un produit : informations générales, composition, informations documentées (avec leur provenance)."""
    cache = cache if cache is not None else {}
    comps = db.query(models.ProductComponent).filter_by(product_id=p.id).all()
    subs = {s.id: s for s in db.query(models.Substance).filter(models.Substance.id.in_([c.substance_id for c in comps if c.substance_id])).all()}
    facts: dict[str, list] = {}
    for f in db.query(models.KnowledgeFact).filter(
            ((models.KnowledgeFact.product_id == p.id) | (models.KnowledgeFact.substance_id.in_(list(subs)) if subs else False)),
            models.KnowledgeFact.validation_status.in_(USABLE)).all():
        facts.setdefault(f.kind, []).append({"text": f.text, "language": f.language, "reference_url": f.reference_url,
                                             **provenance(db, f, cache)})
    drug = db.get(models.Drug, p.legacy_drug_id) if p.legacy_drug_id else None
    fams = (db.query(models.SubstanceFamily.name, models.SubstanceFamily.kind).join(models.FamilyMember)
            .filter(models.FamilyMember.substance_id.in_(list(subs))).all() if subs else [])
    return {"id": p.id, "name": p.name, "form": p.form, "strength": p.strength, "route": p.route, "rx_status": p.rx_status,
            "is_generic": p.is_generic, "manufacturer": p.manufacturer, "country": p.country,
            "components": [{"role": c.role, "name": c.name, "amount": c.amount, "substance_id": c.substance_id} for c in comps],
            "classes": [{"name": n, "kind": k} for n, k in fams],
            "max_daily_mg": drug.max_daily_mg if drug else None,
            "facts": facts, **provenance(db, p, cache)}
