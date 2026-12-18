import pytest

from tmsearch.normalize import normalize


@pytest.mark.parametrize("raw, text", [
    ("KLEENEX", "kleenex"),
    ("4U Fashion GmbH", "for you fashion"),           # textism + legal suffix (not camel-split)
    ("Tom & Jerry Ltd.", "tom and jerry"),
    ("Kleenex S.A.", "kleenex"),                       # dotted legal form
    ("Smith & Co", "smith"),                           # multi-token legal tail
    ("ALPINA AG", "alpina"),
    ("WeMakeVR", "we make vr"),                        # camelCase
    ("B4 Sunset", "before sunset"),
    ("2GO coffee", "to go coffee"),
    ("Toys R Us", "toys are us"),
    ("R2D2", "r two d two"),                           # single-letter textisms only standalone
    ("Formula 1", "formula one"),
    ("007", "zero zero seven"),
    ("MEN´S", "mens"),                                 # acute accent used as apostrophe
    ("Москва", "moskva"),                              # Cyrillic
    ("ΑΘΗΝΑ", "athena"),                               # Greek (not camel-split after translit)
])
def test_canonical_text(raw, text):
    assert normalize(raw).text == text


def test_language_specific_rendering():
    n = normalize("4 & 20")
    assert n.render("en") == "four and twenty"
    assert n.render("de") == "vier und zwanzig"
    assert n.render("fr") == "quatre et vingt"


def test_diacritics_kept_for_phonetics_but_not_spelling_key():
    n = normalize("Löwenbräu AG")
    assert n.text == "löwenbräu"
    assert n.compact == "lowenbrau"


def test_legal_suffix_never_empties_mark():
    assert normalize("AG").text == "ag"
    assert normalize("SA").text == "sa"


def test_compound_split_adds_tokens_only():
    n = normalize("CLICKRIDERS")
    assert n.text == "clickriders"                   # pronunciation keeps the coined whole
    assert {"click", "riders"} <= set(n.tokens)


def test_coined_word_not_split():
    assert normalize("KLEENEX").tokens == ["kleenex"]


@pytest.mark.parametrize("raw, spoken", [
    ("kyoocumber", "cue cumber"),
    ("qcumba", "cue cumba"),
    ("qcamz", "cue cams"),
    ("quick", "quick"),          # qu- untouched
    ("q", "q"),                   # standalone letter left to espeak
    ("jazz boyz", "jazz boyz"),   # zz and vowel+z untouched
])
def test_respell_for_speech_en(raw, spoken):
    from tmsearch.normalize import respell_for_speech
    assert respell_for_speech(raw, "en") == spoken
    assert respell_for_speech(raw, "de") == raw


def test_respelling_does_not_change_spelling_key():
    from tmsearch.prepare import prepare
    p = prepare("KYOOCUMBER")
    assert p.norm.compact == "kyoocumber"
    assert p.forms["en"].ipa == prepare("CUCUMBER").forms["en"].ipa
