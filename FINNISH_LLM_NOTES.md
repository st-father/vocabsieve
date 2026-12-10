# Finnish LLM lemmatizer patch (cycle 3)

This clone of VocabSieve (upstream `master` at `9e1e329`, i.e. `v0.12.5` plus three
later fixes; branch `llm-lookup`) replaces simplemma
for Finnish (`fi`) with a single **per-click LLM call** that returns both the
lemma — resolved in the context of the current sentence — and a Russian
translation. Plan: `../docs/superpowers/plans/2026-08-01-vocabsieve-llm-lemmatizer.md`.

Cycle 2's resident **Stanza** lemmatizer was removed in this cycle: its lemmas
were wrong too often on live subtitle mining (notably inflected compounds —
`paahtoleipää` came back unchanged). The branch `finnish-stanza` still holds that
work if it is ever needed, and `llm-lemmatizer` holds the original step-by-step
history of this patch on top of `v0.12.4`. `llm-lookup` carries the same code,
condensed into four commits on the newer upstream.

## Configuration (environment variables)

| Variable | Required | Default | Notes |
|---|---|---|---|
| `OPENROUTER_API_KEY` | yes | — | Without it the Finnish path degrades silently to simplemma. No error dialog. |
| `VOCABSIEVE_LLM_MODEL` | no | `google/gemini-3.5-flash-lite` | Any OpenRouter model id. Prefer one whose `supported_parameters` include `response_format`. |

Both must be set as **user-level** Windows environment variables (`setx`, or
System Properties → Environment Variables), not `$env:` assignments: the desktop
shortcut launches `pythonw` outside any shell and would never see a shell-local
value. Changing either **requires a Windows sign-out** to take effect everywhere.

Verify without printing the secret:

```powershell
[bool][Environment]::GetEnvironmentVariable("OPENROUTER_API_KEY", "User")
```

Note that `Remove-Item Env:OPENROUTER_API_KEY` only clears the variable for the
*current process*; the persistent user-level value above is untouched. To run
without a key, remove it and launch the app in that same shell session.

## The prompt is the tuning surface

`vocabsieve/prompts/fi_lookup.txt` is **re-read on every request** — edit it and
click the next word, no restart. `llm_lemmatizer.DEFAULT_PROMPT` is a byte-for-byte
copy, used only if the file is missing or empty.

The response format (`{"lemma": …, "translation": …}`) is owned by code
(`analyze()`'s system message plus `response_format`), never by the prompt file,
so no edit to that file can break parsing.

`{word}`, `{sentence}` and `{language}` are substituted if present; `{word}` and
`{sentence}` are appended if the template omits them. **`{language}` is not in the
default prompt** — the prompt names Russian in its own words, so the app's
`gtrans_lang` setting is passed to the model but has no effect on the output
language. To translate into something else, edit the prompt text.

The full request and the raw reply are logged at DEBUG level (visible in the
built-in log view) — the only way to see what the model actually returned while
tuning. This also means **subtitle text is written to the session log on disk**,
which has no rotation.

## What changed (tracked in this repo)
- `vocabsieve/llm_lemmatizer.py` (new): Qt-free core — prompt loading, the
  OpenRouter call (`analyze()`, never raises), reply parsing (tolerates ```json
  fences), the single-slot lemma stash, and the pure `decide()` helper that
  chooses `drop`/`store`/`clear` for an arriving reply.
- `vocabsieve/llm_worker.py` (new): `LlmLookupWorker(QObject)` running `analyze()`
  off the UI thread and emitting `(generation, word, LlmResult)`.
- `vocabsieve/prompts/fi_lookup.txt` (new): the editable prompt.
- `vocabsieve/sources/llm_translation_source.py` (new): the `LLM Translation`
  dictionary source. Reads the stashed answer of the click in progress and
  **never calls the network itself** — otherwise a bulk import would turn into
  thousands of billed requests. Registered in `sources/__init__.py`,
  `tools.py::make_dict_source()` and `dictionary.py::getDictsForLang()` (Finnish
  only).
- `vocabsieve/lemmatizer.py`: the `fi` branch of `lemmatize()` reads the LLM stash
  and falls back to `_lemmatize_cached` (simplemma) on any miss or error, wrapped
  so it can never raise. Re-exports `store_llm_result`, `clear_llm_result`.
- `vocabsieve/main.py`: `lookup()` split into an async trigger plus the
  `onLlmResult` slot and `finishLookup()`. Only `double_clicked` /
  `shortcut_normal` with `no_lemma=False` reach the model — hover lookups and
  `shortcut_exact` fall through to simplemma instantly, so a Shift mouse sweep
  costs nothing. `setSentence()` bumps `llm_generation` so a reply for a subtitle
  that has already scrolled past is discarded.
- `vocabsieve/__init__.py`: keeps only the UTF-8 stdout/stderr block (Finnish text
  in prints would otherwise raise `UnicodeEncodeError` on Windows cp125x and pop
  an error dialog). The torch pre-import block is gone along with torch.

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
- **A lookup takes a few seconds** — ~3 s measured on `gemini-3.6-flash`, the default
  during development; `gemini-3.5-flash-lite` replaced it because the user found it
  faster in practice, but that was not timed here. The first call after idle is the
  slow one and can approach `TIMEOUT_SECONDS`. Nothing in the UI changes during the
  wait — the fields still show the *previous* lookup, and `Ctrl+S` (Add to Anki)
  reads those fields, so pressing it early mines the previous word.
- **A failed call looks exactly like a good one.** An expired key, exhausted
  credits or a retired model id degrade every lookup to simplemma with no signal
  outside the debug log. If lemma quality suddenly drops, read the log first.
- **The stash holds one word.** `boldWordInSentence` lemmatizes every token in the
  sentence, so only the clicked word gets the LLM lemma; other inflected forms of
  the same lemma stop bolding where simplemma and the model disagree.
- **The stash is process-global.** Any in-process `lem_word('fi')` caller — the
  importers, `record.py`'s known-data rebuild — picks up the LLM lemma for the one
  word equal to the current click's. Harmless for a user who runs no known-word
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
   loguru, packaging, typing_extensions, waitress, pynput)
3. `pip install readmdict --no-deps`
4. **Patch `.venv/Lib/site-packages/readmdict/__init__.py`**: its `except
   ModuleNotFoundError: raise SystemExit(...)` becomes `lzo = None`. `readmdict.py`
   already degrades gracefully (LZO-compressed MDX blocks skipped; zlib-compressed
   MDX still work).

Consequence: **LZO-compressed MDX dictionaries are unsupported** in this install
(everything else — StarDict, zlib-MDX, the local frequency list — works).

## Run
`.venv/Scripts/python -m vocabsieve` (venv on Python 3.12). Target Language must be
set to Finnish; **changing the language requires restarting the app**. Add
`LLM Translation` to a definition source group in Configure → Sources to see the
translation.

Tests: `.venv/Scripts/python -m pytest tests/ -v`. They never hit the network
(`requests.post` is mocked). Three failures in `tests/test_local_dictionary.py`
are pre-existing — the `testdata/` fixtures they need are not in the repository.

Close the MSI build of VocabSieve before running either: both share
`%LOCALAPPDATA%\FreeLanguageTools\VocabSieve` (`dict.db`, `records.db`), and
`local_dictionary.py` opens the database at *import* time, so `pytest` touches it
just as much as launching the app does.

## Reapplying after an upstream update
`git fetch origin`, rebase the `llm-lookup` branch onto the new upstream commit, and
resolve the files listed under "What changed" above. The branch is four commits —
the `remove_punctuations` fix, the stdio fix, the LLM lookup, the frequency field —
so conflicts stay local to one of them.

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
