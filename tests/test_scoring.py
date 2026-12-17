from tmsearch.prepare import prepare
from tmsearch.scoring import score


def s(a, b):
    return score(prepare(a).rep, prepare(b).rep)


def test_identical_is_100():
    assert s("KLEENEX", "Kleenex").score == 100.0


def test_sound_alike_beats_unrelated():
    assert s("KLEENEX", "CLEANEX").score > 85
    assert s("KLEENEX", "ADIDAS").score < 50


def test_components_reported():
    c = s("ZARA", "SARA")
    assert c.phonetic >= 95 and c.phon_lang in {"fr", "nl", "es"}
    assert 0 <= c.spelling < 100
    assert c.query_ipa and c.mark_ipa


def test_embedded_mark_floor():
    c = s("ZARA", "ZARA HOME")
    assert c.embed_kind == "query-in-mark"
    assert c.score >= 85
    c = s("KLEENEX ULTRA", "KLEENEX")
    assert c.embed_kind == "mark-in-query"


def test_short_fragments_do_not_count_as_embedded():
    assert s("LOWENBRAU", "LOVE").embed_kind is None


def test_score_bounded():
    for a, b in [("A", "B"), ("X", "XXXXXXXXXXXX"), ("4U", "FOR YOU")]:
        assert 0 <= s(a, b).score <= 100


def test_numeral_expansion_matches_words():
    assert s("4YOU", "FOR YOU").score == 100.0
