"""Appel du modèle de langage (Anthropic ou API compatible OpenAI). Sans clé : LLMUnavailable -> réponse extractive."""
import httpx

from ...core.config import Settings


class LLMUnavailable(Exception):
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
