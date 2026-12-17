from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from collections.abc import Iterator

from ..model import MarkRecord


class Source(ABC):
    """An office's data set. Subclasses set ``name`` and implement the three methods."""

    name: str = "?"

    @abstractmethod
    def download(self) -> None:
        """Fetch / refresh the raw files into the source's data directory."""

    @abstractmethod
    def iter_records(self, limit: int | None = None) -> Iterator[MarkRecord]:
        """Yield records that have a verbal element. With ``limit``, yield a deterministic,
        evenly spread sample of about ``limit`` records (see ``sample_key``)."""

    def describe(self) -> dict:
        return {"name": self.name}


def sample_key(source_id: str) -> bytes:
    """Stable pseudo-random ordering used for sampling (same sample on every run)."""
    return hashlib.blake2b(source_id.encode(), digest_size=8).digest()
