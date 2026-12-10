# LLM lookup patch for VocabSieve

This clone of VocabSieve (upstream `master` at `9e1e329`, i.e. `v0.12.5` plus three
later fixes; branch `llm-lookup`) adds a **per-click LLM call** that returns both the
lemma — resolved in the context of the current sentence — and a translation. It
started as a Finnish-only patch and now works for **any target language**; it is
configured in **Configure → LLM**. Plans: `../docs/superpowers/plans/2026-08-01-vocabsieve-llm-lemmatizer.md`
(cycle 3) and `../docs/superpowers/plans/2026-12-10-vocabsieve-llm-settings.md`
(settings tab).

Cycle 2's resident **Stanza** lemmatizer was removed: its lemmas were wrong too
often on live subtitle mining (notably inflected compounds — `paahtoleipää` came
back unchanged). The branch `finnish-stanza` still holds that work if it is ever
needed, and `llm-lemmatizer` holds the original step-by-step history of this patch
on top of `v0.12.4`. `llm-lookup` carries the same code, condensed and continued on
the newer upstream.

## Configuration (Configure → LLM)

Every setting applies from the next click; no restart, no Windows sign-out.

| Setting | QSettings key | Default | Notes |
|---|---|---|---|
| Use an LLM… | `llm/enabled` | off | Off: every lookup behaves exactly as upstream. |
| Provider | `llm/provider` | `openrouter` | Presets for OpenAI-compatible APIs (`llm_providers.PROVIDERS`): OpenRouter, OpenAI, Google Gemini, DeepSeek, Mistral, Groq, Ollama, LM Studio, Custom. |
| API URL | `llm/custom_base_url` | — | Editable for Custom only; a trailing `/` or `/chat/completions` is tolerated. |
| API key | keyring / `llm/api_key/<provider>` | — | See below. Not needed for Ollama / LM Studio. |
| Model | `llm/model/<provider>` | `google/gemini-3.5-flash-lite` for OpenRouter, none elsewhere | Remembered per provider. **Load models** fills the list from `GET {base}/models` and keeps the selected model. |
| Translate into | `llm/translation_language` | the Google Translate target (`gtrans_lang`) on first open | |
| Timeout | `llm/timeout` | 8 s | 1–120 s, per attempt. |
| Prompt | `llm/prompt` | empty = built-in | See below. |

**Test connection** sends one real (billed) request for `houses` in an English test
sentence and shows the lemma, the translation and the time, or the error.

### Where the API key lives

1. The system keyring via `keyring` — on Windows the **Credential Manager**, service
   `VocabSieve`, user `llm/<provider id>`. One key per provider.
2. If `keyring` is missing or has no usable backend: plain text in QSettings
   (`llm/api_key/<provider>`, i.e. the registry). The tab says so under the field.
3. For OpenRouter only, as a last resort: the `OPENROUTER_API_KEY` environment
   variable (the pre-tab setup). The field then stays empty with the hint "Using the
   OPENROUTER_API_KEY environment variable" and the key is never copied anywhere.

Keys are stripped and reduced to printable ASCII, and never appear in logs or error
text. `VOCABSIEVE_LLM_MODEL`, `TIMEOUT_SECONDS` and `prompts/fi_lookup.txt` no longer
exist.

## The prompt is the tuning surface

The built-in prompt (`llm_lemmatizer.DEFAULT_PROMPT`) is English and names no
language itself; `{word}`, `{sentence}`, `{language}` (the target language, e.g.
"Finnish") and `{translation_language}` (e.g. "Russian") are substituted, and
`{word}` / `{sentence}` are appended if a custom prompt omits them. Literal braces
(a JSON example) are left alone. The setting stores only a prompt that differs from
the built-in one, so an unedited setup picks up an improved default on update;
**Reset to default prompt** clears it.

The response format (`{"lemma": …, "translation": …}`) is owned by code
(`SYSTEM_PROMPT` plus `response_format`), never by the prompt, so no edit can break
parsing. A server that rejects `response_format` with HTTP 400 (LM Studio wants
`json_schema`) gets the request once more without it.

The request (URL, model, word, sentence) and the raw reply are logged at DEBUG level
(visible in the built-in log view) — the only way to see what the model actually
returned while tuning. This also means **subtitle text is written to the session log
on disk**, which has no rotation.

## What changed (tracked in this repo)
- `vocabsieve/llm_providers.py` (new, Qt-free): provider presets, base-URL
  normalization, `fetch_models()`, `redact_key()`.
- `vocabsieve/llm_lemmatizer.py` (new, Qt-free): `LlmConfig`, the default and system
  prompts, `analyze(word, sentence, config)` (never raises; HTTP-400 retry without
  `response_format`), reply parsing (tolerates ```json fences), the single-slot lemma
  stash keyed by word **and language**, and the pure `decide()` helper.
- `vocabsieve/llm_settings.py` (new, Qt-free): the `llm/*` keys, key storage
  (`save_api_key` / `load_api_key`), `build_config()` and `load_config()` (None when
  off or incomplete).
- `vocabsieve/llm_worker.py` (new): `LlmLookupWorker` (the click's request) and
  `CallWorker` (the tab's model list and connection test) off the UI thread.
- `vocabsieve/config/llm_tab.py` (new): the LLM tab; registered in
  `config/config_dialog.py` right after Sources.
- `vocabsieve/sources/llm_translation_source.py` (new): the `LLM Translation`
  dictionary source. Reads the stashed answer of the click in progress for its own
  language and **never calls the network itself** — otherwise a bulk import would
  turn into thousands of billed requests. Registered in `sources/__init__.py`,
  `tools.py::make_dict_source()` and `dictionary.py::getDictsForLang()` (every
  language).
- `vocabsieve/lemmatizer.py`: `lemmatize()` reads the LLM stash for the word and
  language, and falls back to `_lemmatize_cached` (pymorphy3 / simplemma) on any miss
  or error, wrapped so it can never raise. Re-exports `store_llm_result`,
  `clear_llm_result`.
- `vocabsieve/main.py`: `lookup()` split into an async trigger plus the
  `onLlmResult` slot and `finishLookup()`. Only `double_clicked` / `shortcut_normal`
  with `no_lemma=False` reach the model; they read the config with
  `load_config(settings)` at click time (a failure there counts as "not configured").
  Hover lookups and `shortcut_exact` skip the model and leave the stash alone.
  `setSentence()` bumps `llm_generation` so a reply for a subtitle that has already
  scrolled past is discarded.
- `vocabsieve/__init__.py`: the UTF-8 stdout/stderr block (non-ASCII text in prints
  would otherwise raise `UnicodeEncodeError` on Windows cp125x and pop an error
  dialog; under `pythonw` the streams are `None`).
- Two upstream 0.12.5 regressions fixed on this branch: `tools.remove_punctuations`
  (see below) and the Wiktionary source's 403 (`cached_get()` now sends a
  `VocabSieve/<version>` User-Agent, as Wikimedia requires).

## Writing the frequency rank into the note (cycle 4)

Upstream VocabSieve keeps a half-removed **frequency field** setting: `config/anki_tab.py`
creates the combobox, loads and saves it as `frequency_field`, but the `addRow` that
would show it is commented out, so it never appears in Configure → Anki. Nothing else
reads the key either — `AnkiSettings` has no such member and `prepareAnkiNoteDict()`
builds no such field. So the rank was computed and shown on screen, but nothing ever
carried it into Anki — cards created here were leaving `Frequency` empty regardless
of how that setting was set.

- `models.py`: `SRSNote.frequency` and `AnkiSettings.frequency_field`, both optional,
  both appended at the end so existing keyword call sites are untouched.
- `ui/main_window_base.py::getAnkiSettings()`: starts reading the existing
  `frequency_field` key.
- `tools.py::prepareAnkiNoteDict()`: adds the field only when it is configured, is not
  `<disabled>`, and a rank was found. A missing rank leaves the field out entirely
  rather than writing an empty string, so a later batch pass can still fill it.
- `main.py::createNote()`: looks the rank up afresh via `freq_widget.getFreq()` instead
  of reading the widget's text — the widget may be in "stars" display mode, where its
  text is not a number. By then `self.word` holds the LLM lemma, which is what the
  frequency list is keyed on. `getFreq()` returns `-1` for a word outside the list and
  `-2` when no source is configured; only values above zero are written.
- `config/anki_tab.py`: the commented-out `addRow` is restored and relabelled
  `Field name for "Frequency"`. Without it the setting cannot be changed from the UI
  at all — the first cut of this patch missed that, and the registry stayed at
  `<disabled>` for months while the code path was ready.
- `tests/test_prepare_anki_note.py` (new): covers configured / `<disabled>` / unset
  field and the missing-rank case.

Both settings must be set for this to do anything: **General → Frequency list** picks
the source, **Anki → Frequency field** picks the destination.

## Behaviour worth knowing
- **One request per deliberate lookup.** Double-click and `Ctrl+D` send one; so does a
  single word (with "single word" mode on) or VocabSieve JSON copied to the
  clipboard, because `clipboardChanged()` reaches `lookup()` as a double-click.
  Ordinary subtitle text in the clipboard only fills the sentence. Hover and
  `Ctrl+Shift+D` never send one.
- **A lookup takes a few seconds** — ~3 s measured on `gemini-3.6-flash`, the default
  during development; `gemini-3.5-flash-lite` replaced it because the user found it
  faster in practice, but that was not timed here. The first call after idle is the
  slow one and can approach the timeout. Nothing in the UI changes during the wait —
  the fields still show the *previous* lookup, and `Ctrl+S` (Add to Anki) reads those
  fields, so pressing it early mines the previous word.
- **A failed call looks exactly like a good one.** An expired key, exhausted credits
  or a retired model id degrade every lookup to the local lemmatizer with no signal
  outside the debug log. **Test connection** in the LLM tab is the quick check.
- **The stash holds one word.** `boldWordInSentence` lemmatizes every token in the
  sentence, so only the clicked word gets the LLM lemma; other inflected forms of the
  same lemma stop bolding where the local lemmatizer and the model disagree.
- **The stash is process-global.** Any in-process `lem_word(word, language)` caller —
  the importers, `record.py`'s known-data rebuild — picks up the LLM lemma for the one
  word (in the same language) equal to the current click's. This now applies to every
  language with the LLM lookup on. Harmless for a user who runs no known-word
  tracking; if tracking is ever enabled, this needs explicit isolation.
- **No caching between lookups**, on purpose: lemmas are context-dependent, so a
  word-keyed cache would discard the context this change exists to capture.

## Environment setup (NOT tracked — redo on a fresh venv)

Python 3.12 venv, `pip install pytest`. No LLM SDK is needed — `requests` is
already a dependency. **`python-lzo` has no cp312 Windows wheel and fails to
build** (needs the LZO C lib + MSVC). It is unrelated to lemmatization but is a
hard dependency of `readmdict`, which `vocabsieve.main` imports — so
`pip install -e .` aborts and, unpatched, the app won't even import. Workaround
applied to this venv:

1. `pip install -e . --no-deps`
2. `pip install <all setup.cfg deps except python-lzo>` (lxml, PyQt5, requests,
   beautifulsoup4, simplemma, pystardict, bidict, flask, charset-normalizer, slpp,
   mobi, sentence_splitter, pymorphy3, pyqtgraph, pymorphy3-dicts-ru,
   pymorphy3-dicts-uk, ebooklib, pyqtdarktheme-fork, pysubs2, markdownify, markdown,
   loguru, packaging, typing_extensions, waitress, keyring)
3. `pip install readmdict --no-deps`
4. **Patch `.venv/Lib/site-packages/readmdict/__init__.py`**: its `except
   ModuleNotFoundError: raise SystemExit(...)` becomes `lzo = None`. `readmdict.py`
   already degrades gracefully (LZO-compressed MDX blocks skipped; zlib-compressed
   MDX still work).

Without `keyring` the app still works, but API keys fall back to plain text in the
registry. Consequence of step 4: **LZO-compressed MDX dictionaries are unsupported**
in this install (everything else — StarDict, zlib-MDX, the local frequency list —
works).

## Run
`.venv/Scripts/python -m vocabsieve` (venv on Python 3.12). **Changing the target
language requires restarting the app.** Add `LLM Translation` to a definition source
group in Configure → Sources to see the translation.

Tests: `VOCABSIEVE_DEBUG=__tests .venv/Scripts/python -m pytest tests/ -v` (bash).
`VOCABSIEVE_DEBUG` moves QSettings and the data folder to the `VocabSieve__tests`
namespace, as upstream's `run_tests.sh` does. The tests never hit the network, the
real keyring or the `OPENROUTER_API_KEY` variable. Three failures in
`tests/test_local_dictionary.py` are pre-existing — the `testdata/` fixtures they need
are not in the repository.

Without `VOCABSIEVE_DEBUG`, close VocabSieve (and the MSI build) first: both share
`%LOCALAPPDATA%\FreeLanguageTools\VocabSieve` (`dict.db`, `records.db`), and
`local_dictionary.py` opens the database at *import* time.

## Reapplying after an upstream update
`git fetch origin`, rebase the `llm-lookup` branch onto the new upstream commit, and
resolve the files listed under "What changed" above. The branch is a short series of
commits on top of upstream; list them with `git log --oneline 9e1e329..llm-lookup`.

Last done 2026-12-10, from `v0.12.4` to upstream `9e1e329`: no textual conflicts,
and upstream had not touched `lemmatize`, so `_lemmatize_cached` is still in sync.
That update brought a regression of its own: upstream `96d6646` broke
`tools.remove_punctuations` (it stripped punctuation only when followed by `_`);
the first commit of `llm-lookup` fixes it. Drop that commit once upstream fixes it.

Two spots need real re-derivation, not just accepting hunks:
- `_lemmatize_cached` in `lemmatizer.py` is a **fork copy** of upstream's original
  `lemmatize` body. If upstream changes `lemmatize` (new language, caching,
  `removeAccents`), that change must be **manually re-synced** — a clean rebase
  will not flag it.
- The `main.py` changes anchor on `lookup()` / `setSentence()` / `__init__`; if
  upstream refactors those, re-place them by intent. In particular `lookup()` is no
  longer a single method: the trigger, `onLlmResult` and `finishLookup` must stay
  consistent with each other.

**Remotes:** `origin` is upstream (fetch only, no write access); the branches are
backed up to a private remote, `backup`. Keep `llm-lemmatizer` and `finnish-stanza`
private; publish only `llm-lookup` and what grows from it.
