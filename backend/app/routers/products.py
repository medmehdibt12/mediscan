from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import models, schemas
from ..connectors import complalim
from ..database import get_db
from ..services import products as svc
from .deps import current_user

router = APIRouter(prefix="/products", tags=["produits personnels"])


@router.get("")
def list_products(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Vos produits hors catalogue (compléments alimentaires, parapharmacie, médicaments non référencés). Non vérifiés."""
    return {"categories": svc.CATEGORIES, "products": [svc.serialize(p) for p in svc.list_products(db, user)],
            "avertissement": svc.NOT_VERIFIED}


@router.get("/complements")
def search_supplements(q: str = Query(min_length=3, max_length=80), _user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Recherche dans la liste officielle française des compléments déclarés (Compl'Alim), importée sur ce serveur."""
    return {"available": db.query(models.Supplement.id).first() is not None, "results": [complalim.out(s) for s in complalim.search(db, q)],
            "source": "Compl'Alim, ministère de l'Agriculture (France), Licence Ouverte 2.0",
            "avis": "Une déclaration décrit la composition d'un complément. Elle ne prouve ni son efficacité ni son absence de risque."}


@router.post("", status_code=201)
def create_product(body: schemas.ProductIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    if body.complement_ref:
        s = db.query(models.Supplement).filter_by(ref=body.complement_ref).first()
        if s is None:
            raise HTTPException(404, "Complément introuvable dans la liste officielle.")
        nom = s.name if not s.brand or s.brand.lower() in s.name.lower() else f"{s.name} ({s.brand})"
        p = svc.create_product(db, user, nom[:120].strip(), "complement_alimentaire", ", ".join(s.actives or [])[:255], s.form, source=s.ref)
        if p.source != s.ref:
            raise HTTPException(409, "Un de vos produits porte déjà ce nom : supprimez-le d'abord pour utiliser la fiche officielle.")
        db.commit()
        return svc.serialize(p)
    p = svc.create_product(db, user, body.name, body.category, body.composition, body.form)
    db.commit()
    return svc.serialize(p)


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(models.UserProduct, product_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "Produit introuvable.")
    db.delete(p)
    db.commit()


@router.post("/{product_id}/prendre", status_code=201)
def take_product(product_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """« Je le prends » : ajoute le produit au traitement, sans dose ni horaire inventés, pour qu'il compte dans les alertes."""
    p = db.get(models.UserProduct, product_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "Produit introuvable.")
    if db.query(models.UserMedication).filter_by(user_id=user.id, drug_name=p.name, active=True).first():
        raise HTTPException(409, "Ce produit est déjà dans vos traitements.")
    m = models.UserMedication(user_id=user.id, drug_name=p.name, dci=(p.composition or p.name).strip().lower()[:255], catalog_status="personnel",
                              start_date=date.today())
    db.add(m)
    db.commit()
    return {"id": m.id, "drug_name": m.drug_name}
