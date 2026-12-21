"""Allergies déclarées et vérification d'un produit contre elles.

Quatre niveaux, jamais confondus :
- confirmed      : la substance (ou l'excipient, ou le produit) déclarée est EXACTEMENT présente dans la composition ;
- to_verify      : relation à faire vérifier (famille déclarée contenant la substance, ou groupe d'allergie croisée documenté) ;
- insufficient   : la composition documentée ne permet pas de conclure (composition absente, excipients non documentés) ;
- none_found     : aucune correspondance identifiée. Ce n'est JAMAIS une preuve d'absence de risque.

Deux substances d'une même classe thérapeutique ne sont pas considérées comme identiques."""
from datetime import datetime

from sqlalchemy.orm import Session

from .. import models
from ..models_knowledge import USABLE
from . import knowledge_service as ks

KINDS = ("substance", "family", "excipient", "reaction_history")
ORDER = {"confirmed": 0, "to_verify": 1, "insufficient": 2, "none_found": 3}
NO_PROOF = ("Aucune correspondance identifiée ne prouve pas l'absence de risque : MediScan ne connaît que les compositions "
            "présentes dans sa base. En cas de doute, demandez l'avis d'un pharmacien.")
EMERGENCY = ("Signes d'allergie grave (gonflement du visage ou de la gorge, difficulté à respirer, malaise) : appelez "
             "immédiatement les services d'urgence (en Tunisie le 190, en Europe le 112).")


class ConsentRequired(Exception):
    pass


# ---------- Profil et consentement ----------

def get_profile(db: Session, user: models.User) -> models.HealthProfile | None:
    return db.query(models.HealthProfile).filter_by(user_id=user.id).one_or_none()


def give_consent(db: Session, user: models.User, pregnancy_status: str | None = None) -> models.HealthProfile:
    p = get_profile(db, user)
    if p is None:
        p = models.HealthProfile(user_id=user.id)
        db.add(p)
    if pregnancy_status is not None:
        p.pregnancy_status = pregnancy_status or None
    p.updated_at = datetime.now()
    db.commit()
    return p


def delete_everything(db: Session, user: models.User) -> dict:
    """Droit à l'effacement : profil, allergies déclarées et ancienne liste d'allergies du compte."""
    n = db.query(models.UserAllergy).filter_by(user_id=user.id).delete()
    p = db.query(models.HealthProfile).filter_by(user_id=user.id).delete()
    legacy = len(user.allergies or [])
    user.allergies = []
    db.commit()
    return {"allergies_deleted": n + legacy, "profile_deleted": bool(p)}


# ---------- Allergies ----------

def declare(db: Session, user: models.User, kind: str, label: str, reaction: str | None = None) -> models.UserAllergy:
    if get_profile(db, user) is None:
        raise ConsentRequired("Le consentement à l'enregistrement de données de santé est nécessaire.")
    if kind not in KINDS:
        raise ValueError(f"Type d'allergie inconnu : {kind}")
    label = label.strip()
    k = ks.key(label)
    if not k:
        raise ValueError("Le nom de l'allergie est vide.")
    sub_id = fam_id = None
    if kind == "substance":
        found = ks.resolve(db, label)
        if found and found["type"] == "substance":
            sub_id = found["id"]
        elif found and found["type"] == "product":      # « Doliprane » : on retient sa ou ses substances actives
            subs = ks.active_substances(db, found["id"])
            sub_id = subs[0].id if len(subs) == 1 else None
    elif kind == "family":
        fam = db.query(models.SubstanceFamily).filter_by(key=k).one_or_none()
        fam_id = fam.id if fam else None
    existing = db.query(models.UserAllergy).filter_by(user_id=user.id, kind=kind, label_key=k).one_or_none()
    if existing:
        existing.reaction = reaction or existing.reaction
        db.commit()
        return existing
    a = models.UserAllergy(user_id=user.id, kind=kind, label=label, label_key=k, substance_id=sub_id, family_id=fam_id,
                           reaction=(reaction or None))
    db.add(a)
    db.commit()
    return a


def list_allergies(db: Session, user: models.User) -> list[models.UserAllergy]:
    return db.query(models.UserAllergy).filter_by(user_id=user.id).order_by(models.UserAllergy.id).all()


def remove(db: Session, user: models.User, allergy_id: int) -> bool:
    n = db.query(models.UserAllergy).filter_by(id=allergy_id, user_id=user.id).delete()   # filtré par utilisateur
    db.commit()
    return bool(n)


def serialize(a: models.UserAllergy, db: Session) -> dict:
    recognised = None
    if a.substance_id:
        recognised = {"type": "substance", "name": db.get(models.Substance, a.substance_id).name}
    elif a.family_id:
        recognised = {"type": "family", "name": db.get(models.SubstanceFamily, a.family_id).name}
    return {"id": a.id, "kind": a.kind, "label": a.label, "reaction": a.reaction, "recognised_as": recognised,
            "declared_at": a.declared_at.isoformat(timespec="seconds")}


def _legacy(user: models.User, db: Session) -> list[models.UserAllergy]:
    """Ancienne liste de textes libres (`users.allergies`) : lue comme des allergies de type substance, sans être stockée."""
    out = []
    for label in user.allergies or []:
        k = ks.key(label)
        if not k:
            continue
        found = ks.resolve(db, label)
        sid = found["id"] if found and found["type"] == "substance" else None
        out.append(models.UserAllergy(id=0, user_id=user.id, kind="substance", label=str(label), label_key=k, substance_id=sid))
    return out


# ---------- Vérification ----------

def check_product(db: Session, user: models.User, product: models.Product, allergies: list | None = None,
                  cache: dict | None = None) -> dict:
    """Compare la composition d'un produit aux allergies de l'utilisateur. `allergies` : liste déjà chargée (optionnel)."""
    cache = cache if cache is not None else {}
    allergies = allergies if allergies is not None else list_allergies(db, user) + _legacy(user, db)
    comps = db.query(models.ProductComponent).filter_by(product_id=product.id).all()
    actives = [c for c in comps if c.role == "active"]
    excipients = [c for c in comps if c.role == "excipient"]
    src = ks.source_dict(db, product.source_id, cache)
    findings: list[dict] = []

    def add(level, allergy, component, why):
        findings.append({"level": level, "allergy": allergy.label, "allergy_kind": allergy.kind,
                         "component": component.name if component else None, "explanation": why, "source": src,
                         "external_id": product.external_id, "validation_status": product.validation_status,
                         "source_updated_at": product.source_updated_at.isoformat(timespec="seconds") if product.source_updated_at else None})

    for al in allergies:
        matched = False
        if al.kind in ("substance", "reaction_history"):
            for c in actives:
                if (al.substance_id and c.substance_id == al.substance_id) or al.label_key == c.name_key:
                    add("confirmed", al, c, f"« {al.label} » correspond à la substance active « {c.name} » de {product.name}.")
                    matched = True
            if al.label_key == product.key:
                add("confirmed", al, None, f"Vous avez déclaré une réaction à « {product.name} » lui-même.")
                matched = True
            if not matched and al.substance_id:       # groupes d'allergie croisée documentés (hors classes thérapeutiques)
                matched = _cross_group(db, al, actives, product, add)
        elif al.kind == "family":
            fam = db.get(models.SubstanceFamily, al.family_id) if al.family_id else None
            if fam is not None and fam.validation_status in USABLE:
                for c in actives:
                    if c.substance_id and db.query(models.FamilyMember).filter_by(family_id=fam.id, substance_id=c.substance_id).first():
                        add("to_verify", al, c, f"« {c.name} » fait partie de la famille « {fam.name} » que vous avez déclarée. "
                                                 "L'appartenance à une famille ne prouve pas que vous réagirez à cette substance : à faire vérifier.")
                        matched = True
            else:
                add("insufficient", al, None, f"La famille « {al.label} » n'est pas connue de la base : impossible de savoir si "
                                              f"{product.name} en fait partie.")
                matched = True
        elif al.kind == "excipient":
            for c in excipients:
                if al.label_key == c.name_key:
                    add("confirmed", al, c, f"L'excipient « {c.name} » figure dans la composition de {product.name}.")
                    matched = True
            if not matched and src and src["code"] in ks.EXCIPIENTS_PARTIAL:
                add("insufficient", al, None, f"La source ({src['name']}) ne liste que les excipients à effet notoire de {product.name} : "
                                              f"l'absence de « {al.label} » dans cette liste ne prouve pas qu'il n'est pas présent.")
                matched = True
            elif not matched and not excipients:
                add("insufficient", al, None, f"Les excipients de {product.name} ne sont pas documentés dans la base : "
                                              f"impossible de vérifier votre allergie à « {al.label} ».")
                matched = True
        if not matched and not actives and al.kind != "excipient":
            add("insufficient", al, None, f"La composition de {product.name} n'est pas documentée : impossible de vérifier « {al.label} ».")

    findings.sort(key=lambda f: ORDER[f["level"]])
    level = findings[0]["level"] if findings else "none_found"
    return {"product_id": product.id, "product": product.name, "level": level, "findings": findings,
            "allergies_checked": len(allergies), "notice": NO_PROOF if level in ("none_found", "insufficient") else None}


def _cross_group(db, al, actives, product, add) -> bool:
    """Allergie croisée : seulement via un groupe de type chemical_family ou allergen_group, validé ou importé depuis une source.
    Les classes thérapeutiques n'impliquent aucune allergie croisée et sont ignorées ici."""
    hit = False
    groups = (db.query(models.SubstanceFamily).join(models.FamilyMember)
              .filter(models.FamilyMember.substance_id == al.substance_id,
                      models.SubstanceFamily.kind.in_(("chemical_family", "allergen_group")),
                      models.SubstanceFamily.validation_status.in_(USABLE)).all())
    for g in groups:
        for c in actives:
            if c.substance_id and c.substance_id != al.substance_id and \
                    db.query(models.FamilyMember).filter_by(family_id=g.id, substance_id=c.substance_id).first():
                add("to_verify", al, c, f"« {c.name} » et « {al.label} » appartiennent au même groupe « {g.name} » "
                                         "(allergie croisée possible, non établie pour vous) : à faire vérifier par un professionnel.")
                hit = True
    return hit


def check_user(db: Session, user: models.User, include_legacy: bool = True) -> list[dict]:
    """Vérifie tous les médicaments actifs de l'utilisateur. Ne retourne que les niveaux qui demandent une action."""
    allergies = list_allergies(db, user) + (_legacy(user, db) if include_legacy else [])
    if not allergies:
        return []
    cache: dict = {}
    out = []
    meds = db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all()
    for m in meds:
        # le médicament de l'utilisateur est relié au produit par son nom ; sinon il est « non vérifié » (aucune composition)
        found = ks.resolve(db, m.drug_name)
        if not found or found["type"] != "product":
            continue
        res = check_product(db, user, db.get(models.Product, found["id"]), allergies, cache)
        if res["level"] in ("confirmed", "to_verify"):
            out.append({**res, "medication": m.drug_name})
    return out
