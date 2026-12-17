"""Source-agnostic record model. Every data source (EUIPO, USPTO, ...) yields MarkRecord."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field


@dataclass(slots=True)
class MarkRecord:
    source: str                         # 'EUIPO', 'USPTO', 'EVAL', ...
    source_id: str                      # application / serial number as issued by the office
    mark_text: str                      # verbal element exactly as published
    nice_classes: list[int]
    status: str                         # one of config.STATUSES
    is_live: bool
    mark_type: str | None = None        # 'word', 'figurative', ... or None when the source lacks it
    filing_date: dt.date | None = None
    filing_date_estimated: bool = False
    registration_date: dt.date | None = None
    expiry_date: dt.date | None = None
    status_detail: str | None = None    # free text explaining how status was derived
    goods: dict[int, str] = field(default_factory=dict)  # Nice class -> goods/services wording
