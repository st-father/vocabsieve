from ..models import DictionarySource, LookupResult, SourceOptions
from .. import llm_lemmatizer as llm


class LLMTranslationSource(DictionarySource):
    """Translation from the same LLM call that produced the lemma.

    Reads the current click's answer and never calls the network itself. That
    is deliberate: DictionarySource is a generic plug-in point, and the same
    define() cascade is driven by GenericImporter.defineWords() once per word
    during a bulk import, re-run by LookupWorker with word rules applied when a
    first pass finds nothing, and reached again right after a failed click (when
    the stash has just been cleared). A network call on a stash miss would turn
    each of those into billed traffic — including the thousands-of-words import
    that the plan's constraints exist to prevent.
    """

    def __init__(self, langcode: str, options: SourceOptions) -> None:
        super().__init__("LLM Translation", langcode, options)

    def _lookup(self, word: str) -> LookupResult:
        result = llm.stashed_result(word, self.langcode)
        if result is None:
            return LookupResult(error=f"no LLM result for {word!r} in the current lookup")
        if result.error is not None:
            return LookupResult(error=result.error)
        if not result.translation:
            return LookupResult(error=f"no translation returned for {word!r}")
        return LookupResult(definition=result.translation)
