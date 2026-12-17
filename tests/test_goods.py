from tmsearch.goods import content_words, match, split_terms, term_score

GOODS = {9: "Headphones; Earphones; Loudspeakers; Computer software for controlling audio equipment; "
            "Batteries; Headphones; Credit cards",
         25: "Clothing; Footwear; Headgear"}


def test_split_terms_dedupes_and_trims():
    assert split_terms("Headphones; Batteries; Headphones; ") == ["Headphones", "Batteries"]


def test_boilerplate_words_ignored():
    assert content_words("Parts and fittings for electric apparatus") == frozenset()


def test_exact_and_plural_terms_match():
    assert term_score("headphone", "Headphones") == 100
    assert term_score("wireless headphones", "Headphones") == 100


def test_containment_matches_compounds_but_not_short_fragments():
    assert term_score("bluetooth speakers", "Loudspeakers") > 80
    assert term_score("car stereo", "Credit cards") == 0


def test_match_ranks_terms_and_reports_user_item():
    m = match("wireless headphones; bluetooth speakers", GOODS)
    assert m["score"] == 100
    assert m["terms"][0]["term"] == "Headphones" and m["terms"][0]["user_term"] == "wireless headphones"
    assert {t["term"] for t in m["terms"]} >= {"Headphones", "Loudspeakers"}


def test_no_overlap_is_zero():
    assert match("cosmetics, perfume", GOODS) == {"score": 0.0, "terms": []}


def test_semicolon_lists_are_not_split_on_commas():
    goods = {41: "Providing on-line electronic publications, not downloadable; Providing of training"}
    m = match("Organisation of cooking classes; Providing recipes, not downloadable", goods)
    assert m["score"] < 50          # no junk fragment like "not downloadable" matching at 100
