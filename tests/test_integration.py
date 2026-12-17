"""End-to-end tests against the Postgres index. Skipped if the DB is unreachable or empty."""
import pytest

psycopg = pytest.importorskip("psycopg")

from tmsearch import db  # noqa: E402


def _has_data():
    try:
        with db.connect(connect_timeout=2) as c:
            return c.execute("SELECT count(*) FROM marks WHERE source = 'EUIPO'").fetchone()[0] > 0
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _has_data(), reason="no EUIPO data loaded")


@pytest.fixture(scope="module")
def searcher():
    from tmsearch.search import Searcher

    s = Searcher()
    s.warmup()
    yield s
    s.close()


def test_exact_mark_ranks_first(searcher):
    r = searcher.search("KLEENEX", top=10)
    assert r.hits and r.hits[0]["group_key"] == "kleenex"
    assert r.hits[0]["score"] == 100.0


def test_class_filter(searcher):
    from tmsearch.search import Filters

    r = searcher.search("ZARA", Filters(classes=[25]), top=20)
    assert r.hits and all(25 in h["nice_classes"] for h in r.hits)


def test_status_filter(searcher):
    from tmsearch.search import Filters

    live = searcher.search("ZARA", Filters(status="live"), top=20)
    dead = searcher.search("ZARA", Filters(status="dead"), top=20)
    assert all(h["is_live"] for h in live.hits)
    assert all(not h["is_live"] for h in dead.hits)


def test_components_present(searcher):
    h = searcher.search("CLEANEX", top=5).hits[0]
    for k in ("score", "phonetic", "phon_lang", "onset", "spelling", "embedded", "channels"):
        assert k in h


def test_api(searcher):
    from fastapi.testclient import TestClient

    from tmsearch.api import app

    with TestClient(app) as c:
        r = c.get("/search", params={"q": "KLEENEX", "classes": "3,16", "top": 5})
        assert r.status_code == 200
        body = r.json()
        assert len(body["hits"]) <= 5 and body["normalized"] == "kleenex"
        assert all(set(h["nice_classes"]) & {3, 16} for h in body["hits"])
        assert c.get("/search", params={"q": "x", "classes": "99"}).status_code == 422
        assert c.get("/").status_code == 200


def test_identical_marks_grouped(searcher):
    r = searcher.search("KLEENEX", top=25)
    kleenex = [h for h in r.hits if h["group_key"] == "kleenex"]
    assert len(kleenex) == 1                          # one hit per distinct text...
    assert kleenex[0]["n_applications"] >= 2          # ...carrying all its applications
    ungrouped = searcher.search("KLEENEX", top=25, group=False)
    assert sum(h["group_key"] == "kleenex" for h in ungrouped.hits) == kleenex[0]["n_applications"]


def test_filters_exact_on_every_listed_application(searcher):
    from tmsearch.search import Filters

    r = searcher.search("ZARA", Filters(classes=[25], status="live"), top=15)
    for h in r.hits:
        for a in h["applications"]:
            assert 25 in a["nice_classes"] and a["is_live"]


def test_goods_attached_and_matched(searcher):
    from tmsearch.search import Filters

    r = searcher.search("KLEENEX", Filters(classes=[3, 16]), top=5, describe="paper tissues; handkerchiefs")
    h = r.hits[0]
    assert h["goods"] and set(h["goods"]) <= {3, 16}          # only the searched classes
    assert h["goods_match"]["score"] > 0 and h["goods_match"]["terms"]
