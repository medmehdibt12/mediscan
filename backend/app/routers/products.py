from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..services import products as svc
from .deps import current_user

router = APIRouter(prefix="/products", tags=["produits personnels"])


@router.get("")
def list_products(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Vos produits hors catalogue (compléments alimentaires, parapharmacie, médicaments non référencés). Non vérifiés."""
    return {"categories": svc.CATEGORIES, "products": [svc.serialize(p) for p in svc.list_products(db, user)],
            "avertissement": svc.NOT_VERIFIED}


@router.post("", status_code=201)
def create_product(body: schemas.ProductIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    p = svc.create_product(db, user, body.name, body.category, body.composition, body.form)
    db.commit()
    return svc.serialize(p)


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    from fastapi import HTTPException
    p = db.get(models.UserProduct, product_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "Produit introuvable.")
    db.delete(p)
    db.commit()
