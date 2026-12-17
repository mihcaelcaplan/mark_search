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


@lru_cache(maxsize=1 << 16)
def content_words(text: str) -> frozenset[str]:
    return frozenset(_stem(w) for w in _WORD.findall(text.lower()) if w not in STOP and len(w) > 2)


def term_score(user_term: str, mark_term: str) -> float:
    """0-100: share of the shorter side's content words found in the other side, blended
    with fuzzy token matching (catches 'earphone' ~ 'earphones', 'loud-speaker')."""
    a, b = content_words(user_term), content_words(mark_term)
    if not a or not b:
        return 0.0
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    # a word matches if equal, or one contains the other (speaker ~ loudspeaker, phone ~ headphone
    # are both allowed; containment needs >= 5 letters to avoid 'car' ~ 'card')
    hits = sum(1 for w in small if w in big or any(len(w) >= 5 and (w in v or v in w) and len(v) >= 5 for v in big))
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
