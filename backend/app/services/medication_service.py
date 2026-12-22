"""SMART MEDICATION ANALYSIS : sélection de médicaments (ou de substances), puis fiche, composition, allergies, interactions
et sources. L'analyse informe ; elle ne classe pas les médicaments et ne choisit aucun traitement."""
from datetime import datetime

from sqlalchemy.orm import Session

from .. import models
from ..models_knowledge import USABLE
from . import allergy_service, interaction_service
from . import knowledge_service as ks

MAX_ITEMS = 12
DISCLAIMER = ("Cette analyse est une aide à l'information, pas un avis médical. Elle ne remplace ni un médecin ni un pharmacien : "
              "ne modifiez ni n'arrêtez aucun traitement de votre propre initiative.")
MISSING = "Information non disponible dans la base de MediScan."


def _my_products(db: Session, user: models.User) -> list[dict]:
    out = []
    for m in db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all():
        found = ks.resolve(db, m.drug_name)
        out.append({"product_id": found["id"]} if found and found["type"] == "product" else {"name": m.drug_name})
    return out


def _substance_allergy(db, user, sub: models.Substance, allergies) -> dict:
    findings = []
    for al in allergies:
        if al.kind in ("substance", "reaction_history") and (al.substance_id == sub.id or al.label_key == sub.key):
            findings.append({"level": "confirmed", "allergy": al.label, "component": sub.name,
                             "explanation": f"« {al.label} » correspond à la substance « {sub.name} »."})
        elif al.kind == "family" and al.family_id and db.query(models.FamilyMember).filter_by(family_id=al.family_id, substance_id=sub.id).first():
            findings.append({"level": "to_verify", "allergy": al.label, "component": sub.name,
                             "explanation": f"« {sub.name} » fait partie de la famille « {al.label} » que vous avez déclarée : à faire vérifier."})
    level = min((f["level"] for f in findings), key=allergy_service.ORDER.get) if findings else "none_found"
    return {"level": level, "findings": findings, "allergies_checked": len(allergies),
            "notice": allergy_service.NO_PROOF if level == "none_found" else None}


def smart_analysis(db: Session, user: models.User, items: list[dict], include_my_medications: bool = False) -> dict:
    wanted = list(items)
    if include_my_medications:
        wanted += _my_products(db, user)
    if not wanted:
        raise ValueError("Sélectionnez au moins un médicament.")
    if len(wanted) > MAX_ITEMS:
        raise ValueError(f"Maximum {MAX_ITEMS} éléments par analyse.")

    allergies = allergy_service.list_allergies(db, user) + allergy_service._legacy(user, db)
    cache: dict = {}
    entities, cards, unresolved, seen = [], [], [], set()
    for it in wanted:
        found = {"type": "product", "id": it["product_id"]} if it.get("product_id") else ks.resolve(db, it.get("name", ""))
        label_in = it.get("name") or str(it.get("product_id"))
        if not found:
            unresolved.append({"input": label_in, "reason": "Non trouvé dans la base locale. Il n'a pas encore pu être identifié ni vérifié."})
            continue
        if found["type"] == "ambiguous":
            unresolved.append({"input": label_in, "reason": "Plusieurs médicaments portent ce nom : précisez le pays ou la présentation.",
                               "candidates": found["candidates"]})
            continue
        sig = (found["type"], found["id"])
        if sig in seen:
            continue
        seen.add(sig)
        if found["type"] == "product":
            p = db.get(models.Product, found["id"])
            if p is None or p.validation_status not in USABLE:
                unresolved.append({"input": label_in, "reason": "Produit introuvable ou non validé."})
                continue
            subs = ks.active_substances(db, p.id)
            card = ks.product_card(db, p, cache)
            card["allergy_check"] = allergy_service.check_product(db, user, p, allergies, cache)
            card["entity"] = "product"
            entities.append({"label": p.name, "substances": subs})
        else:
            s = db.get(models.Substance, found["id"])
            fams = (db.query(models.SubstanceFamily.name, models.SubstanceFamily.kind).join(models.FamilyMember)
                    .filter(models.FamilyMember.substance_id == s.id).all())
            card = {"id": s.id, "name": s.name, "name_en": s.name_en, "entity": "substance",
                    "classes": [{"name": n, "kind": k} for n, k in fams], "components": [], "facts": {},
                    **ks.provenance(db, s, cache), "allergy_check": _substance_allergy(db, user, s, allergies)}
            entities.append({"label": s.name, "substances": [s]})
        for kind in ("indication", "contraindication", "side_effect", "precaution", "storage"):
            card.setdefault("facts", {}).setdefault(kind, [])
        card["missing"] = [k for k, v in card["facts"].items() if not v]
        cards.append(card)

    pairs = interaction_service.analyze_entities(db, entities) if len(entities) > 1 else \
        {"pairs": [], "interactions": [], "duplicates": [], "max_level": None, "notice": interaction_service.PAIR_NOTICE}
    return {"generated_at": datetime.now().isoformat(timespec="seconds"), "items": cards, "unresolved": unresolved,
            "interactions": pairs, "allergy_summary": _summary(cards), "missing_info_message": MISSING,
            "pregnancy_context": _pregnancy(db, user), "disclaimer": DISCLAIMER, "emergency": allergy_service.EMERGENCY}


def _summary(cards) -> dict:
    levels = [c["allergy_check"]["level"] for c in cards]
    return {"confirmed": levels.count("confirmed"), "to_verify": levels.count("to_verify"),
            "insufficient": levels.count("insufficient"), "none_found": levels.count("none_found")}


def _pregnancy(db, user) -> dict | None:
    p = allergy_service.get_profile(db, user)
    if p is None or not p.pregnancy_status or p.pregnancy_status == "none":
        return None
    return {"status": p.pregnancy_status,
            "message": "Vous avez indiqué être concernée. MediScan ne dispose pas encore de données documentées de contre-indication "
                       "pendant la grossesse ou l'allaitement : demandez l'avis d'un pharmacien ou d'un médecin pour chaque médicament."}
