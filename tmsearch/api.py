"""HTTP API.  GET /search?q=KLEENEX&classes=3,16&status=live&top=25   and   GET / (HTML)."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from .search import Filters, Searcher

STATIC = Path(__file__).parent / "static"
_SEARCHER: Searcher | None = None


def _searcher() -> Searcher:
    # one shared, thread-safe Searcher (pooled DB connections) for all request threads
    global _SEARCHER
    if _SEARCHER is None:
        _SEARCHER = Searcher()
    return _SEARCHER


@asynccontextmanager
async def lifespan(app: FastAPI):
    _searcher().warmup()   # load espeak voices / PanPhon before the first request
    yield


app = FastAPI(title="tmsearch", version="0.1.0", lifespan=lifespan,
              description="Phonetic trade mark similarity search over EUIPO open data (PoC)")


def _parse_classes(s: str | None) -> list[int] | None:
    if not s:
        return None
    try:
        out = []
        for part in s.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-")
                out.extend(range(int(a), int(b) + 1))
            elif part:
                out.append(int(part))
    except ValueError:
        raise HTTPException(422, "classes must look like 3,16 or 9-11")
    if any(not 1 <= c <= 45 for c in out):
        raise HTTPException(422, "Nice classes are 1-45")
    return out


@app.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200, description="mark to search for"),
           classes: str | None = Query(None, description="Nice classes, e.g. 3,16 (any overlap)"),
           status: str = Query("all", pattern="^(all|live|dead|registered|pending|expired|ended)$"),
           top: int = Query(25, ge=1, le=200),
           group: bool = Query(True, description="one hit per mark text (with its applications)"),
           describe: str | None = Query(None, max_length=2000,
                                        description="your own goods/services, ';'-separated: ranks each hit's goods terms")):
    r = _searcher().search(q, Filters(classes=_parse_classes(classes), status=status), top=top, group=group,
                           describe=describe)
    return r.__dict__


@app.get("/health")
def health():
    with _searcher().connection() as c:
        n = c.execute("SELECT source, count(*) FROM marks GROUP BY source").fetchall()
    return {"ok": True, "marks": dict(n)}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
