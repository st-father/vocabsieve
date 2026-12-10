"""LLM lookup settings: QSettings keys, API key storage, and building an LlmConfig.

Every function takes `store`, any QSettings-like object (value / setValue /
remove), so this module imports nothing from Qt and is tested with a dict-backed
fake. The UI thread calls load_config(settings) at click time; the LLM tab reads
and writes the same keys.

The API key lives in the system keyring (Windows Credential Manager on Windows)
through the `keyring` package. When keyring is missing or has no usable backend,
the key falls back to plain QSettings and the tab says so.
"""
import os
from enum import Enum
from typing import Optional

from loguru import logger

from .constants import langcodes
from .llm_lemmatizer import LlmConfig, is_configured
from .llm_providers import DEFAULT_PROVIDER_ID, get_provider

K_ENABLED = "llm/enabled"
K_PROVIDER = "llm/provider"
K_CUSTOM_URL = "llm/custom_base_url"
K_MODEL_PREFIX = "llm/model/"
K_TIMEOUT = "llm/timeout"
K_TRANSLATION = "llm/translation_language"
K_PROMPT = "llm/prompt"
K_KEY_PREFIX = "llm/api_key/"

KEYRING_SERVICE = "VocabSieve"
ENV_KEY = "OPENROUTER_API_KEY"   # back-compat with the env-variable setup, OpenRouter only

DEFAULT_TIMEOUT = 8
MIN_TIMEOUT = 1
MAX_TIMEOUT = 120


class KeyLocation(Enum):
    KEYRING = "keyring"
    SETTINGS = "settings"
    ENVIRONMENT = "environment"
    NONE = "none"


def _keyring():
    """The keyring module, or None when it is not installed."""
    try:
        import keyring  # pylint: disable=import-outside-toplevel
    except ImportError:
        return None
    return keyring


def _username(provider_id: str) -> str:
    return f"llm/{provider_id}"


def _text(store, key: str, default: str = "") -> str:
    value = store.value(key, default)
    if value is None:
        return default
    return value if isinstance(value, str) else str(value)


def clean_key(key: str) -> str:
    """Keep printable ASCII only, then strip.

    A key pasted with a newline, a zero-width space or a letter from another
    keyboard layout would otherwise make requests raise an error whose text
    carries the whole Authorization header. Filtering first matters: strip()
    does not treat a zero-width space as whitespace, so a space behind one
    would survive and go out as "Bearer  key".
    """
    return "".join(c for c in (key or "") if " " <= c <= "~").strip()


def provider_id(store) -> str:
    return get_provider(_text(store, K_PROVIDER, DEFAULT_PROVIDER_ID)).id


def base_url(store, provider_id: str) -> str:  # pylint: disable=redefined-outer-name
    provider = get_provider(provider_id)
    if provider.id == "custom":
        return _text(store, K_CUSTOM_URL).strip()
    return provider.base_url


def model(store, provider_id: str) -> str:  # pylint: disable=redefined-outer-name
    return _text(store, K_MODEL_PREFIX + provider_id).strip() or get_provider(provider_id).default_model


def timeout(store) -> int:
    try:
        value = int(store.value(K_TIMEOUT, DEFAULT_TIMEOUT))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT
    return max(MIN_TIMEOUT, min(MAX_TIMEOUT, value))


def translation_language(store) -> str:
    """Language code to translate into: the tab's own setting, else the Google
    Translate target, else English."""
    return _text(store, K_TRANSLATION).strip() or _text(store, "gtrans_lang").strip() or "en"


def _language_name(code: str) -> str:
    return langcodes.get(code, code)


def save_api_key(store, provider_id: str, key: str) -> KeyLocation:  # pylint: disable=redefined-outer-name
    """Store (or, for an empty key, delete) the key for one provider."""
    key = clean_key(key)
    keyring = _keyring()
    if not key:
        if keyring is not None:
            try:
                keyring.delete_password(KEYRING_SERVICE, _username(provider_id))
            except Exception:  # pylint: disable=broad-except
                pass   # nothing stored there, or no usable backend: nothing to delete
        store.remove(K_KEY_PREFIX + provider_id)
        return KeyLocation.NONE
    if keyring is not None:
        try:
            keyring.set_password(KEYRING_SERVICE, _username(provider_id), key)
        except Exception as e:  # pylint: disable=broad-except
            logger.info(f"keyring unavailable ({type(e).__name__}); storing the API key in settings")
        else:
            store.remove(K_KEY_PREFIX + provider_id)
            return KeyLocation.KEYRING
    store.setValue(K_KEY_PREFIX + provider_id, key)
    return KeyLocation.SETTINGS


def load_api_key(store, provider_id: str) -> tuple[str, KeyLocation]:  # pylint: disable=redefined-outer-name
    """The key and where it came from: keyring, settings fallback, then (for
    OpenRouter only) the OPENROUTER_API_KEY environment variable."""
    keyring = _keyring()
    if keyring is not None:
        try:
            key = clean_key(keyring.get_password(KEYRING_SERVICE, _username(provider_id)) or "")
        except Exception as e:  # pylint: disable=broad-except
            logger.debug(f"keyring read failed ({type(e).__name__})")
            key = ""
        if key:
            return key, KeyLocation.KEYRING
    key = clean_key(_text(store, K_KEY_PREFIX + provider_id))
    if key:
        return key, KeyLocation.SETTINGS
    if provider_id == "openrouter":
        key = clean_key(os.environ.get(ENV_KEY, ""))
        if key:
            return key, KeyLocation.ENVIRONMENT
    return "", KeyLocation.NONE


def build_config(store) -> LlmConfig:
    """The config for the selected provider, whether or not the lookup is enabled."""
    pid = provider_id(store)
    return LlmConfig(
        base_url=base_url(store, pid),
        model=model(store, pid),
        api_key=load_api_key(store, pid)[0],
        key_required=get_provider(pid).key_required,
        timeout_seconds=timeout(store),
        prompt_template=_text(store, K_PROMPT),
        language_name=_language_name(_text(store, "target_language", "en") or "en"),
        translation_language_name=_language_name(translation_language(store)),
    )


def load_config(store) -> Optional[LlmConfig]:
    """The config to use for a click, or None when the lookup is off or incomplete.

    type=bool matters: another process reads a stored False back from the
    registry as the string "false", which is truthy.
    """
    if not store.value(K_ENABLED, False, type=bool):
        return None
    config = build_config(store)
    return config if is_configured(config) else None
