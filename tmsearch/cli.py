"""Command line interface.

  tmsearch download euipo
  tmsearch load euipo [--sample 100000]
  tmsearch search "KLEENEX" --classes 3,16 --top 25 [--status live] [--json]
  tmsearch eval [--pairs eval/pairs.csv]
  tmsearch serve [--port 8000]
"""
from __future__ import annotations

import argparse
import json
import sys


def _classes(s: str | None) -> list[int] | None:
    if not s:
        return None
    out = []
    for part in s.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    bad = [c for c in out if not 1 <= c <= 45]
    if bad:
        raise argparse.ArgumentTypeError(f"Nice classes must be 1-45: {bad}")
    return out


def cmd_download(a):
    from .sources import get_source

    get_source(a.source).download()


def cmd_load(a):
    from .load import load_records
    from .sources import get_source

    src = get_source(a.source)
    load_records(src.iter_records(limit=a.sample), src.name, workers=a.workers,
                 params={"sample": a.sample, **src.describe()})


def _fmt_classes(cs, width=14):
    s = ",".join(map(str, cs))
    return s if len(s) <= width else s[: width - 1] + "…"


def cmd_search(a):
    from .search import Filters, Searcher

    s = Searcher()
    r = s.search(a.query, Filters(classes=_classes(a.classes), status=a.status,
                                  sources=[x.upper() for x in a.source] if a.source else None), top=a.top,
                 group=not a.no_group, describe=a.describe)
    if a.json:
        print(json.dumps(r.__dict__, ensure_ascii=False, indent=2, default=str))
        return
    print(f'query: "{r.query}"  normalised: "{r.normalized}"')
    for lg, ph in r.query_phonetics.items():
        print(f"  [{lg}] /{ph['ipa']}/  key={ph['key']}  skeleton={ph['skeleton']}")
    print(f"{r.n_candidates} candidates, {r.timings_ms['total']:.0f} ms "
          f"(retrieve {r.timings_ms['retrieve']:.0f}, rerank {r.timings_ms['rerank']:.0f})\n")
    hdr = (f"{'#':>3} {'score':>5}  {'phon':>5} {'lang':4} {'onset':>5} {'spell':>5} {'embed':>5}  "
           f"{'mark':30} {'apps':>4} {'first app':10} {'status':10} {'classes':14} why")
    print(hdr)
    print("-" * len(hdr))
    for i, h in enumerate(r.hits, 1):
        why = []
        if h["embed_kind"]:
            why.append(h["embed_kind"])
        if h["metaphone_match"]:
            why.append("dmetaphone")
        gm = h.get("goods_match")
        if gm is not None:
            n_apps = gm.get("applications_scored", 1)
            where = f" in {gm['source_id']}" if n_apps > 1 and gm.get("source_id") != h["source_id"] else ""
            why.insert(0, f"goods {gm['score']:.0f}{where}" + (f" (best of {n_apps} apps)" if n_apps > 1 else ""))
        print(f"{i:>3} {h['score']:5.1f}  {h['phonetic']:5.1f} {h['phon_lang']:4} {h['onset']:5.1f} {h['spelling']:5.1f} "
              f"{h['embedded']:5.1f}  {h['mark_text'][:30]:30} {h['n_applications']:>4} {h['source_id']:10} "
              f"{h['status']:10} {_fmt_classes(h.get('all_classes', h['nice_classes'])):14} {', '.join(why)}")
        if a.goods:
            if gm and gm["terms"]:
                for t in gm["terms"][:3]:
                    print(f"{'':12}~ [{t['class']}] {t['term'][:90]}  ({t['score']:.0f}, vs '{t['user_term']}')")
            else:
                for cl, txt in h.get("goods", {}).items():
                    print(f"{'':12}[{cl}] {txt[:110]}{'…' if len(txt) > 110 else ''}")


def cmd_eval(a):
    from .evaluate import main as eval_main

    eval_main(a)


def cmd_serve(a):
    import uvicorn

    uvicorn.run("tmsearch.api:app", host=a.host, port=a.port, log_level="info")


def main(argv=None):
    p = argparse.ArgumentParser(prog="tmsearch", description="Phonetic trade mark similarity search")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("download", help="download / refresh a source's raw files")
    d.add_argument("source", choices=["euipo"])
    d.set_defaults(fn=cmd_download)

    l = sub.add_parser("load", help="(re)load a source into Postgres (replaces that source's rows)")
    l.add_argument("source", choices=["euipo"])
    l.add_argument("--sample", type=int, default=None, help="load a deterministic sample of N marks")
    l.add_argument("--workers", type=int, default=None)
    l.set_defaults(fn=cmd_load)

    s = sub.add_parser("search", help="search for marks that sound/look like QUERY")
    s.add_argument("query")
    s.add_argument("--classes", help="Nice classes, e.g. 3,16 or 9-11 (any overlap)")
    s.add_argument("--status", default="all", choices=["all", "live", "dead", "registered", "pending", "expired", "ended"])
    s.add_argument("--source", action="append", help="restrict to a source (repeatable), e.g. EUIPO")
    s.add_argument("--top", type=int, default=25)
    s.add_argument("--json", action="store_true")
    s.add_argument("--no-group", action="store_true", help="one row per application instead of per mark text")
    s.add_argument("--describe", help="your own goods, e.g. 'wireless headphones; audio amplifiers': "
                                      "ranks each hit's goods terms by overlap")
    s.add_argument("--goods", action="store_true", help="print goods wording / best-matching goods terms under each hit")
    s.set_defaults(fn=cmd_search)

    e = sub.add_parser("eval", help="recall@k and latency on the sound-alike test set")
    e.add_argument("--pairs", default=None)
    e.add_argument("--k", type=int, default=25)
    e.add_argument("--out", default=None, help="write a markdown report here")
    e.add_argument("--no-plant", action="store_true", help="do not (re)insert planted EVAL marks")
    e.set_defaults(fn=cmd_eval)

    v = sub.add_parser("serve", help="run the HTTP API + HTML page")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8000)
    v.set_defaults(fn=cmd_serve)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
