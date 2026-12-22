"""Accès réseau aux sources externes : cache, délai court, aucune exception qui remonte, aucune donnée personnelle envoyée.

Seuls des noms de substances (information publique) sont envoyés aux sources. Un échec réseau n'est jamais une erreur pour
l'utilisateur : le résultat dit « source indisponible » et, s'il existe, la réponse en cache (marquée périmée) est utilisée."""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from .. import models

UA = "MediScan/1.0 (projet universitaire; contact via le depot GitHub)"   # ASCII obligatoire : un en-tête HTTP non ASCII fait échouer httpx


@dataclass
class Result:
    ok: bool                      # la source a répondu (y compris « introuvable »)
    status: int | None = None
    data: object = None           # JSON décodé ; None si introuvable ou indisponible
    from_cache: bool = False
    stale: bool = False           # réponse en cache plus ancienne que la durée de validité, servie car la source est indisponible
    error: str | None = None
    fetched_at: datetime | None = None

    @property
    def found(self) -> bool:
        return self.ok and self.data is not None


class Fetcher:
    def __init__(self, db: Session, client: httpx.Client | None = None, ttl_hours: int = 24 * 7, timeout: float = 8.0, offline: bool = False):
        self.db, self.ttl, self.offline = db, timedelta(hours=ttl_hours), offline
        self.client = client or httpx.Client(timeout=timeout, headers={"User-Agent": UA, "Accept": "application/json"}, follow_redirects=True)

    @staticmethod
    def _key(url: str, params: dict | None) -> str:
        return hashlib.sha256((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()

    def get_json(self, source_code: str, url: str, params: dict | None = None) -> Result:
        k = self._key(url, params)
        row = self.db.query(models.SourceCache).filter_by(cache_key=k).one_or_none()
        if row and datetime.now() - row.fetched_at < self.ttl:
            return Result(True, row.status, row.payload, from_cache=True, fetched_at=row.fetched_at)
        if self.offline:
            return self._fallback(row, "mode hors ligne")
        try:
            r = self.client.get(url, params=params)
        except httpx.HTTPError as e:
            return self._fallback(row, f"source injoignable ({type(e).__name__})")
        if r.status_code in (200, 404):
            try:
                data = r.json() if r.status_code == 200 else None
            except ValueError:
                return self._fallback(row, "réponse illisible (JSON attendu)")
            if row:
                row.status, row.payload, row.fetched_at = r.status_code, data, datetime.now()
            else:
                row = models.SourceCache(cache_key=k, source_code=source_code, url=str(r.request.url)[:500], status=r.status_code,
                                         payload=data, fetched_at=datetime.now())
                self.db.add(row)
            self.db.commit()
            return Result(True, r.status_code, data, fetched_at=row.fetched_at)
        return self._fallback(row, f"source indisponible (HTTP {r.status_code})")

    def _fallback(self, row, reason: str) -> Result:
        if row is not None:
            return Result(True, row.status, row.payload, from_cache=True, stale=True, error=reason, fetched_at=row.fetched_at)
        return Result(False, None, None, error=reason)
