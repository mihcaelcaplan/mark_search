"""Text normalisation for trade mark verbal elements.

The output is deliberately *language-neutral*: symbols and numbers are kept as typed tokens
and only rendered into words when a specific language variant is requested (``render``).
That way "4 & 20" becomes "four and twenty" for English and "vier und zwanzig" for German.

Steps (in order):
 1. Unicode NFKC, transliterate non-Latin scripts (Greek, Cyrillic, ...) to Latin.
    Latin diacritics are *kept* for phonemisation (German "ö" matters to espeak) and only
    stripped in the ASCII spelling key.
 2. Split camelCase ("WeMakeVR" -> "We Make VR").
 3. Lowercase; collapse dotted abbreviations ("S.A." -> "sa").
 4. Textisms ("4U" -> "for you", "B4" -> "before", "2GO" -> "to go").
 5. Symbols -> typed tokens (& + @ % ...). Remaining punctuation -> word break.
 6. Letter/digit boundaries split ("ABC123" -> "abc 123"); digits -> NUM tokens.
 7. Trailing legal-form suffixes removed (GmbH, Ltd, S.A., B.V., ...).
 8. Compound splitting of long glued tokens with an English unigram model
    ("CLICKRIDERS" -> click riders). Pieces are used as extra *tokens* (token / embedded
    matching), not for pronunciation, because coined marks must stay whole when spoken.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from unidecode import unidecode

# --- tables -----------------------------------------------------------------------------

LEGAL_SUFFIXES = {
    # German / Austrian / Swiss
    "gmbh", "mbh", "ag", "kg", "ohg", "ug", "gbr", "ev", "kgaa", "gmbhcokg",
    # English
    "ltd", "limited", "llc", "llp", "lp", "inc", "incorporated", "corp", "corporation",
    "plc", "co", "company",
    # French / Belgian / Lux
    "sa", "sas", "sasu", "sarl", "eurl", "sca", "scs", "snc", "sprl", "srl", "cie",
    # Spanish / Portuguese
    "sl", "slu", "sau", "lda", "ltda",
    # Italian
    "spa", "sapa", "snc", "scarl",
    # Dutch
    "bv", "nv", "vof", "cv",
    # Nordic
    "ab", "as", "asa", "aps", "oy", "oyj", "hf",
    # Polish / Czech etc.
    "sp", "zoo", "spzoo", "sro", "as", "kft", "zrt", "doo", "ad", "ood", "eood",
}
# Multi-token legal forms are matched on the joined tail.
LEGAL_TAILS = ("sp z o o", "gmbh co kg", "gmbh und co kg", "and co", "und co", "et cie", "y cia")

TEXTISMS = {
    "4u": "for you", "4you": "for you", "4ever": "forever", "4ward": "forward",
    "2u": "to you", "2day": "today", "2nite": "tonight", "2night": "tonight",
    "2morrow": "tomorrow", "b4": "before", "gr8": "great", "l8": "late", "l8r": "later",
    "u": "you", "ur": "your", "r": "are", "n": "and", "thru": "through", "nite": "night",
    "xmas": "christmas", "xpress": "express", "kwik": "quick",
}

# Symbols become typed tokens rendered per language.
SYMBOLS = {"&": "AND", "+": "PLUS", "@": "AT", "%": "PERCENT", "€": "EURO", "$": "DOLLAR",
           "£": "POUND", "#": "HASH", "°": "DEGREE"}
SYMBOL_WORDS = {
    "AND": {"en": "and", "de": "und", "fr": "et", "nl": "en", "es": "y", "it": "e"},
    "PLUS": {"en": "plus", "de": "plus", "fr": "plus", "nl": "plus", "es": "mas", "it": "piu"},
    "AT": {"en": "at", "de": "at", "fr": "arobase", "nl": "at", "es": "arroba", "it": "chiocciola"},
    "PERCENT": {"en": "percent", "de": "prozent", "fr": "pour cent", "nl": "procent",
                "es": "por ciento", "it": "per cento"},
    "EURO": {k: "euro" for k in ("en", "de", "fr", "nl", "es", "it")},
    "DOLLAR": {"en": "dollar", "de": "dollar", "fr": "dollar", "nl": "dollar", "es": "dolar",
               "it": "dollaro"},
    "POUND": {"en": "pound", "de": "pfund", "fr": "livre", "nl": "pond", "es": "libra",
              "it": "sterlina"},
    "HASH": {"en": "hash", "de": "hashtag", "fr": "diese", "nl": "hekje", "es": "almohadilla",
             "it": "cancelletto"},
    "DEGREE": {"en": "degree", "de": "grad", "fr": "degre", "nl": "graden", "es": "grados",
               "it": "gradi"},
}

_CAMEL_1 = re.compile(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ][A-Za-zÀ-ÿ])")  # aBc -> a Bc (not "GmbH")
_CAMEL_2 = re.compile(r"(?<=[A-ZÀ-Þ])(?=[A-ZÀ-Þ][a-zà-ÿ]{2,})")  # VRMake -> VR Make
_DOTTED = re.compile(r"\b(?:[^\W\d_]\.){2,}", re.UNICODE)       # s.a.  b.v.  u.s.a.
_LETTER_DIGIT = re.compile(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", re.UNICODE)
_TOKEN = re.compile(r"[^\W_]+|[&+@%€$£#°]", re.UNICODE)


@dataclass(frozen=True)
class Tok:
    kind: str   # 'W' word, 'N' number, 'S' symbol
    value: str


@dataclass
class Normalized:
    original: str
    toks: list[Tok]
    split_pieces: list[str] = field(default_factory=list)  # compound pieces (extra tokens)

    def render(self, lang: str = "en") -> str:
        """Words for this language variant, separated by single spaces (diacritics kept)."""
        out = []
        for t in self.toks:
            if t.kind == "W":
                out.append(t.value)
            elif t.kind == "S":
                out.append(SYMBOL_WORDS[t.value].get(lang, SYMBOL_WORDS[t.value]["en"]))
            else:
                out.append(number_words(t.value, lang))
        return " ".join(out)

    @property
    def text(self) -> str:
        """Canonical normalised text (English rendering)."""
        return self.render("en")

    @property
    def ascii(self) -> str:
        return ascii_fold(self.text)

    @property
    def compact(self) -> str:
        """Spelling key: ASCII, no spaces. Used for spelling score, substring checks, metaphone."""
        return self.ascii.replace(" ", "")

    @property
    def tokens(self) -> list[str]:
        """Distinct ASCII tokens incl. compound pieces (for token / embedded matching)."""
        seen: dict[str, None] = {}
        for w in self.ascii.split() + [ascii_fold(p) for p in self.split_pieces]:
            if w:
                seen.setdefault(w, None)
        return list(seen)


# --- helpers ----------------------------------------------------------------------------

def ascii_fold(s: str) -> str:
    return unidecode(s).lower()


def _is_latin_or_common(ch: str) -> bool:
    if ord(ch) < 0x250:          # Basic Latin .. Latin Extended-B
        return True
    try:
        return "LATIN" in unicodedata.name(ch)
    except ValueError:
        return True


def transliterate_non_latin(s: str) -> str:
    if all(_is_latin_or_common(c) for c in s):
        return s
    return "".join(c if _is_latin_or_common(c) else unidecode(c) for c in s)


@lru_cache(maxsize=4096)
def number_words(digits: str, lang: str = "en") -> str:
    from num2words import num2words

    lang2 = {"en": "en", "de": "de", "fr": "fr", "nl": "nl", "es": "es", "it": "it"}.get(lang, "en")
    try:
        if len(digits) > 1 and digits.startswith("0") or len(digits) > 6:
            return " ".join(num2words(int(d), lang=lang2) for d in digits)
        return num2words(int(digits), lang=lang2).replace("-", " ").replace(",", "")
    except Exception:  # pragma: no cover - num2words edge cases
        return digits


_ws_loaded = False


def _segment(word: str) -> list[str]:
    global _ws_loaded
    import wordsegment

    if not _ws_loaded:
        wordsegment.load()
        _ws_loaded = True
    return wordsegment.segment(word)


@lru_cache(maxsize=1)
def _vocab() -> frozenset[str]:
    import wordsegment

    global _ws_loaded
    if not _ws_loaded:
        wordsegment.load()
        _ws_loaded = True
    # top-N frequent English words: used to validate compound pieces
    top = sorted(wordsegment.UNIGRAMS.items(), key=lambda kv: -kv[1])[:60000]
    return frozenset(w for w, _ in top)


def split_compound(word: str, min_len: int = 7) -> list[str]:
    """Split a glued token into known English words, or [] if not confidently splittable."""
    w = ascii_fold(word)
    if len(w) < min_len or not w.isalpha():
        return []
    pieces = _segment(w)
    if len(pieces) < 2:
        return []
    vocab = _vocab()
    # Accept only if every piece is a reasonably common word and none is a 1-letter scrap
    # (avoids "kleenex" -> "klee nex").
    if all(len(p) >= 2 and p in vocab for p in pieces) and sum(len(p) >= 3 for p in pieces) >= 2:
        return pieces
    return []


def _expand_textism(tok: str) -> list[Tok] | None:
    if tok in TEXTISMS:
        return [Tok("W", w) for w in TEXTISMS[tok].split()]
    # "4kids" -> "for kids", "2go" -> "to go" (only when the rest is a real word)
    m = re.fullmatch(r"([24])([a-z]{2,})", tok)
    if m and (m.group(2) in _vocab() or m.group(2) in TEXTISMS):
        rest = _expand_textism(m.group(2)) or [Tok("W", m.group(2))]
        return [Tok("W", "for" if m.group(1) == "4" else "to")] + rest
    return None


def _strip_legal(toks: list[Tok]) -> list[Tok]:
    changed = True
    while changed and len(toks) > 1:
        changed = False
        words = [t.value if t.kind == "W" else ("and" if t.value == "AND" else "?") for t in toks]
        tail = " ".join(words)
        for lt in LEGAL_TAILS:
            n = len(lt.split())
            if len(toks) > n and tail.endswith(" " + lt):
                toks = toks[:-n]
                changed = True
                break
        else:
            last = toks[-1]
            if last.kind == "W" and last.value in LEGAL_SUFFIXES:
                toks = toks[:-1]
                changed = True
            elif last.kind == "S" and last.value == "AND":   # dangling "&" after strip
                toks = toks[:-1]
                changed = True
    return toks


def normalize(text: str, split_compounds: bool = True) -> Normalized:
    # U+00B4/U+02CA used as apostrophes; NFKC would turn U+00B4 into a space + accent
    s = unicodedata.normalize("NFKC", (text or "").replace("\u00b4", "'").replace("\u02ca", "'"))
    if any(c.islower() for c in s) and any(c.isupper() for c in s):
        s = _CAMEL_2.sub(" ", _CAMEL_1.sub(" ", s))
    s = transliterate_non_latin(s)
    s = s.lower()
    s = _DOTTED.sub(lambda m: m.group(0).replace(".", "") + " ", s)
    s = re.sub(r"(?<=\w)['’´`](?=\w)", "", s)          # o'neill -> oneill, l'oreal -> loreal

    toks: list[Tok] = []
    for raw in _TOKEN.findall(s):
        if raw in SYMBOLS:
            toks.append(Tok("S", SYMBOLS[raw]))
            continue
        exp = _expand_textism(raw)
        if exp:
            toks.extend(exp)
            continue
        for part in _LETTER_DIGIT.split(raw):
            if not part:
                continue
            # single-letter textisms (u, r, n) only apply to standalone tokens: R2D2 != "are 2 d 2"
            exp = _expand_textism(part) if len(part) > 1 and not part.isdigit() else None
            if exp:
                toks.extend(exp)
            elif part.isdigit():
                toks.append(Tok("N", part))
            else:
                toks.append(Tok("W", part))
    toks = _strip_legal(toks)

    pieces: list[str] = []
    if split_compounds:
        for t in toks:
            if t.kind == "W":
                pieces.extend(split_compound(t.value))
    return Normalized(original=text, toks=toks, split_pieces=pieces)


# --- respelling for speech ---------------------------------------------------------------
# espeak reads invented brand spellings letter-by-letter or with the wrong vowels
# ("KYOO" -> /kaɪoʊoʊ/). These rules rewrite them to how people would say them, for the
# pronunciation only; the spelling key is unchanged. English only (the "cue" respellings are
# English letter names; the best-language score picks this variant up).
_RESPELL_EN = [
    (re.compile(r"\bkyoo"), "cue "),                       # kyoocumber -> cue cumber
    (re.compile(r"\bq(?=[b-df-hj-np-tv-z])"), "cue "),     # qcumba, qcamz, qcut (q + consonant, not qu-)
    (re.compile(r"(?<=[b-df-hj-np-tv-x])z\b"), "s"),      # qcamz -> qcams, not jazz/boyz
]


def respell_for_speech(text: str, lang: str) -> str:
    if lang != "en":
        return text
    for pat, rep in _RESPELL_EN:
        text = pat.sub(rep, text)
    return text
