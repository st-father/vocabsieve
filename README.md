# VocabSieve — LLM lookup fork

> **This is an unofficial fork** of [FreeLanguageTools/vocabsieve](https://github.com/FreeLanguageTools/vocabsieve),
> based on upstream `master` (0.12.5 plus later fixes). It is not affiliated with or supported by the upstream
> project: please report problems with this fork in its [issues](https://github.com/st-father/vocabsieve/issues),
> not in the upstream chat rooms.

## What this fork adds

- **LLM lookup for any language.** One request per deliberate lookup (double-click, `Ctrl+D`) asks a language
  model for the dictionary form of the word *as it is used in its sentence*, plus a translation. This covers what
  word-level lemmatizers miss — inflected compounds, colloquial forms, rare words. It was built for Finnish and
  helps any language with rich morphology (Estonian, Hungarian, …). The translation shows up in a new
  **LLM Translation** dictionary source. If a request fails, the lookup quietly falls back to the built-in
  lemmatizer.
- **Configure → LLM.** Provider presets for OpenAI-compatible APIs (OpenRouter, OpenAI, Google Gemini, DeepSeek,
  Mistral, Groq, and local Ollama / LM Studio) or any custom URL; the API key kept in the system keyring (Windows
  Credential Manager); a model list loaded from the server; timeout; translation language; an editable prompt with
  a reset button; and a *Test connection* button.
- **Frequency rank into Anki.** Restores upstream's half-removed "Frequency" field: the rank from your frequency
  list is written into the card (Configure → Anki).
- **Two fixes for 0.12.5:** Wiktionary lookups failing with HTTP 403 (Wikimedia now requires a descriptive
  User-Agent), and punctuation no longer being stripped from looked-up words.

The LLM lookup is **off by default**. With a hosted provider every lookup is a paid API request; it never fires on
hover, on `Ctrl+Shift+D` or during imports. Settings, behaviour and design notes: [LLM_LOOKUP.md](LLM_LOOKUP.md).

### Installing this fork

There are no binary releases; install from source with Python 3.12:

```
git clone https://github.com/st-father/vocabsieve
cd vocabsieve
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\python -m vocabsieve
```

On Windows, `python-lzo` has no wheel for Python 3.12 and `pip install -e .` stops there; see "Environment setup"
in [LLM_LOOKUP.md](LLM_LOOKUP.md) for the workaround.

*Modified from upstream VocabSieve in 2026; the commit history lists every change. Licensed, like upstream, under
the GPL-3.0.*

## About VocabSieve

VocabSieve is a companion program for language learning with Anki. Its primary function is sentence mining, in which sentences with vocabulary words are collected and added into Anki for long term retention. It aims to help intermediate learners gain vocabulary efficiently by allowing card creation with minimal friction. Possible use cases include sentence mining from videos, texts, asynchronously from ereader highlights, and even completely automatically from books or subtitles. See [workflow page](https://docs.freelanguagetools.org/workflows) for more details.

### Screenshots

![](https://github.com/FreeLanguageTools/vocabsieve/blob/04d0b169c66017f5bdce8d0d8dddb3329b6fb971/docs/assets/demo-0.12.gif)
[![out.gif](https://i.postimg.cc/5yj3VjPB/out.gif)](https://postimg.cc/kR38NMPG)
[![20230220-163240.png](https://i.postimg.cc/rwT8HvJ8/20230220-163240.png)](https://postimg.cc/TpkMLNFS)


### Features
- **Quick word lookups and card creation**: Getting definition, pronunciation, and frequency within one or two keypresses/clicks. Only one more click is needed to save the sentence, word, definition and pronunciation as an Anki card.
- **Wide language support**: Supports all languages listed on Google Translate, though it is currently optimized for European languages. Spanish, German, English, and Russian are routinely tested, but all other languages with a similar morphology should work well.
- **Lemmatization**: Automatically remove inflections to enhance dictionary experience (`books` -> `book`, `ran` -> `run`). This works well for most European languages.
- **Local-first**: No internet is required if you use downloaded resources. VocabSieve has no central server, so there are no fees to keep it running, so you will never have to pay a subscription.
- **Sane defaults**: Little configuration is needed other than settings for the Anki deck. It comes with two dictionary sources by default for most languages and one pronunciation source that should cover most needs. There is also an included note type, saving you the effort of finding an appropriate one and/or styling it if you don't want to.
- **Local resource support**: Dictionaries in StarDict, Migaku, plain JSON, MDX, Lingvo (.dsl), CSV; frequency lists; and audio libraries. Cognates data can also be imported for more accurate vocabulary tracking.
- **Web reader**: Read epubs with one-click word lookups and Anki export.
- **eReader integration**: Batch-convert [KOReader](https://github.com/koreader/koreader) and Kindle highlights to Anki sentence cards to build vocabulary efficiently without interrupting your reading.
- **Vocabulary tracking**: Track your learning progress effortlessly when you look up (including from ereader), review your Anki cards, or immerse. The data never leaves your computer, and can easily be exported for your own use.
- **Book analysis**: Not sure what to read? Once VocabSieve gets enough data of what words you know, it can quickly scan books and predict your level of understanding to help you choose books. 

## The original project

VocabSieve is written and maintained by [FreeLanguageTools](https://github.com/FreeLanguageTools/vocabsieve). Everything
in this section is about the upstream program, not about this fork.

- **Manual and tutorials:** [docs.freelanguagetools.org](https://docs.freelanguagetools.org/) and the
  [video tutorial](https://www.youtube.com/watch?v=EHW-kBLmuHU). They cover everything except this fork's additions.
- **Ready-made builds** — [releases](https://github.com/FreeLanguageTools/vocabsieve/releases/),
  [nightly builds](https://nightly.link/FreeLanguageTools/vocabsieve/workflows/build-binaries/master) and
  [Linux distro packages](https://repology.org/project/vocabsieve/versions) — install upstream VocabSieve, without
  this fork's changes.
- **Community chat** for VocabSieve in general (not for this fork): Matrix
  [#general:freelanguagetools.org](https://matrix.to/#/#general:freelanguagetools.org) (recommended), Telegram
  <https://t.me/fltchat>, Discord <https://discord.gg/DNSsTtHRxz>. The rooms are bridged.
- **Donations:** the upstream author asks those who appreciate the tool to donate to the
  [Free Software Foundation](https://www.fsf.org/) or the [Electronic Frontier Foundation](https://www.eff.org/), and
  to refuse to pay for DRM'd content and devices.

## Development

Run from source as described in [Installing this fork](#installing-this-fork). Tests (bash):

```
VOCABSIEVE_DEBUG=__tests .venv/Scripts/python -m pytest tests
```

Setting the environment variable `VOCABSIEVE_DEBUG` to any value creates a separate profile (settings and databases
for records and dictionaries), so you can test without affecting your normal profile; each value gets its own
profile.

Issues and pull requests about this fork's additions are welcome here. Changes to VocabSieve itself are better
proposed [upstream](https://github.com/FreeLanguageTools/vocabsieve).

## Status

This fork follows upstream `master` and inherits its beta status: expect bugs, and back up your data before
switching versions. The settings this fork adds (the `llm/…` keys) are ignored by upstream VocabSieve.

## Credits

VocabSieve itself is the work of FreeLanguageTools and its contributors; this fork only adds the LLM lookup and the
fixes listed above, and uses [keyring](https://github.com/jaraco/keyring) to store API keys.

The definitions provided by the program by default come from English Wiktionary, without which this program would never have been created. [LingvaTranslate](https://github.com/thedaviddelta/lingva-translate) is used to obtain Google Translate results. Fоrvо scraping code is inspired by this [repository](https://github.com/Rascalov/Anki-Simple-Forvo-Audio). Lemmatization capabilities come from [simplemma](https://github.com/adbar/simplemma) and [pymorphy3](https://github.com/kmike/pymorphy3).

App icon is made from icons by Freepik available on Flaticon.
