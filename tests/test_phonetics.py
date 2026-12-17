import pytest

from tmsearch.distance import onset_end, sub_cost, weighted_similarity
from tmsearch.phonetics import make_key, skeleton
from tmsearch.prepare import prepare


def test_key_merges_cross_language_allophones():
    # r-sounds, voicing of sibilants, vowel length all collapse
    assert make_key(("ʁ", "a", "z", "iː")) == make_key(("ɹ", "a", "s", "i"))


def test_skeleton_drops_vowels_and_repeats():
    assert skeleton("klineks") == "klnks"
    assert skeleton("kalinnekes") == "klnks"


def test_feature_costs_are_graded():
    assert sub_cost("s", "z") < sub_cost("k", "t") < sub_cost("k", "a")
    assert sub_cost("p", "p") == 0


def test_every_language_variant_present():
    p = prepare("KLEENEX")
    assert set(p.forms) == {"en", "de", "fr", "nl", "es", "it"}
    assert all(f.segs for f in p.forms.values())


@pytest.mark.parametrize("a, b, lang", [
    ("KLEENEX", "CLEANEX", "en"),
    ("ZARA", "SARA", "fr"),
    ("MEYER", "MAIER", "de"),
    ("PHOENIX", "FÖNIX", "de"),
    ("CHANEL", "SHANEL", "fr"),
    ("VACA", "BACA", "es"),
])
def test_sound_alikes_are_near_identical_in_some_language(a, b, lang):
    pa, pb = prepare(a), prepare(b)
    assert weighted_similarity(pa.forms[lang].segs, pb.forms[lang].segs) >= 0.95


def test_opening_syllables_weigh_more():
    # the same k->p substitution costs more at the start than near the end
    base = ("k", "a", "t", "a", "l", "o", "n", "i", "k", "a")
    at_start = ("p",) + base[1:]
    at_end = base[:8] + ("p", "a")
    assert weighted_similarity(base, at_start) < weighted_similarity(base, at_end) < 1


def test_onset_region_covers_two_nuclei():
    segs = ("k", "l", "iː", "n", "ɛ", "k", "s")
    assert onset_end(segs) == 5          # k l iː n ɛ | k s
