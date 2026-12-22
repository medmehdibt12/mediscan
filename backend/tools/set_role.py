"""Attribue ou retire le rôle de relecteur du catalogue. Se fait EN LOCAL sur la base : jamais par l'API,
jamais par un champ d'inscription, pour que personne ne puisse s'attribuer le droit de valider des médicaments.

    python -m tools.set_role pharmacien@exemple.fr reviewer
    python -m tools.set_role pharmacien@exemple.fr patient       # retire le rôle

Le relecteur doit être une personne habilitée (pharmacien, médecin) : MediScan n'est pas un dispositif médical,
mais valider un médicament influence les contrôles faits ensuite pour tous les utilisateurs."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import Session  # noqa: E402

from app import models  # noqa: E402
from app.database import engine  # noqa: E402

ROLES = ("patient", "reviewer", "admin")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("email")
    ap.add_argument("role", choices=ROLES)
    a = ap.parse_args()
    with Session(engine) as db:
        u = db.query(models.User).filter(models.User.email == a.email.strip().lower()).first()
        if u is None:
            sys.exit(f"Aucun compte pour {a.email}. Créez-le d'abord (POST /auth/register).")
        avant, u.role = u.role, a.role
        db.add(models.CatalogAuditLog(action="role", actor_id=None, note=f"utilisateur {u.id} : {avant} -> {a.role} (local)"))
        db.commit()
        print(f"{a.email} : {avant} -> {a.role}")


if __name__ == "__main__":
    main()
