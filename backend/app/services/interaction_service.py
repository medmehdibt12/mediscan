"""Moteur de sécurité : alertes sur les médicaments CONFIRMÉS + graphe des interactions documentées.

Règle d'or : l'absence d'interaction documentée n'est JAMAIS une preuve d'absence de risque.
La gravité vient de la base source (DDInter) ; MediScan n'en invente aucune."""
from sqlalchemy import func
from sqlalchemy.orm import Session, object_session

from .. import models
from ..rules import NIVEAU, analyze, load_complements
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
    from . import substances                                     # import tardif : `substances` dépend du catalogue
    infos = {m.id: substances.du_medicament(object_session(m), m) for m in meds if m.catalog_status != "catalogue"}
    payload = [{"nom": m.drug_name, "dose": m.dose, "frequence": m.frequence, "duree": m.duree,
                "a_confirmer": False, **(infos.get(m.id) or {})} for m in meds]
    res = analyze(payload, {"allergies": user.allergies or []})
    return {**res, "medicaments_analyses": [m.drug_name for m in meds], "avis": NO_DATA_NOTICE,
            "produits_non_verifies": [m.drug_name for m in meds if m.catalog_status != "catalogue" and substances.etat(infos[m.id]) == "aucun"],
            "controles_par_substance": [m.drug_name for m in meds if m.id in infos and substances.etat(infos[m.id]) != "aucun"]}


def my_substances(db: Session, meds: list[models.UserMedication]) -> set[str]:
    """Substances à placer dans « mon » graphe : DCI du catalogue, ou substances retrouvées ; à défaut, le nom du produit."""
    from . import substances
    out = set()
    for m in meds:
        info = None if m.catalog_status == "catalogue" else substances.du_medicament(db, m)
        out |= {m.dci.strip().lower()} if m.catalog_status == "catalogue" else set((info or {}).get("substances") or [m.drug_name.strip().lower()])
    return out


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

    if only_dci:                                       # compléments : paires de l'ANSM, tenues à part de la table DDInter
        for n, (paire, (sev, msg)) in enumerate(load_complements().items(), 1):
            if paire <= only_dci and (not wanted or fold(sev) in wanted):
                a, b = sorted(paire)
                edges.append({"id": -n, "source": a, "target": b, "severity": sev, "level": NIVEAU.get(sev, "attention"), "message": msg})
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
    with_data |= {x for e in edges for x in (e["source"], e["target"])}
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


# ---------- Moteur par paires sur la base de connaissances (Phase 5) ----------

LEVEL_ORDER = {"contraindicated": 0, "major": 1, "moderate": 2, "minor": 3, "insufficient": 4}
LEVEL_LABEL = {
    "contraindicated": "Contre-indication documentée", "major": "Interaction majeure", "moderate": "Interaction modérée",
    "mineure": "Interaction mineure", "minor": "Interaction mineure", "insufficient": "Données insuffisantes",
}
PAIR_NOTICE = ("Une interaction signalée n'est pas une contre-indication et n'est pas un ordre d'arrêt : ne modifiez ni "
               "n'arrêtez aucun traitement sans l'avis d'un pharmacien ou d'un médecin.")
NO_DATA_PAIR = ("Aucune interaction documentée dans la base pour cette paire. Cela ne prouve pas l'absence de risque.")


def analyze_entities(db: Session, entities: list[dict]) -> dict:
    """Compare toutes les paires d'une liste. `entities` : [{label, substances: [Substance], product_id?}].

    - même substance dans deux entités : DOUBLON de substance (risque de surdosage), distinct d'une interaction ;
    - interaction : lue dans `interaction_records` (niveau de la source, jamais recalculé) ;
    - paire sans enregistrement : « aucune interaction documentée » ou « données insuffisantes » si une des substances
      n'a aucune donnée d'interaction ou si la composition est inconnue."""
    from ..models_knowledge import USABLE
    from . import knowledge_service as ks

    ids = sorted({s.id for e in entities for s in e["substances"]})
    records: dict[tuple[int, int], list] = {}
    has_data: set[int] = set()
    if ids:
        rows = (db.query(models.InteractionRecord)
                .filter(models.InteractionRecord.substance_a_id.in_(ids), models.InteractionRecord.substance_b_id.in_(ids),
                        models.InteractionRecord.validation_status.in_(USABLE)).all())
        for r in rows:
            records.setdefault((r.substance_a_id, r.substance_b_id), []).append(r)
        for col in (models.InteractionRecord.substance_a_id, models.InteractionRecord.substance_b_id):
            has_data |= {i for (i,) in db.query(col).filter(col.in_(ids), models.InteractionRecord.validation_status.in_(USABLE)).distinct().all()}

    cache: dict = {}
    pairs, interactions, dup_by_sub = [], [], {}
    for i, ea in enumerate(entities):
        for eb in entities[i + 1:]:
            found = []
            for sa in ea["substances"]:
                for sb in eb["substances"]:
                    if sa.id == sb.id:
                        d = dup_by_sub.setdefault(sa.id, {"substance": sa.name, "entities": set()})
                        d["entities"].update((ea["label"], eb["label"]))
                        continue
                    a, b = sorted((sa.id, sb.id))
                    for r in records.get((a, b), []):
                        level = r.level if r.level in LEVEL_ORDER else "insufficient"
                        found.append({
                            "entities": [ea["label"], eb["label"]], "substances": [sa.name, sb.name], "level": level,
                            "level_label": LEVEL_LABEL[level], "source_level": r.source_level, "description": r.description,
                            "mechanism": r.mechanism, "consequences": r.consequences, "precautions": r.precautions,
                            "reference_url": r.reference_url, **ks.provenance(db, r, cache),
                            "why": f"{ea['label']} contient {sa.name} et {eb['label']} contient {sb.name} : la source "
                                   f"« {(ks.source_dict(db, r.source_id, cache) or {}).get('name', 'inconnue')} » documente une "
                                   f"interaction entre ces deux substances (niveau d'origine : {r.source_level or 'non précisé'}).",
                        })
            interactions += found
            unknown = (not ea["substances"] or not eb["substances"]
                       or any(s.id not in has_data for s in ea["substances"] + eb["substances"]))
            if found:
                status = "documented"
            elif all(sa.id == sb.id for sa in ea["substances"] for sb in eb["substances"]) and ea["substances"] and eb["substances"]:
                status = "same_substance"
            else:
                status = "insufficient_data" if unknown else "no_documented_interaction"
            pairs.append({"entities": [ea["label"], eb["label"]], "status": status,
                          "level": min((f["level"] for f in found), key=LEVEL_ORDER.get) if found else None,
                          "note": None if found else (NO_DATA_PAIR if status != "same_substance" else "Même substance active : voir doublons.")})
    interactions.sort(key=lambda x: (LEVEL_ORDER[x["level"]], x["entities"]))
    duplicates = [{"substance": d["substance"], "entities": sorted(d["entities"]),
                   "message": f"{' et '.join(sorted(d['entities']))} contiennent la même substance active ({d['substance']}) : "
                              "risque de cumul de doses. Demandez l'avis d'un pharmacien."} for d in dup_by_sub.values()]
    top = min((x["level"] for x in interactions), key=LEVEL_ORDER.get) if interactions else None
    return {"pairs": pairs, "interactions": interactions, "duplicates": duplicates, "max_level": top, "notice": PAIR_NOTICE}
