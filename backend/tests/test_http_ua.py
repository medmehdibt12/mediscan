"""Un en-tête HTTP non ASCII fait échouer httpx.Client (UnicodeEncodeError) avant toute requête réseau."""
import httpx

from app.connectors import http


def test_user_agent_http_est_ascii():
    http.UA.encode("ascii")
    httpx.Client(headers={"User-Agent": http.UA}).close()
