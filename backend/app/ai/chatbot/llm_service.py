"""Appel du modèle de langage : Ollama (local), Anthropic ou API compatible OpenAI. Non configuré : LLMUnavailable -> réponse extractive."""
import re

import httpx

from ...core.config import Settings


class LLMUnavailable(Exception):
    pass


OLLAMA_URL = "http://127.0.0.1:11434"      # 127.0.0.1 et pas « localhost » : sous Windows, localhost essaie d'abord IPv6 et perd du temps


def ollama(s: Settings, systeme: str, messages: list[dict], client: httpx.Client | None = None, *, temperature: float = 0.2,
           max_tokens: int = 320, schema: dict | None = None, attente: float | None = None) -> str:
    """API d'origine d'Ollama : contrairement à /v1, elle permet de fixer la taille du contexte. Réflexion désactivée (trop lente ici)."""
    own = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(attente or s.llm_timeout_s, connect=3.0), trust_env=False)
    corps = {"model": s.llm_model, "messages": [{"role": "system", "content": systeme}, *messages], "stream": False, "think": False,
             "keep_alive": s.llm_keep_alive, "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": s.llm_context}}
    if schema:
        corps["format"] = schema
    try:
        r = client.post((s.llm_base_url or OLLAMA_URL).rstrip("/") + "/api/chat", json=corps)
        r.raise_for_status()
        texte = r.json()["message"]["content"]
        return re.sub(r"<think>.*?(?:</think>|$)", "", texte, flags=re.S).strip()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError) as e:
        raise LLMUnavailable(f"appel Ollama échoué : {type(e).__name__}") from e
    finally:
        if own:
            client.close()


def decharger(s: Settings) -> None:
    """Demande à Ollama de libérer la mémoire du modèle. Sans effet s'il est éteint."""
    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=2.0), trust_env=False) as c:
            c.post((s.llm_base_url or OLLAMA_URL).rstrip("/") + "/api/generate", json={"model": s.llm_model, "keep_alive": 0})
    except (httpx.HTTPError, httpx.InvalidURL):
        pass


def generate(settings: Settings, system: str, history: list[dict], client: httpx.Client | None = None) -> str:
    """history = [{"role": "user"|"assistant", "content": str}, ...] (le dernier est la question)."""
    provider = settings.llm_provider.lower()
    if provider == "none" or not settings.llm_api_key or not settings.llm_model:
        raise LLMUnavailable("aucun LLM configuré")
    own = client is None
    client = client or httpx.Client(timeout=settings.llm_timeout_s)
    try:
        if provider == "anthropic":
            url = (settings.llm_base_url or "https://api.anthropic.com") + "/v1/messages"
            r = client.post(url, headers={"x-api-key": settings.llm_api_key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"},
                            json={"model": settings.llm_model, "max_tokens": 700, "system": system, "messages": history})
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text").strip()
        if provider == "openai":
            url = (settings.llm_base_url or "https://api.openai.com/v1") + "/chat/completions"
            r = client.post(url, headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                            json={"model": settings.llm_model, "max_tokens": 700,
                                  "messages": [{"role": "system", "content": system}, *history]})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
        raise LLMUnavailable(f"fournisseur inconnu : {provider}")
    except httpx.HTTPError as e:
        raise LLMUnavailable(f"appel LLM échoué : {type(e).__name__}") from e
    finally:
        if own:
            client.close()
