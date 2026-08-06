"""LLM-backed Finnish lookup for VocabSieve (cycle 3).

Replaces the Stanza lemmatizer. One call per click returns both the lemma
(in the context of the sentence) and a translation. Deliberately free of Qt
imports so it can be unit-tested without a QApplication; the threading wrapper
lives in llm_worker.py.
"""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Optional

import requests
from loguru import logger

API_URL = "https://openrouter.ai/api/v1/chat/completions"
# Chosen on live subtitle mining: fast enough to stay well inside TIMEOUT_SECONDS
# and accurate enough on Finnish. Override per-run with VOCABSIEVE_LLM_MODEL.
DEFAULT_MODEL = "google/gemini-3.5-flash-lite"
# Short on purpose: the fallback is instant simplemma, so a long wait buys
# nothing but a frozen-looking window with no feedback.
TIMEOUT_SECONDS = 8

_JSON_OBJECT = re.compile(r"\{.*\}", re.S)


@dataclass(frozen=True, slots=True)
class LlmResult:
    """One click's answer. `lemma is None` means the call failed; `error` says why."""
    lemma: Optional[str] = None
    translation: Optional[str] = None
    error: Optional[str] = None


def is_configured() -> bool:
    return bool(os.environ.get("OPENROUTER_API_KEY"))


PROMPT_PATH = Path(__file__).parent / "prompts" / "fi_lookup.txt"

# Identical to vocabsieve/prompts/fi_lookup.txt. Kept byte-for-byte the same so
# the fallback cannot quietly differ from the file the user actually edits.
DEFAULT_PROMPT = """Укажи **начальную форму** (lemma) слова {word} из предложения {sentence}.

Приведи все основные варианты перевода этой начальной формы на русский язык через запятую, как в словаре. Если это идиома — укажи это явно."""

_logged_prompt_path = False


def _read_prompt() -> str:
    """Read the editable prompt, falling back to DEFAULT_PROMPT.

    Re-read on every call on purpose: editing the file takes effect on the next
    click, with no restart. The read costs microseconds against a ~1s network call.
    """
    global _logged_prompt_path
    try:
        text = PROMPT_PATH.read_text(encoding="utf-8")
    except OSError as e:
        logger.debug(f"LLM prompt file unreadable ({PROMPT_PATH}): {e!r}; using built-in default")
        return DEFAULT_PROMPT
    if not text.strip():
        logger.debug(f"LLM prompt file is empty ({PROMPT_PATH}); using built-in default")
        return DEFAULT_PROMPT
    if not _logged_prompt_path:
        logger.info(f"LLM prompt loaded from {PROMPT_PATH}")
        _logged_prompt_path = True
    return text


def build_prompt(word: str, sentence: str, target_language: str) -> str:
    """Fill the editable prompt with this lookup's word, sentence and target language.

    {word} and {sentence} are appended if the template omits them — the model
    cannot answer without that data. {language} is substituted when present but
    never appended: the default prompt names the target language in its own
    words, and a tacked-on line would just repeat it.
    """
    template = _read_prompt()
    result = (template
              .replace("{sentence}", sentence)
              .replace("{word}", word)
              .replace("{language}", target_language))
    if "{word}" not in template:
        result += f"\n\nСлово: {word}"
    if "{sentence}" not in template:
        result += f"\nПредложение: {sentence}"
    return result


def _extract_json(content: str) -> dict:
    """Parse the model's reply, tolerating ```json fences and surrounding prose.

    Tries a plain parse first: the regex is greedy, so on a reply containing two
    objects or stray prose braces it would span from the first '{' to the last
    '}' and fail. The clean case must not depend on it.
    """
    try:
        return json.loads(content)
    except (ValueError, TypeError):
        pass
    match = _JSON_OBJECT.search(content or "")
    if match is None:
        raise ValueError(f"no JSON object in model reply: {str(content)[:200]!r}")
    return json.loads(match.group(0))


def analyze(word: str, sentence: str, target_language: str) -> LlmResult:
    """Ask the model for this word's lemma and translation. Never raises."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return LlmResult(error="OPENROUTER_API_KEY is not set")

    model = os.environ.get("VOCABSIEVE_LLM_MODEL") or DEFAULT_MODEL
    prompt = build_prompt(word, sentence, target_language)
    # The response format is owned here, never by the editable prompt file, so
    # no edit to that file can break parsing.
    body = {
        "model": model,
        "messages": [
            {"role": "system",
             "content": 'Ответь ТОЛЬКО объектом JSON вида '
                        '{"lemma": "...", "translation": "..."} без каких-либо пояснений.'},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    logger.debug(f"LLM request: model={model} word={word!r} sentence={sentence!r}")
    try:
        response = requests.post(
            API_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=body,
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        # OpenRouter reports some provider failures as HTTP 200 with an error
        # body. Without this the KeyError below hides the actual message and the
        # smoke test in Step 6 becomes undiagnosable.
        if isinstance(payload, dict) and payload.get("error"):
            return LlmResult(error=f"provider error: {payload['error']!r}")
        content = payload["choices"][0]["message"]["content"]
        logger.debug(f"LLM raw reply: {content!r}")
        data = _extract_json(content)
    except Exception as e:  # pylint: disable=broad-except
        logger.debug(f"LLM call failed for {word!r}: {e!r}")
        return LlmResult(error=repr(e))

    lemma = data.get("lemma")
    if not isinstance(lemma, str) or not lemma.strip():
        return LlmResult(error=f"model reply has no usable lemma: {data!r}")
    translation = data.get("translation")
    if not isinstance(translation, str) or not translation.strip():
        translation = None
    return LlmResult(lemma=lemma.strip(), translation=translation.strip() if translation else None)


# One click's answer. Not a cache — lemmas are context-dependent, so a
# word-keyed cache would throw away the context this module exists to capture.
#
# Written from the UI thread (onLlmResult), read from background threads:
# DictionarySource.define (models.py:302) and FreqSource.define (models.py:198)
# call lem_word inside LookupWorker, which runs in its own QThread per internet
# source. The keys and the result must therefore never be observed out of step —
# a reader landing between the two assignments would pair the new word with the
# previous click's result and return a wrong lemma, not a fallback. Cycle 2's
# stanza_lemmatizer serialized its state the same way.
_stash_lock = Lock()
_current_keys: set = set()
_current_result: Optional[LlmResult] = None


def _keys_for(word: str) -> set:
    """Every spelling a reader might query this word under.

    lookup() stores the word after remove_punctuations(); readers arrive via
    lem_word -> lem_pre, which strips more (quotes, <...>, {...}). Registering
    both spellings keeps a quoted or marked-up token from silently missing the
    map. The import is local: lemmatizer imports this module, so a top-level
    import would be circular.
    """
    from .lemmatizer import lem_pre
    raw = (word or "").strip().lower()
    keys = {raw} if raw else set()
    try:
        pre = lem_pre(word or "", "fi").strip().lower()
    except Exception:  # pylint: disable=broad-except
        pre = ""
    if pre:
        keys.add(pre)
    return keys


def store_result(word: str, result: LlmResult) -> None:
    """Make `result` the answer for the lookup currently in progress."""
    global _current_keys, _current_result
    keys = _keys_for(word)            # regex work stays outside the lock
    with _stash_lock:
        _current_keys = keys
        _current_result = result


def clear() -> None:
    global _current_keys, _current_result
    with _stash_lock:
        _current_keys = set()
        _current_result = None


def _snapshot():
    with _stash_lock:
        return _current_keys, _current_result


def lemma_for(word: str) -> Optional[str]:
    """The stored lemma for `word`, or None if this is not the stored word."""
    if not word:
        return None
    query = _keys_for(word)
    keys, result = _snapshot()
    if result is None or not (keys & query):
        return None
    return result.lemma


def stashed_result(word: str) -> Optional[LlmResult]:
    """The stored result if `word` is either the looked-up form or its lemma.

    The translation source receives whichever of the two the LemmaPolicy picked,
    so both must match to avoid a second network call.
    """
    if not word:
        return None
    query = _keys_for(word)
    keys, result = _snapshot()
    if result is None:
        return None
    keys = set(keys)
    if result.lemma:
        keys.add(result.lemma.strip().lower())
    if keys & query:
        return result
    return None


def decide(generation: int, current_generation: int, result: LlmResult) -> str:
    """What onLlmResult should do with an arriving reply: 'drop', 'store' or 'clear'.

    Pure so the ordering logic — the riskiest part of this change — is testable
    without a QApplication, like the rest of this module.
    """
    if generation != current_generation:
        return "drop"
    if result is None or result.lemma is None:
        return "clear"
    return "store"
