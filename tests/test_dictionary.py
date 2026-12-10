import pytest

from vocabsieve.dictionary import getDictsForLang


@pytest.mark.parametrize("lang", ["fi", "et", "hu", "en"])
def test_llm_translation_is_offered_for_every_language(lang):
    assert "LLM Translation" in getDictsForLang(lang, [])
