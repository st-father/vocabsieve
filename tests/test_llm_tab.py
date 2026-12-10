"""Offscreen tests of the LLM settings tab.

They create real widgets and write QSettings, so they only run in the isolated
namespace that VOCABSIEVE_DEBUG=__tests selects (see FINNISH_LLM_NOTES.md, "Run");
without it they are skipped rather than touch the user's settings.
"""
import sys

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QShowEvent

from vocabsieve import llm_settings
from vocabsieve.global_names import settings
from llm_fakes import FakeKeyring

pytestmark = pytest.mark.skipif(settings.applicationName() == "VocabSieve",
                                reason="run with VOCABSIEVE_DEBUG=__tests to isolate QSettings")

from vocabsieve.config.llm_tab import LlmTab  # noqa: E402  (after the isolation check)

SERVICE = "VocabSieve"


class _CountingKeyring(FakeKeyring):
    """Counts reads. (Raising would not show up: load_api_key swallows keyring errors.)"""

    def __init__(self):
        super().__init__()
        self.reads = 0

    def get_password(self, service, username):
        self.reads += 1
        return super().get_password(service, username)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    settings.remove("llm")
    yield
    settings.remove("llm")


def test_status_labels_show_plain_text(monkeypatch):
    monkeypatch.setattr(llm_settings, "_keyring", lambda: FakeKeyring())
    tab = LlmTab()
    for label in (tab.key_status, tab.models_status, tab.test_status):
        assert label.textFormat() == Qt.PlainText


def test_the_keyring_is_read_only_once_the_tab_is_shown(monkeypatch):
    keyring = _CountingKeyring()
    keyring.passwords[(SERVICE, "llm/openrouter")] = "sk-or-test-key"
    monkeypatch.setattr(llm_settings, "_keyring", lambda: keyring)

    tab = LlmTab()   # opening Configure builds every tab; this one is not shown yet
    assert keyring.reads == 0

    tab.showEvent(QShowEvent())
    assert keyring.reads == 1

    expected = ("Stored in Windows Credential Manager" if sys.platform == "win32"
                else "Stored in the system keyring")
    assert tab.key_status.text() == expected
    assert tab.api_key.text() == "sk-or-test-key"


def test_settings_change_only_on_user_edits(monkeypatch):
    monkeypatch.setattr(llm_settings, "_keyring", lambda: FakeKeyring())
    settings.setValue("llm/model/openrouter", "sentinel/model")
    settings.setValue("llm/custom_base_url", "http://sentinel.test/v1")
    tab = LlmTab()
    tab.showEvent(QShowEvent())

    tab.on_models_loaded(["a-model", "z-model"])
    tab.provider.setCurrentIndex(tab.provider.findData("custom"))
    tab.provider.setCurrentIndex(tab.provider.findData("openrouter"))

    assert settings.value("llm/model/openrouter") == "sentinel/model"
    assert settings.value("llm/custom_base_url") == "http://sentinel.test/v1"
    assert settings.value("llm/provider") == "openrouter"
