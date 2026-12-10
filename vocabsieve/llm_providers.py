"""OpenAI-compatible LLM providers: presets, URL building, model lists.

Every preset speaks the same protocol (POST {base}/chat/completions,
GET {base}/models, key as "Authorization: Bearer"), so a provider is just a
base URL plus a few facts about it. Qt-free so it can be unit-tested without a
QApplication.
"""
from dataclasses import dataclass

import requests


@dataclass(frozen=True, slots=True)
class Provider:
    id: str
    name: str
    base_url: str        # "" for the custom provider: the user types it
    key_required: bool
    default_model: str   # "" when the user must pick one


# Base URLs checked against each provider's documentation on 2026-12-10.
PROVIDERS: tuple[Provider, ...] = (
    Provider("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", True,
             "google/gemini-3.5-flash-lite"),
    Provider("openai", "OpenAI", "https://api.openai.com/v1", True, ""),
    Provider("gemini", "Google Gemini",
             "https://generativelanguage.googleapis.com/v1beta/openai", True, ""),
    Provider("deepseek", "DeepSeek", "https://api.deepseek.com", True, ""),
    Provider("mistral", "Mistral", "https://api.mistral.ai/v1", True, ""),
    Provider("groq", "Groq", "https://api.groq.com/openai/v1", True, ""),
    Provider("ollama", "Ollama (local)", "http://localhost:11434/v1", False, ""),
    Provider("lmstudio", "LM Studio (local)", "http://localhost:1234/v1", False, ""),
    Provider("custom", "Custom (OpenAI-compatible)", "", False, ""),
)

DEFAULT_PROVIDER_ID = "openrouter"

_BY_ID = {provider.id: provider for provider in PROVIDERS}
_CHAT_SUFFIX = "/chat/completions"


def get_provider(provider_id: str) -> Provider:
    """The preset with this id; an unknown id falls back to OpenRouter."""
    return _BY_ID.get(provider_id, _BY_ID[DEFAULT_PROVIDER_ID])


def normalize_base_url(url: str) -> str:
    """Accept a base URL however the user typed it: spaces, a trailing slash,
    or the full chat-completions endpoint pasted from a provider's docs."""
    url = (url or "").strip().rstrip("/")
    for suffix in (_CHAT_SUFFIX, "/models"):
        if url.endswith(suffix):
            url = url[:-len(suffix)].rstrip("/")
    return url


def chat_url(base_url: str) -> str:
    return normalize_base_url(base_url) + _CHAT_SUFFIX


def models_url(base_url: str) -> str:
    return normalize_base_url(base_url) + "/models"


# Local servers (Ollama, LM Studio) accept any placeholder key such as "x" or
# "lm-studio"; a string this short is not a secret, and replacing every "x" in an
# error message would only garble it. Real provider keys are far longer.
_MIN_SECRET_LENGTH = 8


def redact_key(text: str, key: str) -> str:
    """Hide every occurrence of the API key in text bound for a log or the UI."""
    return text.replace(key, "***") if len(key or "") >= _MIN_SECRET_LENGTH else text


def describe_error(error: Exception, key: str) -> str:
    """A key-free, one-line description of a failed request for the log and the UI.

    For an HTTP error it adds the start of the server's reply: "400 Bad Request"
    alone does not say whether the model id or the key was wrong, and that is
    exactly what "Test connection" is for.
    """
    text = f"{type(error).__name__}: {error}"
    response = getattr(error, "response", None)
    if isinstance(error, requests.HTTPError) and response is not None:
        body = " ".join((getattr(response, "text", "") or "").split())[:200]
        if body:
            text += f" — {body}"
    return redact_key(text, key)


def parse_models(payload: object) -> list[str]:
    """Model ids from an OpenAI-style {"data": [{"id": ...}]} reply, sorted.

    Gemini lists ids as "models/<name>"; both forms work as a model name, the
    short one reads better in a list.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError(f"unexpected models reply: {str(payload)[:200]!r}")
    ids = set()
    for item in payload["data"]:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]:
            model_id = item["id"]
            ids.add(model_id[len("models/"):] if model_id.startswith("models/") else model_id)
    return sorted(ids)


def fetch_models(base_url: str, api_key: str, timeout: float) -> list[str]:
    """GET {base}/models. Raises RuntimeError with a key-free message on failure."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        response = requests.get(models_url(base_url), headers=headers, timeout=timeout)
        response.raise_for_status()
    except Exception as e:  # pylint: disable=broad-except
        raise RuntimeError(describe_error(e, api_key)) from None
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("server did not return JSON") from None
    try:
        return parse_models(payload)
    except ValueError as e:
        raise RuntimeError(redact_key(str(e), api_key)) from None
