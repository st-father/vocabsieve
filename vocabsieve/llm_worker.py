"""QThread worker for the per-click LLM lookup.

Kept apart from llm_lemmatizer so that module stays Qt-free and unit-testable.
Mirrors the LookupWorker pattern already used by MultiDefinitionWidget.
"""
from PyQt5.QtCore import QObject, pyqtSignal

from loguru import logger

from . import llm_lemmatizer as llm


class LlmLookupWorker(QObject):
    # (generation, word, LlmResult) — generation lets a stale reply be dropped
    done = pyqtSignal(int, str, object)
    finished = pyqtSignal()

    def __init__(self, generation: int, word: str, sentence: str, target_language: str):
        super().__init__()
        self.generation = generation
        self.word = word
        self.sentence = sentence
        self.target_language = target_language

    def run(self):
        try:
            result = llm.analyze(self.word, self.sentence, self.target_language)
        except Exception as e:  # pylint: disable=broad-except
            logger.debug(f"LlmLookupWorker failed for {self.word!r}: {e!r}")
            result = llm.LlmResult(error=repr(e))
        self.done.emit(self.generation, self.word, result)
        self.finished.emit()
