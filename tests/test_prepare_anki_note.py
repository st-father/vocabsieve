from vocabsieve.models import AnkiSettings, SRSNote
from vocabsieve.tools import prepareAnkiNoteDict


def make_settings(**kwargs) -> AnkiSettings:
    defaults = dict(
        deck="uusi",
        model="Простая с аудио",
        word_field="Word",
        sentence_field="Sentence",
        definition1_field="Definition",
    )
    defaults.update(kwargs)
    return AnkiSettings(**defaults)


def test_frequency_written_when_field_configured():
    settings = make_settings(frequency_field="Frequency")
    note = SRSNote(word="talo", frequency="318")
    fields = prepareAnkiNoteDict(settings, note)["fields"]
    assert fields["Frequency"] == "318"


def test_frequency_skipped_when_field_disabled():
    settings = make_settings(frequency_field="<disabled>")
    note = SRSNote(word="talo", frequency="318")
    fields = prepareAnkiNoteDict(settings, note)["fields"]
    assert "Frequency" not in fields
    assert "<disabled>" not in fields


def test_frequency_skipped_when_field_unset():
    settings = make_settings()
    note = SRSNote(word="talo", frequency="318")
    assert "Frequency" not in prepareAnkiNoteDict(settings, note)["fields"]


def test_frequency_skipped_when_rank_missing():
    settings = make_settings(frequency_field="Frequency")
    note = SRSNote(word="lärpättää")
    assert "Frequency" not in prepareAnkiNoteDict(settings, note)["fields"]


def test_frequency_does_not_disturb_other_fields():
    settings = make_settings(frequency_field="Frequency")
    note = SRSNote(word="talo", sentence="Talo on iso.", definition1="дом", frequency="318")
    fields = prepareAnkiNoteDict(settings, note)["fields"]
    assert fields["Word"] == "talo"
    assert fields["Sentence"] == "Talo on iso."
    assert fields["Definition"] == "дом"
