# Adding USPTO (stretch goal)

The pipeline is already source-agnostic. Everything after `MarkRecord` (normalisation,
phonetics, Postgres schema, retrieval, scoring, API) ignores which office a mark came from.
`marks` (applications) is keyed on `(source, source_id)` and points at a shared `texts` row,, and every search can be filtered by source.
Adding the USPTO is mostly one new adapter plus incremental loading.

## 1. New adapter: `tmsearch/sources/uspto.py`

Implement `Source` (`download`, `iter_records`) and register it in `tmsearch/sources/__init__.py`.

**Input.** Use the Trademark Full Text XML (no images) products on data.uspto.gov: the
annual backfile for the initial load, and the daily application files for refreshes. Both
are zipped XML containing `<case-file>` elements. The Open Data Portal may require an API key
for bulk downloads. Pass it in an environment variable and never commit it.

**Parsing.** Stream with `xml.etree.ElementTree.iterparse` (or lxml), calling `elem.clear()`
after each `<case-file>`. The backfile is far too large for a DOM. Before writing the mapping,
check element names against the DTD shipped with the files. Expected mapping:

| `MarkRecord` field | USPTO XML (inside `<case-file>`) | Notes |
|---|---|---|
| `source_id` | `serial-number` | 8 digits |
| `mark_text` | `case-file-header/mark-identification` | skip if empty (design-only marks) |
| `mark_type` | `case-file-header/mark-drawing-code` | first digit: 1/4 → `word` (standard characters), 3 → `figurative+words`, 5 → `stylized`, 2 → design only (skip) |
| `filing_date` | `case-file-header/filing-date` | `YYYYMMDD`, never estimated |
| `registration_date` | `case-file-header/registration-date` | |
| `expiry_date` | derived from registration date and renewals | or leave NULL |
| `status`, `is_live` | `case-file-header/status-code` | map the 3-digit status codes with a lookup table built from the USPTO status-code list: registered / pending / ended (abandoned) / expired (cancelled or expired). This is **better** than EUIPO, where status had to be inferred. |
| `nice_classes` | `classifications/classification/international-code` | drop US-only codes (A, B, 200) or map them to NULL |

## 2. Incremental loading (needed for daily files)

`load.load_records` already has an incremental path (`replace=False, rebuild_indexes=False`,
used to plant evaluation marks). It reuses existing `texts` rows, phonemises only new texts,
and maintains `phon_keys` / `skel_nbr` and text aggregates incrementally. For daily USPTO
deltas, the missing piece is updating existing applications:

* add `upsert=True`: delete the incoming `(source, source_id)` rows from `marks` first, then
  insert as now. `refresh_aggregates` already recomputes touched texts and drops orphans.
* record the last processed file in `load_runs.params` so `tmsearch refresh uspto` knows
  where to resume.

## 3. Languages per source

`config.LANGUAGES` is global today. US marks are mainly heard in English (and Spanish).
Make it per source, for example `SOURCE_LANGUAGES = {"EUIPO": [en, de, fr, nl, es, it], "USPTO": [en, es]}`,
used by `prepare_many` at load time. A US-only text then stores two pronunciation rows instead
of about six. Texts are shared across sources, so a text filed at both offices gets the
union of languages. Comparison already works across sources: scoring compares only languages that
both the query and the candidate have (`scoring.score` iterates over the query's languages
and skips any the candidate lacks).

## 4. Scale

The USPTO register has roughly 10M+ case files, which is about 6x EUIPO. With two languages
per text, `text_phon` grows by roughly 15–20M rows, and the `skel_nbr` neighbourhood table
(27M rows for EUIPO) grows with distinct skeletons.

* Partition `marks` by `source` (declarative LIST partitioning), so per-source reloads become
  `TRUNCATE` partition + COPY. `texts`/`text_phon` are shared and stay unpartitioned.
* Most US case files are dead. If searches default to `status=live`, the `texts.has_live`
  pre-filter already skips texts with no live application. A partial index can keep the
  hot set small if needed.
* Retrieval limits in `config.RetrievalLimits` are per channel, so latency stays flat in
  the number of sources. Watch the `phon` trigram channel for very short keys.

## 5. Small touches

* UI/CLI: there's already a `source` column and a `--source` filter. Add USPTO to the CLI
  `choices` lists.
* Eval: add US sound-alike pairs to `eval/pairs.csv` (for example from TTAB decisions) and
  run `tmsearch eval` with the USPTO source included.
* Tests: add `tests/test_uspto_source.py` with a small hand-written `<case-file>` XML fixture,
  mirroring `tests/test_euipo_source.py`.
