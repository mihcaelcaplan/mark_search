"""Bulk loader: Source -> normalise + phonemise (multiprocess, once per distinct text) ->
COPY into Postgres (texts, text_phon, marks)."""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import sys
import time
from collections.abc import Iterable, Iterator
from itertools import islice

from . import db
from .model import MarkRecord
from .prepare import prepare_many

CHUNK = 2000

MARK_COLS = ("id", "source", "source_id", "mark_text", "mark_type", "status", "is_live",
             "filing_date", "filing_date_estimated", "registration_date", "expiry_date",
             "status_detail", "nice_classes", "text_id")
TEXT_COLS = ("id", "norm_text", "compact", "tokens")
PHON_COLS = ("text_id", "langs", "segs", "key", "skel")
GOODS_COLS = ("mark_id", "nice_class", "terms")


def _chunks(it: Iterable, n: int) -> Iterator[list]:
    it = iter(it)
    while chunk := list(islice(it, n)):
        yield chunk


def _work(texts: list[str]) -> list[tuple[str, str, str, list[str], list]]:
    prepped = prepare_many(texts)
    return [(t, p.norm.text, p.norm.compact, p.norm.tokens, p.phon_rows()) for t, p in zip(texts, prepped)]


def load_records(records: Iterable[MarkRecord], source_name: str, *, replace: bool = True,
                 workers: int | None = None, rebuild_indexes: bool = True, params: dict | None = None,
                 dsn: str | None = None, log=lambda m: print(m, file=sys.stderr)) -> int:
    """Load records of one source. ``replace`` first removes that source's applications.
    With ``rebuild_indexes`` (bulk loads) secondary indexes are dropped and rebuilt;
    without it (small incremental loads) they stay and are maintained incrementally."""
    workers = workers or max(1, (os.cpu_count() or 2))
    t0 = time.time()

    # identical raw texts are phonemised once
    by_text: dict[str, list[MarkRecord]] = {}
    n_records = 0
    for r in records:
        by_text.setdefault(r.mark_text, []).append(r)
        n_records += 1
    log(f"{n_records:,} records, {len(by_text):,} distinct raw texts ({time.time() - t0:.0f}s)")

    with db.connect(dsn) as conn:
        db.init_schema(conn)
        with conn.cursor() as cur:
            cur.execute("INSERT INTO load_runs (source, params) VALUES (%s, %s) RETURNING id",
                        (source_name, json.dumps(params or {}, default=str)))
            run_id = cur.fetchone()[0]
            if replace:
                log(f"removing existing {source_name} applications")
                cur.execute("DELETE FROM goods WHERE mark_id IN (SELECT id FROM marks WHERE source = %s)",
                            (source_name,))
                cur.execute("DELETE FROM marks WHERE source = %s", (source_name,))
            cur.execute("SELECT coalesce(max(id), 0) FROM marks")
            next_mark = cur.fetchone()[0] + 1
            cur.execute("SELECT coalesce(max(id), 0) FROM texts")
            next_text = cur.fetchone()[0] + 1
            known: dict[str, int] = dict(cur.execute("SELECT norm_text, id FROM texts").fetchall())
        conn.commit()
        if rebuild_indexes:
            db.drop_indexes(conn)

        n = n_skipped = n_phon = 0
        new_texts: list[int] = []
        touched: set[int] = set()
        ctx = mp.get_context("fork")
        with db.connect(dsn) as c2, db.connect(dsn) as c3, db.connect(dsn) as c4, ctx.Pool(workers) as pool, \
                conn.cursor() as cur, c2.cursor() as cur2, c3.cursor() as cur3, c4.cursor() as cur4:
            with cur.copy(f"COPY marks ({', '.join(MARK_COLS)}) FROM STDIN") as cm, \
                    cur2.copy(f"COPY texts ({', '.join(TEXT_COLS)}) FROM STDIN") as ct, \
                    cur3.copy(f"COPY text_phon ({', '.join(PHON_COLS)}) FROM STDIN") as cp, \
                    cur4.copy(f"COPY goods ({', '.join(GOODS_COLS)}) FROM STDIN") as cg:
                done_texts = 0
                for batch in pool.imap(_work, _chunks(list(by_text), CHUNK)):
                    for raw, norm_text, compact, tokens, phon in batch:
                        recs = by_text[raw]
                        if not compact or not phon:          # only symbols / punctuation
                            n_skipped += len(recs)
                            continue
                        tid = known.get(norm_text)
                        if tid is None:
                            tid = known[norm_text] = next_text
                            next_text += 1
                            new_texts.append(tid)
                            ct.write_row((tid, norm_text, compact, tokens))
                            for langs, segs, key, skel in phon:
                                cp.write_row((tid, langs, segs, key, skel))
                                n_phon += 1
                        touched.add(tid)
                        for r in recs:
                            cm.write_row((next_mark, r.source, r.source_id, r.mark_text, r.mark_type,
                                          r.status, r.is_live, r.filing_date, r.filing_date_estimated,
                                          r.registration_date, r.expiry_date, r.status_detail,
                                          r.nice_classes, tid))
                            for cl, terms in r.goods.items():
                                cg.write_row((next_mark, cl, terms))
                            next_mark += 1
                            n += 1
                    done_texts += len(batch)
                    if done_texts % 50000 < CHUNK:
                        log(f"  {done_texts:,} texts prepared ({done_texts / (time.time() - t0):,.0f}/s)")
            cur.execute("UPDATE load_runs SET finished_at = now(), n_marks = %s WHERE id = %s", (n, run_id))
            c2.commit()
            c3.commit()
            c4.commit()
        conn.commit()
        log(f"loaded {n:,} applications, {len(new_texts):,} new texts, {n_phon:,} pronunciations; "
            f"{n_skipped:,} skipped (no letters or digits) in {time.time() - t0:.0f}s")
        db.refresh_aggregates(conn, None if rebuild_indexes else sorted(touched), log=log)
        if rebuild_indexes:
            log("building indexes")
            db.create_indexes(conn, log=log)
        else:
            db.add_new_texts(conn, new_texts)
            with conn.cursor() as cur:
                cur.execute("ANALYZE texts")
                cur.execute("ANALYZE marks")
            conn.commit()
    log(f"done in {time.time() - t0:.0f}s")
    return n
