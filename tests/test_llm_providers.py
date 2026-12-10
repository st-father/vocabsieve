import pytest

from vocabsieve import llm_providers
from vocabsieve.llm_providers import (PROVIDERS, chat_url, fetch_models, get_provider, models_url,
                                      parse_models, redact_key)


def test_presets_match_the_spec_table():
    ids = [p.id for p in PROVIDERS]
    assert ids == ["openrouter", "openai", "gemini", "deepseek", "mistral",
                   "groq", "ollama", "lmstudio", "custom"]
    assert get_provider("gemini").base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert get_provider("ollama").key_required is False
    assert get_provider("lmstudio").key_required is False
    assert get_provider("custom").key_required is False
    assert get_provider("custom").base_url == ""
    assert get_provider("openai").key_required is True
    assert get_provider("openrouter").default_model == "google/gemini-3.5-flash-lite"
    assert all(p.default_model == "" for p in PROVIDERS if p.id != "openrouter")


def test_unknown_provider_falls_back_to_openrouter():
    assert get_provider("nonsense").id == "openrouter"


@pytest.mark.parametrize("url", [
    "https://x.test/v1",
    "https://x.test/v1/",
    " https://x.test/v1/chat/completions ",
])
def test_chat_url_tolerates_how_the_user_typed_it(url):
    assert chat_url(url) == "https://x.test/v1/chat/completions"
    assert models_url(url) == "https://x.test/v1/models"


def test_parse_models_sorts_dedups_and_strips_gemini_prefix():
    payload = {"data": [{"id": "models/gemini-3.5-flash"}, {"id": "b"}, {"id": "a"}, {"id": "b"}]}
    assert parse_models(payload) == ["a", "b", "gemini-3.5-flash"]


def test_parse_models_accepts_an_empty_list():
    assert parse_models({"data": []}) == []


@pytest.mark.parametrize("payload", ["<html>502</html>", {"error": "x"}, {"data": "x"}])
def test_parse_models_rejects_unexpected_payloads(payload):
    with pytest.raises(ValueError):
        parse_models(payload)


class _Response:
    def __init__(self, payload=None, json_error=None):
        self._payload = payload
        self._json_error = json_error

    def raise_for_status(self):
        pass

    def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload


def _capture_get(monkeypatch, response):
    seen = {}

    def fake_get(url, headers=None, timeout=None):
        seen.update(url=url, headers=headers or {}, timeout=timeout)
        return response

    monkeypatch.setattr(llm_providers.requests, "get", fake_get)
    return seen


def test_fetch_models_sends_key_only_when_present(monkeypatch):
    seen = _capture_get(monkeypatch, _Response({"data": [{"id": "m"}]}))
    assert fetch_models("https://x.test/v1", "k", 5) == ["m"]
    assert seen["url"] == "https://x.test/v1/models"
    assert seen["headers"]["Authorization"] == "Bearer k"
    assert seen["timeout"] == 5

    seen = _capture_get(monkeypatch, _Response({"data": []}))
    fetch_models("https://x.test/v1", "", 5)
    assert "Authorization" not in seen["headers"]


def test_fetch_models_reports_a_non_json_reply(monkeypatch):
    _capture_get(monkeypatch, _Response(json_error=ValueError("Expecting value: line 1 column 1")))
    with pytest.raises(RuntimeError, match="did not return JSON"):
        fetch_models("https://x.test/v1", "k", 5)


def test_fetch_models_never_puts_the_key_in_the_exception(monkeypatch):
    def fake_get(*args, **kwargs):
        raise RuntimeError("boom Bearer secret-key")

    monkeypatch.setattr(llm_providers.requests, "get", fake_get)
    with pytest.raises(RuntimeError) as excinfo:
        fetch_models("https://x.test/v1", "secret-key", 5)
    assert "secret-key" not in str(excinfo.value)


def test_redact_key():
    assert redact_key("a secret-key b secret-key", "secret-key") == "a *** b ***"
    assert redact_key("nothing", "") == "nothing"


class _ErrorResponse:
    status_code = 401
    text = '{"error": "Invalid API key secret-key"}'

    def raise_for_status(self):
        raise llm_providers.requests.HTTPError("401 Client Error: Unauthorized", response=self)


def test_fetch_models_error_includes_the_server_reply_without_the_key(monkeypatch):
    _capture_get(monkeypatch, _ErrorResponse())
    with pytest.raises(RuntimeError) as excinfo:
        fetch_models("https://x.test/v1", "secret-key", 5)
    assert "Invalid API key" in str(excinfo.value)
    assert "secret-key" not in str(excinfo.value)


def test_redact_key_leaves_text_alone_for_short_dummy_keys():
    # Local servers accept any key; "x" or "lm" are not secrets, and replacing every
    # "x" would garble the error text ("e***ceeded").
    assert redact_key("Max retries exceeded", "x") == "Max retries exceeded"
    assert redact_key("token secret-key here", "secret-key") == "token *** here"


@pytest.mark.parametrize("url", ["https://x.test/v1/models", "https://x.test/v1/models/"])
def test_a_pasted_models_url_is_normalized_too(url):
    assert chat_url(url) == "https://x.test/v1/chat/completions"
    assert models_url(url) == "https://x.test/v1/models"
