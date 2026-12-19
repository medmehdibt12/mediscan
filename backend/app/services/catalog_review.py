"""Propositions de catalogue : recherche dans les sources, détection de doublons, validation par un relecteur, journal.

Chaîne : OCR (nom incertain) -> recherche dans une source -> PROPOSITION « a_verifier » -> soumise
(« en_attente_validation ») -> relecteur habilité : « valide » (création dans le catalogue) ou « rejete ».
Une proposition n'est jamais du catalogue : seule la validation crée une ligne `Drug`."""
import re
from datetime import datetime

from fastapi import HTTPException
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from .. import models
from . import catalog
from .reference_sources import SourceError, SourceRecord, clean_query, fold

STATUSES = ("a_verifier", "en_attente_validation", "valide", "rejete")
OPEN = ("a_verifier", "en_attente_validation")
REVIEW_ROLES = ("reviewer", "admin")
DUP_SCORE = 90


def is_reviewer(user: models.User) -> bool:
    return user.role in REVIEW_ROLES


def _key(name: str) -> str:
    return re.sub(r"\s+", "", fold(name))


def audit(db: Session, action: str, actor: models.User | None, proposal=None, drug=None, before=None, after=None, note=None):
    db.add(models.CatalogAuditLog(
        action=action, actor_id=actor.id if actor else None, proposal_id=proposal.id if proposal else None,
        drug_id=drug.id if drug else None, before=before, after=after, note=note))


def snapshot(p: models.CatalogProposal) -> dict:
    return {k: getattr(p, k) for k in ("status", "brand_name", "dci", "strength", "form", "therapeutic_class")}


def find_duplicates(db: Session, brand_name: str) -> tuple[models.Drug | None, list[dict]]:
    """(doublon exact au catalogue, noms proches). Exact = même nom aux espaces, accents et casse près."""
    k = _key(brand_name)
    exact, near = None, []
    for d in db.query(models.Drug).all():
        dk = _key(d.brand_name)
        if dk == k:
            exact = d
        else:
            score = fuzz.ratio(dk, k)
            if score >= DUP_SCORE:
                near.append({"name": d.brand_name, "score": round(float(score), 1)})
    return exact, sorted(near, key=lambda x: -x["score"])


def lookup(db: Session, user: models.User, sources: list, query: str, scan_item_id: int | None, ocr_text: str | None):
    """Cherche `query` dans les sources et crée des propositions « a_verifier ». Ne touche pas au catalogue."""
    try:
        q = clean_query(query)
    except ValueError as e:
        raise HTTPException(422, str(e))
    live = [s for s in sources if s.available()]
    if not live:
        raise HTTPException(503, "Aucune source de référence configurée (BDPM_DIR). Voir docs/CATALOGUE.md.")
    already, created, existing = [], [], []
    for src in live:
        try:
            records = src.search(q)
        except SourceError as e:
            raise HTTPException(503, str(e))
        for rec in records:
            exact, near = find_duplicates(db, rec.brand_name)
            if exact is not None:
                already.append({"brand_name": exact.brand_name, "dci": exact.dci, "message": "Déjà dans le catalogue."})
                continue
            prev = (db.query(models.CatalogProposal)
                    .filter(models.CatalogProposal.source == rec.source, models.CatalogProposal.source_id == rec.source_id,
                            models.CatalogProposal.status.in_(OPEN)).first())
            if prev is not None:
                existing.append(prev)
                continue
            created.append(_create(db, user, rec, q, scan_item_id, ocr_text, near))
    db.commit()
    for p in created:
        db.refresh(p)
    return {"query": q, "proposals": created + existing, "already_in_catalog": already,
            "sources": [{"name": s.name, "version": s.version()} for s in live]}


def _create(db, user, rec: SourceRecord, q, scan_item_id, ocr_text, near) -> models.CatalogProposal:
    now = datetime.utcnow()
    prov = {f: {"source": rec.source, "source_id": rec.source_id, "at": now.isoformat(timespec="seconds")}
            for f in ("brand_name", "dci", "strength", "form") if getattr(rec, f)}
    notes = list(rec.notes)
    if near:
        notes.append("Nom proche d'un médicament du catalogue : vérifiez qu'il ne s'agit pas d'un doublon.")
    if not rec.dci:
        notes.append("DCI absente : le relecteur doit la renseigner avant validation.")
    notes.append("Classe thérapeutique non fournie par la source : champ laissé vide.")
    p = models.CatalogProposal(
        status="a_verifier", created_by=user.id, scan_item_id=scan_item_id, ocr_text=(ocr_text or None) and ocr_text[:200],
        query=q, brand_name=rec.brand_name, dci=rec.dci, strength=rec.strength, form=rec.form,
        source=rec.source, source_id=rec.source_id, source_url=rec.url, source_version=rec.version,
        retrieved_at=now, provenance=prov, raw=rec.raw, notes=notes, duplicates=near)
    db.add(p)
    db.flush()
    audit(db, "create", user, p, after=snapshot(p), note=f"recherche « {q} » dans {rec.source}")
    return p


def get(db: Session, user: models.User, pid: int) -> models.CatalogProposal:
    p = db.get(models.CatalogProposal, pid)
    if p is None or (p.created_by != user.id and not is_reviewer(user)):
        raise HTTPException(404, "Proposition introuvable.")
    return p


def submit(db: Session, user: models.User, pid: int, note: str | None) -> models.CatalogProposal:
    p = get(db, user, pid)
    if p.status != "a_verifier":
        raise HTTPException(409, f"Proposition au statut « {p.status} » : soumission impossible.")
    before = snapshot(p)
    p.status, p.updated_at = "en_attente_validation", datetime.utcnow()
    audit(db, "submit", user, p, before=before, after=snapshot(p), note=note)
    db.commit()
    db.refresh(p)
    return p


def _canonical_dci(db: Session, dci: str) -> str:
    """Reprend l'écriture déjà utilisée par le catalogue / les interactions (accents) : 'omeprazole' -> 'oméprazole'.
    Sinon une DCI écrite autrement ne serait jamais reliée aux interactions, en silence."""
    target = fold(dci).strip()
    known = {d for (d,) in db.query(models.Drug.dci).distinct()}
    for col in (models.Interaction.dci_a, models.Interaction.dci_b):
        known |= {d for (d,) in db.query(col).distinct()}
    for k in known:
        if fold(k).strip() == target:
            return k
    return dci.strip().lower()


def approve(db: Session, reviewer: models.User, pid: int, edits: dict, note: str | None) -> tuple[models.CatalogProposal, models.Drug, int]:
    p = get(db, reviewer, pid)
    if p.status != "en_attente_validation":
        raise HTTPException(409, "Seule une proposition « en_attente_validation » peut être validée.")
    before = snapshot(p)
    for f in ("brand_name", "dci", "strength", "form", "therapeutic_class"):
        v = edits.get(f)
        if v is not None and v.strip() and v.strip() != (getattr(p, f) or ""):
            setattr(p, f, v.strip())
            p.provenance = {**p.provenance, f: {"source": f"relecteur:{reviewer.id}", "source_id": None,
                                                "at": datetime.utcnow().isoformat(timespec="seconds")}}
    dci = (p.dci or "").strip()
    if not dci:
        raise HTTPException(422, "DCI obligatoire : renseignez-la avant de valider.")
    if "+" in dci or "/" in dci or "," in dci:
        raise HTTPException(422, "Association de plusieurs substances : non prise en charge (une DCI par médicament). "
                                 "Ne validez pas ce médicament avant d'étendre le catalogue.")
    exact, _ = find_duplicates(db, p.brand_name)
    if exact is not None:
        raise HTTPException(409, f"« {exact.brand_name} » existe déjà au catalogue.")
    drug = models.Drug(brand_name=p.brand_name, dci=_canonical_dci(db, dci), strength=p.strength, form=p.form,
                       therapeutic_class=p.therapeutic_class, max_daily_mg=None)
    db.add(drug)
    db.flush()
    p.status, p.drug_id, p.reviewed_by = "valide", drug.id, reviewer.id
    p.reviewed_at = p.updated_at = datetime.utcnow()
    p.review_note = note
    audit(db, "approve", reviewer, p, drug, before=before,
          after={**snapshot(p), "dci_catalogue": drug.dci, "source": p.source, "source_id": p.source_id,
                 "source_version": p.source_version}, note=note)
    db.commit()
    db.refresh(p)
    db.refresh(drug)
    catalog.reload_matcher(db)
    covered = db.query(models.Interaction).filter(
        (models.Interaction.dci_a == drug.dci) | (models.Interaction.dci_b == drug.dci)).count()
    return p, drug, covered


def reject(db: Session, reviewer: models.User, pid: int, note: str) -> models.CatalogProposal:
    p = get(db, reviewer, pid)
    if p.status not in OPEN:
        raise HTTPException(409, f"Proposition au statut « {p.status} » : rejet impossible.")
    before = snapshot(p)
    p.status, p.reviewed_by = "rejete", reviewer.id
    p.reviewed_at = p.updated_at = datetime.utcnow()
    p.review_note = note
    audit(db, "reject", reviewer, p, before=before, after=snapshot(p), note=note)
    db.commit()
    db.refresh(p)
    return p
