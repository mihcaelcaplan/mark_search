"""Goods/services wording: splitting and a keyword-overlap matcher.

EUIPO goods text is a ';'-separated list of terms per Nice class ("Headphones; Loudspeakers;
Computer software for ..."). Given the user's own product description, ``match`` ranks a
mark's terms by content-word overlap, so a reviewer (human or agent) sees *which* goods
overlap. This is keyword overlap, not legal goods similarity: EU practice also weighs nature,
purpose, method of use, complementarity, competition, distribution channels and end users.
That judgement is left to the reviewer (see CLAUDE.md).
"""
from __future__ import annotations

import re
from functools import lru_cache

from rapidfuzz import fuzz

# function words and Nice-list boilerplate that carry no product meaning
STOP = {
    "a", "an", "and", "or", "the", "of", "for", "to", "in", "on", "with", "without", "by", "from",
    "as", "at", "its", "their", "being", "other", "not", "included", "classes", "class", "thereof",
    "therefor", "parts", "fittings", "accessories", "all", "aforesaid", "goods", "products",
    "relating", "related", "namely", "including", "use", "used", "particular", "particularly",
    "such", "also", "any", "via", "electric", "electrical", "electronic", "apparatus",
    "instruments", "devices", "device", "equipment",
    # generic service wording: "Providing ...", "... services", "not downloadable", "online"
    "services", "service", "providing", "provision", "downloadable", "online", "on-line",
}
_WORD = re.compile(r"[a-z0-9]+")


def split_terms(text: str) -> list[str]:
    """';'-separated terms, whitespace-normalised and de-duplicated (order kept)."""
    seen: dict[str, None] = {}
    for t in re.split(r"[;\n]", text or ""):
        t = " ".join(t.split()).strip(" .,")
        if t:
            seen.setdefault(t, None)
    return list(seen)


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


# where a term's head phrase ends: "Downloadable software | for controlling ...",
# "Design and development | of loudspeakers", "Retail services | , including ..."
_HEAD_CUT = re.compile(r"\b(?:for|of|in|with|namely|relating|being|used|to|from|on|as|including|"
                       r"especially|particularly|except|excluding)\b|[,(:\[]")


_CLAUSE_CUT = re.compile(r"\b(?:for|of|in|with|namely|relating|being|used|to|from|on|as|including|"
                         r"especially|particularly)\b|[(:\[;]")


def _content_list(text: str) -> list[str]:
    return [_stem(w) for w in _WORD.findall(text) if w not in STOP and len(w) > 2]


@lru_cache(maxsize=1 << 16)
def head_words(text: str) -> frozenset[str]:
    """The term's main product word(s): the last content word before its first qualifier
    ("Wireless loudspeakers" -> loudspeaker, "Downloadable software for ..." -> software).
    If the head is boilerplate ("Apparatus for recording, transmission or reproduction of
    sound"), the main word of each item of the following clause (recording, transmission,
    reproduction). Empty if none is found."""
    t = text.lower()
    m = _HEAD_CUT.search(t)
    pre = _content_list(t[: m.start()] if m else t)
    if pre:
        return frozenset({pre[-1]})
    if not m:
        return frozenset()
    rest = t[m.end():]
    m2 = _CLAUSE_CUT.search(rest)
    clause = rest[: m2.start()] if m2 else rest
    out = set()
    for item in re.split(r",|\bor\b|\band\b", clause):
        words = _content_list(item)
        if words:
            out.add(words[-1])
    return frozenset(out)


def head_word(text: str) -> str | None:
    """Single main word, if the term has exactly one (see head_words)."""
    h = head_words(text)
    return next(iter(h)) if len(h) == 1 else None


def compound_match(a: str, b: str) -> bool:
    """Equal, or one word is the tail of a compound of the other with a real word in front
    (speaker ~ loudspeaker, phone ~ headphone, phone ~ earphone), but not placement ~
    replacement."""
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 5 and long_.endswith(short) and len(long_) - len(short) >= 3


# activity heads: whether two such terms conflict depends on *what* is sold/repaired/designed,
# so a shared head alone does not make them match ("retail of teas" vs "retail of speakers")
ACTIVITY_HEADS = {"retail", "retailing", "wholesale", "wholesaling", "sale", "rental", "repair",
                  "maintenance", "installation", "design", "development", "organisation",
                  "organization", "consultancy", "advice", "information", "research", "advertising",
                  "management", "training", "education", "testing", "engineering", "manufacture",
                  "replacement", "placement", "provision", "creation", "creating"}


def _heads_match(ha: frozenset[str], hb: frozenset[str]) -> bool:
    return any(compound_match(x, y) for x in ha for y in hb)


@lru_cache(maxsize=1 << 16)
def content_words(text: str) -> frozenset[str]:
    return frozenset(_stem(w) for w in _WORD.findall(text.lower()) if w not in STOP and len(w) > 2)


def term_score(user_term: str, mark_term: str) -> float:
    """0-100: share of the shorter side's content words found in the other side, blended
    with fuzzy token matching (catches 'earphone' ~ 'earphones', 'loud-speaker').
    Capped at 50 when both terms have a head word and the heads differ: then only
    modifiers are shared ("wireless services" vs "wireless loudspeakers"). At least 85 when
    the heads are the same product word."""
    s = _overlap_score(user_term, mark_term)
    ha, hb = head_words(user_term), head_words(mark_term)
    if ha and hb:
        if not _heads_match(ha, hb):
            return min(s, 50.0)
        if not (ha | hb) & ACTIVITY_HEADS:
            # same product word: a broad term covers the narrower one
            # ("computer software" covers "downloadable software for controlling speakers")
            return max(s, 85.0)
    return s


def _overlap_score(user_term: str, mark_term: str) -> float:
    a, b = content_words(user_term), content_words(mark_term)
    if not a or not b:
        return 0.0
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    # a word matches if equal or the tail of a compound (speaker ~ loudspeaker, see compound_match)
    hits = sum(1 for w in small if any(compound_match(w, v) for v in big))
    overlap = hits / len(small)
    if overlap == 0:
        fz = fuzz.token_set_ratio(" ".join(sorted(a)), " ".join(sorted(b)))
        return round(fz * 0.6, 1) if fz >= 85 else 0.0      # near-miss spellings only
    return round(100 * (0.75 * overlap + 0.25 * fuzz.token_set_ratio(" ".join(sorted(a)), " ".join(sorted(b))) / 100), 1)


def match(describe: str, goods: dict[int, str], top: int = 5) -> dict:
    """Rank a mark's goods terms against the user's description.

    ``describe``: the user's products, separated by ';' or newlines. Only if neither occurs is
    ',' used as the separator: Nice terms contain commas ("Providing recipes, not
    downloadable"), and splitting those yields junk fragments ("not downloadable").
    Returns {"score": best 0-100, "terms": [{"class", "term", "score", "user_term"}, ...]}.
    """
    sep = r"[;\n]" if re.search(r"[;\n]", describe or "") else r","
    user_terms = [t for t in (" ".join(x.split()) for x in re.split(sep, describe or "")) if t]
    found = []
    for cl, text in goods.items():
        for term in split_terms(text):
            best, best_u = 0.0, ""
            for u in user_terms:
                s = term_score(u, term)
                if s > best:
                    best, best_u = s, u
            if best > 0:
                found.append({"class": cl, "term": term, "score": best, "user_term": best_u})
    found.sort(key=lambda x: (-x["score"], x["class"], len(x["term"])))
    return {"score": found[0]["score"] if found else 0.0, "terms": found[:top]}
