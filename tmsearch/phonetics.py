"""Phonetic representations of a normalised mark.

For each language variant we produce:
  * ``segs``  - IPA segments (PanPhon-compatible), the input to the feature-weighted
                edit distance used for re-ranking;
  * ``key``   - a coarse, ASCII "phone-class" string, one letter per segment, that merges
                cross-language allophones (r/ɾ/ɹ/ʁ -> r, s/z/θ/ts -> s, long/short vowels ...).
                It is indexed with pg_trgm, so trigram similarity on it is a cheap phonetic
                candidate generator;
  * ``skel``  - the consonant skeleton of ``key`` (vowels dropped, repeats collapsed),
                indexed for exact lookup.
Double Metaphone keys are computed in Postgres (fuzzystrmatch) from the ASCII text.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from .config import LANGUAGES

_BACKENDS: dict[str, object] = {}

# espeak phones PanPhon does not know -> PanPhon-friendly IPA
_PHONE_FIX = {"ɚ": "əɹ", "ɝ": "ɜɹ", "ᵻ": "ɨ", "aɪɚ": "aɪəɹ", "ɐ̯": "ɐ", "??": "", "ʔ": "",
              "ss": "s"}

# coarse classes (by full segment first, then by base character)
_COARSE_SEG = {"ts": "s", "dz": "s", "tʃ": "j", "dʒ": "j", "pf": "f", "ç": "j", "ʝ": "y"}
_COARSE_CHAR = {}
for chars, cls in [
    ("pb", "p"), ("tdðʈɖ", "t"), ("kgɡqcɟ", "k"), ("fvβɸʋ", "f"), ("θsz", "s"),
    ("ʃʒɕʑ", "j"), ("xɣχhħ", "h"), ("mɱ", "m"), ("nɲŋɳ", "n"), ("lʎɫɬ", "l"),
    ("rɾɹʁʀɽ", "r"), ("j", "y"), ("wɥ", "w"),
    ("iɪyʏɨ", "i"), ("eɛøœæɜəɘɵ", "e"), ("aɑɐʌɒɶ", "a"), ("oɔ", "o"), ("uʊɯ", "u"),
]:
    for ch in chars:
        _COARSE_CHAR[ch] = cls
VOWEL_CLASSES = set("ieaou")


@dataclass(frozen=True, slots=True)
class PhoneticForm:
    lang: str
    segs: tuple[str, ...]
    key: str
    skel: str

    @property
    def ipa(self) -> str:
        return "".join(self.segs)


def _backend(lang: str):
    b = _BACKENDS.get(lang)
    if b is None:
        import logging

        from phonemizer.backend import EspeakBackend

        logger = logging.getLogger("phonemizer")
        logger.setLevel(logging.ERROR)
        b = EspeakBackend(LANGUAGES[lang], preserve_punctuation=False, with_stress=False,
                          language_switch="remove-flags", logger=logger)
        _BACKENDS[lang] = b
    return b


@lru_cache(maxsize=1)
def _ft():
    import warnings

    warnings.filterwarnings("ignore", category=SyntaxWarning)
    import panphon

    return panphon.FeatureTable()


@lru_cache(maxsize=4096)
def phone_to_segs(phone: str) -> tuple[str, ...]:
    """Split one espeak phone into PanPhon segments (diphthongs -> 2 segments)."""
    phone = unicodedata.normalize("NFD", _PHONE_FIX.get(phone, phone))
    phone = unicodedata.normalize("NFC", phone)
    if not phone:
        return ()
    segs = tuple(_ft().ipa_segs(phone))
    if "".join(segs) != phone:
        # keep whatever PanPhon recognised; drop unknown symbols
        segs = tuple(s for s in segs if _ft().seg_known(s))
    return segs


@lru_cache(maxsize=4096)
def coarse(seg: str) -> str:
    nfc = unicodedata.normalize("NFC", seg)
    if nfc in _COARSE_SEG:
        return _COARSE_SEG[nfc]
    base = unicodedata.normalize("NFD", seg)
    for ch in base:
        if ch in _COARSE_CHAR:
            return _COARSE_CHAR[ch]
    return ""


def make_key(segs: tuple[str, ...]) -> str:
    out: list[str] = []
    for s in segs:
        c = coarse(s)
        if c and (not out or out[-1] != c):
            out.append(c)
    return "".join(out)


def skeleton(key: str) -> str:
    out: list[str] = []
    for c in key:
        if c in VOWEL_CLASSES:
            continue
        if not out or out[-1] != c:
            out.append(c)
    return "".join(out)


def phonemize_texts(texts: list[str], lang: str) -> list[tuple[str, ...]]:
    """Phonemise many texts in one espeak call. Returns PanPhon segment tuples."""
    from phonemizer.separator import Separator

    if not texts:
        return []
    sep = Separator(phone=" ", word="|")
    raw = _backend(lang).phonemize(texts, separator=sep, strip=True, njobs=1)
    out = []
    for s in raw:
        segs: list[str] = []
        for ph in s.replace("|", " ").split():
            segs.extend(phone_to_segs(ph))
        out.append(tuple(segs))
    return out


def forms_for(texts_by_lang: dict[str, list[str]]) -> list[dict[str, PhoneticForm]]:
    """texts_by_lang[lang][i] is the rendering of item i in lang -> list of {lang: form}."""
    langs = list(texts_by_lang)
    n = len(texts_by_lang[langs[0]])
    result: list[dict[str, PhoneticForm]] = [dict() for _ in range(n)]
    for lang in langs:
        texts = texts_by_lang[lang]
        # espeak chokes on empty strings in a batch; phonemise only non-empty ones
        idx = [i for i, t in enumerate(texts) if t.strip()]
        segs_list = phonemize_texts([texts[i] for i in idx], lang)
        for i, segs in zip(idx, segs_list):
            key = make_key(segs)
            result[i][lang] = PhoneticForm(lang, segs, key, skeleton(key))
    return result


def analyze(norm, langs: list[str] | None = None) -> dict[str, PhoneticForm]:
    """Phonetic forms of one Normalized mark for each language."""
    langs = langs or list(LANGUAGES)
    return forms_for({lg: [norm.render(lg)] for lg in langs})[0]
