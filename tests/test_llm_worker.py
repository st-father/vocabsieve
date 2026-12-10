import pytest

from vocabsieve import llm_lemmatizer as llm
from vocabsieve.llm_worker import CallWorker, LlmLookupWorker
from llm_fakes import make_config


def test_worker_emits_result_with_its_generation(monkeypatch):
    seen = {}

    def fake_analyze(word, sentence, config):
        seen["config"] = config
        return llm.LlmResult(lemma="voida", translation="мочь")

    monkeypatch.setattr(llm, "analyze", fake_analyze)

    config = make_config()
    worker = LlmLookupWorker(7, "voi", "En voi tulla.", config)
    emitted = []
    worker.done.connect(lambda gen, word, result: emitted.append((gen, word, result)))

    worker.run()

    assert len(emitted) == 1
    generation, word, result = emitted[0]
    assert generation == 7
    assert word == "voi"
    assert result.lemma == "voida"
    assert seen["config"] is config


def test_worker_emits_error_result_instead_of_raising(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(llm, "analyze", boom)

    worker = LlmLookupWorker(1, "voi", "En voi tulla.", make_config())
    emitted = []
    worker.done.connect(lambda gen, word, result: emitted.append(result))

    worker.run()

    assert len(emitted) == 1
    assert emitted[0].lemma is None
    assert "boom" in emitted[0].error


def test_call_worker_emits_the_return_value():
    worker = CallWorker(lambda: 42)
    got = []
    worker.done.connect(got.append)

    worker.run()

    assert got == [42]


def test_call_worker_emits_the_exception_instead_of_raising():
    def boom():
        raise ValueError("x")

    worker = CallWorker(boom)
    got = []
    worker.done.connect(got.append)

    worker.run()

    assert len(got) == 1
    assert isinstance(got[0], ValueError)
