"""LLM-backed word lookup for VocabSieve.

One request per deliberate lookup returns both the lemma (in the context of the
sentence) and a translation, for any target language. Everything the request
needs arrives in an immutable LlmConfig built by the UI thread (llm_settings.py),
so this module stays free of Qt imports and can be unit-tested without a
QApplication; the threading wrapper lives in llm_worker.py.
"""
import json
import re
from dataclasses import dataclass, field
from threading import Lock
from typing import Optional

import requests
from loguru import logger

from .llm_providers import chat_url, describe_error, redact_key

_JSON_OBJECT = re.compile(r"\{.*\}", re.S)
_PLACEHOLDER = re.compile(r"\{(word|sentence|translation_language|language)\}")


@dataclass(frozen=True, slots=True)
class LlmConfig:
    """Everything one request needs. Built in the UI thread, read by the worker."""
    base_url: str
    model: str
    api_key: str = field(repr=False)   # never in a repr: reprs end up in logs and test output
    key_required: bool
    timeout_seconds: int
    prompt_template: str               # "" means DEFAULT_PROMPT
    language_name: str                 # the language being learned, e.g. "Finnish"
    translation_language_name: str     # e.g. "Russian"


@dataclass(frozen=True, slots=True)
class LlmResult:
    """One click's answer. `lemma is None` means the call failed; `error` says why."""
    lemma: Optional[str] = None
    translation: Optional[str] = None
    error: Optional[str] = None


DEFAULT_PROMPT = (
    'Give the dictionary form (lemma) of the {language} word "{word}" as it is used in this '
    'sentence: "{sentence}"\n'
    "\n"
    "Then translate that dictionary form into {translation_language}: list its main meanings, "
    "comma-separated, as a dictionary entry would. If the word is part of an idiom in this "
    "sentence, say so."
)

# The response format is owned here, never by the editable prompt, so no prompt
# edit can break parsing. It names "JSON" because DeepSeek's JSON mode requires it.
SYSTEM_PROMPT = ('Reply ONLY with a JSON object of the form '
                 '{"lemma": "...", "translation": "..."} and nothing else.')


def is_configured(config: LlmConfig) -> bool:
    return bool(config.base_url.strip() and config.model.strip()
                and (config.api_key or not config.key_required))


def build_prompt(template: str, word: str, sentence: str, language: str,
                 translation_language: str) -> str:
    """Fill the prompt's placeholders with this lookup's data.

    One pass over the four known names, never str.format: a prompt may contain
    literal braces (a JSON example), and text inserted for one placeholder (a
    sentence that happens to contain "{word}") must not be substituted again.
    {word} and {sentence} are appended if the template omits them, because the
    model cannot answer without that data; the language placeholders are optional.
    """
    values = {"word": word, "sentence": sentence, "language": language,
              "translation_language": translation_language}
    result = _PLACEHOLDER.sub(lambda match: values[match.group(1)], template)
    if "{word}" not in template:
        result += f"\n\nWord: {word}"
    if "{sentence}" not in template:
        result += f"\nSentence: {sentence}"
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


def _post(url: str, headers: dict, body: dict, timeout: int):
    response = requests.post(url, headers=headers, json=body, timeout=timeout)
    response.raise_for_status()
    return response.json()


def analyze(word: str, sentence: str, config: LlmConfig) -> LlmResult:
    """Ask the model for this word's lemma and translation. Never raises."""
    if not is_configured(config):
        return LlmResult(error="LLM lookup is not configured (base URL, model or API key missing)")

    prompt = build_prompt(config.prompt_template or DEFAULT_PROMPT, word, sentence,
                          config.language_name, config.translation_language_name)
    body = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    url = chat_url(config.base_url)
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    logger.debug(f"LLM request: url={url} model={config.model} word={word!r} sentence={sentence!r}")
    try:
        try:
            payload = _post(url, headers, body, config.timeout_seconds)
        except requests.HTTPError as e:
            # Not every OpenAI-compatible server accepts JSON mode (LM Studio wants
            # json_schema). Parsing already tolerates prose, so ask once without it.
            if e.response is None or e.response.status_code != 400:
                raise
            logger.debug("LLM server rejected the request with HTTP 400; retrying without response_format")
            body = {key: value for key, value in body.items() if key != "response_format"}
            payload = _post(url, headers, body, config.timeout_seconds)
        # OpenRouter reports some provider failures as HTTP 200 with an error body.
        if isinstance(payload, dict) and payload.get("error"):
            return LlmResult(error=redact_key(f"provider error: {payload['error']!r}", config.api_key))
        content = payload["choices"][0]["message"]["content"]
        logger.debug(f"LLM raw reply: {content!r}")
        data = _extract_json(content)
    except Exception as e:  # pylint: disable=broad-except
        message = describe_error(e, config.api_key)
        logger.debug(f"LLM call failed for {word!r}: {message}")
        return LlmResult(error=message)

    if not isinstance(data, dict):
        # A model without JSON mode may answer with an array or a bare string.
        return LlmResult(error=f"model reply is not a JSON object: {str(data)[:200]!r}")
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
#
# The language travels with the answer: a lemma is only valid for the language
# it was asked in, so a reader for another language gets no match.
_stash_lock = Lock()
_current_keys: set = set()
_current_result: Optional[LlmResult] = None
_current_language: str = ""


def _keys_for(word: str, language: str) -> set:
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
        pre = lem_pre(word or "", language).strip().lower()
    except Exception:  # pylint: disable=broad-except
        pre = ""
    if pre:
        keys.add(pre)
    return keys


def store_result(word: str, result: LlmResult, language: str) -> None:
    """Make `result` the answer for the lookup currently in progress, in `language`."""
    global _current_keys, _current_result, _current_language
    keys = _keys_for(word, language)  # regex work stays outside the lock
    with _stash_lock:
        _current_keys = keys
        _current_result = result
        _current_language = language


def clear() -> None:
    global _current_keys, _current_result, _current_language
    with _stash_lock:
        _current_keys = set()
        _current_result = None
        _current_language = ""


def _snapshot():
    with _stash_lock:
        return _current_keys, _current_result, _current_language


def lemma_for(word: str, language: str) -> Optional[str]:
    """The stored lemma for `word` in `language`, or None if this is not the stored word."""
    if not word:
        return None
    # Check the stash before computing the word's keys: this runs for every word
    # lemmatized anywhere (book analysis included), usually with nothing to match.
    keys, result, stored_language = _snapshot()
    if result is None or stored_language != language:
        return None
    if not (keys & _keys_for(word, language)):
        return None
    return result.lemma


def stashed_result(word: str, language: str) -> Optional[LlmResult]:
    """The stored result if `word` is either the looked-up form or its lemma.

    The translation source receives whichever of the two the LemmaPolicy picked,
    so both must match to avoid a second network call.
    """
    if not word:
        return None
    keys, result, stored_language = _snapshot()
    if result is None or stored_language != language:
        return None
    query = _keys_for(word, language)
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
