import pytest

from vocabsieve import llm_lemmatizer as llm
from vocabsieve.models import DisplayMode, LemmaPolicy, SourceOptions
from vocabsieve.sources.llm_translation_source import LLMTranslationSource


@pytest.fixture
def source():
    options = SourceOptions(
        lemma_policy=LemmaPolicy.no_lemma,
        display_mode=DisplayMode.markdown,
        skip_top=0,
        collapse_newlines=0,
    )
    return LLMTranslationSource("fi", options)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """This source must never call the model. Any attempt fails the test."""
    def must_not_be_called(*a, **k):
        raise AssertionError("LLMTranslationSource must not call the network")

    monkeypatch.setattr(llm, "analyze", must_not_be_called)
    llm.clear()
    yield
    llm.clear()


def test_uses_the_stashed_translation(source):
    llm.store_result("voi", llm.LlmResult(lemma="voida", translation="мочь"), "fi")

    assert source._lookup("voi").definition == "мочь"


def test_stash_matches_the_lemma_too(source):
    llm.store_result("voi", llm.LlmResult(lemma="voida", translation="мочь"), "fi")

    assert source._lookup("voida").definition == "мочь"


def test_stash_miss_returns_an_error_and_makes_no_call(source):
    # This is the bulk-import / word-rules / after-a-failed-click path.
    result = source._lookup("kissa")

    assert result.definition is None
    assert "no LLM result" in result.error


def test_propagates_a_failed_lookups_error(source):
    llm.store_result("kissa", llm.LlmResult(error="network down"), "fi")

    result = source._lookup("kissa")

    assert result.definition is None
    assert "network down" in result.error


def test_returns_error_when_the_reply_had_no_translation(source):
    llm.store_result("kissa", llm.LlmResult(lemma="kissa", translation=None), "fi")

    result = source._lookup("kissa")

    assert result.definition is None
    assert result.error is not None


def test_source_for_another_language_does_not_see_the_stash():
    llm.store_result("voi", llm.LlmResult(lemma="voida", translation="мочь"), "fi")
    options = SourceOptions(lemma_policy=LemmaPolicy.no_lemma, display_mode=DisplayMode.markdown,
                            skip_top=0, collapse_newlines=0)

    assert LLMTranslationSource("et", options)._lookup("voi").definition is None
