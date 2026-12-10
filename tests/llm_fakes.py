"""Shared fakes for the LLM tests. Imported as `from llm_fakes import ...`
(tests/ has no __init__.py; pytest puts this folder on sys.path)."""
from vocabsieve.llm_lemmatizer import LlmConfig


def make_config(**overrides) -> LlmConfig:
    values = dict(base_url="https://x.test/v1", model="m", api_key="secret-key", key_required=True,
                  timeout_seconds=8, prompt_template="", language_name="Finnish",
                  translation_language_name="Russian")
    values.update(overrides)
    return LlmConfig(**values)


class FakeStore:
    """dict-backed stand-in for QSettings.

    Mimics what another process reads back from the Windows registry: a bool
    written with setValue comes back as the string "true"/"false" unless
    type=bool is passed, and type=int converts strings.
    """

    def __init__(self, values=None):
        self._values = {}
        for key, value in (values or {}).items():
            self.setValue(key, value)

    def setValue(self, key, value):
        self._values[key] = ("true" if value else "false") if isinstance(value, bool) else value

    def value(self, key, default=None, type=None):  # pylint: disable=redefined-builtin
        raw = self._values.get(key, default)
        if type is bool:
            return raw is True or (isinstance(raw, str) and raw.lower() == "true")
        if type is int and raw is not None:
            return int(raw)
        return raw

    def remove(self, key):
        self._values.pop(key, None)

    def contains(self, key):
        return key in self._values


class FakePasswordDeleteError(Exception):
    """Stands in for keyring.errors.PasswordDeleteError."""


class FakeKeyring:
    """In-memory keyring. Deleting an absent entry raises, like the real backends.
    FakeKeyring(fail=True) behaves like a keyring with no usable backend."""

    def __init__(self, fail=False):
        self.fail = fail
        self.passwords = {}

    def _check(self):
        if self.fail:
            raise RuntimeError("no backend")

    def get_password(self, service, username):
        self._check()
        return self.passwords.get((service, username))

    def set_password(self, service, username, password):
        self._check()
        self.passwords[(service, username)] = password

    def delete_password(self, service, username):
        self._check()
        if (service, username) not in self.passwords:
            raise FakePasswordDeleteError(username)
        del self.passwords[(service, username)]
