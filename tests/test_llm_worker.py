import pytest

from vocabsieve import llm_lemmatizer as llm
from vocabsieve.llm_worker import LlmLookupWorker


def test_worker_emits_result_with_its_generation(monkeypatch):
    monkeypatch.setattr(
        llm, "analyze",
        lambda word, sentence, lang: llm.LlmResult(lemma="voida", translation="мочь"))

    worker = LlmLookupWorker(7, "voi", "En voi tulla.", "Russian")
    emitted = []
    worker.done.connect(lambda gen, word, result: emitted.append((gen, word, result)))

    worker.run()

    assert len(emitted) == 1
    generation, word, result = emitted[0]
    assert generation == 7
    assert word == "voi"
    assert result.lemma == "voida"


def test_worker_emits_error_result_instead_of_raising(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(llm, "analyze", boom)

    worker = LlmLookupWorker(1, "voi", "En voi tulla.", "Russian")
    emitted = []
    worker.done.connect(lambda gen, word, result: emitted.append(result))

    worker.run()

    assert len(emitted) == 1
    assert emitted[0].lemma is None
    assert "boom" in emitted[0].error
