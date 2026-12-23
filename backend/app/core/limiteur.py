"""Limite du nombre d'essais (connexion). En mémoire du processus : suffisant pour un serveur unique, remis à zéro au redémarrage.
Avec plusieurs processus ou serveurs, chacun compte de son côté : il faudra alors un compteur partagé (Redis, base)."""
import math
import threading
import time
from collections import deque


class Limiteur:
    """Au plus `maximum` essais par clé sur une fenêtre glissante de `fenetre_s` secondes."""

    def __init__(self, cles_max: int = 10_000, horloge=time.monotonic):
        self._essais: dict[str, deque] = {}
        self._verrou = threading.Lock()
        self._cles_max, self._horloge = cles_max, horloge

    def reserver(self, cle: str, maximum: int, fenetre_s: float) -> int:
        """Compte un essai AVANT la vérification (des requêtes simultanées ne contournent donc pas la limite).
        Renvoie 0 si l'essai est permis, sinon le nombre de secondes à attendre. Un essai refusé n'allonge pas l'attente."""
        t = self._horloge()
        with self._verrou:
            q = self._essais.setdefault(cle, deque())
            while q and t - q[0] >= fenetre_s:
                q.popleft()
            if len(q) >= maximum:
                return max(1, math.ceil(fenetre_s - (t - q[0])))
            q.append(t)
            if len(self._essais) > self._cles_max:                    # mémoire bornée, même sous une pluie de clés inventées
                for k in [k for k, v in self._essais.items() if not v or t - v[-1] >= fenetre_s]:
                    del self._essais[k]
                while len(self._essais) > self._cles_max:
                    del self._essais[next(iter(self._essais))]
            return 0

    def rendre(self, cle: str) -> None:
        """Annule le dernier essai compté (connexion réussie)."""
        with self._verrou:
            q = self._essais.get(cle)
            if q:
                q.pop()
            if not q:
                self._essais.pop(cle, None)

    def oublier(self, cle: str) -> None:
        with self._verrou:
            self._essais.pop(cle, None)

    def vider(self) -> None:
        with self._verrou:
            self._essais.clear()


connexions = Limiteur()
