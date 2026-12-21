"""Moteur de sécurité : alertes sur les médicaments CONFIRMÉS + graphe des interactions documentées.

Règle d'or : l'absence d'interaction documentée n'est JAMAIS une preuve d'absence de risque.
La gravité vient de la base source (DDInter) ; MediScan n'en invente aucune."""
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..rules import NIVEAU, analyze
from .catalog import fold

SEVERITIES = ("majeure", "modérée", "mineure")
LEGEND = [
    {"severity": "majeure", "level": "danger", "label": "Majeure : avis d'un pharmacien/médecin avant la prise"},
    {"severity": "modérée", "level": "attention", "label": "Modérée : à signaler à un professionnel de santé"},
    {"severity": "mineure", "level": "info", "label": "Mineure : à connaître"},
]
NO_DATA_NOTICE = (
    "Une absence d'interaction documentée dans notre base ne prouve pas l'absence de risque : "
    "demandez toujours l'avis d'un pharmacien."
)


def analyze_user(user: models.User, meds: list[models.UserMedication]) -> dict:
    payload = [{"nom": m.drug_name, "dose": m.dose, "frequence": m.frequence, "duree": m.duree,
                "a_confirmer": False} for m in meds]
    res = analyze(payload, {"allergies": user.allergies or []})
    return {**res, "medicaments_analyses": [m.drug_name for m in meds], "avis": NO_DATA_NOTICE,
            "produits_non_verifies": [m.drug_name for m in meds if m.catalog_status != "catalogue"]}


def build_graph(db: Session, only_dci: set[str] | None = None, severity: list[str] | None = None,
                q: str | None = None, max_edges: int | None = None) -> dict:
    cols = (models.Interaction.id, models.Interaction.dci_a, models.Interaction.dci_b,
            models.Interaction.severity, models.Interaction.message)
    rows = db.query(*cols).all()          # colonnes seules : bien plus léger que des objets ORM complets

    wanted = {fold(s) for s in severity} if severity else None
    edges = []
    for rid, a, b, sev, msg in rows:
        a, b = a.strip().lower(), b.strip().lower()
        if only_dci is not None and not (a in only_dci and b in only_dci):
            continue
        if wanted and fold(sev) not in wanted:
            continue
        edges.append({"id": rid, "source": a, "target": b, "severity": sev,
                      "level": NIVEAU.get(sev, "attention"), "message": msg})

    ids = set(only_dci or ()) | {e["source"] for e in edges} | {e["target"] for e in edges}
    if q:
        needle = fold(q)
        brands = db.query(models.Drug.dci, models.Drug.brand_name).all()
        by_name: dict[str, list[str]] = {}
        for dci, brand in brands:
            by_name.setdefault(dci.strip().lower(), []).append(brand)
        keep = {i for i in ids if needle in fold(i) or any(needle in fold(n) for n in by_name.get(i, []))}
        edges = [e for e in edges if e["source"] in keep or e["target"] in keep]
        ids = keep | {e["source"] for e in edges} | {e["target"] for e in edges}

    total_edges = len(edges)
    if max_edges is not None and total_edges > max_edges:      # on garde d'abord les interactions les plus graves
        rank = {"majeure": 0, "modérée": 1, "mineure": 2}
        edges = sorted(edges, key=lambda e: (rank.get(e["severity"], 3), e["source"], e["target"]))[:max_edges]
        ids = set(only_dci or ()) | {e["source"] for e in edges} | {e["target"] for e in edges}

    # médicaments et classes : seulement pour les nœuds affichés
    by_dci: dict[str, list] = {}
    wanted_dci = sorted(ids)
    for i in range(0, len(wanted_dci), 500):
        chunk = wanted_dci[i:i + 500]
        for d in db.query(models.Drug.dci, models.Drug.brand_name, models.Drug.therapeutic_class).filter(
                func.lower(func.trim(models.Drug.dci)).in_(chunk)):
            by_dci.setdefault(d.dci.strip().lower(), []).append(d)

    with_data = {r[1].strip().lower() for r in rows} | {r[2].strip().lower() for r in rows}
    nodes = [{
        "id": i, "label": i,
        "drugs": sorted(d.brand_name for d in by_dci.get(i, [])),
        "therapeutic_class": next((d.therapeutic_class for d in by_dci.get(i, []) if d.therapeutic_class), None),
        "has_documented_data": i in with_data,
        "mine": bool(only_dci and i in only_dci),
    } for i in sorted(ids)]
    return {"nodes": nodes, "edges": edges, "legend": LEGEND, "avis": NO_DATA_NOTICE,
            "truncated": len(edges) < total_edges, "total_edges": total_edges,
            # alternative accessible au graphe : la même information sous forme de liste
            "list": [{"pair": [e["source"], e["target"]], "severity": e["severity"], "message": e["message"]} for e in edges]}
