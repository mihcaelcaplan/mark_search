"""Postgres schema and connection helpers.

The index is built over *distinct mark texts*, not applications: the register holds many
identical marks (1.55 M EUIPO applications -> 1.21 M distinct normalised texts; "FUCHS" or
"PHOENIX" appear dozens of times). Indexing applications let identical copies crowd every
retrieval channel's quota and every result page.

  texts      - one row per distinct normalised text: spelling key, tokens, Double Metaphone
               codes (fuzzystrmatch), and filter aggregates over its applications (union of
               Nice classes, has a live / dead application, sources). The aggregates are a
               superset pre-filter for retrieval; exact filtering happens on `marks`.
  text_phon  - one row per distinct pronunciation of a text (languages that share one are
               grouped): IPA segments, coarse phone key, consonant skeleton.
  phon_keys  - distinct coarse keys (trigram GIN): phonetic fuzzy lookup runs here, then
               joins back to text_phon by key equality.
  skel_nbr   - one-deletion neighbourhood of consonant skeletons (len >= 4).
  marks      - applications (source, number, text as filed, status, dates, classes) -> text_id.
  goods      - the goods/services wording of each application per Nice class (shown on hits
               and matched against the user's own product description).
"""
from __future__ import annotations

import time

import psycopg

from .config import DSN

EXTENSIONS = ["pg_trgm", "fuzzystrmatch"]

TABLES = """
CREATE TABLE IF NOT EXISTS texts (
    id            bigint PRIMARY KEY,
    norm_text     text NOT NULL UNIQUE,
    compact       text NOT NULL,
    tokens        text[] NOT NULL,
    dm1           text GENERATED ALWAYS AS (dmetaphone(compact)) STORED,
    dm2           text GENERATED ALWAYS AS (dmetaphone_alt(compact)) STORED,
    nice_classes  smallint[] NOT NULL DEFAULT '{}',
    has_live      boolean NOT NULL DEFAULT false,
    has_dead      boolean NOT NULL DEFAULT false,
    sources       text[] NOT NULL DEFAULT '{}',
    n_apps        integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS text_phon (
    text_id  bigint NOT NULL,
    langs    text[] NOT NULL,
    segs     text NOT NULL,
    key      text NOT NULL,
    skel     text NOT NULL
);
CREATE TABLE IF NOT EXISTS marks (
    id                     bigint PRIMARY KEY,
    source                 text NOT NULL,
    source_id              text NOT NULL,
    mark_text              text NOT NULL,
    mark_type              text,
    status                 text NOT NULL,
    is_live                boolean NOT NULL,
    filing_date            date,
    filing_date_estimated  boolean NOT NULL DEFAULT false,
    registration_date      date,
    expiry_date            date,
    status_detail          text,
    nice_classes           smallint[] NOT NULL,
    text_id                bigint NOT NULL,
    UNIQUE (source, source_id)
);
CREATE TABLE IF NOT EXISTS goods (
    mark_id     bigint NOT NULL,
    nice_class  smallint NOT NULL,
    terms       text NOT NULL
);
CREATE TABLE IF NOT EXISTS phon_keys (
    key  text PRIMARY KEY,
    n    integer NOT NULL
);
CREATE TABLE IF NOT EXISTS skel_nbr (
    variant  text NOT NULL,
    skel     text NOT NULL
);
CREATE TABLE IF NOT EXISTS load_runs (
    id          serial PRIMARY KEY,
    source      text NOT NULL,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    n_marks     integer,
    params      jsonb
);
CREATE INDEX IF NOT EXISTS marks_text_id ON marks (text_id);
"""

# Secondary indexes: dropped before a bulk load and rebuilt after (much faster).
INDEXES = {
    "texts_compact_trgm": "CREATE INDEX IF NOT EXISTS texts_compact_trgm ON texts USING gin (compact gin_trgm_ops)",
    "texts_compact_eq": "CREATE INDEX IF NOT EXISTS texts_compact_eq ON texts (compact)",
    "texts_dm1": "CREATE INDEX IF NOT EXISTS texts_dm1 ON texts (dm1)",
    "texts_dm2": "CREATE INDEX IF NOT EXISTS texts_dm2 ON texts (dm2)",
    "texts_tokens": "CREATE INDEX IF NOT EXISTS texts_tokens ON texts USING gin (tokens)",
    "phon_keys_trgm": "CREATE INDEX IF NOT EXISTS phon_keys_trgm ON phon_keys USING gin (key gin_trgm_ops)",
    "text_phon_key": "CREATE INDEX IF NOT EXISTS text_phon_key ON text_phon (key)",
    "text_phon_skel": "CREATE INDEX IF NOT EXISTS text_phon_skel ON text_phon (skel)",
    "text_phon_text": "CREATE INDEX IF NOT EXISTS text_phon_text ON text_phon (text_id)",
    "goods_mark": "CREATE INDEX IF NOT EXISTS goods_mark ON goods (mark_id)",
    "skel_nbr_variant": "CREATE INDEX IF NOT EXISTS skel_nbr_variant ON skel_nbr (variant)",
}

_SKEL_NBR = """
INSERT INTO skel_nbr (variant, skel)
SELECT DISTINCT overlay(s.skel placing '' from i for 1), s.skel
FROM (SELECT DISTINCT skel FROM text_phon WHERE length(skel) >= 4 {where}) s,
     generate_series(1, length(s.skel)) AS i
"""
SKEL_NBR_FILL = _SKEL_NBR.format(where="")
# Incremental: no "already present?" check. A NOT IN against the 27 M-row table took >10 min,
# and duplicate neighbour rows are harmless (retrieval only tests membership).
SKEL_NBR_ADD = _SKEL_NBR.format(where="AND text_id = ANY(%s)")

# Recompute texts' filter aggregates from their applications. Staged through analysed temp
# tables: a single UPDATE ... FROM (aggregate CTEs) got a 1e9-row join estimate and ran for
# many minutes on a reload, instead of ~20 s.
AGGREGATE_STEPS = [
    """CREATE TEMP TABLE agg ON COMMIT DROP AS
       SELECT text_id, bool_or(is_live) AS l, bool_or(NOT is_live) AS d,
              array_agg(DISTINCT source) AS s, count(*) AS n
       FROM marks {where} GROUP BY text_id""",
    """CREATE TEMP TABLE agg_cls ON COMMIT DROP AS
       SELECT text_id, array_agg(DISTINCT cl ORDER BY cl) AS cls
       FROM marks, unnest(nice_classes) AS cl {where} GROUP BY text_id""",
    "CREATE INDEX ON agg_cls (text_id)",
    "ANALYZE agg",
    "ANALYZE agg_cls",
    """UPDATE texts t SET has_live = a.l, has_dead = a.d, sources = a.s, n_apps = a.n,
                         nice_classes = coalesce(c.cls, '{{}}')
       FROM agg a LEFT JOIN agg_cls c USING (text_id)
       WHERE t.id = a.text_id""",
]


def connect(dsn: str | None = None, **kw) -> psycopg.Connection:
    return psycopg.connect(dsn or DSN, **kw)


def init_schema(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        for ext in EXTENSIONS:
            cur.execute(f"CREATE EXTENSION IF NOT EXISTS {ext}")
        if cur.execute("SELECT to_regclass('mark_phon') IS NOT NULL").fetchone()[0]:
            # pre-texts layout from an earlier version: rebuild from scratch
            cur.execute("DROP TABLE IF EXISTS mark_phon, marks, phon_keys, skel_nbr CASCADE")
        cur.execute(TABLES)
    conn.commit()


def drop_indexes(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        for name in INDEXES:
            cur.execute(f"DROP INDEX IF EXISTS {name}")
    conn.commit()


def refresh_aggregates(conn: psycopg.Connection, text_ids: list[int] | None = None,
                       log=print) -> None:
    """Recompute texts' filter aggregates (all, or only `text_ids`) and drop texts that no
    longer have any application (e.g. after a source was replaced)."""
    t = time.time()
    with conn.cursor() as cur:
        cur.execute("SET LOCAL jit = off")
        where = "" if text_ids is None else "WHERE text_id = ANY(%(ids)s)"
        for step in AGGREGATE_STEPS:
            sql = step.format(where=where)
            cur.execute(sql, {"ids": text_ids} if "%(ids)s" in sql else None)
        cur.execute("CREATE TEMP TABLE orphan ON COMMIT DROP AS SELECT id FROM texts t "
                    "WHERE NOT EXISTS (SELECT 1 FROM marks m WHERE m.text_id = t.id)")
        cur.execute("DELETE FROM text_phon WHERE text_id IN (SELECT id FROM orphan)")
        cur.execute("DELETE FROM texts WHERE id IN (SELECT id FROM orphan)")
    conn.commit()
    log(f"  aggregates: {time.time() - t:.1f}s")


def create_indexes(conn: psycopg.Connection, log=print) -> None:
    with conn.cursor() as cur:
        cur.execute("SET maintenance_work_mem = '1GB'")
        for label, sqls in (("phon_keys", ["TRUNCATE phon_keys",
                                           "INSERT INTO phon_keys SELECT key, count(*) FROM text_phon GROUP BY key"]),
                            ("skel_nbr", ["TRUNCATE skel_nbr", SKEL_NBR_FILL])):
            t = time.time()
            for sql in sqls:
                cur.execute(sql)
            conn.commit()
            log(f"  {label}: {time.time() - t:.1f}s")
        for name, ddl in INDEXES.items():
            t = time.time()
            cur.execute(ddl)
            conn.commit()
            log(f"  index {name}: {time.time() - t:.1f}s")
        for table in ("texts", "text_phon", "marks", "goods", "phon_keys", "skel_nbr"):
            cur.execute(f"ANALYZE {table}")
    conn.commit()


def add_new_texts(conn: psycopg.Connection, text_ids: list[int]) -> None:
    """Incremental index maintenance for texts added without an index rebuild."""
    if not text_ids:
        return
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO phon_keys SELECT key, count(*) FROM text_phon WHERE text_id = ANY(%s)
                       GROUP BY key ON CONFLICT (key) DO UPDATE SET n = phon_keys.n + EXCLUDED.n""", (text_ids,))
        cur.execute(SKEL_NBR_ADD, (text_ids,))
    conn.commit()
