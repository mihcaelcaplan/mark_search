"""Combine phonetic, opening-syllable, spelling and embedded-mark evidence into 0-100."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from rapidfuzz.distance import Levenshtein

from .config import WEIGHTS, Weights
from .distance import onset_similarity, weighted_similarity


@dataclass
class Rep:
    """What scoring needs about one mark (query or candidate)."""

    compact: str                                # ASCII spelling key, no spaces
    tokens: list[str]                           # ASCII tokens incl. compound pieces
    segs: dict[str, tuple[str, ...]]            # lang -> IPA segments
    keys: dict[str, str] = field(default_factory=dict)  # lang -> coarse key


@dataclass
class Components:
    score: float          # 0-100 combined
    phonetic: float       # 0-100
    phon_lang: str        # language in which the two marks sound most alike
    onset: float          # 0-100
    spelling: float       # 0-100
    embedded: float       # 0-100 floor contributed by containment (0 if none)
    embed_kind: str | None
    query_ipa: str
    mark_ipa: str

    def as_dict(self) -> dict:
        return asdict(self)


def _contig(needle: list[str], hay: list[str]) -> bool:
    n = len(needle)
    return n > 0 and any(hay[i:i + n] == needle for i in range(len(hay) - n + 1))


def embedded(q: Rep, c: Rep) -> tuple[str | None, float, float]:
    """Return (kind, strength, coverage) for the best containment relation, or (None, 0, 0)."""
    qa, ca = q.compact, c.compact
    if not qa or not ca or qa == ca:
        return None, 0.0, 0.0
    qt = [t for t in q.tokens]
    ct = [t for t in c.tokens]
    best = (None, 0.0, 0.0)

    def better(kind, strength, cov):
        nonlocal best
        if strength * (WEIGHTS.embed_base + WEIGHTS.embed_span * cov) > \
                best[1] * (WEIGHTS.embed_base + WEIGHTS.embed_span * best[2]):
            best = (kind, strength, cov)

    if len(qa) >= 3 and qa in ca:
        q_words = qt[: len(qt)] if qt else [qa]
        token = (qa in ct) or _contig(q_words, ct)
        if token or len(qa) >= 4:
            better("query-in-mark" if token else "query-substring-of-mark",
                   1.0 if token else 0.85, len(qa) / len(ca))
    if len(ca) >= 4 and ca in qa:
        token = (ca in qt) or _contig(ct, qt)
        # an arbitrary 4-letter fragment of the query is weak evidence: require coverage
        if token or len(ca) / len(qa) >= 0.5:
            better("mark-in-query" if token else "mark-substring-of-query",
                   1.0 if token else 0.85, len(ca) / len(qa))
    # phonetic containment: the query *sounds* embedded in the mark (or vice versa) in some
    # language. Keys are coarse, so demand >= 5 phone classes and half the longer key.
    for lang, qk in q.keys.items():
        ck = c.keys.get(lang)
        if not ck or qk == ck:
            continue
        if len(qk) >= 5 and qk in ck and len(qk) / len(ck) >= 0.5:
            better(f"phonetic-query-in-mark[{lang}]", 0.8, len(qk) / len(ck))
        elif len(ck) >= 5 and ck in qk and len(ck) / len(qk) >= 0.5:
            better(f"phonetic-mark-in-query[{lang}]", 0.8, len(ck) / len(qk))
    return best


def score(q: Rep, c: Rep, w: Weights = WEIGHTS) -> Components:
    # phonetic + onset in the language where the pair sounds most alike
    best_lang, best_ph, best_on, best_val = "", 0.0, 0.0, -1.0
    for lang, qs in q.segs.items():
        cs = c.segs.get(lang)
        if not cs or not qs:
            continue
        ph = weighted_similarity(qs, cs)
        on = onset_similarity(qs, cs)
        val = w.phonetic * ph + w.onset * on
        if val > best_val:
            best_lang, best_ph, best_on, best_val = lang, ph, on, val
    sp = Levenshtein.normalized_similarity(q.compact, c.compact) if q.compact and c.compact else 0.0
    base = max(0.0, best_val) + w.spelling * sp
    kind, strength, cov = embedded(q, c)
    floor = strength * (w.embed_base + w.embed_span * cov) if kind else 0.0
    total = max(base, floor)
    return Components(
        score=round(100 * total, 1),
        phonetic=round(100 * best_ph, 1),
        phon_lang=best_lang,
        onset=round(100 * best_on, 1),
        spelling=round(100 * sp, 1),
        embedded=round(100 * floor, 1),
        embed_kind=kind,
        query_ipa="".join(q.segs.get(best_lang, ())),
        mark_ipa="".join(c.segs.get(best_lang, ())),
    )
