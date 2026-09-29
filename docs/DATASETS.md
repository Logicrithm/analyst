# Datasets

Everything here is fetched into `external/` (git-ignored) by
`python tools/fetch_benchmarks.py`. Nothing in `external/` is committed or
shared; licences are for local research use.

**Why outside data matters:** our own test cases in `testdata/` were written by
the same hands that write the code. These sources have answer keys written by
other people, so they are the honest tests.

**Rule for every benchmark:** split in half by file hash. The *build* half may
be inspected while developing; the *check* half is only ever scored, never
looked at (`tools/grade.py --suite <name>-check`).

| Source | What it is | Answer key | Licence | Used for |
|---|---|---|---|---|
| `pollock` | 2,290 CSVs made by damaging one real file | Loading parameters per file (delimiter, quote, preamble, header, footer) | MIT | Part 1 Step 2 |
| `wrangling` | Real CSVs from GitHub and UK government sites | Hand-labelled dialect (delimiter, quote, escape) | MIT | Step 2; real columns for Step 3 and cleaning |
| `strudel` | Real "verbose" CSVs from statistical reports (SAUS, CIUS, DeEx, Troy) | Every line labelled: metadata, header, group header, data, derived/total, notes | Apache-2.0 | Step 2: title, total and note rows |
| `deco` | 1,165 real Enron Excel files | Cells labelled Header / Data / Notes / Derived…, table outlines | research data | Step 2: Excel table regions |
| `sotab` | Web tables (products, events, businesses…) | Column meaning as schema.org types (telephone, price, date, …) | research data; must never be used as training data | Step 3 |
| `openml` | 72 classification (CC18) + 35 regression (CTR23) real datasets | Target column, numeric vs nominal per column, row-id columns | public | Steps 3–4; Part 5 modelling |
| `raha` | hospital, flights, beers, rayyan, tax, movies | Dirty file paired with its clean version | Apache-2.0 | Part 2 cleaning |
| `dabench` | 257 analysis questions on 52 CSVs | Closed-form answers | Apache-2.0 | Whole system (Parts 3–7) |
| `dabstep` | 450 hard multi-step questions over payments data | Answers for the 10 dev tasks only | CC-BY-4.0 | Whole system, hardest level |
| `datameet_elections` | Indian election results | None | open data (DataMeet) | Real Indian names, spellings and layouts |
| `reference/` (geonames) | 34,148 cities of 15,000+ people, country codes, states/provinces | Reference data, not a benchmark: Step 3b uses it to recognise place names | CC-BY 4.0 | Step 3b |
| `real` | Titanic and the 630,000-row irrigation file, copied from the owner's machine (not downloadable) | Hand-written keys in `testdata/expected_real/` | Kaggle competition data | Final exam for Part 1 |

## Known gaps

- **Real messy Excel from India.** RBI's Handbook tables are behind a bot check;
  download them in a browser into `external/manual/`. Answer keys for those
  will be written by hand and checked by a person who knows the data.
- **Our semantic labels (id, measure, count, ordinal…) have no public benchmark.**
  OpenML's numeric/nominal/row-id and SOTAB's schema.org types cover part of it;
  the rest needs a small hand-labelled set.
- **DABstep's answers are hidden** except for 10 tasks, so it measures progress
  only through its public leaderboard.
