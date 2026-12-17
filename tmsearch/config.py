"""Central configuration. Everything tunable lives here so it can be documented in one place."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

DSN = os.environ.get("TMSEARCH_DSN", "postgresql://tmsearch:tmsearch@localhost:5432/tmsearch")

# Languages a mark is "heard" in. Keys are our short codes; values are espeak-ng voices.
# English is the default/primary; the others model how EU consumers in those markets
# would pronounce the same written mark.
LANGUAGES: dict[str, str] = {
    "en": "en-us",
    "de": "de",
    "fr": "fr-fr",
    "nl": "nl",
    "es": "es",
    "it": "it",
}
DEFAULT_LANGUAGE = "en"


@dataclass(frozen=True)
class Weights:
    """Weights of the combined 0-100 score. See README "Scoring"."""

    phonetic: float = 0.55   # whole-mark PanPhon-weighted phoneme similarity (best language)
    onset: float = 0.20      # similarity of the opening syllables (first two vowel nuclei)
    spelling: float = 0.25   # normalised Levenshtein similarity of the normalised text
    # Embedded-mark floor: if the query is embedded in the mark (or vice versa) the score
    # is at least embed_base + embed_span * coverage.
    embed_base: float = 0.78
    embed_span: float = 0.17
    # Positional weighting inside the phoneme edit distance: edits that touch the opening
    # syllables cost this much more than edits later in the word.
    onset_position_weight: float = 1.6


WEIGHTS = Weights()


@dataclass(frozen=True)
class RetrievalLimits:
    """How many candidates each retrieval channel may contribute before re-ranking."""

    phon_trgm: int = 400      # per query language variant
    skeleton: int = 200
    skeleton_nbr: int = 200   # skeletons one deletion away (SymSpell-style neighbourhood)
    metaphone: int = 200
    spelling_trgm: int = 300
    embedded: int = 200
    token: int = 200
    rerank_pool: int = 1500   # hard cap on distinct candidate marks fetched
    full_score: int = 300     # candidates that get the full PanPhon DP (after a cheap proxy)
    trgm_threshold: float = 0.35


LIMITS = RetrievalLimits()

# Status vocabulary shared by every source (sources map their own codes onto it).
STATUSES = ("registered", "pending", "expired", "ended")
LIVE_STATUSES = ("registered", "pending")
