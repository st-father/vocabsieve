import pytest

from vocabsieve import llm_settings
from vocabsieve.llm_settings import KeyLocation
from llm_fakes import FakeKeyring, FakeStore

SERVICE = "VocabSieve"


@pytest.fixture(autouse=True)
def fake_keyring(monkeypatch):
    """Never touch the developer's real key: no env variable, no real keyring."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    fake = FakeKeyring()
    monkeypatch.setattr(llm_settings, "_keyring", lambda: fake)
    return fake


class _ForbiddenKeyring:
    def __getattr__(self, name):
        raise AssertionError(f"keyring.{name} must not be called while the LLM lookup is disabled")


@pytest.mark.parametrize("seed", [{}, {"llm/enabled": False}])
def test_disabled_returns_none_and_never_reads_the_keyring(monkeypatch, seed):
    monkeypatch.setattr(llm_settings, "_keyring", lambda: _ForbiddenKeyring())
    store = FakeStore(seed)
    assert llm_settings.load_config(store) is None


def test_enabled_openrouter_config(fake_keyring):
    fake_keyring.passwords[(SERVICE, "llm/openrouter")] = "k"
    store = FakeStore({"llm/enabled": True, "target_language": "fi", "llm/translation_language": "ru"})

    config = llm_settings.load_config(store)

    assert config is not None
    assert config.base_url == "https://openrouter.ai/api/v1"
    assert config.model == "google/gemini-3.5-flash-lite"
    assert config.api_key == "k"
    assert config.key_required is True
    assert config.language_name == "Finnish"
    assert config.translation_language_name == "Russian"
    assert config.timeout_seconds == 8
    assert config.prompt_template == ""


def test_enabled_but_unconfigured_returns_none():
    store = FakeStore({"llm/enabled": True, "llm/provider": "openai"})   # no key, no model
    assert llm_settings.load_config(store) is None


def test_unknown_provider_falls_back_to_openrouter():
    assert llm_settings.provider_id(FakeStore({"llm/provider": "gone"})) == "openrouter"


@pytest.mark.parametrize("raw", ["  sk-x\n", "sk-\nx", "sk-x\u200b", "sk-x\u044b", "\u200b sk-x", "sk-x \u200b"])
def test_key_is_cleaned_before_saving(fake_keyring, raw):
    store = FakeStore()
    assert llm_settings.save_api_key(store, "openai", raw) is KeyLocation.KEYRING
    assert fake_keyring.passwords[(SERVICE, "llm/openai")] == "sk-x"
    assert llm_settings.load_api_key(store, "openai") == ("sk-x", KeyLocation.KEYRING)


def test_keyring_failure_falls_back_to_plain_settings(monkeypatch):
    monkeypatch.setattr(llm_settings, "_keyring", lambda: FakeKeyring(fail=True))
    store = FakeStore()

    assert llm_settings.save_api_key(store, "openai", "sk-x") is KeyLocation.SETTINGS
    assert store.value("llm/api_key/openai") == "sk-x"
    assert llm_settings.load_api_key(store, "openai") == ("sk-x", KeyLocation.SETTINGS)


def test_missing_keyring_package_falls_back_to_plain_settings(monkeypatch):
    monkeypatch.setattr(llm_settings, "_keyring", lambda: None)
    store = FakeStore()

    assert llm_settings.save_api_key(store, "openai", "sk-x") is KeyLocation.SETTINGS
    assert llm_settings.load_api_key(store, "openai") == ("sk-x", KeyLocation.SETTINGS)


def test_saving_to_the_keyring_removes_a_plain_settings_copy(fake_keyring):
    store = FakeStore({"llm/api_key/openai": "old"})
    assert llm_settings.save_api_key(store, "openai", "sk-x") is KeyLocation.KEYRING
    assert not store.contains("llm/api_key/openai")


def test_empty_key_deletes_both_copies(fake_keyring):
    fake_keyring.passwords[(SERVICE, "llm/openai")] = "k"
    store = FakeStore({"llm/api_key/openai": "s"})

    assert llm_settings.save_api_key(store, "openai", "  ") is KeyLocation.NONE
    assert (SERVICE, "llm/openai") not in fake_keyring.passwords
    assert not store.contains("llm/api_key/openai")


def test_empty_key_with_nothing_stored_returns_none(fake_keyring):
    store = FakeStore({"llm/api_key/openai": "s"})   # keyring empty: delete_password raises

    assert llm_settings.save_api_key(store, "openai", "") is KeyLocation.NONE
    assert not store.contains("llm/api_key/openai")


def test_key_lookup_order(monkeypatch, fake_keyring):
    monkeypatch.setenv("OPENROUTER_API_KEY", "env")
    fake_keyring.passwords[(SERVICE, "llm/openrouter")] = "k"
    store = FakeStore({"llm/api_key/openrouter": "s"})

    assert llm_settings.load_api_key(store, "openrouter") == ("k", KeyLocation.KEYRING)
    del fake_keyring.passwords[(SERVICE, "llm/openrouter")]
    assert llm_settings.load_api_key(store, "openrouter") == ("s", KeyLocation.SETTINGS)
    store.remove("llm/api_key/openrouter")
    assert llm_settings.load_api_key(store, "openrouter") == ("env", KeyLocation.ENVIRONMENT)


def test_environment_key_only_for_openrouter(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "env")
    store = FakeStore()
    assert llm_settings.load_api_key(store, "openrouter") == ("env", KeyLocation.ENVIRONMENT)
    assert llm_settings.load_api_key(store, "openai") == ("", KeyLocation.NONE)


def test_model_is_remembered_per_provider():
    store = FakeStore({"llm/model/openai": "gpt-x", "llm/model/groq": "llama"})
    assert llm_settings.model(store, "openai") == "gpt-x"
    assert llm_settings.model(store, "groq") == "llama"
    assert llm_settings.model(store, "openrouter") == "google/gemini-3.5-flash-lite"
    assert llm_settings.model(store, "mistral") == ""


def test_custom_provider_uses_the_custom_url_and_needs_no_key():
    store = FakeStore({"llm/enabled": True, "llm/provider": "custom",
                       "llm/custom_base_url": "http://my.box:8080/v1", "llm/model/custom": "local-m"})

    config = llm_settings.load_config(store)

    assert config is not None
    assert config.base_url == "http://my.box:8080/v1"
    assert config.api_key == ""
    assert config.key_required is False
    assert llm_settings.base_url(store, "openai") == "https://api.openai.com/v1"


@pytest.mark.parametrize("stored, expected", [("300", 120), ("0", 1), ("abc", 8), (None, 8), ("15", 15)])
def test_timeout_is_clamped_and_parsed(stored, expected):
    store = FakeStore({} if stored is None else {"llm/timeout": stored})
    assert llm_settings.timeout(store) == expected


def test_translation_language_defaults_to_gtrans_lang():
    assert llm_settings.translation_language(FakeStore({"gtrans_lang": "de"})) == "de"
    assert llm_settings.translation_language(
        FakeStore({"gtrans_lang": "de", "llm/translation_language": "ru"})) == "ru"
    assert llm_settings.translation_language(FakeStore()) == "en"


def test_custom_prompt_reaches_the_config(fake_keyring):
    fake_keyring.passwords[(SERVICE, "llm/openrouter")] = "k"
    store = FakeStore({"llm/enabled": True, "llm/prompt": "MY {word}"})
    assert llm_settings.load_config(store).prompt_template == "MY {word}"
