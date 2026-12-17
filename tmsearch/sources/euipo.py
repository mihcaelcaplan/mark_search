"""EUIPO open data (data.europa.eu dataset ``euipo-eu-trade-mark-applications``).

Files (snapshot of the register up to 2020-01-21, published 2020-03-25):

* ``tm.csv.gz`` - one row per (registered EUTM, Nice class):
  ``appli_code, euipo_owner_code, receiving_date, Nice_class, date_grant, date_expi``.
  Every row has a grant date, i.e. this file lists *registered* marks only
  (1.29 M applications; ~175 k of them have no verbal element).
* ``TM_GANDS.zip.gz`` - a gzipped zip of 57 CSVs, one row per (application, Nice class):
  ``appli_code, tm_verbal_element, Nice_class, product_desc, serie`` (``serie`` = file
  number; ``product_desc`` = the goods/services wording for that class, stored as
  ``MarkRecord.goods``). 1.62 M applications with a verbal element, registered or not.

What the open data does NOT contain, and how we cope:

* **Missing verbal elements are exported as the string "NA"** (67.7 k rows). Those are
  skipped; the price is losing the few genuine marks that read "NA".
* **Mark type** (word / figurative / ...): absent. ``mark_type`` is left NULL; every mark
  here has a verbal element, so figurative marks with words are included.
* **Status**: absent. Derived relative to the snapshot date (``as_of``):
  registered & expiry >= as_of -> ``registered`` (live); expiry < as_of -> ``expired`` (dead);
  not in tm.csv -> filed but not registered: ``pending`` (live) if the estimated filing
  date is within ``pending_window_days`` of as_of, else ``ended`` (refused / withdrawn /
  lapsed, dead). Renewals after the snapshot are unknown.
* **Filing date of unregistered applications**: absent. Application numbers are issued
  sequentially, so we estimate it by interpolating the median filing date of registered
  marks with nearby numbers (``filing_date_estimated = true``).
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import gzip
import io
import os
import shutil
import statistics
import sys
import urllib.request
import zipfile
from collections.abc import Iterator
from pathlib import Path

from ..model import MarkRecord
from .base import Source, sample_key

BASE_URLS = [
    "https://data.europa.eu/euodp/data/storage/f/agencies/euipo/",
    # the URL advertised in the dataset metadata; currently redirects to the portal home
    "https://data.europa.eu/euodp/repository/agencies/euipo/",
]
FILES = ["tm.csv.gz", "TM_GANDS.zip.gz"]
SNAPSHOT_DATE = dt.date(2020, 1, 21)


def _data_dir() -> Path:
    return Path(os.environ.get("TMSEARCH_DATA", Path(__file__).resolve().parents[2] / "data")) / "raw" / "euipo"


def _key(code: str) -> str:
    """Join key: application codes are zero/space padded in tm.csv, bare in TM_GANDS."""
    return code.strip().lstrip("0") or "0"


def _date(s: str) -> dt.date | None:
    s = s.strip()
    if not s or s == "NA":
        return None
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        return None


class FilingDateEstimator:
    """Monotone piecewise-linear map application number -> filing date."""

    def __init__(self, pairs: list[tuple[int, dt.date]], bucket: int | None = None):
        pairs.sort()
        # medians over ~2000 neighbours smooth out the ~7% local number/date inversions
        bucket = bucket or max(1, min(2000, len(pairs) // 50))
        xs, ys = [], []
        for i in range(0, len(pairs), bucket):
            chunk = pairs[i:i + bucket]
            xs.append(statistics.median(p[0] for p in chunk))
            ys.append(statistics.median(p[1].toordinal() for p in chunk))
        # enforce monotonicity (running max) so the estimate never goes back in time
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1])
        self.xs, self.ys = xs, ys

    def __call__(self, n: int) -> dt.date | None:
        if not self.xs:
            return None
        i = bisect.bisect_left(self.xs, n)
        if i <= 0:
            return dt.date.fromordinal(int(self.ys[0]))
        if i >= len(self.xs):
            return dt.date.fromordinal(int(self.ys[-1]))
        x0, x1, y0, y1 = self.xs[i - 1], self.xs[i], self.ys[i - 1], self.ys[i]
        y = y0 + (y1 - y0) * (n - x0) / (x1 - x0) if x1 != x0 else y0
        return dt.date.fromordinal(int(y))


class EuipoSource(Source):
    name = "EUIPO"

    def __init__(self, data_dir: str | Path | None = None, as_of: dt.date = SNAPSHOT_DATE,
                 pending_window_days: int = 548):
        self.dir = Path(data_dir) if data_dir else _data_dir()
        self.as_of = as_of
        self.pending_window = dt.timedelta(days=pending_window_days)

    # -- download -------------------------------------------------------------------------
    def download(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        for f in FILES:
            dest = self.dir / f
            for base in BASE_URLS:
                url = base + f
                print(f"downloading {url}", file=sys.stderr)
                tmp = dest.with_suffix(dest.suffix + ".part")
                with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as out:
                    shutil.copyfileobj(r, out, 1 << 20)
                with open(tmp, "rb") as fh:
                    if fh.read(2) == b"\x1f\x8b":       # gzip magic -> real file
                        tmp.replace(dest)
                        break
                tmp.unlink()
                print(f"  {url} did not return a gzip file, trying next mirror", file=sys.stderr)
            else:
                raise SystemExit(f"could not download {f} from any mirror")
        # zipfile needs a seekable file: unpack the outer gzip once
        with gzip.open(self.dir / "TM_GANDS.zip.gz", "rb") as src, open(self.dir / "TM_GANDS.zip", "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)

    def describe(self) -> dict:
        return {"name": self.name, "snapshot": SNAPSHOT_DATE.isoformat(), "as_of": self.as_of.isoformat(),
                "dir": str(self.dir)}

    # -- parsing --------------------------------------------------------------------------
    def _gands_zip(self) -> zipfile.ZipFile:
        z = self.dir / "TM_GANDS.zip"
        if not z.exists():
            gz = self.dir / "TM_GANDS.zip.gz"
            if not gz.exists():
                raise SystemExit(f"{gz} missing: run `tmsearch download euipo` first")
            with gzip.open(gz, "rb") as src, open(z, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
        return zipfile.ZipFile(z)

    def read_registered(self) -> dict[str, tuple[dt.date | None, dt.date | None, dt.date | None]]:
        """appli key -> (filing, grant, expiry) for registered marks (tm.csv)."""
        reg: dict[str, tuple] = {}
        with gzip.open(self.dir / "tm.csv.gz", "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            next(r)
            for row in r:
                if len(row) < 6:
                    continue
                k = _key(row[0])
                if k not in reg:
                    reg[k] = (_date(row[2]), _date(row[4]), _date(row[5]))
        return reg

    def read_verbal(self) -> dict[str, tuple[str, dict[int, str]]]:
        """appli key -> (verbal element, {Nice class: goods/services wording}) from TM_GANDS."""
        csv.field_size_limit(1 << 30)
        out: dict[str, tuple[str, dict[int, str]]] = {}
        z = self._gands_zip()
        for name in sorted(n for n in z.namelist() if n.startswith("tm_gands_")):
            with z.open(name) as fh:
                r = csv.reader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline=""))
                for row in r:
                    if len(row) < 3 or row[0] == "appli_code":
                        continue
                    text = row[1].strip()
                    # "NA" is the export's missing-value marker (67.7k figurative-only marks)
                    if not text or text == "NA":
                        continue
                    k = _key(row[0])
                    ent = out.get(k)
                    if ent is None:
                        ent = out[k] = (text, {})
                    c = row[2].strip()
                    if c.isdigit() and 1 <= int(c) <= 45:
                        desc = row[3].strip() if len(row) > 3 else ""
                        ent[1][int(c)] = desc if desc != "NA" else ""
        return out

    def iter_records(self, limit: int | None = None) -> Iterator[MarkRecord]:
        reg = self.read_registered()
        est = FilingDateEstimator([(int(k), v[0]) for k, v in reg.items() if k.isdigit() and v[0]])
        verbal = self.read_verbal()
        keys = list(verbal)
        if limit is not None and limit < len(keys):
            keys = sorted(keys, key=sample_key)[:limit]
        keys.sort(key=lambda k: (len(k), k))
        for k in keys:
            text, goods = verbal[k]
            classes = set(goods)
            r = reg.get(k)
            if r:
                filing, grant, expiry = r
                estimated = False
                if expiry is None or expiry >= self.as_of:
                    status, live, detail = "registered", True, "in tm.csv, not expired at as_of"
                else:
                    status, live, detail = "expired", False, f"in tm.csv, expired {expiry}"
            else:
                grant = expiry = None
                filing = est(int(k)) if k.isdigit() else None
                estimated = filing is not None
                if filing and filing >= self.as_of - self.pending_window:
                    status, live, detail = "pending", True, "not registered; filed recently (estimated)"
                else:
                    status, live, detail = "ended", False, "not registered; refused/withdrawn/lapsed (inferred)"
            yield MarkRecord(
                source=self.name, source_id=k.zfill(9), mark_text=text,
                nice_classes=sorted(classes), status=status, is_live=live, mark_type=None,
                filing_date=filing, filing_date_estimated=estimated,
                registration_date=grant, expiry_date=expiry, status_detail=detail,
                goods={c: d for c, d in goods.items() if d},
            )
