"""Query pipeline.

1. normalise + phonemise the query (all languages);
2. retrieve candidate *texts* from several cheap indexed channels, run concurrently;
3. re-rank texts in Python (cheap proxy first, full PanPhon scorer on the best);
4. expand the best texts into their applications, applying the exact filters, and return
   one hit per text (``group=True``) or one hit per application.

Retrieval works on distinct texts so that dozens of identical applications ("PHOENIX" x 40)
cannot use up a channel's quota or the result page.
"""
from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field

import psycopg
from rapidfuzz.distance import Levenshtein

from . import db
from .config import LIMITS, LIVE_STATUSES, RetrievalLimits
from .prepare import Prepared, prepare
from .goods import match as goods_match
from .scoring import Rep, embedded, score

STOPWORDS = {"the", "and", "for", "you", "of", "de", "la", "le", "les", "der", "die", "das",
             "und", "et", "el", "los", "il", "di", "del", "von", "van", "with", "by"}
MAX_APPS_PER_HIT = 50


@dataclass
class Filters:
    classes: list[int] | None = None       # any overlap
    status: str = "all"                   # 'live' | 'dead' | 'all' | a single status name
    sources: list[str] | None = None      # None = all real sources (EVAL rows excluded)


@dataclass
class SearchResult:
    query: str
    normalized: str
    query_phonetics: dict[str, dict]
    hits: list[dict]
    n_candidates: int
    timings_ms: dict[str, float]
    channels: dict[str, int] = field(default_factory=dict)
    channel_ms: dict[str, float] = field(default_factory=dict)   # per channel (they run concurrently)


# --- filters ---------------------------------------------------------------------------

def text_filter_sql(f: Filters, params: list, alias: str = "t") -> str:
    """Superset pre-filter on a text's aggregates (some application may match)."""
    conds = []
    if f.sources:
        conds.append(f"{alias}.sources && %s::text[]")
        params.append(f.sources)
    else:
        conds.append(f"NOT ({alias}.sources <@ ARRAY['EVAL'])")
    if f.classes:
        conds.append(f"{alias}.nice_classes && %s::smallint[]")
        params.append(list(f.classes))
    if f.status == "live" or f.status in LIVE_STATUSES:
        conds.append(f"{alias}.has_live")
    elif f.status not in ("all", None, ""):
        conds.append(f"{alias}.has_dead")
    return " AND ".join(conds)


def mark_filter_sql(f: Filters, params: list, alias: str = "m") -> str:
    """Exact filter on applications."""
    conds = []
    if f.sources:
        conds.append(f"{alias}.source = ANY(%s)")
        params.append(f.sources)
    else:
        conds.append(f"{alias}.source <> 'EVAL'")
    if f.classes:
        conds.append(f"{alias}.nice_classes && %s::smallint[]")
        params.append(list(f.classes))
    if f.status == "live":
        conds.append(f"{alias}.is_live")
    elif f.status == "dead":
        conds.append(f"NOT {alias}.is_live")
    elif f.status not in ("all", None, ""):
        conds.append(f"{alias}.status = %s")
        params.append(f.status)
    return " AND ".join(conds)


def trgm_threshold(key: str, base: float) -> float:
    """Short strings share their few, very common trigrams with huge numbers of keys, which
    makes a low threshold both slow and useless; raise it for short keys."""
    n = len(key)
    if n <= 4:
        return max(base, 0.5)
    if n <= 6:
        return max(base, 0.45)
    return base


# --- retrieval channels ----------------------------------------------------------------

@dataclass
class Channel:
    name: str
    sql: str
    params: list
    threshold: float | None = None    # pg_trgm.similarity_threshold for this statement


def build_channels(q: Prepared, f: Filters, lim: RetrievalLimits = LIMITS) -> list[Channel]:
    """Each channel returns text ids."""
    chans: list[Channel] = []
    compact = q.norm.compact

    keys: dict[str, str] = {}
    skels: dict[str, str] = {}
    for lg, form in q.forms.items():
        if form.key:
            keys.setdefault(form.key, lg)
        if len(form.skel) >= 2:
            skels.setdefault(form.skel, form.key)

    # 1. phonetic trigram on coarse keys: nearest distinct keys, then the texts carrying them
    for key in keys:
        p: list = [key, key]
        w = text_filter_sql(f, p)
        chans.append(Channel("phon", f"""
            SELECT p.text_id FROM (SELECT key FROM phon_keys WHERE key %% %s
                                   ORDER BY similarity(key, %s) DESC LIMIT {lim.phon_trgm}) k
            JOIN text_phon p ON p.key = k.key JOIN texts t ON t.id = p.text_id
            WHERE {w} ORDER BY similarity(p.key, %s) DESC LIMIT {lim.phon_trgm}""", p + [key],
            trgm_threshold(key, lim.trgm_threshold)))
    # 2. consonant skeleton, exact
    for skel, key in skels.items():
        p = [skel]
        w = text_filter_sql(f, p)
        chans.append(Channel("skeleton", f"""
            SELECT p.text_id FROM text_phon p JOIN texts t ON t.id = p.text_id
            WHERE p.skel = %s AND {w} ORDER BY similarity(p.key, %s) DESC LIMIT {lim.skeleton}""",
            p + [key]))
    # 2b. skeletons one consonant edit away (shared one-deletion variant). Only for
    #     skeletons of length >= 4: shorter ones have enormous neighbourhoods.
    for skel, key in skels.items():
        if len(skel) < 4:
            continue
        variants = sorted({skel[:i] + skel[i + 1:] for i in range(len(skel))} | {skel})
        p = [variants, variants]
        w = text_filter_sql(f, p)
        chans.append(Channel("skeleton~1", f"""
            SELECT p.text_id FROM text_phon p JOIN texts t ON t.id = p.text_id
            WHERE p.skel IN (SELECT skel FROM skel_nbr WHERE variant = ANY(%s)
                             UNION SELECT unnest(%s::text[]))
              AND {w}
            ORDER BY similarity(p.key, %s) DESC LIMIT {lim.skeleton_nbr}""", p + [key]))
    if compact:
        # 3. Double Metaphone (fuzzystrmatch), primary or alternate code
        p = [compact, compact, compact, compact]
        w = text_filter_sql(f, p)
        chans.append(Channel("metaphone", f"""
            SELECT t.id FROM texts t
            WHERE (t.dm1 IN (dmetaphone(%s), dmetaphone_alt(%s)) OR t.dm2 IN (dmetaphone(%s), dmetaphone_alt(%s)))
              AND {w} ORDER BY similarity(t.compact, %s) DESC LIMIT {lim.metaphone}""", p + [compact]))
        # 4. spelling trigram
        p = [compact]
        w = text_filter_sql(f, p)
        chans.append(Channel("spelling", f"""
            SELECT t.id FROM texts t WHERE t.compact %% %s AND {w}
            ORDER BY similarity(t.compact, %s) DESC LIMIT {lim.spelling_trgm}""",
            p + [compact], trgm_threshold(compact, lim.trgm_threshold)))
    if len(compact) >= 4:
        # 5a. query embedded in a mark
        p = ["%" + compact + "%"]
        w = text_filter_sql(f, p)
        chans.append(Channel("embedded", f"SELECT t.id FROM texts t WHERE t.compact LIKE %s AND {w} "
                                         f"ORDER BY length(t.compact) LIMIT {lim.embedded}", p))
        # 5b. an existing mark embedded in the query
        subs = sorted({compact[i:j] for i in range(len(compact)) for j in range(i + 4, len(compact) + 1)} - {compact})
        if subs:
            p = [subs]
            w = text_filter_sql(f, p)
            chans.append(Channel("embedded", f"SELECT t.id FROM texts t WHERE t.compact = ANY(%s) AND {w} "
                                             f"ORDER BY length(t.compact) DESC LIMIT {lim.embedded}", p))
    # 6. shared tokens (incl. compound pieces)
    toks = [t for t in q.norm.tokens if len(t) >= 3 and t not in STOPWORDS]
    if toks:
        p = [toks]
        w = text_filter_sql(f, p)
        chans.append(Channel("token", f"SELECT t.id FROM texts t WHERE t.tokens && %s::text[] AND {w} "
                                      f"ORDER BY cardinality(t.tokens) LIMIT {lim.token}", p))
    return chans


DETAIL_SQL = """
SELECT t.id, t.norm_text, t.compact, t.tokens, t.dm1, t.dm2,
       array_agg(array_to_string(p.langs, ',')), array_agg(p.segs), array_agg(p.key)
FROM texts t JOIN text_phon p ON p.text_id = t.id
WHERE t.id = ANY(%s)
GROUP BY t.id
"""
APP_COLS = ("text_id", "id", "source", "source_id", "mark_text", "mark_type", "status", "is_live",
            "nice_classes", "filing_date", "filing_date_estimated", "registration_date", "expiry_date")


def _iso(d):
    return d.isoformat() if d else None


# --- searcher --------------------------------------------------------------------------

class Searcher:
    """Thread-safe: share one instance. Retrieval channels run concurrently on a small
    connection pool; espeak (not thread-safe) is serialised behind a lock."""

    def __init__(self, dsn: str | None = None, limits: RetrievalLimits = LIMITS, pool_size: int = 4):
        self.dsn = dsn
        self.limits = limits
        self.pool_size = pool_size
        self._pool: queue.Queue[psycopg.Connection] = queue.Queue()
        self._created = 0
        self._pool_lock = threading.Lock()
        self._prep_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=pool_size, thread_name_prefix="tmsearch-db")
        self._conn: psycopg.Connection | None = None

    # -- connections ----------------------------------------------------------------------
    def _new_conn(self) -> psycopg.Connection:
        c = db.connect(self.dsn, autocommit=True)
        c.execute(f"SET pg_trgm.similarity_threshold = {self.limits.trgm_threshold}")
        return c

    @contextmanager
    def connection(self):
        """Borrow a pooled connection."""
        with self._pool_lock:
            if self._pool.empty() and self._created < self.pool_size:
                self._created += 1
                self._pool.put(self._new_conn())
        c = self._pool.get()
        try:
            if c.closed:
                c = self._new_conn()
            yield c
        finally:
            self._pool.put(c)

    @property
    def conn(self) -> psycopg.Connection:
        """A dedicated connection for ad-hoc single-threaded use (evaluation baselines, tests)."""
        if self._conn is None or self._conn.closed:
            self._conn = self._new_conn()
        return self._conn

    def close(self):
        self._executor.shutdown(wait=False)
        while not self._pool.empty():
            self._pool.get().close()
        if self._conn is not None:
            self._conn.close()

    def warmup(self) -> None:
        """Load espeak voices, PanPhon tables and the segmentation model once."""
        self.search("WARMUP SUNFLOWERSEEDS 4U & Co", top=1)

    def _run_channel(self, ch: Channel) -> tuple[Channel, list[int], float]:
        tc = time.perf_counter()
        with self.connection() as c:
            thr = ch.threshold if ch.threshold is not None else self.limits.trgm_threshold
            c.execute(f"SET pg_trgm.similarity_threshold = {thr:.2f}")
            ids = [r[0] for r in c.execute(ch.sql, ch.params).fetchall()]
        return ch, ids, 1000 * (time.perf_counter() - tc)

    # -- search ---------------------------------------------------------------------------
    def search(self, query: str, filters: Filters | None = None, top: int = 25,
               langs: list[str] | None = None, group: bool = True,
               describe: str | None = None, goods_chars: int = 2000) -> SearchResult:
        """``langs`` restricts which language pronunciations are used (default: all).
        ``group=True``: one hit per distinct mark text, with its applications attached;
        ``group=False``: one hit per application.
        Every hit carries ``goods`` ({class: wording}, limited to the searched classes and to
        ``goods_chars`` per class). With ``describe`` (the user's own products), each hit also
        gets ``goods_match``: its goods terms ranked by keyword overlap with that description."""
        f = filters or Filters()
        t0 = time.perf_counter()
        with self._prep_lock:
            q = prepare(query, langs)
        t1 = time.perf_counter()

        # 2. retrieval (concurrent channels)
        channels: dict[int, set[str]] = {}
        chan_ms: dict[str, float] = {}
        for ch, ids_, ms in self._executor.map(self._run_channel, build_channels(q, f, self.limits)):
            for tid in ids_:
                channels.setdefault(tid, set()).add(ch.name)
            chan_ms[ch.name] = chan_ms.get(ch.name, 0.0) + ms
        ids = list(channels)[: self.limits.rerank_pool]
        t2 = time.perf_counter()
        with self.connection() as c:
            rows = c.execute(DETAIL_SQL, [ids]).fetchall() if ids else []
            q_dm = c.execute("SELECT dmetaphone(%s), dmetaphone_alt(%s)",
                             [q.norm.compact, q.norm.compact]).fetchone() if q.norm.compact else (None, None)
        t3 = time.perf_counter()

        # 3. re-rank texts
        qrep = q.rep
        cands = []
        for tid, norm_text, compact, tokens, dm1, dm2, langs_, segs, keys in rows:
            seg_map, key_map = {}, {}
            for lg_str, sg, ky in zip(langs_, segs, keys):
                for lg in lg_str.split(","):
                    seg_map[lg] = tuple(sg.split())
                    key_map[lg] = ky
            cands.append(((tid, norm_text, compact, dm1, dm2),
                          Rep(compact=compact, tokens=list(tokens), segs=seg_map, keys=key_map)))
        # a cheap C-speed proxy (coarse-key + spelling Levenshtein) decides which candidates
        # get the full PanPhon DP; anything with an embedded-mark relation is always kept
        if len(cands) > self.limits.full_score:
            def proxy(rep: Rep) -> float:
                ph = max((Levenshtein.normalized_similarity(qk, rep.keys.get(lg, ""))
                          for lg, qk in qrep.keys.items()), default=0.0)
                return 0.7 * ph + 0.3 * Levenshtein.normalized_similarity(qrep.compact, rep.compact)
            ranked = sorted(cands, key=lambda c: -proxy(c[1]))
            cands = ranked[: self.limits.full_score] + \
                [c for c in ranked[self.limits.full_score:] if embedded(qrep, c[1])[0]]
        scored = []
        for (tid, norm_text, compact, dm1, dm2), rep in cands:
            d = score(qrep, rep).as_dict()
            d.update(text_id=tid, normalized=norm_text, group_key=compact,
                     metaphone_match=bool(q_dm[0]) and bool({dm1, dm2} & {q_dm[0], q_dm[1]}),
                     channels=sorted(channels.get(tid, ())))
            scored.append(d)
        scored.sort(key=lambda h: (-h["score"], -h["phonetic"], -h["spelling"], h["normalized"]))
        t4 = time.perf_counter()

        # 4. expand to applications with the exact filters
        hits = self._expand(scored, f, top, group)
        self._attach_goods(hits, f, describe, goods_chars)
        t5 = time.perf_counter()

        ch_count: dict[str, int] = {}
        for s in channels.values():
            for c in s:
                ch_count[c] = ch_count.get(c, 0) + 1
        return SearchResult(
            query=query,
            normalized=q.norm.text,
            query_phonetics={lg: {"ipa": fm.ipa, "key": fm.key, "skeleton": fm.skel} for lg, fm in q.forms.items()},
            hits=hits,
            n_candidates=len(ids),
            timings_ms={"prepare": round(1000 * (t1 - t0), 1), "retrieve": round(1000 * (t2 - t1), 1),
                        "fetch": round(1000 * (t3 - t2), 1), "rerank": round(1000 * (t4 - t3), 1),
                        "expand": round(1000 * (t5 - t4), 1), "total": round(1000 * (t5 - t0), 1)},
            channels=ch_count,
            channel_ms={k: round(v, 1) for k, v in chan_ms.items()},
        )

    def _attach_goods(self, hits: list[dict], f: Filters, describe: str | None, goods_chars: int) -> None:
        """Attach goods/services wording to each hit.

        Without ``describe``: the goods of the hit's representative application.
        With ``describe``: every listed application of the hit (a grouped mark can have dozens,
        each with its own goods) is scored, and the hit carries the goods of the
        best-matching one. ``goods_source_id`` says which; ``goods_match.applications`` lists
        each application's best score. The representative application (live first, then
        earliest filed) is often not the one whose goods conflict."""
        if not hits:
            return
        app_ids = {a["mark_id"] for h in hits for a in h.get("applications", [h])} if describe \
            else {h["mark_id"] for h in hits}
        sql = "SELECT mark_id, nice_class, terms FROM goods WHERE mark_id = ANY(%s)"
        params: list = [list(app_ids)]
        if f.classes:
            sql += " AND nice_class = ANY(%s)"
            params.append(list(f.classes))
        by_mark: dict[int, dict[int, str]] = {}
        with self.connection() as c:
            for mid, cl, terms in c.execute(sql + " ORDER BY nice_class", params).fetchall():
                by_mark.setdefault(mid, {})[cl] = terms

        def clip(full: dict[int, str]) -> dict[int, str]:
            return {cl: (t if len(t) <= goods_chars else t[:goods_chars] + " …") for cl, t in full.items()}

        for h in hits:
            chosen = h["mark_id"]
            if describe:
                per_app = []
                best = None
                for a in h.get("applications", [h]):
                    m = goods_match(describe, by_mark.get(a["mark_id"], {}))
                    per_app.append({"source_id": a["source_id"], "status": a["status"], "score": m["score"]})
                    if best is None or m["score"] > best[1]["score"]:   # ties keep the representative
                        best = (a, m)
                chosen = best[0]["mark_id"]
                per_app.sort(key=lambda x: -x["score"])
                h["goods_match"] = {**best[1], "source_id": best[0]["source_id"],
                                    "applications_scored": len(per_app),
                                    "applications": [x for x in per_app if x["score"] > 0][:10]}
            full = by_mark.get(chosen, {})
            h["goods"] = clip(full)
            h["goods_truncated"] = any(len(t) > goods_chars for t in full.values())
            h["goods_source_id"] = next((a["source_id"] for a in h.get("applications", [h])
                                         if a["mark_id"] == chosen), h["source_id"])

    def _expand(self, scored: list[dict], f: Filters, top: int, group: bool) -> list[dict]:
        hits: list[dict] = []
        batch = max(2 * top, 50)
        params: list = []
        where = mark_filter_sql(f, params)
        sql = (f"SELECT {', '.join('m.' + c for c in APP_COLS)} FROM marks m "
               f"WHERE m.text_id = ANY(%s) AND {where} "
               f"ORDER BY m.is_live DESC, m.filing_date NULLS LAST, m.source_id")
        with self.connection() as c:
            for i in range(0, len(scored), batch):
                chunk = scored[i:i + batch]
                apps: dict[int, list[dict]] = {}
                for row in c.execute(sql, [[h["text_id"] for h in chunk]] + params).fetchall():
                    a = dict(zip(APP_COLS, row))
                    a["mark_id"] = a.pop("id")
                    a["nice_classes"] = list(a["nice_classes"])
                    for k in ("filing_date", "registration_date", "expiry_date"):
                        a[k] = _iso(a[k])
                    apps.setdefault(a.pop("text_id"), []).append(a)
                for h in chunk:
                    lst = apps.get(h["text_id"])
                    if not lst:            # the text matched the superset filter only
                        continue
                    if group:
                        rep = lst[0]       # live first, then earliest filing
                        hits.append({**h, **rep,
                                     "n_applications": len(lst),
                                     "applications": lst[:MAX_APPS_PER_HIT],
                                     "any_live": any(a["is_live"] for a in lst),
                                     "all_classes": sorted({cl for a in lst for cl in a["nice_classes"]})})
                    else:
                        hits.extend({**h, **a, "n_applications": 1} for a in lst)
                    if len(hits) >= top:
                        return hits[:top]
        return hits[:top]
