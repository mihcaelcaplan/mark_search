"""Data sources. Each source turns an office's raw files into ``MarkRecord`` objects.

To add an office, implement ``Source`` (see base.py) and register it in ``SOURCES``.
Nothing downstream (normalisation, phonetics, DB, search) knows which office a record came from.
"""
from __future__ import annotations

from .base import Source
from .euipo import EuipoSource

SOURCES: dict[str, type[Source]] = {
    "euipo": EuipoSource,
}


def get_source(name: str, **kwargs) -> Source:
    try:
        cls = SOURCES[name.lower()]
    except KeyError:
        raise SystemExit(f"unknown source {name!r}; available: {', '.join(SOURCES)}")
    return cls(**kwargs)
