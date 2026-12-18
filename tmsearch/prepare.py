"""Turn raw mark text into everything we store / compare. Shared by loader and query path,
so indexed data and queries are always processed identically."""
from __future__ import annotations

from dataclasses import dataclass

from .config import LANGUAGES
from .normalize import Normalized, normalize, respell_for_speech
from .phonetics import PhoneticForm, forms_for
from .scoring import Rep


@dataclass
class Prepared:
    norm: Normalized
    forms: dict[str, PhoneticForm]

    @property
    def rep(self) -> Rep:
        return Rep(
            compact=self.norm.compact,
            tokens=self.norm.tokens,
            segs={lg: f.segs for lg, f in self.forms.items()},
            keys={lg: f.key for lg, f in self.forms.items()},
        )

    def phon_rows(self) -> list[tuple[list[str], str, str, str]]:
        """Distinct phonetic variants: (langs, segs 'k l iː n', key, skel)."""
        by_segs: dict[tuple[str, ...], list[str]] = {}
        for lg, f in self.forms.items():
            by_segs.setdefault(f.segs, []).append(lg)
        rows = []
        for segs, langs in by_segs.items():
            f = self.forms[langs[0]]
            rows.append((langs, " ".join(segs), f.key, f.skel))
        return rows


def prepare_many(texts: list[str], langs: list[str] | None = None) -> list[Prepared]:
    langs = langs or list(LANGUAGES)
    norms = [normalize(t) for t in texts]
    forms = forms_for({lg: [respell_for_speech(n.render(lg), lg) for n in norms] for lg in langs})
    return [Prepared(n, f) for n, f in zip(norms, forms)]


def prepare(text: str, langs: list[str] | None = None) -> Prepared:
    return prepare_many([text], langs)[0]
