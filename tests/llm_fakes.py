"""Shared fakes for the LLM tests. Imported as `from llm_fakes import ...`
(tests/ has no __init__.py; pytest puts this folder on sys.path)."""
from vocabsieve.llm_lemmatizer import LlmConfig


def make_config(**overrides) -> LlmConfig:
    values = dict(base_url="https://x.test/v1", model="m", api_key="secret-key", key_required=True,
                  timeout_seconds=8, prompt_template="", language_name="Finnish",
                  translation_language_name="Russian")
    values.update(overrides)
    return LlmConfig(**values)
