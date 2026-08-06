import pytest

from vocabsieve import llm_lemmatizer as llm


def test_build_prompt_substitutes_placeholders(tmp_path, monkeypatch):
    prompt_file = tmp_path / "fi_lookup.txt"
    prompt_file.write_text("SENTENCE: {sentence}\nWORD: {word}\nTO: {language}\n", encoding="utf-8")
    monkeypatch.setattr(llm, "PROMPT_PATH", prompt_file)

    result = llm.build_prompt("voi", "En voi tulla.", "Russian")

    assert "SENTENCE: En voi tulla." in result
    assert "WORD: voi" in result
    assert "TO: Russian" in result


def test_build_prompt_appends_word_and_sentence_when_placeholders_absent(tmp_path, monkeypatch):
    prompt_file = tmp_path / "fi_lookup.txt"
    prompt_file.write_text("Give me the lemma.", encoding="utf-8")
    monkeypatch.setattr(llm, "PROMPT_PATH", prompt_file)

    result = llm.build_prompt("kissa", "Talossa on kissa.", "Russian")

    assert result.startswith("Give me the lemma.")
    assert "kissa" in result
    assert "Talossa on kissa." in result


def test_build_prompt_falls_back_to_default_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "PROMPT_PATH", tmp_path / "does_not_exist.txt")

    result = llm.build_prompt("kissa", "Talossa on kissa.", "Russian")

    # Assert on wording, not on DEFAULT_PROMPT itself: its placeholders are
    # already substituted by the time build_prompt returns.
    assert "начальную форму" in result
    assert "kissa" in result
    assert "Talossa on kissa." in result
    assert "{word}" not in result and "{sentence}" not in result


def test_build_prompt_falls_back_to_default_when_file_empty(tmp_path, monkeypatch):
    prompt_file = tmp_path / "fi_lookup.txt"
    prompt_file.write_text("   \n\n", encoding="utf-8")
    monkeypatch.setattr(llm, "PROMPT_PATH", prompt_file)

    result = llm.build_prompt("kissa", "Talossa on kissa.", "Russian")

    assert "начальную форму" in result


def test_build_prompt_rereads_file_between_calls(tmp_path, monkeypatch):
    prompt_file = tmp_path / "fi_lookup.txt"
    prompt_file.write_text("FIRST {word}", encoding="utf-8")
    monkeypatch.setattr(llm, "PROMPT_PATH", prompt_file)
    assert "FIRST" in llm.build_prompt("kissa", "", "Russian")

    prompt_file.write_text("SECOND {word}", encoding="utf-8")
    assert "SECOND" in llm.build_prompt("kissa", "", "Russian")


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _completion(content: str):
    return {"choices": [{"message": {"content": content}}]}


@pytest.fixture
def _api_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")


def test_analyze_parses_lemma_and_translation(monkeypatch, _api_key):
    monkeypatch.setattr(
        llm.requests, "post",
        lambda *a, **k: _FakeResponse(_completion('{"lemma": "voida", "translation": "мочь"}')))

    result = llm.analyze("voi", "En voi tulla.", "Russian")

    assert result.lemma == "voida"
    assert result.translation == "мочь"
    assert result.error is None


def test_analyze_tolerates_markdown_fenced_json(monkeypatch, _api_key):
    fenced = '```json\n{"lemma": "olla", "translation": "быть"}\n```'
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: _FakeResponse(_completion(fenced)))

    result = llm.analyze("oon", "Mä oon täällä.", "Russian")

    assert result.lemma == "olla"
    assert result.translation == "быть"


def test_analyze_returns_error_on_malformed_json(monkeypatch, _api_key):
    monkeypatch.setattr(llm.requests, "post",
                        lambda *a, **k: _FakeResponse(_completion("not json at all")))

    result = llm.analyze("voi", "En voi tulla.", "Russian")

    assert result.lemma is None
    assert result.error is not None


def test_analyze_returns_error_on_missing_lemma_field(monkeypatch, _api_key):
    monkeypatch.setattr(llm.requests, "post",
                        lambda *a, **k: _FakeResponse(_completion('{"translation": "мочь"}')))

    result = llm.analyze("voi", "En voi tulla.", "Russian")

    assert result.lemma is None
    assert result.error is not None


def test_analyze_returns_error_on_network_exception(monkeypatch, _api_key):
    def boom(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(llm.requests, "post", boom)

    result = llm.analyze("voi", "En voi tulla.", "Russian")

    assert result.lemma is None
    assert "network down" in result.error


def test_analyze_returns_error_when_key_missing(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    def must_not_be_called(*a, **k):
        raise AssertionError("no request may be made without an API key")

    monkeypatch.setattr(llm.requests, "post", must_not_be_called)

    result = llm.analyze("voi", "En voi tulla.", "Russian")

    assert result.lemma is None
    assert "OPENROUTER_API_KEY" in result.error


def test_is_configured_reflects_env(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert llm.is_configured() is False
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert llm.is_configured() is True


@pytest.fixture(autouse=True)
def _clear_llm_state():
    llm.clear()
    yield
    llm.clear()


def test_lemma_for_returns_stored_lemma_case_insensitively():
    llm.store_result("Voi", llm.LlmResult(lemma="voida", translation="мочь"))
    assert llm.lemma_for("voi") == "voida"
    assert llm.lemma_for("VOI") == "voida"


def test_lemma_for_returns_none_for_other_words():
    llm.store_result("voi", llm.LlmResult(lemma="voida"))
    assert llm.lemma_for("kissa") is None


def test_store_result_replaces_previous_click():
    llm.store_result("voi", llm.LlmResult(lemma="voida"))
    llm.store_result("kissa", llm.LlmResult(lemma="kissa"))
    assert llm.lemma_for("voi") is None
    assert llm.lemma_for("kissa") == "kissa"


def test_failed_result_stores_no_lemma():
    llm.store_result("voi", llm.LlmResult(error="boom"))
    assert llm.lemma_for("voi") is None


def test_stashed_result_matches_word_or_lemma():
    llm.store_result("voi", llm.LlmResult(lemma="voida", translation="мочь"))
    assert llm.stashed_result("voi").translation == "мочь"
    assert llm.stashed_result("voida").translation == "мочь"
    assert llm.stashed_result("kissa") is None


def test_lemma_for_matches_a_quoted_token():
    # lookup() stores 'voi"' (remove_punctuations keeps the quote); readers arrive
    # through lem_pre, which strips it. Both spellings must hit the same entry.
    llm.store_result('voi"', llm.LlmResult(lemma="voida"))
    assert llm.lemma_for('voi"') == "voida"
    assert llm.lemma_for("voi") == "voida"


def test_decide_drops_a_stale_generation():
    assert llm.decide(3, 5, llm.LlmResult(lemma="voida")) == "drop"


def test_decide_stores_a_current_successful_reply():
    assert llm.decide(5, 5, llm.LlmResult(lemma="voida")) == "store"


def test_decide_clears_on_a_current_failed_reply():
    assert llm.decide(5, 5, llm.LlmResult(error="boom")) == "clear"


from vocabsieve.lemmatizer import lem_word, lemmatize


def test_finnish_lemmatize_prefers_llm_result():
    llm.store_result("voi", llm.LlmResult(lemma="voida"))
    assert lem_word("voi", "fi") == "voida"


def test_finnish_lemmatize_falls_back_to_simplemma():
    llm.clear()
    # simplemma's answer for an unambiguous form; no LLM entry present
    assert lem_word("talossa", "fi") == "talo"


def test_finnish_lemmatize_never_raises(monkeypatch):
    def boom(_w):
        raise RuntimeError("boom")

    monkeypatch.setattr(llm, "lemma_for", boom)
    assert lem_word("talossa", "fi") == "talo"


def test_empty_word_is_returned_as_is():
    assert lemmatize("", "fi") == ""


def test_non_finnish_ignores_llm_state():
    llm.store_result("voi", llm.LlmResult(lemma="voida"))
    assert lemmatize("кошки", "ru") == "кошка"
