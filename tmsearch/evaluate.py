"""Recall@k and latency on a small set of known sound-alike pairs.

Protocol
--------
For every (query, target) pair the *target* is planted into the index as a mark of source
``EVAL`` (no Nice classes, status registered), so it has to compete with the full EUIPO
corpus. A pair counts as found if, searching for *query* with no class filter, the top-k
contains the planted mark or any real mark whose normalised text equals the target's
(identical real marks would otherwise push the planted copy out on tie-breaks).

Systems compared (all except full-ungrouped collapse identical normalised spellings into
one hit, because the register holds many identical marks from different owners)
----------------
  full            - this system, all languages (en, de, fr, nl, es, it)
  full-ungrouped  - same, one hit per application (identical marks not collapsed)
  en-only         - this system, English pronunciations only (ablation)
  trigram         - baseline: pg_trgm similarity on the normalised spelling only
  dmetaphone      - baseline: Double Metaphone equality, ties broken by trigram similarity
"""
from __future__ import annotations

import csv
import statistics
import sys
import time
from pathlib import Path

from . import db
from .load import load_records
from .model import MarkRecord
from .normalize import normalize
from .search import Filters, Searcher

DEFAULT_PAIRS = Path(__file__).resolve().parents[1] / "eval" / "pairs.csv"


def read_pairs(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["query"].strip()]


def plant(pairs: list[dict]) -> None:
    recs = [MarkRecord(source="EVAL", source_id=f"pair-{i:03d}", mark_text=p["target"], nice_classes=[],
                       status="registered", is_live=True, status_detail="planted evaluation target")
            for i, p in enumerate(pairs)]
    load_records(recs, "EVAL", replace=True, rebuild_indexes=False, workers=2, log=lambda m: None)


def _found(hits: list[tuple[str, str, str]], planted_id: str, target_compact: str, k: int) -> int | None:
    """hits: (source, source_id, compact). Return 1-based rank or None."""
    for rank, (src, sid, compact) in enumerate(hits[:k], 1):
        if (src == "EVAL" and sid == planted_id) or compact == target_compact:
            return rank
    return None


def run_system(name: str, pairs, k: int, searcher: Searcher) -> list[dict]:
    out = []
    filt = Filters(sources=["EUIPO", "EVAL"])
    conn = searcher.conn
    for i, p in enumerate(pairs):
        pid = f"pair-{i:03d}"
        tc = normalize(p["target"]).compact
        qc = normalize(p["query"]).compact
        t = time.perf_counter()
        if name.startswith(("full", "en-only")):
            r = searcher.search(p["query"], filt, top=k, langs=["en"] if name.startswith("en-only") else None,
                                group=not name.endswith("ungrouped"))
            hits = [(h["source"], h["source_id"], h["group_key"]) for h in r.hits]
        elif name == "trigram":
            rows = conn.execute(
                "SELECT 'T', id::text, compact FROM texts "
                "WHERE sources && %s AND compact %% %s "
                "ORDER BY similarity(compact, %s) DESC, compact LIMIT %s",
                [filt.sources, qc, qc, k]).fetchall()
            hits = list(rows)
        elif name == "dmetaphone":
            rows = conn.execute(
                "SELECT 'T', id::text, compact FROM texts "
                "WHERE sources && %s AND "
                "(dm1 IN (dmetaphone(%s), dmetaphone_alt(%s)) OR dm2 IN (dmetaphone(%s), dmetaphone_alt(%s))) "
                "ORDER BY similarity(compact, %s) DESC, compact LIMIT %s",
                [filt.sources, qc, qc, qc, qc, qc, k]).fetchall()
            hits = list(rows)
        else:
            raise ValueError(name)
        ms = 1000 * (time.perf_counter() - t)
        out.append({**p, "rank": _found(hits, pid, tc, k), "ms": ms})
    return out


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def report(results: dict[str, list[dict]], k: int, n_marks: int, n_texts: int) -> str:
    systems = list(results)
    cats = list(dict.fromkeys(r["category"] for r in results[systems[0]]))
    lines = [f"# Evaluation: recall@{k} on {len(results[systems[0]])} sound-alike pairs", "",
             f"Index: {n_marks:,} EUIPO applications ({n_texts:,} distinct texts). "
             "Targets planted as EVAL marks; no class filter.", "",
             "| system | recall@%d | found | p50 ms | p95 ms | mean ms |" % k, "|---|---|---|---|---|---|"]
    for s in systems:
        rs = results[s]
        found = sum(r["rank"] is not None for r in rs)
        ms = [r["ms"] for r in rs]
        lines.append(f"| {s} | {found / len(rs):.2f} | {found}/{len(rs)} | {pct(ms, .5):.0f} | {pct(ms, .95):.0f} | {statistics.mean(ms):.0f} |")
    lines += ["", "## Recall@%d by category" % k, "", "| category | n | " + " | ".join(systems) + " |",
              "|---|---|" + "---|" * len(systems)]
    for c in cats:
        row = [c, str(sum(r["category"] == c for r in results[systems[0]]))]
        for s in systems:
            rs = [r for r in results[s] if r["category"] == c]
            row.append(f"{sum(r['rank'] is not None for r in rs) / len(rs):.2f}")
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## Per pair (rank of target; - = not in top %d)" % k, "",
              "| query | target | category | " + " | ".join(systems) + " |", "|---|---|---|" + "---|" * len(systems)]
    for i, r in enumerate(results[systems[0]]):
        ranks = [str(results[s][i]["rank"] or "-") for s in systems]
        lines.append(f"| {r['query']} | {r['target']} | {r['category']} | " + " | ".join(ranks) + " |")
    return "\n".join(lines) + "\n"


def main(a) -> None:
    pairs = read_pairs(a.pairs or DEFAULT_PAIRS)
    k = a.k
    if not a.no_plant:
        print(f"planting {len(pairs)} targets", file=sys.stderr)
        plant(pairs)
    s = Searcher()
    s.warmup()
    n_marks = s.conn.execute("SELECT count(*) FROM marks WHERE source <> 'EVAL'").fetchone()[0]
    n_texts = s.conn.execute("SELECT count(*) FROM texts WHERE NOT (sources <@ ARRAY['EVAL'])").fetchone()[0]
    results = {}
    for name in ("full", "full-ungrouped", "en-only", "trigram", "dmetaphone"):
        run_system(name, pairs[:5], k, s)            # warm caches for fair latency
        results[name] = run_system(name, pairs, k, s)
        found = sum(r["rank"] is not None for r in results[name])
        print(f"{name:10} recall@{k} = {found}/{len(pairs)} = {found / len(pairs):.2f}", file=sys.stderr)
    md = report(results, k, n_marks, n_texts)
    print(md)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
