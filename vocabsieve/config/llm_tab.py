"""The "LLM" tab of the settings dialog: provider, API key, model, prompt.

Like every tab it saves on change. Two rules keep it from writing what the
user did not choose:
- every programmatic change to the URL, key and model fields (a provider
  switch, filling the model list) happens with that widget's signals blocked;
- the key field writes only when its text differs from what the tab loaded, and
  a key coming from the OPENROUTER_API_KEY variable is never shown in the field,
  so it is never copied into the keyring by tabbing through.
The network work (model list, connection test) runs in CallWorker threads; the
settings it needs are read here, in the UI thread, before the thread starts.
"""
import dataclasses
import sys
import time
from contextlib import contextmanager

from PyQt5.QtCore import QThread, Qt, pyqtSlot
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QCompleter, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QPlainTextEdit, QPushButton, QSpinBox)

from .base_tab import BaseTab
from .. import llm_settings as ls
from ..dictionary import langs_supported
from ..global_names import settings
from ..llm_lemmatizer import DEFAULT_PROMPT, analyze
from ..llm_providers import DEFAULT_PROVIDER_ID, PROVIDERS, fetch_models, get_provider
from ..llm_worker import CallWorker

TEST_WORD = "houses"
TEST_SENTENCE = "The houses on this street are very old."

HINT_REQUESTS = ("◊ One request per deliberate lookup: double-click, Ctrl+D, or a single word / "
                 "VocabSieve JSON copied to the clipboard. Hovering and Ctrl+Shift+D never send one.")
HINT_SOURCE = ('◊ To see the translation, add "LLM Translation" to a dictionary group on the '
               "Sources tab.")
HINT_PLACEHOLDERS = "◊ Placeholders: {word} {sentence} {language} {translation_language}"
ENV_KEY_TEXT = "Using the OPENROUTER_API_KEY environment variable"


@contextmanager
def _quiet(widget):
    """Change a widget without its change signals reaching the autosave handlers."""
    previous = widget.blockSignals(True)
    try:
        yield
    finally:
        widget.blockSignals(previous)


def _key_status_text(location: ls.KeyLocation) -> str:
    if location is ls.KeyLocation.KEYRING:
        return ("Stored in Windows Credential Manager" if sys.platform == "win32"
                else "Stored in the system keyring")
    if location is ls.KeyLocation.SETTINGS:
        return "Stored in VocabSieve settings as plain text"
    if location is ls.KeyLocation.ENVIRONMENT:
        return ENV_KEY_TEXT
    return "No key saved"


class LlmTab(BaseTab):
    def initWidgets(self):
        self.enabled = QCheckBox("Use an LLM for the lemma and translation")
        self.provider = QComboBox()
        self.base_url = QLineEdit()
        self.api_key = QLineEdit()
        self.show_key = QPushButton("Show")
        self.key_status = QLabel()
        self.model = QComboBox()
        self.load_models = QPushButton("Load models")
        self.models_status = QLabel()
        self.translation_language = QComboBox()
        self.timeout = QSpinBox()
        self.test_button = QPushButton("Test connection (sends one request)")
        self.test_status = QLabel()
        self.prompt = QPlainTextEdit()
        self.reset_prompt = QPushButton("Reset to default prompt")
        # Running threads and workers: keep references or Qt collects them mid-run.
        self._threads: list = []
        self._workers: list = []
        self._loaded_key = ""
        self._models_for = ""
        self._test_for = ""
        self._test_started = 0.0
        self._key_loaded = False   # the keyring is read on first show, see _load_key_field

    def setupWidgets(self):
        for provider in PROVIDERS:
            self.provider.addItem(provider.name, provider.id)
        self.api_key.setEchoMode(QLineEdit.Password)
        self.show_key.setCheckable(True)
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        completer = QCompleter(self.model.model(), self.model)
        completer.setFilterMode(Qt.MatchContains)          # OpenRouter lists hundreds of models
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.model.setCompleter(completer)
        self.translation_language.addItems(langs_supported.values())
        self.timeout.setRange(ls.MIN_TIMEOUT, ls.MAX_TIMEOUT)
        self.timeout.setSuffix(" s")
        for label in (self.key_status, self.models_status, self.test_status):
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)   # model replies and server errors may start with "<"

        with _quiet(self.provider):
            self.provider.setCurrentIndex(max(0, self.provider.findData(ls.provider_id(settings))))
        self._load_provider_fields()
        with _quiet(self.prompt):
            self.prompt.setPlainText(settings.value(ls.K_PROMPT, "") or DEFAULT_PROMPT)

        self.provider.currentIndexChanged.connect(self._on_provider_changed)
        self.base_url.editingFinished.connect(self._save_url)
        self.api_key.editingFinished.connect(self._save_key)
        self.show_key.toggled.connect(self._toggle_key_visibility)
        self.model.currentTextChanged.connect(self._save_model)
        self.load_models.clicked.connect(self._start_load_models)
        self.test_button.clicked.connect(self._start_test)
        self.prompt.textChanged.connect(self._save_prompt)
        self.reset_prompt.clicked.connect(self._reset_prompt)

    def setupLayout(self):
        layout = QFormLayout(self)
        layout.addRow(QLabel("<h3>LLM lookup</h3>"))
        layout.addRow(self.enabled)
        for text in (HINT_REQUESTS, HINT_SOURCE):
            hint = QLabel(text)
            hint.setWordWrap(True)
            layout.addRow(hint)
        layout.addRow(QLabel("Provider"), self.provider)
        layout.addRow(QLabel("API URL"), self.base_url)
        key_row = QHBoxLayout()
        key_row.addWidget(self.api_key)
        key_row.addWidget(self.show_key)
        layout.addRow(QLabel("API key"), key_row)
        layout.addRow(QLabel(""), self.key_status)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model, 1)
        model_row.addWidget(self.load_models)
        layout.addRow(QLabel("Model"), model_row)
        layout.addRow(QLabel(""), self.models_status)
        layout.addRow(QLabel("Translate into"), self.translation_language)
        layout.addRow(QLabel("Timeout"), self.timeout)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test_button)
        test_row.addWidget(self.test_status, 1)
        layout.addRow(test_row)
        layout.addRow(QLabel("<h4>Prompt</h4>"))
        layout.addRow(self.prompt)
        placeholders = QLabel(HINT_PLACEHOLDERS)
        placeholders.setWordWrap(True)
        layout.addRow(placeholders)
        layout.addRow(self.reset_prompt)

    def setupAutosave(self):
        self.register_config_handler(self.enabled, ls.K_ENABLED, False)
        self.register_config_handler(self.timeout, ls.K_TIMEOUT, ls.DEFAULT_TIMEOUT)
        # The default is the Google Translate target; registering writes it on first open.
        self.register_config_handler(self.translation_language, ls.K_TRANSLATION,
                                     ls.translation_language(settings), code_translate=True)

    # --- provider-dependent fields ---------------------------------------------

    def _provider_id(self) -> str:
        return self.provider.currentData() or DEFAULT_PROVIDER_ID

    def _load_provider_fields(self) -> None:
        """Show the selected provider's URL, key and model without saving anything."""
        pid = self._provider_id()
        is_custom = pid == "custom"
        with _quiet(self.base_url):
            self.base_url.setText(ls.base_url(settings, pid))
        self.base_url.setReadOnly(not is_custom)
        self.base_url.setPlaceholderText("http://localhost:8080/v1" if is_custom else "")
        if self._key_loaded:
            self._load_key_field()
        with _quiet(self.model):
            self.model.clear()
            self.model.setEditText(ls.model(settings, pid))

    def _load_key_field(self) -> None:
        """Read the key from the keyring into the field. Deferred until the tab is
        first shown: opening Configure builds every tab, and on Linux a keyring read
        can pop up an unlock prompt for someone who never uses the LLM lookup."""
        pid = self._provider_id()
        key, location = ls.load_api_key(settings, pid)
        shown = "" if location is ls.KeyLocation.ENVIRONMENT else key
        with _quiet(self.api_key):
            self.api_key.setText(shown)
        self._loaded_key = shown
        self._key_loaded = True
        if location is ls.KeyLocation.ENVIRONMENT:
            self.api_key.setPlaceholderText(ENV_KEY_TEXT)
        else:
            self.api_key.setPlaceholderText("" if get_provider(pid).key_required else "Optional")
        self.key_status.setText(_key_status_text(location))

    def showEvent(self, event) -> None:  # pylint: disable=invalid-name
        super().showEvent(event)
        if not self._key_loaded:
            self._load_key_field()

    @pyqtSlot(int)
    def _on_provider_changed(self, _index: int) -> None:
        settings.setValue(ls.K_PROVIDER, self._provider_id())
        self._load_provider_fields()
        # A result still in flight belongs to the previous provider: drop its status lines.
        self.models_status.clear()
        self.test_status.clear()

    # --- autosave handlers (user edits only) ------------------------------------

    @pyqtSlot()
    def _save_url(self) -> None:
        if self._provider_id() == "custom":
            settings.setValue(ls.K_CUSTOM_URL, self.base_url.text().strip())

    @pyqtSlot()
    def _save_key(self) -> None:
        if not self._key_loaded:   # nothing on screen to save yet
            return
        text = ls.clean_key(self.api_key.text())
        if text == self._loaded_key:
            return
        pid = self._provider_id()
        ls.save_api_key(settings, pid, text)
        key, location = ls.load_api_key(settings, pid)
        shown = "" if location is ls.KeyLocation.ENVIRONMENT else key
        with _quiet(self.api_key):
            self.api_key.setText(shown)
        self._loaded_key = shown
        if location is ls.KeyLocation.ENVIRONMENT:
            self.api_key.setPlaceholderText(ENV_KEY_TEXT)
        self.key_status.setText(_key_status_text(location))

    @pyqtSlot(bool)
    def _toggle_key_visibility(self, visible: bool) -> None:
        self.api_key.setEchoMode(QLineEdit.Normal if visible else QLineEdit.Password)

    @pyqtSlot(str)
    def _save_model(self, text: str) -> None:
        settings.setValue(ls.K_MODEL_PREFIX + self._provider_id(), text.strip())

    @pyqtSlot()
    def _save_prompt(self) -> None:
        text = self.prompt.toPlainText()
        if not text.strip() or text.strip() == DEFAULT_PROMPT.strip():
            settings.remove(ls.K_PROMPT)     # empty setting = the built-in prompt
        else:
            settings.setValue(ls.K_PROMPT, text)

    @pyqtSlot()
    def _reset_prompt(self) -> None:
        self.prompt.setPlainText(DEFAULT_PROMPT)

    def _commit_fields(self) -> None:
        """Save what is on screen before a button uses the settings (Enter, Alt shortcuts)."""
        self._save_url()
        self._save_key()

    # --- background work ---------------------------------------------------------

    def _run_in_thread(self, fn, button, on_done, on_finished) -> None:
        button.setEnabled(False)
        thread = QThread()
        worker = CallWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(on_done)
        worker.finished.connect(on_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._threads.append(thread)
        self._workers.append(worker)
        thread.start()

    def on_models_loaded(self, models: list[str]) -> None:
        """Fill the model list; the selected model stays what it was."""
        current = self.model.currentText()
        with _quiet(self.model):
            self.model.clear()
            self.model.addItems(models)
            self.model.setEditText(current)

    @pyqtSlot()
    def _start_load_models(self) -> None:
        self._commit_fields()
        pid = self._provider_id()
        url = ls.base_url(settings, pid)
        key = ls.load_api_key(settings, pid)[0]
        timeout = ls.timeout(settings)
        self._models_for = pid
        self.models_status.setText("Loading…")
        self._run_in_thread(lambda: fetch_models(url, key, timeout), self.load_models,
                            self._on_models_done, self._on_models_finished)

    @pyqtSlot(object)
    def _on_models_done(self, value) -> None:
        if self._provider_id() != self._models_for:
            return
        if isinstance(value, Exception):
            self.models_status.setText(str(value))     # fetch_models already redacted the key
            return
        self.on_models_loaded(value)
        self.models_status.setText(f"{len(value)} models")

    @pyqtSlot()
    def _on_models_finished(self) -> None:
        self.load_models.setEnabled(True)

    @pyqtSlot()
    def _start_test(self) -> None:
        self._commit_fields()
        config = dataclasses.replace(ls.build_config(settings), language_name="English")
        self._test_for = self._provider_id()
        self._test_started = time.monotonic()
        self.test_status.setText("Testing…")
        self._run_in_thread(lambda: analyze(TEST_WORD, TEST_SENTENCE, config), self.test_button,
                            self._on_test_done, self._on_test_finished)

    @pyqtSlot(object)
    def _on_test_done(self, result) -> None:
        if self._provider_id() != self._test_for:
            return
        if isinstance(result, Exception):          # analyze() never raises; belt and braces
            self.test_status.setText(f"Error: {type(result).__name__}")
            return
        if result.lemma is None:
            self.test_status.setText(f"Error: {result.error}")
            return
        seconds = time.monotonic() - self._test_started
        translation = result.translation or "(no translation)"
        self.test_status.setText(f'OK: "{TEST_WORD}" → "{result.lemma}" · {translation} ({seconds:.1f} s)')

    @pyqtSlot()
    def _on_test_finished(self) -> None:
        self.test_button.setEnabled(True)
