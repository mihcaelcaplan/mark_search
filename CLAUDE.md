# mark_search: phonetic trade mark search (EUIPO open data)

Colleagues use this repo in Claude cloud sessions to check whether candidate brand names
sound or look like existing EU trade marks. The environment's setup script has already
installed everything and loaded the data. See README.md for the design.

## Company profile (the default for every check)

The shared cloud environment may define our company's own mark as environment variables
(set in the environment's settings, not in this public repo):

* `COMPANY_MARK`: our word mark;
* `COMPANY_CLASSES`: our Nice classes, comma-separated, e.g. `9,35,42`;
* `COMPANY_GOODS`: our goods and services, `;`-separated.

Check with `echo "$COMPANY_MARK | $COMPANY_CLASSES"` at session start.

* **If they are set:** unless the user says otherwise, check every candidate name against
  that scope:
  ```bash
  .venv/bin/tmsearch search "NAME" --classes "$COMPANY_CLASSES" --top 20 --goods \
    --describe "$COMPANY_GOODS"
  ```
  Then follow "Comparing goods and services" below, grading each close hit against *these*
  goods. Hits covering the same core goods as ours (the first terms of `COMPANY_GOODS`) are
  the most serious. When the user asks to check `$COMPANY_MARK` itself, that's a
  clearance check of our own mark: report earlier marks that could block its registration
  or use.
* **If they are not set:** ask the user for the classes and concrete products before judging
  goods similarity.
* If the user names other products or classes for a check, use theirs for that check.
* Don't write the profile into files in this repo. It is public.



Do this before the first search and keep the user informed. A colleague may not know there
is a database behind this.

1. Tell the user in one line: "Starting the trade mark database (a few seconds)…". Then run:
   ```bash
   bash scripts/start_db.sh
   PGPASSWORD=tmsearch psql -h localhost -U tmsearch tmsearch -tAc \
     "SELECT count(*) FROM marks WHERE source = 'EUIPO'" 2>/dev/null || echo 0
   ```
2. **Count around 1.55 million:** tell the user it's ready, e.g. "Ready: 1.55 M EU trade
   marks (EUIPO snapshot, January 2020)". If `COMPANY_MARK` is set, add "Checks default to
   <COMPANY_MARK>'s scope: classes <COMPANY_CLASSES> and its goods list". Then go on with
   their request.
3. **Count 0, or the query errors** (setup was skipped or failed): tell the user *before*
   starting that first-time setup takes **about 10 minutes** (download ~1 min, load ~7 min,
   indexes ~2 min), and that you'll tell them when it's done. Run
   ```bash
   .venv/bin/tmsearch download euipo && .venv/bin/tmsearch load euipo
   ```
   in the background, so the user can keep talking to you. When it finishes, notify them
   with the new count, or with the error if it failed. If `.venv` is missing too, run
   `bash scripts/cloud_setup.sh` from the parent folder instead (same ~10 minutes).

Normally the environment's setup script has already done all this before the session
opened. A brand-new environment shows "setting up" for about 9-10 minutes the first time;
Claude isn't running yet during that step, so it can't send messages. The setup log
prints the stages with timestamps.

## Running searches

```bash
.venv/bin/tmsearch search "NAME" --classes 9 --top 15           # one name
.venv/bin/tmsearch search "NAME" --classes 9,42 --json          # all score components
```

* Several names: write a short Python script that creates one `tmsearch.search.Searcher`,
  calls `.warmup()`, then `.search(...)` for each name. Each CLI call pays about 1.3 s to start up.
* Nice classes: ask the user which goods and services they mean. Electronics hardware and
  software is class 9; design and engineering services and SaaS is class 42; retail and
  advertising is class 35.
* Keep `--status all` (the default). Live/dead status in this data is unreliable.

## Comparing goods and services

A conflict needs **similar marks and similar goods**. Mark similarity alone says little.
Every hit carries its goods/services wording (`goods`: {class: text}, limited to the searched
classes).

1. **Ask the user what they will sell** before judging risk, if they haven't said: concrete
   products and services, not just a class. For example: "wireless headphones; portable
   speakers; companion app for controlling them".
2. **Search with `--describe`:**
   ```bash
   .venv/bin/tmsearch search "NAME" --classes 9 --top 15 --goods \
       --describe "wireless headphones; portable speakers; mobile app for audio control"
   ```
   Each hit gets `goods_match`: its goods terms ranked by keyword overlap with the
   description (0-100, with the term and which of the user's items it matched). Terms
   whose main product word differs and share only a modifier are capped at 50 ("wireless
   services" vs "wireless loudspeakers"). A broad term with the same product word scores at
   least 85 ("computer software" covers "downloadable software for ...").
3. **Treat `goods_match` as a pointer, not a verdict.** It only sees shared words: "t-shirts" vs
   "clothing" scores 0, and "software" can match unrelated software. For every hit with a mark
   score of about 80 or more, read its `goods` text yourself (use `--json` for the full
   wording) and grade the goods against the user's products:
   * **identical**: the same goods, or one term covers the other ("audio equipment" covers
     "headphones");
   * **similar**: same nature or purpose, used together (complementary), in competition, or
     sold through the same channels to the same buyers (headphones vs loudspeakers; a device
     vs the app that controls it);
   * **dissimilar**: different purpose, users and channels (headphones vs scientific
     measuring instruments), even inside the same class.
   Quote the specific overlapping terms in your answer.
4. **Combine both similarities.** The more similar the goods, the less mark similarity a
   conflict needs, and vice versa. A near-identical sound with identical goods is high risk.
   The same sound with dissimilar goods is usually low risk, unless the earlier mark is famous
   (well-known brands are protected beyond their goods).
5. A mark text often has several applications (`n_applications`), each with its own goods.
   With `--describe`, *every* application is scored. The hit shows the goods of the
   best-matching one (`goods_source_id`; the CLI prints "goods 100 in 006468797 (best of 13
   apps)"), and `goods_match.applications` lists each application's score. Cite that
   application number in your answer, not the hit's first application. Without
   `--describe`, the goods shown are the first application's only.

## Reporting results to the user

* Give a per-name verdict (low / medium / high risk) and name the specific hits behind it:
  mark text, application number, classes, status, the score components (phonetic score
  and language, spelling, embedded), and the goods similarity grade with the overlapping
  terms.
* Discount hits that only share a common word (BLUE, OPEN, THE …). Note when the name
  itself is descriptive or weak, because it will be hard to protect.
* Always state the limits: the data is a **January 2020 snapshot** (nothing filed later);
  status is derived and can be wrong (KLEENEX shows as "ended"); some marks are missing
  entirely (no plain CHANEL word mark). Tell the user to verify every flagged mark and the
  finalist names in **TMview** (tmdn.org/tmview), and to get an attorney clearance check
  before committing to a name. Never present a clean result as legal clearance.

## Development

* `pytest` runs 50 tests; the DB tests need loaded data.
* `tmsearch eval` measures recall@25 against baselines (~3 min) and plants EVAL rows,
  which are excluded from normal searches.
* Data layer: add a new office by writing a `tmsearch/sources/` adapter (see docs/USPTO.md).
