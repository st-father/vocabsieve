import pytest
import requests

from vocabsieve import llm_lemmatizer as llm
from llm_fakes import make_config


def test_build_prompt_fills_all_four_placeholders():
    out = llm.build_prompt("{language}|{word}|{sentence}|{translation_language}",
                           "voi", "En voi tulla.", "Finnish", "Russian")
    assert out == "Finnish|voi|En voi tulla.|Russian"


def test_build_prompt_leaves_literal_braces_alone():
    out = llm.build_prompt('Answer like {"lemma": "x"} for {word} in {sentence}',
                           "voi", "s", "Finnish", "Russian")
    assert '{"lemma": "x"}' in out


def test_build_prompt_appends_word_and_sentence_when_missing():
    out = llm.build_prompt("Give me the lemma.", "kissa", "Talossa on kissa.", "Finnish", "Russian")
    assert out.startswith("Give me the lemma.")
    assert "kissa" in out
    assert "Talossa on kissa." in out


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error", response=self)


def _completion(content: str):
    return {"choices": [{"message": {"content": content}}]}


def _ok(content='{"lemma": "voida", "translation": "мочь"}'):
    return _FakeResponse(_completion(content))


class _Recorder:
    """Stand-in for requests.post: returns (or raises) queued replies and records each call."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers or {}, "json": json, "timeout": timeout})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_empty_template_means_default_prompt(monkeypatch):
    rec = _Recorder(_ok())
    monkeypatch.setattr(llm.requests, "post", rec)

    llm.analyze("voi", "En voi tulla.", make_config())

    user_message = rec.calls[0]["json"]["messages"][1]["content"]
    assert 'Give the dictionary form (lemma) of the Finnish word "voi"' in user_message
    assert "En voi tulla." in user_message
    assert "into Russian" in user_message


def test_analyze_uses_the_configured_template(monkeypatch):
    rec = _Recorder(_ok())
    monkeypatch.setattr(llm.requests, "post", rec)

    llm.analyze("voi", "En voi tulla.", make_config(prompt_template="MY {word} / {sentence}"))

    assert rec.calls[0]["json"]["messages"][1]["content"] == "MY voi / En voi tulla."


def test_analyze_posts_to_the_configured_url_with_model_timeout_and_system_prompt(monkeypatch):
    rec = _Recorder(_ok())
    monkeypatch.setattr(llm.requests, "post", rec)

    llm.analyze("voi", "En voi tulla.", make_config())

    call = rec.calls[0]
    assert call["url"] == "https://x.test/v1/chat/completions"
    assert call["json"]["model"] == "m"
    assert call["timeout"] == 8
    assert call["json"]["messages"][0] == {"role": "system", "content": llm.SYSTEM_PROMPT}
    assert call["json"]["response_format"] == {"type": "json_object"}
    assert call["headers"]["Authorization"] == "Bearer secret-key"


def test_analyze_sends_no_authorization_header_without_a_key(monkeypatch):
    rec = _Recorder(_ok())
    monkeypatch.setattr(llm.requests, "post", rec)

    llm.analyze("voi", "En voi tulla.", make_config(api_key="", key_required=False))

    assert "Authorization" not in rec.calls[0]["headers"]


def test_analyze_retries_once_without_response_format_after_http_400(monkeypatch):
    rec = _Recorder(_FakeResponse({"error": "response_format not supported"}, status_code=400), _ok())
    monkeypatch.setattr(llm.requests, "post", rec)

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert len(rec.calls) == 2
    assert "response_format" in rec.calls[0]["json"]
    assert "response_format" not in rec.calls[1]["json"]
    assert result.lemma == "voida"


def test_analyze_does_not_retry_other_http_errors(monkeypatch):
    rec = _Recorder(_FakeResponse({"error": "server"}, status_code=500))
    monkeypatch.setattr(llm.requests, "post", rec)

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert len(rec.calls) == 1
    assert result.lemma is None
    assert result.error


def test_analyze_never_puts_the_key_in_the_error_or_the_log(monkeypatch):
    from loguru import logger
    monkeypatch.setattr(llm.requests, "post", _Recorder(RuntimeError("boom Bearer secret-key")))
    lines = []
    sink_id = logger.add(lines.append, level="DEBUG")
    try:
        result = llm.analyze("voi", "En voi tulla.", make_config())
    finally:
        logger.remove(sink_id)

    assert result.error and "secret-key" not in result.error
    assert lines, "the failed call should have been logged"
    assert all("secret-key" not in str(line) for line in lines)


def test_config_repr_hides_the_key():
    assert "secret-key" not in repr(make_config())


def test_analyze_refuses_an_unconfigured_config_without_a_request(monkeypatch):
    def must_not_be_called(*a, **k):
        raise AssertionError("no request may be made without an API key")

    monkeypatch.setattr(llm.requests, "post", must_not_be_called)

    result = llm.analyze("voi", "En voi tulla.", make_config(api_key=""))

    assert result.lemma is None
    assert result.error


def test_is_configured():
    assert llm.is_configured(make_config()) is True
    assert llm.is_configured(make_config(api_key="")) is False
    assert llm.is_configured(make_config(api_key="", key_required=False)) is True
    assert llm.is_configured(make_config(model="")) is False
    assert llm.is_configured(make_config(base_url="")) is False


def test_analyze_parses_lemma_and_translation(monkeypatch):
    monkeypatch.setattr(llm.requests, "post", _Recorder(_ok()))

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert result.lemma == "voida"
    assert result.translation == "мочь"
    assert result.error is None


def test_analyze_tolerates_markdown_fenced_json(monkeypatch):
    fenced = '```json\n{"lemma": "olla", "translation": "быть"}\n```'
    monkeypatch.setattr(llm.requests, "post", _Recorder(_ok(fenced)))

    result = llm.analyze("oon", "Mä oon täällä.", make_config())

    assert result.lemma == "olla"
    assert result.translation == "быть"


def test_analyze_returns_error_on_malformed_json(monkeypatch):
    monkeypatch.setattr(llm.requests, "post", _Recorder(_ok("not json at all")))

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert result.lemma is None
    assert result.error is not None


def test_analyze_returns_error_on_missing_lemma_field(monkeypatch):
    monkeypatch.setattr(llm.requests, "post", _Recorder(_ok('{"translation": "мочь"}')))

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert result.lemma is None
    assert result.error is not None


def test_analyze_returns_error_on_network_exception(monkeypatch):
    monkeypatch.setattr(llm.requests, "post", _Recorder(OSError("network down")))

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert result.lemma is None
    assert "network down" in result.error


@pytest.fixture(autouse=True)
def _clear_llm_state():
    llm.clear()
    yield
    llm.clear()


def test_lemma_for_returns_stored_lemma_case_insensitively():
    llm.store_result("Voi", llm.LlmResult(lemma="voida", translation="мочь"), "fi")
    assert llm.lemma_for("voi", "fi") == "voida"
    assert llm.lemma_for("VOI", "fi") == "voida"


def test_lemma_for_returns_none_for_other_words():
    llm.store_result("voi", llm.LlmResult(lemma="voida"), "fi")
    assert llm.lemma_for("kissa", "fi") is None


def test_store_result_replaces_previous_click():
    llm.store_result("voi", llm.LlmResult(lemma="voida"), "fi")
    llm.store_result("kissa", llm.LlmResult(lemma="kissa"), "fi")
    assert llm.lemma_for("voi", "fi") is None
    assert llm.lemma_for("kissa", "fi") == "kissa"


def test_failed_result_stores_no_lemma():
    llm.store_result("voi", llm.LlmResult(error="boom"), "fi")
    assert llm.lemma_for("voi", "fi") is None


def test_stashed_result_matches_word_or_lemma():
    llm.store_result("voi", llm.LlmResult(lemma="voida", translation="мочь"), "fi")
    assert llm.stashed_result("voi", "fi").translation == "мочь"
    assert llm.stashed_result("voida", "fi").translation == "мочь"
    assert llm.stashed_result("kissa", "fi") is None


def test_lemma_for_matches_a_quoted_token():
    # lookup() stores 'voi"' (remove_punctuations keeps the quote); readers arrive
    # through lem_pre, which strips it. Both spellings must hit the same entry.
    llm.store_result('voi"', llm.LlmResult(lemma="voida"), "fi")
    assert llm.lemma_for('voi"', "fi") == "voida"
    assert llm.lemma_for("voi", "fi") == "voida"


def test_decide_drops_a_stale_generation():
    assert llm.decide(3, 5, llm.LlmResult(lemma="voida")) == "drop"


def test_decide_stores_a_current_successful_reply():
    assert llm.decide(5, 5, llm.LlmResult(lemma="voida")) == "store"


def test_decide_clears_on_a_current_failed_reply():
    assert llm.decide(5, 5, llm.LlmResult(error="boom")) == "clear"


from vocabsieve.lemmatizer import lem_word, lemmatize


def test_finnish_lemmatize_prefers_llm_result():
    llm.store_result("voi", llm.LlmResult(lemma="voida"), "fi")
    assert lem_word("voi", "fi") == "voida"


def test_finnish_lemmatize_falls_back_to_simplemma():
    llm.clear()
    # simplemma's answer for an unambiguous form; no LLM entry present
    assert lem_word("talossa", "fi") == "talo"


def test_finnish_lemmatize_never_raises(monkeypatch):
    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(llm, "lemma_for", boom)
    assert lem_word("talossa", "fi") == "talo"


def test_empty_word_is_returned_as_is():
    assert lemmatize("", "fi") == ""


def test_other_language_ignores_llm_state():
    llm.store_result("voi", llm.LlmResult(lemma="voida"), "fi")
    assert lemmatize("кошки", "ru") == "кошка"


def test_lemma_for_ignores_another_language():
    llm.store_result("voi", llm.LlmResult(lemma="voida"), "fi")
    assert llm.lemma_for("voi", "et") is None


def test_stashed_result_ignores_another_language():
    llm.store_result("voi", llm.LlmResult(lemma="voida", translation="мочь"), "fi")
    assert llm.stashed_result("voi", "et") is None


def test_estonian_lemmatize_prefers_llm_result():
    llm.store_result("majas", llm.LlmResult(lemma="maja"), "et")
    assert lem_word("majas", "et") == "maja"


def test_empty_or_other_language_stash_skips_the_key_work(monkeypatch):
    # lemmatize() runs for every word of a book analysis; with nothing usable in the
    # stash it must not pay for lem_pre's regexes (the LLM-off path must not get slower).
    def must_not_be_called(*args):
        raise AssertionError("_keys_for must not run when the stash cannot match")

    llm.clear()
    monkeypatch.setattr(llm, "_keys_for", must_not_be_called)
    assert llm.lemma_for("talo", "fi") is None
    assert llm.stashed_result("talo", "fi") is None

    monkeypatch.undo()
    llm.store_result("voi", llm.LlmResult(lemma="voida"), "fi")
    monkeypatch.setattr(llm, "_keys_for", must_not_be_called)
    assert llm.lemma_for("talo", "et") is None
    assert llm.stashed_result("talo", "et") is None


def test_http_error_text_includes_the_server_reply_without_the_key(monkeypatch):
    reply = {"error": {"message": "model gpt-x is not a valid model ID (key secret-key)"}}
    rec = _Recorder(_FakeResponse(reply, status_code=400), _FakeResponse(reply, status_code=400))
    monkeypatch.setattr(llm.requests, "post", rec)

    result = llm.analyze("voi", "En voi tulla.", make_config())

    assert result.lemma is None
    assert "not a valid model ID" in result.error
    assert "secret-key" not in result.error


@pytest.mark.parametrize("content", ['["voida", "мочь"]', '"voida"', "42"])
def test_analyze_reports_a_reply_that_is_not_a_json_object(monkeypatch, content):
    monkeypatch.setattr(llm.requests, "post", _Recorder(_ok(content)))

    result = llm.analyze("voi", "En voi tulla.", make_config())   # must not raise

    assert result.lemma is None
    assert "JSON object" in result.error


def test_build_prompt_does_not_substitute_inside_the_inserted_text():
    out = llm.build_prompt("{word} in {sentence} ({language})", "voi", "see {word} and {language}",
                           "Finnish", "Russian")
    assert out == "voi in see {word} and {language} (Finnish)"
