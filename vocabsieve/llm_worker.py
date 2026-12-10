"""QThread workers for the LLM lookup and the LLM settings tab.

Kept apart from llm_lemmatizer so that module stays Qt-free and unit-testable.
Mirrors the LookupWorker pattern already used by MultiDefinitionWidget.
"""
from typing import Callable

from PyQt5.QtCore import QObject, pyqtSignal

from loguru import logger

from . import llm_lemmatizer as llm


class LlmLookupWorker(QObject):
    # (generation, word, LlmResult) — generation lets a stale reply be dropped
    done = pyqtSignal(int, str, object)
    finished = pyqtSignal()

    def __init__(self, generation: int, word: str, sentence: str, config: llm.LlmConfig):
        super().__init__()
        self.generation = generation
        self.word = word
        self.sentence = sentence
        self.config = config

    def run(self):
        try:
            result = llm.analyze(self.word, self.sentence, self.config)
        except Exception as e:  # pylint: disable=broad-except
            logger.debug(f"LlmLookupWorker failed for {self.word!r}: {e!r}")
            result = llm.LlmResult(error=repr(e))
        self.done.emit(self.generation, self.word, result)
        self.finished.emit()


class CallWorker(QObject):
    """Runs one callable off the UI thread for the settings tab (model list,
    connection test). Emits the return value, or the exception it raised,
    so a failure reaches the UI as data instead of an uncaught-error dialog."""
    done = pyqtSignal(object)
    finished = pyqtSignal()

    def __init__(self, fn: Callable[[], object]):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            value = self.fn()
        except Exception as e:  # pylint: disable=broad-except
            value = e
        self.done.emit(value)
        self.finished.emit()
