"""Compteur d'essais qui survit au redémarrage du serveur.

La mémoire reste le premier contrôle (rapide, et sûr si plusieurs requêtes arrivent ensemble) ; la base garde une trace de chaque essai pour
qu'un redémarrage ne remette pas les compteurs à zéro et que deux serveurs partagent le même décompte.
La base ne contient ni e-mail ni adresse : seulement une empreinte (SHA-256) et une date, effacées une fois la fenêtre passée.
Si la table n'existe pas encore ou si la base est occupée, on garde le compteur en mémoire : la connexion n'est jamais empêchée pour cela."""
import hashlib
import logging
import math
import threading
import time

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from .limiteur import Limiteur

log = logging.getLogger(__name__)
CONSERVATION_S = 24 * 3600          # au-delà, une trace ne sert plus à aucune fenêtre


def empreinte(cle: str) -> str:
    return hashlib.sha256(f"mediscan-essai:{cle}".encode()).hexdigest()


class LimiteurDurable(Limiteur):
    def __init__(self, session, modele, heure=time.time, **kw):
        super().__init__(**kw)
        self._session, self._modele, self._heure = session, modele, heure
        self._base = threading.Lock()                # une écriture à la fois : le décompte lu est bien celui qu'on complète
        self._averti = False

    def _executer(self, action, defaut=None):
        try:
            with self._base, self._session() as db:
                r = action(db)
                db.commit()
                return r
        except SQLAlchemyError as e:
            if not self._averti:
                log.warning("Essais de connexion comptés en mémoire seulement (%s).", type(e).__name__)
                self._averti = True
            return defaut

    def reserver(self, cle: str, maximum: int, fenetre_s: float) -> int:
        attente = super().reserver(cle, maximum, fenetre_s)
        if attente:
            return attente
        M, t, k = self._modele, self._heure(), empreinte(cle)

        def compter(db):
            db.execute(delete(M).where(M.at < t - max(fenetre_s, CONSERVATION_S)))
            dates = sorted(db.scalars(select(M.at).where(M.key == k, M.at > t - fenetre_s)))
            if len(dates) >= maximum:
                # horloge du PC reculée : une date « future » compte comme maintenant, l'attente ne dépasse jamais la fenêtre
                return max(1, math.ceil(fenetre_s - (t - min(dates[len(dates) - maximum], t))))
            db.add(M(key=k, at=t))
            return 0
        attente = self._executer(compter, 0)
        if attente:
            super().rendre(cle)                      # refusé par la base : cet essai ne compte pas non plus en mémoire
        return attente

    def rendre(self, cle: str) -> None:
        super().rendre(cle)
        M = self._modele

        def annuler(db):
            dernier = db.scalars(select(M).where(M.key == empreinte(cle)).order_by(M.at.desc(), M.id.desc()).limit(1)).first()
            if dernier is not None:
                db.delete(dernier)
        self._executer(annuler)

    def oublier(self, cle: str) -> None:
        super().oublier(cle)
        self._executer(lambda db: db.execute(delete(self._modele).where(self._modele.key == empreinte(cle))) and None)

    def vider(self) -> None:
        super().vider()
        self._executer(lambda db: db.execute(delete(self._modele)) and None)
        self._averti = False
