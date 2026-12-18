# tmsearch: phonetic trade mark similarity search (proof of concept)

Search EU trade marks by how they **sound**, not just how they are spelled. A query such
as `KLEENEX` finds `CLEANEX`, `clean x` and `KLEENEDGE`. Each hit comes with a 0–100 score
broken into its components, and the language in which the two marks sound most alike.

```
$ tmsearch search "KLEENEX" --classes 3,16 --top 25
query: "KLEENEX"  normalised: "kleenex"
  [en] /kliːnɛks/  key=klineks  skeleton=klnks
  [de] /kleːnɛks/  key=kleneks  skeleton=klnks
  ...
  # score   phon lang onset spell embed  mark              apps first app  status     classes        why
  1 100.0  100.0 en   100.0 100.0   0.0  KLEENEX              4 000202317  ended      3,16,21,25     dmetaphone
  2  89.3  100.0 en   100.0  57.1   0.0  clean x              1 000222471  registered 3              dmetaphone
  3  89.3   95.8 en   100.0  66.7   0.0  KLEENEDGE            1 010475671  ended      16,17
  4  88.8   91.7 de    98.1  75.0   0.0  KLEENEZE             2 000217455  registered 1,3,5,16,21,35
  5  88.5   99.0 en    98.8  57.1   0.0  CLEANIX              1 017986993  pending    3              dmetaphone
  6  87.2   65.9 es   100.0  53.8  87.2  KLEENEX BALSAM       1 015241144  ended      16             query-in-mark, dmetaphone
```

(KLEENEX itself shows as `ended`: its registration is missing from the open-data file. See
[Data caveats](#data-caveats).) Each `tmsearch search` call is a fresh process and pays a
~1.3 s start-up (espeak voices, PanPhon). `tmsearch serve` loads them once, after which
searches take 90–450 ms.

Data: **EUIPO open data**, a register snapshot up to **2020-01-21**: 1,549,584 applications
with a verbal element, 1,212,032 distinct mark texts. Read [Data caveats](#data-caveats)
before trusting any status.

---

## Setup

Requirements: Python ≥ 3.11, PostgreSQL ≥ 14 with `postgresql-contrib` (for `pg_trgm` and
`fuzzystrmatch`), and `espeak-ng`.

```bash
sudo apt-get install -y espeak-ng postgresql postgresql-contrib
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
scripts/setup_db.sh          # creates role/db tmsearch and prints the DSN
export TMSEARCH_DSN=postgresql://tmsearch:tmsearch@localhost:5432/tmsearch   # the default
```

Postgres settings used for the numbers below (4 cores, 15 GB RAM): `shared_buffers=3GB`,
`work_mem=64MB`, `maintenance_work_mem=2GB`, `effective_cache_size=10GB`.

### Claude cloud environment

`scripts/cloud_setup.sh` is the environment setup script. Sessions don't need GitHub access:
if the repo isn't checked out, the script clones this public repo to `/opt/mark_search`. It then
installs espeak-ng and Postgres, builds `.venv`, downloads the data and runs the full load
(~10 min). Finally it writes a pointer into `~/.claude/CLAUDE.md` (and the session's start
folder), so Claude reads this repo's `CLAUDE.md` wherever the session starts. The environment
needs network access to `github.com`, `data.europa.eu` and the package registries. Sessions
then run `bash scripts/start_db.sh` first (see `CLAUDE.md`). Company-specific defaults
(`COMPANY_MARK`, `COMPANY_CLASSES`, `COMPANY_GOODS`) go in the environment's variables, never
in this public repo.

## Load the data

```bash
tmsearch download euipo                 # ~600 MB from data.europa.eu into data/raw/euipo/
tmsearch load euipo --sample 100000     # prove the pipeline: ~1 min
tmsearch load euipo                     # full load: ~8 min (4 cores), ~8.7 GB in Postgres (1.8 GB of it goods text)
```

A load replaces that source's rows: it drops the secondary indexes, streams COPYs, then
rebuilds them. `scripts/refresh_euipo.sh` runs download → load → eval in one go.

## Search

```bash
tmsearch search "ZARA" --classes 25 --status live --top 25
tmsearch search "MEYER" --no-group      # one row per application instead of per mark text
tmsearch search "PHOENIX" --json        # every component, IPA, channel and timing
tmsearch serve --port 8000              # http://localhost:8000/  (HTML page)
curl 'localhost:8000/search?q=KLEENEX&classes=3,16&status=live&top=25'
```

**Goods and services.** Every hit carries its goods/services wording for the searched classes
(`goods`). Add your own products to see which of a hit's terms overlap:

```
$ tmsearch search "OMBRIA" --classes 9 --top 6 --goods \
    --describe "wireless headphones; portable speakers; mobile app for audio control"
  1  88.9 ... UMBRiO   1 017485251  registered 9,35,41,42   goods 0, dmetaphone
            [9] Computer software; Platforms for computer software; Digital platforms; ...
  3  84.0 ... AMPRIO   1 016916471  registered 9,12,35,42   goods 47, dmetaphone
            ~ [9] Electric and electronic controllers for drives and gear shifts for land vehicles ...
```

The example shows both limits of keyword overlap. UMBRiO's "Computer software" is relevant
to a "mobile app" but shares no word with it (0). AMPRIO's vehicle gear-shift
controllers share "control" (47) but are dissimilar goods. That is why a reviewer reads the
goods text.

`goods_match` is keyword overlap (plural-insensitive, generic Nice filler such as "apparatus"
or "parts and fittings" ignored, compounds such as speaker/loudspeaker matched). It is a
pointer for a reviewer, not legal goods similarity: "t-shirts" vs "clothing" scores 0.
`CLAUDE.md` tells a Claude session how to grade goods identical / similar / dissimilar and
combine that with mark similarity. The API takes `describe=` too, and the HTML page has a
"Your products" field.

Filters: `classes` (any overlap, `3,16` or `9-11`); `status` = `all` (default) | `live` |
`dead` | `registered` | `pending` | `expired` | `ended`. By default, results are **grouped by
mark text**: identical marks (KLEENEX ×4, PHOENIX ×40) form one hit that lists its
applications, and the representative is the first live application, then the earliest filed.

## Evaluate and test

```bash
tmsearch eval --out eval/RESULTS.md     # recall@25 + latency, ~3 min
pytest                                   # 57 tests; DB tests skip if no data is loaded
```

---

## Results

79 known sound-alike pairs (`eval/pairs.csv`) cover English, German, French, Spanish,
Italian and Dutch spellings, numerals/symbols, legal suffixes, transliteration, compounds,
embedded marks, and six pairs from EU case law. Each **target is planted into the full index**
and must surface in the top 25 for its query, competing with all 1.2 M real texts, with no
class filter. Full per-pair table: [`eval/RESULTS.md`](eval/RESULTS.md).

| system | recall@25 | p50 ms | p95 ms |
|---|---|---|---|
| **this system** (6 languages, grouped) | **0.85** (67/79) | 245 | 460 |
| same, one hit per application | 0.77 | 235 | 455 |
| English pronunciations only | 0.66 | 104 | 272 |
| Double Metaphone (fuzzystrmatch) + trigram tie-break | 0.66 | 1 | 4 |
| pg_trgm spelling similarity | 0.44 | 8 | 26 |

| category | n | this system | English only | Double Metaphone |
|---|---|---|---|---|
| en | 15 | 0.93 | 0.87 | 0.73 |
| de | 15 | 0.87 | 0.47 | 0.73 |
| fr | 12 | 0.83 | 0.33 | 0.50 |
| es / it / nl | 12 | 0.83 | 0.58 | 0.50 |
| numeral, legal suffix, translit, compound | 15 | 1.00 | 1.00 | 1.00 |
| embedded | 4 | 0.50 | 0.75 | 0.50 |
| case law | 6 | 0.50 | 0.50 | 0.17 |

What this shows:

* **Multilingual pronunciation is the main win.** It adds +19 points over English-only, and
  nearly all of it comes from de/fr/es/it pairs (MEYER/MAIER, CHANEL/SHANEL, CERVEZA/SERVESA).
* **Grouping identical marks matters on a real register.** Without it, 40 identical PHOENIX
  applications push FÖNIX off the page.
* Baselines are built from the same data and are also grouped, so the comparison is fair.

**Honest caveats on these numbers.**
* 79 pairs is small: one pair is 1.3 points.
* The pairs were written by me, not sampled from opposition decisions.
* Weights were adjusted once after a first evaluation run, which exposed the crowding
  problem. Expect real-world recall to be lower.
* Latency is warm-cache, single user, 4 cores. The first query after start-up takes about
  1.3 s while espeak voices load; `serve` warms up at start.

Known misses (12):
* **Ranked 26–46, just off the page:** FUCHS/FUX, PHOENIX/FÖNIX, PEUGEOT/PEJO, GOOGLE/GUGEL.
  Spelling weight still pulls exact sound-alikes down, and PanPhon treats vowel changes
  (u→a) as cheap, so WACHS outranks FUX.
* **Never retrieved:** MYSTERY/MIXERY and LLOYD/LOINTS. Over 200 closer skeleton neighbours
  fill the channel first.
* **Lost among many equally embedded marks:** ZARA/ZARA HOME. Hundreds of "ZARA …" texts
  tie with it.
* **Language rules espeak doesn't apply to these spellings:** LLAMA/YAMA, GNOCCHI/NIOKKI.

## Design

```
Source adapter (EUIPO)  →  MarkRecord (source-agnostic)
   →  prepare.py: normalise → espeak-ng ×6 languages → PanPhon segments → coarse key + skeleton
   →  load.py:    phonemise each distinct text once (multiprocess) → 3 parallel COPY streams
   →  Postgres:   texts ─< text_phon     marks (applications) → texts
                  phon_keys (trigram GIN)   skel_nbr (skeleton deletion neighbourhood)
   →  search.py:  8 retrieval channels concurrently (4-connection pool)
                  → cheap proxy → full PanPhon re-rank of top 300 → expand to applications
```

**The index is over distinct mark texts, not applications.** Applications point to a shared
`texts` row, which holds the phonetics and filter aggregates (union of classes, has a
live/dead application, sources). Retrieval uses the aggregates as a *superset* pre-filter;
the exact class and status filters are applied when the best texts are expanded into their
applications. This stops dozens of identical applications from using up the retrieval and
display quotas, and phonemisation runs once per text, not once per application.

### 1. Normalisation (`normalize.py`)

1. NFKC; non-Latin scripts transliterated (Москва → moskva, ΑΘΗΝΑ → athena). Latin
   diacritics are *kept* for pronunciation (German ö matters) and folded only in the ASCII
   spelling key.
2. camelCase split (WeMakeVR → we make vr; `GmbH` is left alone).
3. Textisms: 4U → for you, B4 → before, 2GO → to go, standalone R → are, N → and.
4. Symbols and numbers stay as typed tokens and are **rendered per language**: `4 & 20` is
   "four and twenty" in English and "vier und zwanzig" in German.
5. Trailing legal forms removed (GmbH, Ltd, S.A., B.V., & Co, sp. z o.o., …).
6. Glued English compounds are split with a unigram model (CLICKRIDERS → click + riders).
   The pieces become extra **tokens** for token/embedded matching, but pronunciation keeps
   the coined whole. Coined words are not split (KLEENEX stays one word).

### 2. Phonetics (`phonetics.py`)

* **espeak-ng** (via `phonemizer`) produces phones for en-us, de, fr, nl, es and it. A few
  espeak symbols are mapped to PanPhon IPA (ɚ → əɹ, ᵻ → ɨ).
* **Coarse key**: one ASCII letter per segment class. It merges cross-language allophones
  (r/ɾ/ɹ/ʁ, s/z/θ/ts, long/short vowels), collapses repeats, and is indexed with pg_trgm.
* **Consonant skeleton**: the key without vowels (kleenex → `klnks`), indexed for exact
  lookup and for a one-deletion neighbourhood (`skel_nbr`), so skeletons about one
  consonant apart meet.
* **Double Metaphone** codes come from Postgres `fuzzystrmatch` (generated columns), so the
  index and the query side always use the same implementation.

### 3. Retrieval (`search.build_channels`)

Each channel is cheap, high-recall and capped. They run concurrently, and each sets its own
trigram threshold:

| channel | index | cap |
|---|---|---|
| `phon`: trigram on coarse key, per distinct query key | GIN on `phon_keys` (4.9 M distinct keys), then join by equality | 400 |
| `skeleton`: exact consonant skeleton | btree | 200 |
| `skeleton~1`: skeleton one consonant away | btree on `skel_nbr` | 200 |
| `metaphone`: dmetaphone primary/alt equality | btree | 200 |
| `spelling`: trigram on ASCII spelling | GIN | 300 |
| `embedded`: query inside a mark (`LIKE`), and a mark inside the query | GIN / btree | 200 + 200 |
| `token`: shared tokens incl. compound pieces | GIN | 200 |

Short keys share their few, very common trigrams with huge numbers of keys. Thresholds
therefore rise for short strings (0.5 for ≤4 characters, 0.45 for ≤6, otherwise 0.35),
which took the `phon` channel from about 700 ms to about 30–150 ms.

### 4. Scoring (`distance.py`, `scoring.py`)

All components are in [0, 1] and shown ×100:

* **phonetic**: weighted phoneme edit distance. Substitution cost is the PanPhon weighted
  articulatory-feature distance (s/z ≈ 0.03, k/t ≈ 0.27, consonant/vowel = 1);
  insert/delete costs 1, or 0.5 for schwa. Every edit inside the **opening syllables**
  (through the second vowel nucleus) costs **1.6×**, reflecting the EU case-law principle
  that consumers pay most attention to the beginning of a mark. The pair is compared in each
  of the six languages, and the best language is reported (`phon_lang`).
* **onset**: the same distance on the opening syllables alone, in the same language.
* **spelling**: normalised Levenshtein on the ASCII spelling key.
* **embedded**: a containment check in both directions, at the text, token and phonetic
  level, with minimum lengths and coverage (so LOVE does not count as inside LÖWENBRÄU).

```
score = max( 0.55·phonetic + 0.20·onset + 0.25·spelling ,
             strength · (0.78 + 0.17·coverage) )     # embedded-mark floor
strength: whole-token 1.0, substring 0.85, phonetic 0.8
```

Weights live in `config.Weights`. Before full scoring, a C-speed proxy (Levenshtein on
coarse keys plus spelling) picks the 300 best candidates; marks with an embedded relation
always get full scoring.

## Data caveats

The EUIPO open dataset is **not a complete register**, so treat results as a demo.

* **Frozen at 2020-01-21** (`tm.csv.gz` + `TM_GANDS.zip.gz` on data.europa.eu; the link
  advertised in the dataset metadata is dead, so the loader uses the working
  `/euodp/data/storage/f/` path).
* **No mark type, and no status field.** `mark_type` is NULL. Status is *derived*:
  * an application in `tm.csv` (the registered-marks file) that hasn't expired by the
    snapshot date is `registered` (live);
  * one with an expiry date before the snapshot is `expired` (dead);
  * an application not in `tm.csv` is `pending` (live) if its estimated filing date is
    within 18 months of the snapshot, otherwise `ended` (dead).
* **`tm.csv` is incomplete.** It lists only 57–74% of applications per number range.
  Well-known registered marks are missing from it (KLEENEX 000202317), so they show as
  `ended`. **The live/dead filter is unreliable**, especially for older marks; the default
  is `status=all`.
* **Filing dates of unregistered applications are estimated** by interpolating application
  numbers against the filing dates of registered marks (`filing_date_estimated`, shown as
  "(est.)" in the UI).
* **Some famous marks are missing from the source entirely.** There is no plain CHANEL word
  mark in `TM_GANDS`, while NIKE, ZARA and KLEENEX are present.
* **Missing verbal elements are exported as the string "NA"** (67,750 rows, probably
  figurative-only marks). They are skipped, along with the few genuine "NA" marks. 62 marks
  made only of symbols are skipped too.

For current, complete data: the EUIPO API portal (`dev.euipo.europa.eu`, Trademark Search
API) or an EUIPO bulk re-use feed. Both need registration and approval. Only
`tmsearch/sources/euipo.py` would change; the API also provides real status and mark type.

## Known limitations and next steps

1. **`skel_nbr` is 3.7 GB of the 8.7 GB database** (27 M rows) for one channel. Restrict it to
   live texts, or keep only variants of length ≥ 4, or replace it with a trigram index on
   skeletons.
2. **Taking the best of six languages inflates scores.** Every candidate gets six chances.
   Weight languages by the designated territory, or blend the best score with the average.
3. **Weights are hand-set on a small test set.** Learn them from a few hundred labelled
   pairs, for example from EUIPO opposition decisions.
4. **Reloads are all-or-nothing.** Searches see a partial index for about 7 minutes during a
   reload. Load into shadow tables and swap them in.
5. **Compound splitting is English-only**, so German compounds are not split.
6. **Single-process espeak lock.** Query preparation (about 1 ms) is serialised. Fine at
   this scale; use several worker processes for throughput.

## Adding USPTO

See [`docs/USPTO.md`](docs/USPTO.md). In short: write a `sources/uspto.py` adapter (stream
`<case-file>` XML; mark-drawing-code gives the mark type; status codes give real status),
add upserts for daily files, set languages per source (en + es), and partition `marks` by
source.

## Layout

```
tmsearch/
  config.py        languages, weights, retrieval limits
  model.py         MarkRecord (source-agnostic)
  normalize.py     text normalisation
  phonetics.py     espeak → PanPhon segments, coarse key, skeleton
  distance.py      feature-weighted, onset-weighted phoneme edit distance
  scoring.py       components + combined score
  goods.py         goods/services term splitting + keyword-overlap matcher
  prepare.py       shared load/query preparation
  db.py            schema, indexes, aggregates
  load.py          bulk loader
  search.py        retrieval channels, re-rank, expansion
  evaluate.py      recall@k + latency vs baselines
  cli.py, api.py, static/index.html
  sources/base.py, sources/euipo.py
scripts/  setup_db.sh, refresh_euipo.sh
eval/     pairs.csv, RESULTS.md
tests/    unit tests + DB integration tests
docs/     USPTO.md
```
