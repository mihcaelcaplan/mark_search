"""Feature-weighted phoneme edit distance (PanPhon articulatory features).

Substitution cost between two segments = weighted articulatory feature difference
(PanPhon's per-feature weights) scaled to [0, 1]: s/z ~ 0.06, p/b ~ 0.06, k/t ~ 0.3,
consonant/vowel ~ 1. Insertion/deletion cost 1 (0.5 for schwa, which espeak inserts or drops
freely between languages).

Opening-syllable emphasis: every edit operation is multiplied by a positional weight
(``Weights.onset_position_weight`` inside the opening region, 1 afterwards). The opening
region runs from the start through the second vowel nucleus, because consumers attend
most to the beginning of a mark (settled EU case law, e.g. T-183/02 MUNDICOR).
"""
from __future__ import annotations

from functools import lru_cache

from .config import WEIGHTS
from .phonetics import _ft, coarse, VOWEL_CLASSES

_SCALE = 4.0          # weighted feature distance that counts as a "full" substitution
_SCHWA = {"ə", "ɐ", "ɘ"}


@lru_cache(maxsize=1 << 16)
def sub_cost(a: str, b: str) -> float:
    if a == b:
        return 0.0
    ft = _ft()
    va, vb = ft.word_fts(a), ft.word_fts(b)
    if not va or not vb:
        return 1.0
    fa, fb = va[0].numeric(), vb[0].numeric()
    w = ft.weights
    d = sum(wi * abs(x - y) for wi, x, y in zip(w, fa, fb)) / 2.0  # |+1 - -1| = 2
    # length / nasalisation diacritics only: small cost
    if d == 0.0:
        return 0.05
    return min(1.0, d / _SCALE)


def indel_cost(a: str) -> float:
    return 0.5 if a in _SCHWA else 1.0


def is_vowel(seg: str) -> bool:
    return coarse(seg) in VOWEL_CLASSES


def onset_end(segs: tuple[str, ...], nuclei: int = 2) -> int:
    """Index just past the `nuclei`-th vowel nucleus (consecutive vowels = one nucleus)."""
    seen = 0
    in_vowel = False
    for i, s in enumerate(segs):
        v = is_vowel(s)
        if v and not in_vowel:
            seen += 1
        if not v and in_vowel and seen >= nuclei:
            return i
        in_vowel = v
    return len(segs)


def positional_weights(segs: tuple[str, ...], w_onset: float | None = None) -> list[float]:
    w_onset = WEIGHTS.onset_position_weight if w_onset is None else w_onset
    end = onset_end(segs)
    return [w_onset if i < end else 1.0 for i in range(len(segs))]


@lru_cache(maxsize=1 << 17)
def weighted_similarity(a: tuple[str, ...], b: tuple[str, ...], positional: bool = True) -> float:
    """1 - normalised weighted edit distance, in [0, 1]."""
    if a == b:
        return 1.0 if a else 0.0
    if not a or not b:
        return 0.0
    wa = positional_weights(a) if positional else [1.0] * len(a)
    wb = positional_weights(b) if positional else [1.0] * len(b)
    del_a = [indel_cost(x) * w for x, w in zip(a, wa)]
    ins_b = [indel_cost(y) * w for y, w in zip(b, wb)]
    prev = [0.0] * (len(b) + 1)
    for j in range(len(b)):
        prev[j + 1] = prev[j] + ins_b[j]
    for i, x in enumerate(a):
        cur = [prev[0] + del_a[i]] + [0.0] * len(b)
        wx = wa[i]
        dx = del_a[i]
        for j, y in enumerate(b):
            wy = wb[j]
            s = prev[j] + sub_cost(x, y) * (wx if wx > wy else wy)
            d = prev[j + 1] + dx
            n = cur[j] + ins_b[j]
            cur[j + 1] = s if s < d and s < n else (d if d < n else n)
        prev = cur
    norm = max(sum(wa), sum(wb))
    return max(0.0, 1.0 - prev[-1] / norm)


def onset_similarity(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    """Similarity of the opening syllables only (unweighted inside the region)."""
    return weighted_similarity(a[: onset_end(a)], b[: onset_end(b)], positional=False)
