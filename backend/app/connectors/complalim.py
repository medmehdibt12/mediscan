"""Import des compléments alimentaires déclarés en France (Compl'Alim, ministère de l'Agriculture, Licence Ouverte 2.0).

Le fichier « Déclarations » (CSV) est téléchargé par le propriétaire du serveur et lu en LOCAL :
https://www.data.gouv.fr/datasets/declarations-de-complements-alimentaires

Format : schéma officiel `schema_declarations.json` (séparateur « ; », colonnes de composition en JSON).
Repris : nom, marque, forme, ingrédients ACTIFS, mises en garde, populations à risque. Ignorés : produits refusés ou retirés.
Aucune interaction n'est déduite du fichier : il n'en contient pas.

Usage : python -m app.connectors.sync complements <declarations.csv>    (relançable : la liste est remplacée)"""
import ast
import csv
import json
import re
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from .. import models
from ..services.catalog import fold
from ..services.substances import suivis_dans

REQUIRED = ("id", "decision", "nom_commercial", "marque", "plantes", "nutriments", "substances", "autres_ingredients_actifs")
LOT = 2000


def _liste(brut: str | None):
    """Colonne JSON -> liste. [] si vide, None si illisible."""
    s = (brut or "").strip()
    if not s:
        return []
    for lire in (json.loads, ast.literal_eval):
        try:
            v = lire(s)
            return v if isinstance(v, list) else None
        except (ValueError, SyntaxError, RecursionError):
            continue
    return None


def _noms(v: list) -> list[str]:
    out = []
    for x in v:
        if isinstance(x, dict):
            x = x.get("nom") or " ".join(str(x[k]) for k in ("genre", "espece", "espèce") if x.get(k))
        x = re.sub(r"\s+", " ", str(x or "")).strip()
        if x and x.lower() not in {o.lower() for o in out}:
            out.append(x[:160])
    return out


def _texte(brut: str | None, n: int) -> str | None:
    s = (brut or "").strip()
    v = _liste(s) if s.startswith("[") else None
    s = ", ".join(_noms(v)) if v is not None else s
    return re.sub(r"\s+", " ", s)[:n] or None


def _vendable(r: dict) -> bool:
    d = fold(r.get("decision"))
    return (d == "commercialisation possible" or d.startswith("autoris")) and not (r.get("date_retrait") or "").strip()


def import_csv(db: Session, path: Path | str) -> dict:
    path = Path(path)
    csv.field_size_limit(16 * 1024 * 1024)
    now = datetime.now()
    rep = {"source": "complalim", "file": path.name, "rows": 0, "imported": 0, "skipped_not_sold": 0, "skipped_no_name": 0, "duplicate_id": 0,
           "unreadable_composition": 0, "with_followed_ingredient": 0}
    lot, vus = [], set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        lecteur = csv.DictReader(f, delimiter=";", quotechar='"', doublequote=True, escapechar="\\")
        manque = [c for c in REQUIRED if c not in (lecteur.fieldnames or [])]
        if manque:
            raise ValueError(f"Ce n'est pas le fichier « Déclarations » attendu : colonnes absentes ({', '.join(manque)}).")
        db.execute(delete(models.Supplement))              # même transaction : en cas d'erreur, l'ancienne liste est conservée
        for r in lecteur:
            rep["rows"] += 1
            if not _vendable(r):
                rep["skipped_not_sold"] += 1
                continue
            nom, ident = re.sub(r"\s+", " ", r["nom_commercial"] or "").strip()[:255], (r["id"] or "").strip()
            if len(nom) < 2 or not ident:
                rep["skipped_no_name"] += 1
                continue
            if ident in vus:
                rep["duplicate_id"] += 1
                continue
            vus.add(ident)
            cols = [_liste(r[c]) for c in ("substances", "plantes", "nutriments", "autres_ingredients_actifs")] + [_liste(r.get("micro_organismes"))]
            actifs = None if any(c is None for c in cols) else _noms([x for c in cols for x in c])
            rep["unreadable_composition"] += actifs is None
            suivis = suivis_dans(actifs or [])
            rep["with_followed_ingredient"] += bool(suivis)
            marque = re.sub(r"\s+", " ", r["marque"] or "").strip()[:160] or None
            lot.append({"ref": f"complalim:{ident}"[:40], "name": nom, "brand": marque, "key": re.sub(r"\s+", " ", fold(f"{nom} {marque or ''}")).strip()[:420],
                        "form": (r.get("forme_galenique") or "").strip()[:100] or None, "actives": actifs, "substances": suivis,
                        "warnings": _texte(r.get("mises_en_garde"), 2000), "risk_groups": _texte(r.get("facteurs_risques"), 1000),
                        "decided_on": (r.get("date_decision") or "").strip()[:10] or None, "fetched_at": now})
            if len(lot) >= LOT:
                db.execute(insert(models.Supplement), lot)
                rep["imported"] += len(lot)
                lot = []
    if lot:
        db.execute(insert(models.Supplement), lot)
        rep["imported"] += len(lot)
    if not rep["imported"]:
        db.rollback()
        raise ValueError("Aucun complément lisible dans ce fichier : l'ancienne liste est conservée.")
    db.commit()
    return rep


def search(db: Session, q: str, limit: int = 20) -> list[models.Supplement]:
    """Tous les mots cherchés doivent être présents (nom ou marque) ; d'abord les noms qui commencent par la recherche."""
    mots = re.findall(r"[a-z0-9]+", fold(q))[:6]
    if sum(len(m) for m in mots) < 3:
        return []
    req = select(models.Supplement).where(*[models.Supplement.key.contains(m, autoescape=True) for m in mots])
    debut = models.Supplement.key.startswith(" ".join(mots), autoescape=True)
    return list(db.scalars(req.order_by(debut.desc(), func.length(models.Supplement.key), models.Supplement.id).limit(limit)))


def out(s: models.Supplement) -> dict:
    return {"ref": s.ref, "name": s.name, "brand": s.brand, "form": s.form, "actives": s.actives, "followed": s.substances or [],
            "warnings": s.warnings, "risk_groups": s.risk_groups, "decided_on": s.decided_on}
