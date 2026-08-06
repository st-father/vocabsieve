import simplemma
import pymorphy3
import re
from functools import lru_cache
import unicodedata

from . import llm_lemmatizer as _llm

# Re-export so main.py stores results through the usual module.
store_llm_result = _llm.store_result
clear_llm_result = _llm.clear

PYMORPHY_SUPPORT = []
morph = {}
try:
    import pymorphy3_dicts_ru
    morph['ru'] = pymorphy3.MorphAnalyzer(path=pymorphy3_dicts_ru.get_path(), lang="ru")
    PYMORPHY_SUPPORT.append("ru")
    print("pymorphy3 is available for RU")
except ImportError as e:
    print("pymorphy3 is not available for RU, performance may be bad:", e)
except FileNotFoundError as e:
    print("pymorphy3 is not available for RU, performance may be bad:", e)

try:
    import pymorphy3_dicts_uk
    morph['uk'] = pymorphy3.MorphAnalyzer(path=pymorphy3_dicts_uk.get_path(), lang="uk")
    print("pymorphy3 is available for UK")
    PYMORPHY_SUPPORT.append("uk")
except ImportError as e:
    print("pymorphy3 is not available for UK, performance may be bad:", e)
except FileNotFoundError as e:
    print("pymorphy3 is not available for UK, performance may be bad:", e)

simplemma_languages = ["ast", "bg", "ca", "cs", "cy", "da", "de", "el", "en",
                       "enm", "es", "et", "fa", "fi", "fr", "ga", "gd", "gl",
                       "gv", "hbs", "hi", "hu", "hy", "id", "is", "it", "ka",
                       "la", "lb", "lt", "lv", "mk", "ms", "nb", "nl", "nn",
                       "pl", "pt", "ro", "ru", "se", "sk", "sl", "sq", "sv",
                       "sw", "tl", "tr", "uk"]


def lem_pre(word, language):
    _ = language
    word = re.sub(r'[\?\.!«»”“"…,()\[\]]*', "", word).strip()
    word = re.sub(r"<.*?>", "", word)
    word = re.sub(r"\{.*?\}", "", word)
    return word


def lem_word(word, language, greedy=False):
    return lemmatize(lem_pre(word, language), language, greedy)


def removeAccents(word) -> str:
    #print("Removing accent marks from query ", word)
    ACCENT_MAPPING = {
        '́': '',
        '̀': '',
        'а́': 'а',
        'а̀': 'а',
        'е́': 'е',
        'ѐ': 'е',
        'и́': 'и',
        'ѝ': 'и',
        'о́': 'о',
        'о̀': 'о',
        'у́': 'у',
        'у̀': 'у',
        'ы́': 'ы',
        'ы̀': 'ы',
        'э́': 'э',
        'э̀': 'э',
        'ю́': 'ю',
        '̀ю': 'ю',
        'я́́': 'я',
        'я̀': 'я',
    }
    word = unicodedata.normalize('NFKC', word)
    for old, new in ACCENT_MAPPING.items():
        word = word.replace(old, new)
    return word


@lru_cache(maxsize=500000)
def _lemmatize_cached(word, language, greedy=False):
    """Cached word-level lemmatization for non-Finnish languages (pymorphy3 for
    ru/uk, simplemma otherwise). Safe to cache: context-free.
    Should not fail under any circumstances."""
    try:
        if language == 'ru':
            word = removeAccents(word)
        if not word:
            return word
        if language in PYMORPHY_SUPPORT and morph.get(language):
            return morph[language].parse(word)[0].normal_form
        if language in simplemma_languages:
            return simplemma.lemmatize(word, lang=language, greedy=greedy)  # pyright: ignore[reportPrivateImportUsage]
        else:
            return word
    except ValueError as e:  # pylint: disable=redefined-outer-name
        print("encountered ValueError", repr(e))
        return word
    except Exception as e:  # pylint: disable=redefined-outer-name
        print(repr(e))
        return word


def lemmatize(word, language, greedy=False):
    """Dispatch lemmatization. Finnish uses the lemma the LLM returned for the
    click currently being processed; anything else — a different word, a failed
    call, a non-interactive caller — falls through to the original cached
    simplemma path. Not itself cached on the Finnish path: it depends on
    external per-click state."""
    if not word:
        return word
    if language == 'fi':
        # Never-fail contract: a broken LLM path must degrade, never raise.
        try:
            lemma = _llm.lemma_for(word)
            if lemma is not None:
                return lemma
        except Exception as e:  # pylint: disable=broad-except
            print("llm lemma lookup failed, falling back to simplemma:", repr(e))
    return _lemmatize_cached(word, language, greedy)
