"""Moteur de sécurité : alertes sur les médicaments CONFIRMÉS + graphe des interactions documentées.

Règle d'or : l'absence d'interaction documentée n'est JAMAIS une preuve d'absence de risque.
La gravité vient de la base source (DDInter) ; MediScan n'en invente aucune."""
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
                q: str | None = None) -> dict:
    inter = db.query(models.Interaction).all()
    drugs = db.query(models.Drug).all()
    by_dci: dict[str, list[models.Drug]] = {}
    for d in drugs:
        by_dci.setdefault(d.dci.strip().lower(), []).append(d)

    wanted = {fold(s) for s in severity} if severity else None
    edges = []
    for r in inter:
        a, b = r.dci_a.strip().lower(), r.dci_b.strip().lower()
        if only_dci is not None and not (a in only_dci and b in only_dci):
            continue
        if wanted and fold(r.severity) not in wanted:
            continue
        edges.append({"id": r.id, "source": a, "target": b, "severity": r.severity,
                      "level": NIVEAU.get(r.severity, "attention"), "message": r.message})

    ids = set(only_dci or ()) | {e["source"] for e in edges} | {e["target"] for e in edges}
    if q:
        needle = fold(q)
        keep = {i for i in ids if needle in fold(i) or any(needle in fold(d.brand_name) for d in by_dci.get(i, []))}
        edges = [e for e in edges if e["source"] in keep or e["target"] in keep]
        ids = keep | {e["source"] for e in edges} | {e["target"] for e in edges}

    with_data = {r.dci_a.strip().lower() for r in inter} | {r.dci_b.strip().lower() for r in inter}
    nodes = [{
        "id": i, "label": i,
        "drugs": sorted(d.brand_name for d in by_dci.get(i, [])),
        "therapeutic_class": next((d.therapeutic_class for d in by_dci.get(i, []) if d.therapeutic_class), None),
        "has_documented_data": i in with_data,
        "mine": bool(only_dci and i in only_dci),
    } for i in sorted(ids)]
    return {"nodes": nodes, "edges": edges, "legend": LEGEND, "avis": NO_DATA_NOTICE,
            # alternative accessible au graphe : la même information sous forme de liste
            "list": [{"pair": [e["source"], e["target"]], "severity": e["severity"], "message": e["message"]} for e in edges]}

