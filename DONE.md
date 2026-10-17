# Part 1 (pre-analysis) — definition of done

Written before building. Each box is checked by a test or by something you can see.

## Step 1 — test files
- [x] 32 generated files covering CSV, TSV, pipe, gzip, Excel, JSON, JSONL and Parquet
- [x] Traps combined in one file, traps hidden after row 20,480, messy headers, and look-alikes that must NOT be flagged
- [x] 2 real datasets (Titanic; 630,000-row irrigation) with hand-written answer keys
- [x] Cases split into dev / holdout / real, so we can't just fit the cases we build against
- [x] The correct answer for every file is written down (`testdata/expected/`, `testdata/expected_real/`)
- [x] Tests prove each answer key is true of its file (`tests/test_cases.py`, 174 tests)
- [x] Deliberately wrong answer keys make the tests fail (6 of 6 caught)
- [x] The generator is deterministic: re-running gives identical files

## How we test (from Step 2 on)
- `tools/grade.py` runs Stage 0 on every case and compares each answer with the answer key, field by field
- It prints a scorecard and fails if any score drops below `results/baseline.json`
- Run it after every change. Dev scores guide the work; holdout and real run only at the end of Part 1
- Public benchmarks (`tools/fetch_benchmarks.py`) are split in half by file hash: the build half shows
  every miss; the `-check` half shows scores only, so we can't tune to it

## Step 2 — read any file
- [x] Every dev file loads with the right format, encoding, delimiter, decimal mark and header row (100%)
- [x] Nothing is guessed silently: every guess records its confidence, runner-up and evidence
- [x] Bad input (empty, binary garbage, unclosed quotes, broken zip) never crashes the reader
- [x] Pollock (researcher answer keys): 99.7-100% per field on the half never looked at
- [x] Real hand-labelled CSVs: 98.1% full dialect on the half never looked at (2,050 files; 99.3% on the first 283 overstated it)
- Top remaining miss: picking the space as the separator (most of the ~2% misses). Improve before Part 1 ends

## Step 2b — real spreadsheet layouts (found by the owner's RBI files)
- [x] Hidden sheets are ignored when choosing the data sheet; `read_file(path, sheet=...)` picks one explicitly
- [x] Headers spread over several rows become one name per column, e.g.
      "Infrastructure / Number - Outstanding (as on month end) / ATMs & CRMs / On-site"
      (merged cells spread; a heading carries right until the next one; a 1, 2, 3 column-number row is left out)
- [x] Section rows inside a table ("Public Sector Banks") are found, kept in the table and listed
- [x] Numbered notes, "Label: value" form fields, drawn lines (-----) and '# comments' are not headers or tables
- [x] A table split into groups by blank rows is read as one table (Excel: any blank row; CSV: truly
      empty lines only, because pandas reads ",,," as a row). This also fixed a 278,918-line CSV that
      had been silently cut to 18,221 rows since Step 2
- [x] Headers are never data: a row that holds values, repeats values found below it, or looks like
      the rows below it (codes like 'P2', '1560mil') is data. In CSV files a second header row must also
      put words over a number column, like '(%)' or 'Numeric' does: wrongly taking a data row as a header
      loses it silently, while a missed units row shows up in Step 3 as a stray text value
- [x] Wrong multi-row headers on real CSVs (build half, 1,899 files): 125 flagged before the guards,
      58 after (counted just before the last divider and comment fix); checked by eye, about half of
      those are genuine (units rows, type rows, Census headers)
- [x] Workbooks that only open in read-only mode (damaged pivot cache) still read, and say so
- [x] Web pages holding data in a <pre> block are read; login and bot-check pages are still rejected
- [x] The owner's 3 RBI files: header rows 2-7, 6 section rows, 63 banks, Total and notes recognised (tests)
- [x] No Step 2 score got worse: dev 100%; Pollock and real-CSV counts identical or better; no read errors left
- [ ] DECO (real Enron Excel), unseen half, per labelled sheet: **table found 85.7%** (target 90%) and
      **header rows exactly right 60.3%** (target 80%). Targets missed; these are the real numbers.
      Build half: 84.1% and 59.5%. Before Step 2b (build half, reader choosing the sheet itself, out of
      all 439 files): 44.2% and 23.2%. The last round of header guards gained 14 files on the build half
      but lost 6 on the unseen half, so part of that gain does not carry over; kept because the same
      guards stop CSVs losing data rows. Published systems reach about 79% on exact table edges
- Sheet choice 78.7%: nearly all misses are sheets the DECO annotators never labelled, not reader errors
- Known gap: non-Latin legacy encodings (e.g. Chinese GBK) are read as cp1252 and come out garbled.
  Not needed for v1; a real charset detector would fix it

## Step 3 — understand the columns
Built in three parts. All of 3a and 3b run on this machine with rules; nothing leaves it.

### 3a — storage type and missing-value codes (research: this is nearly solved; ptype 93%)
- [x] Missing-value codes are found first, over the whole column ("-99", "?", "NA", "9999-12-31", "pending"),
      and "NA" meaning North America (file 28) is not taken for missing. Learned from real OpenML data:
      a code must lie far from the real values (-99 under ages 19-85, not -1 beside 0 and 1), needs at
      least 3 other values to stand out from, and "-" is a value when every value is a symbol (+/- labels)
- [x] Storage type (integer, float, boolean, string, date, datetime) right for every column of every dev file
      (156/156), with missing codes (156/156) and date formats (13/13) right too
- [x] Every type decision records its evidence: the share that parsed and the values that didn't
- [x] A value that breaks the type late in the file (file 27, row 23,488) is found, not missed by sampling
- [x] OpenML (107 real datasets, written as text the way their ARFF originals were, '?' for missing),
      unseen half (56 datasets): numbers typed as numbers 1723/1723 (100%), missing values found
      2227/2229 (99.9%), categories typed as text 209/210 (99.5%). Build half: 100% on every check
- [x] Speed: 630,000 rows x 21 columns in 16 s (was 101 s before counting and number checks were vectorised)
- [x] One answer key fixed: file 27 lists "pending" as a missing code but did not raise missing_sentinel.
      The grader showed the disagreement; a new test then checked every key for the same rule and
      found only this one, and now guards all keys against it

### 3b — what each column means (research: no benchmark exists for most of our labels)
- [x] Labels from a small fixed list: id, measure, count, currency, percentage, nominal, ordinal, boolean,
      date, datetime, text, geo, pii_name, pii_email, pii_phone, pii_aadhaar, pii_pan (analyst/meaning.py)
- [x] Every label records its evidence (name hint, value pattern, uniqueness, range, checksum)
- [x] Look-alikes are not flagged (file 28: 10-digit numbers are not phones, a 0-5 count is not a rating;
      'Male' is a gender, though GeoNames also knows Malé, capital of the Maldives)
- [x] Aadhaar needs a valid Verhoeff checksum; PAN needs the right letter pattern; ISBN/EAN/UPC codes are
      proven by their checksum
- [x] Dev files: 144/156 columns (92.3%). The 12 misses are all the wide table's month columns (units sold):
      nothing in the data says whether those numbers are units, money or a measurement
- [x] OpenML, unseen half: real quantities labelled quantities 1367/1368 (99.9%); categories written as
      numbers (1/2/3, -1/0/1 codes) labelled categories 267/282 (94.7%)
- [x] SOTAB (real web tables with no column names; only labels that map exactly to ours), unseen test set:
      65.8% overall (build set 70.9%). Strong: text 98.8%, categories 93.7%, emails 92.6%, dates 83.7%.
      Weak, and why:
        prices 20.7%: a bare number like 22 can't be known as money without a header or a currency sign
        places 35.4%: small towns and 5-digit postal codes look like any other word or number
        people's names 29.7%: author lists and rare names; no given-name list covers them
        yes/no 50% (5 of 10): too few to judge; not tuned
      Place names come from GeoNames (34,148 cities, states, country codes; CC-BY 4.0), kept on this computer
- Known reader limit found here (Step 2): a one-column CSV whose values contain spaces or ';' gets split on
  them, because there is no comma to find. Same family as the "space as separator" miss

### 3c — AI help where the rules are unsure (only after 3a and 3b are measured)
- [x] The owner decided (2026-09-29): **everything stays on this computer.** No column samples go to an
      online AI. Any AI help must run locally, and only if measurement shows it helps
- [ ] The AI only chooses from the same fixed list, and code overrules a label the numbers contradict
- [ ] Measured with and without the AI on the same files; kept only if it helps

## Step 4 — understand the whole table
Research: keys can be computed exactly but most candidates are accidents; nothing classifies the kind of
dataset; no tool picks the target reliably, so targets are suggestions that Step 5 asks the person to confirm.
- [x] Exact duplicate rows counted and flagged; the key is judged after removing them (file 32)
- [x] Key right for every dev file (29/29), including "no natural key" (files 22 and 30). Several columns
      must form a grid (8 stores x 12 months) and a single date column must form a regular series; values
      that merely happen to differ are a coincidence, not a key. A leftover row number is never a key
- [x] Facts that belong to the entity, not the row, are found (store_id -> city, district -> state)
- [x] Dataset kind right for 28/29 dev files, each with its evidence. Miss: file 22 is orders, but none of
      its columns (Cust Name, Amt, Date, शहर) says so; left as a recorded miss rather than a one-file rule
- [x] Wide layout found (months as columns) with a reshape suggestion
- [x] Time step found (daily, weekly, monthly, yearly, hourly: 6/6) and missing periods listed (file 15)
- [x] Target suggestions with reasons: the expected target is first for 8/8 dev files that have one;
      two strong candidates raise ambiguous_target (file 18). Strong suggestions only where there is
      evidence; weak guesses (last column, few classes, quantities) fill the list to three for Step 5.
      Rainfall (file 06) and temperature (file 21) are suggested where the key lists none: the main
      measure of a series is a fair thing to forecast, so this is reported, not counted as a failure
- [x] OpenML (107 real datasets with published targets), unseen half (56): right target in the top 3
      94.6%, first 89.3%. Honest comparison: "take the last column" alone scores 91.1% on this half,
      so the first suggestion is slightly worse than that convention on prepared ML datasets; strong
      evidence alone finds 64.3%. Build half: top 3 86.3%, first 80.4% (last column 78.4%)
- [x] Leakage: a column that alone predicts the suggested target perfectly is flagged (file 19), and other
      target candidates are not counted as leaks (file 18: revenue and converted are both outcomes)
- [x] Every expected Step 4 flag is raised, and no unexpected ones (29/29)
- [x] Reader sped up for wide files (8.1 s -> 3.8 s for 2,600 x 100); all 14 earlier benchmark suites
      re-run and identical to their saved scores

## Practical recheck (owner's request, 2026-10-01) — the whole pipeline on real files, as he'd use it
`python tools/show.py <file>` prints what the analyst understands. Run on his RBI file, Raha hospital and
flights (dirty), DataMeet elections, DABstep payments (138k rows), DABench tables. Found and fixed:
- [x] RBI: blank section-row cells were read as numbers -> number columns came out "text". Now measures
- [x] RBI: "Transactions" in measure headers made the table "transactional". Kind now looks only at what
      identifies or dates a row, plus the file name (payments.csv)
- [x] Grain named from the name column when the key is a serial number or bare ID ("one row per bank",
      "one row per candidate")
- [x] A bare "name" header (hospitals, banks) is not a person without a person word or given names;
      "Candidate", "member", "nominee" are person words
- [x] Phone numbers and times with typos: the better of the distinct-value and row shares is used
- [x] New label "time" (times of day: 7:10 a.m., 14:30)
- [x] Year columns with a few non-years (feb2005) are still years
- [x] Count words (votes, cases, clicks, views, ...); outcome words by stem (fraudulent, refused, ...)
- [x] Wordy labels that repeat thousands of times ("Indian National Congress") are categories, not text
- [x] "reference" ends an id header (psp_reference)
- [x] Speed: payments file 29-55 s -> 16 s (pattern shares measured on up to 5,000 distinct values)
- Pinned by tests/test_real_files.py (runs when the downloads are present)
- Cost, recorded not tuned: OpenML coded categories on the unseen half 267 -> 266 of 282; the column
  was not looked at, to keep that half unseen. Everything else identical or better (SOTAB build 472 -> 473)
- Still open: a key of three columns (state x year x constituency) is not searched; heavily corrupted
  columns (flights sched_arr_time, under 90% time-shaped) stay text

## Step 5 — ask the person
Research (docs/research/notes/human_analyst_practice.md): agents that don't ask quietly pick a plausible
but wrong goal or target; one question recovers most of it, but agents can't tell when to ask. So the
first questions are fixed, and the rest appear only for what Steps 2-4 flagged.
- [x] Fixed questions, in order: the goal (own words) and the decision it serves; the type of question,
      proposed from the goal and confirmed; the column to predict when there is one; what one row is;
      all the data or a sample. "May the data leave this machine" is already answered: never (3c)
- [x] Personal data found -> asked whether to keep, mask or leave out those columns (default: mask);
      asked exactly when a column is labelled personal (all 29 dev files)
- [x] Time data -> asked whether the last period is complete
- [x] Follow-ups only for raised flags (ambiguous dates, ordinal order, missing codes, leakage, wide
      layout, totals row, several tables or sheets, duplicates, gaps, coded categories, section rows,
      joined headers, mixed formats, numbers stored as text), each with a default and the reason.
      Checked on all 29 dev files: the follow-ups are exactly the raised flags, no more, no fewer
- [x] The goal is mapped to descriptive / diagnostic / predictive / prescriptive / causal, in English and
      common Hinglish (kyun, agle ... hoga, kaise kam, ki wajah se); a causal question on data that is not
      an experiment gets a plain warning. On an experiment, "does X increase/improve/reduce Y" is causal
      (found by a test: it was first proposed as descriptive)
- [x] Works typed in a terminal (`python -m analyst ask <file>`) and from a saved answers file
      (`--answers a.json`, `--save out.json`). An unanswered question keeps its default and is marked
      "not confirmed". A reply that fits none of the choices is asked again in the terminal; from a file it
      keeps the default, stays "not confirmed", and the reply is recorded. Tried on the owner's RBI file
- [x] Measured: the goal mapping on DABench's 257 analysis questions written by others (categories
      mapped by me: summaries/distribution/outliers -> descriptive, correlation -> diagnostic, machine
      learning -> predictive), split by hash like the other benchmarks:
      build half 120/125 = 96.0% (descriptive 98.7%, diagnostic 90.3%, predictive 93.3%);
      unseen half 103/108 = 95.4% (descriptive 98.6%, diagnostic 88.6%, predictive 4/4).
      Honest limits: DABench has no prescriptive or causal questions and almost no predictive ones, and
      the mapping of its categories is mine. "The strongest single word decides" was tried and was worse
      on the build half (95.2%), so the weighted sum stays.
      My own 20 goals (4 per type, one Hinglish each): 20/20 - reported separately because I wrote them,
      and they are the only check of prescriptive, causal and Hinglish
- 359 tests pass

## Step 6 — one summary file
- [x] One intake record per dataset, with a fixed schema (docs/INTAKE.md, `SCHEMA` in analyst/intake.py),
      that later parts read with `load_record` (refuses a broken record or another schema version) and
      reopen with `open_table` (refuses if the file changed or no longer reads the same way)
- [x] The record says exactly what the steps found: checked field by field against the steps' own
      output on all 29 dev files (types, meanings, counts, key, kind, targets, every flag and where it
      came from); saving and loading changes nothing; a schema check catches missing, extra and
      wrongly typed fields (tested by breaking records on purpose)
- [x] Row numbers in the record count from 0, and the record says so
- [x] Personal data: unless the person says "keep", the record quotes no values from personal columns
      (tested: with the hiding switched off, 15 of 200 personal values from file 17 leaked into it)
- [x] Naming another sheet in the sheet question re-reads that sheet and keeps the earlier answers (the
      question used to be yes/no, so a "no" led nowhere)
- [x] `python -m analyst intake <file>` runs end to end on all 37 files: 32 test files (dev and holdout),
      Titanic and irrigation, and the owner's 3 RBI files (`tools/intake_all.py`; holdout contents not
      looked at). Irrigation (630k rows): about 33 s (read 14, types 8, meaning 6, table 5)
- [x] Small fixes found by reading records: a real Excel date no longer says "written as text"; the grain
      writes out short forms ("one row per customer", not "cust"). The dev, columns and table suites
      give the same scores as before
- 393 tests pass

## Final exam — holdout and real (rules written 2026-10-03, before any run)
The files Part 1 was never tuned on: 3 holdout files (26 combined bank export, 28 look-alikes, 31 two
tables) and 2 real files (Titanic, 630k-row irrigation), each with an answer key written in Step 1.
- Suites, each run exactly once: `holdout`, `real` (Step 2: reading), `columns-holdout`, `columns-real`
  (Step 3: types, missing codes, meaning, flags), `table-holdout`, `table-real` (Step 4: key, kind,
  layout, targets, flags). Plus `python -m analyst intake` on all five (already done in Step 6: all valid)
- The first numbers are the result. They are written here unchanged, whatever they are
- Only after that are the misses looked at. Any fix made afterwards is marked "after the exam", and
  from then on these five files no longer count as unseen
- What to expect, said now: 5 files is a small exam (one file = 20-33% of a score), so it can expose
  a weakness but can't prove reliability; the large unseen benchmark halves (Pollock, real CSVs, DECO,
  OpenML, SOTAB, DABench) remain the main evidence. A measure scoring well below its dev score, or any
  crash, is a weakness to fix before Part 2 depends on it

### Exam result (first and only blind run, 2026-10-03; raw output in results/exam/)
| Measure | Holdout (3 files) | Real (2 files) | Dev, for comparison |
|---|---|---|---|
| Reading: format, encoding, separator, quote, decimal, thousands, header row, footer, rows, columns, flags | 100% on all | 100% on all | 100% |
| Column storage type | 12/12 | 33/33 | 156/156 |
| Missing-value codes | 12/12 | 33/33 | 156/156 |
| Date formats | 2/2 | - | 13/13 |
| Column meaning | 10/12 = 83.3% | 25/33 = **75.8%** | 144/156 = 92.3% |
| Ordinal order (e.g. low < medium < high) | - | **1/3** | (all dev) |
| Column and meaning flags, no false alarms | 100% | 100% | 100% |
| Duplicates, key, layout, leakage, table flags | 100% | 100% | 100% |
| Dataset kind | **2/3** | 2/2 | 28/29 |
| Target (top 3 and first) | no strong target expected: 3/3 | 2/2 | 8/8 |
| Crashes | none | none | none |
Weaknesses by the rule written above: column meaning on real data (75.8% vs 92.3% on dev), ordinal order
(1/3), and dataset kind on the holdout (one file wrong).

### The misses, and what was done after the exam (these five files no longer count as unseen)
11 misses, in four groups:
- Needs knowledge the data doesn't hold: Embarked S/C/Q are ports (geo); Humidity is a percentage;
  crop stages run Sowing < Vegetative < Flowering < Harvest. Not fixed by rules. This is what asking
  is for, and checking it showed three gaps in Step 5, now fixed:
  - [x] answers about a column now change the record's column (meaning, order, `meaning_from: person`,
        "you said ..." as evidence); before, "SibSp is a count" was stored but the column still said code
  - [x] "Is Low < Medium < High right?" -> "no" now asks for the right order (checked: every value
        once, else asked again in the terminal / left unconfirmed from a file), instead of stopping
  - [x] the codes question offers "ordered categories" (Pclass 1/2/3), not just categories vs amounts
- Order named only by the header: [x] a text column whose header says stage, level, grade, phase,
  tier, rank, severity or priority, with 3-10 repeating word values, is ordinal with the order
  unknown, and Step 5 asks for it (Crop_Growth_Stage). Not "class": in prepared datasets that is
  usually an unordered target. Pclass (one word, "Pclass") stays a miss unless the person answers
- Short codes called free text: [x] short values with digits that mostly differ row to row
  ('A/5 21171', 'C85') are reference codes (id), not prose. Fixes Ticket; Cabin's key says nominal,
  so it moves from one wrong label to another
- German headers (file 26: betrag = amount, verwendungszweck = purpose, so the kind "transactional"
  was missed): not fixed. A word list built from the one file I've now seen would be tuning to the exam
- Small counts with cryptic headers (SibSp, Parch) look like codes: not fixed by a rule (counts and
  codes 0-8 look the same); Step 5 asks, and the answer now reaches the record
After these changes: real meaning 25 -> 27/33 (81.8%), holdout unchanged (10/12, kind 2/3), ordinal
order still 1/3 until the person answers. Checked against the large benchmarks so the fixes don't just
fit these files: SOTAB build 473 -> 474 (ids 13 -> 14/21, free text still 89/89); SOTAB unseen half,
OpenML build and unseen halves, and the dev suites all unchanged. All 37 files still give valid
records; 396 tests pass.

## Part 1 status
Done. Its single output is the intake record (docs/INTAKE.md). Known weak spots that Part 2 must not
trust blindly: column meaning on unfamiliar data (SOTAB unseen 65.8%: places, prices, person names),
non-English headers, Excel header rows (DECO 60.3%), and anything in `open_questions`.

---

# Part 2 (cleaning) — definition of done
Written 2026-10-03, before building. Research: docs/research/notes/cleaning.md. Input: one intake record.

## Rules (decided now; the owner can overrule any of them)
1. The original file is never changed. Every changed cell is logged (row, column, before, after, rule,
   evidence) and the log can undo the whole cleaning
2. Mechanical fixes that Part 1 found are applied: formats, missing codes, types, table shape. Where
   the person did not confirm a suggestion, the suggestion is used and logged as an assumption
3. Judgement fixes (typos, conflicting values, impossible values) are proposed with evidence and applied
   only when the person confirms. With `--defaults`, only proposals above a strict bar are applied; the
   bar is set on the build half so that applied changes stay at least 95% right
4. Missing values are never filled here (filling belongs to modelling, fitted on training rows only)
5. Outliers are flagged, never removed
6. Everything stays on this computer

## Step 1 — test pairs with known clean answers
- [x] Generated dirty files, each with its true clean table and the exact text of every cell
      (`testdata/build_clean_cases.py` -> `testdata/clean/`): 10 dev and 3 holdout files, 2,800+ rows.
      Every kind of fix appears (money formats 5 ways, percent, units, missing codes, date and time
      formats, yes/no codes, case and space variants, typos, entity conflicts, impossible values,
      section rows, duplicates, wide to long, Excel text and dates), and so do traps that must not
      change (leading zeros, a rare real city, a 101-year-old, a huge real bill; in the holdout:
      codes one letter apart, Jon/John/Joan, negative temperatures, age 0)
- [x] The generator refuses a key where a dirty cell has no error kind, or an error kind sits on a
      plainly written cell; the same check runs on every saved key. Building twice gives identical files
- [x] Raha's 6 pairs split by the same name-hash rule as the other benchmarks: build = rayyan, tax;
      check = beers, flights, hospital, movies. Uneven (the format-heavy and typo-heavy sets landed in
      the check half), kept anyway: choosing the split by hand after seeing the data would bias it.
      Run without a person, duplicates kept so rows line up with the clean files
- [x] A grader (`tools/clean_grading.py`; `grade.py --suite clean|clean-holdout|raha|raha-check`):
      kept_right (1 - harm), traps_kept, fix:<kind>, found:<kind>, changes_right, flags, shape. A
      case with the wrong shape counts every cell wrong. The true table scores 100% and the dirty
      text scores 0% on every fix (tested). A grader bug found on the first run (an empty cell counted
      as "changed" by a cleaner that changed nothing) is fixed
- [x] Tests prove each answer key is true of its file (read with plain csv/openpyxl); deliberately
      broken keys fail the tests: 6 of 6 caught (2 were missed at first; the check above was added)
- [x] The floor, `analyst/clean.py` doing nothing but naming columns: dev kept_right 83.6% (cells
      left as text), every fix 0%, 3 of 10 tables the wrong shape; Raha build kept_right 100%, fixed
      0%. Saved as the baseline. Note for Step 3: Excel dates must come from the reader's typed
      values, not its text
- 438 tests pass

## Step 2 — table shape
- [x] Totals and footer notes out (the reader already does this); section rows become a 'section'
      column (c07: 28/28 cells; the owner's RBI files: Public / Private / Foreign / Payment / Small
      Finance Banks); empty columns dropped. A heading straight above another heading ('Scheduled
      Commercial Banks') labels no row and the file doesn't show where it ends: it is kept in the log
      and named there, not guessed into a column
- [x] Column names clean and unique (snake_case, Hindi letters kept, '_2' for clashes); the file's
      names kept in `names`
- [x] Exact duplicates removed only when the person agreed (the intake's suggestion is yes); wide to
      long only when agreed, row by row (store 1's months, then store 2's), with the period column
      named from the intake record and the numbers in 'value'
- [x] Every removed row is kept in `steps` with its values; `origin` says which file row each clean
      row came from; the original file is never changed (checked by hash on every test file)
- [x] Found while building: Part 1 did not see months as columns when headers were bare month
      names ('Jan' ... 'Jun'); now it does (3 or more such columns, as before). Part 1 suites
      unchanged (table, columns, OpenML target build and unseen halves)
- [x] Scores: dev tables with the right shape 7 -> 10 of 10; section cells 28/28; reshape right;
      traps kept 53/53; Raha build: nothing changed that was right (100%)
- [x] Runs on all 37 Part 1 files (no crash, typed Excel/JSON/Parquet cells stay aligned with the
      text). `clean()` now reads the file once, not twice. Speed honestly: on the 630k-row file the
      shape step takes 15 s; the whole run (mostly Part 1's reader) took 2-2.5 min today on a busy
      machine (the same reader took 14 s on 2026-10-02 when the machine was idle)
- 457 tests pass

## Step 3 — values to types
- [x] Missing codes become empty; numbers (Indian and European grouping, decimal comma, ₹/Rs./$/€, %,
      units like "12.0 oz" with the unit recorded) become numbers; dates and times parse with the
      confirmed format and order; yes/no in any spelling (even mixed in one column) becomes true/false;
      ids keep leading zeros; text loses stray spaces; in category columns, spellings that differ only
      in case or spacing become the column's usual spelling (`analyst/values.py`, `analyst/clean_types.py`)
- [x] A column converts only if 95% of its rows read cleanly; the cells that don't are emptied, logged
      and flagged 'unreadable' (never silently). Below 95% the column stays text, and the log says why
- [x] Every change that isn't a plain reading is logged cell by cell (before, after, rule, file row);
      plain readings ('1200' -> 1200) are summarised per column
- [x] The person's answers are obeyed: 'missing: no' keeps the code as a value, 'month first' reads
      dates month first (a test found Part 1's own day-first format overriding that answer; fixed),
      'formats: no' and 'text numbers: no' keep the text
- [x] Dev: every mechanical fix 100% (formats 77/77, percent 80/80, units 60/60, yes/no 155/155, missing
      codes 36/36, dates 105/105, times 30/30, case 18/18, spaces 18/18), units 5/5, right cells kept
      right 1964/1964, every change right 614/614, traps 53/53
- [x] Raha build half: tax, nothing right made wrong (2,997,034 cells); rayyan, 2 of 10,052 cells made
      different: '-' in article_pagination is a missing code by Part 1's rules, Raha keeps it as a value.
      Recorded, not tuned away. 400 tax cells like '0-*' were emptied as unreadable: all 400 really were
      wrong (Raha's answer is 0), but emptying is not fixing. Fixed: 0, because the build half's errors
      are garbled characters and doubled apostrophes, not formats (the format-heavy beers set is in the
      unseen half); the dev files are the evidence for Step 3
- [x] Grader made fairer, each change measured first: Raha's text is compared by meaning (Y = True,
      'NaN' = missing, case ignored: Raha corrects no error by case alone, 0 of 122,167 in the build
      half); an emptied cell is scored by whether it really was wrong, apart from corrections
- [x] Found while building: Part 1 called '24.9 kg' weights reference codes (the post-exam digit-code
      rule); numbers with a unit are now measures. Part 1 suites unchanged (columns, SOTAB build and
      unseen, OpenML meaning build and unseen)
- [x] Runs on all 37 Part 1 files. The first run crashed on the German bank export: a value that is
      only a symbol ('€', '%', '-') left nothing to read and the sign check failed on the empty text
      ('' in '+-' is True in Python). Fixed and pinned by tests; that file now cleans fully (dates,
      decimal-comma amounts). The 630k-row file: about 2.5 min on a busy machine (mostly Part 1)
- [x] A number column stored as text only because of a few odd values ('12x' among scores) is read as
      numbers when 95% of rows are plain numbers (rows, not distinct spellings: a test caught that);
      never for ids, free text, personal data or codes with leading zeros
- 489 tests pass (plus the 7 symbol-only values added after); 502 after Step 4

## Step 4 — suspicious values (detect, propose)
`analyst/clean_suspicious.py`. Every finding is a proposal with evidence and a group (one question per
pattern for Step 5); nothing is changed unless the person confirms. Decided: no judgement fix is applied
by default, because the evidence for a safe automatic bar is one real dataset (tax) plus my own files.
- [x] Spelling: case and spacing variants are unified in Step 3 (mechanical). Typos: a rare value 1-2
      letters from a value at least 5 times as common, only in small-vocabulary columns (95% of rows hold
      a frequent value); never names, ids or free text, never codes differing in digits, never a real
      place name. Real data forced the vocabulary rule: on tax's city column (a long tail of US small
      towns) the first version made 883 proposals holding 5 real errors. Now 0 there
- [x] Entity conflicts: found without Part 1's exact facts (pincode 600028 is Chennai in 8 of 9 rows). The
      usual value must stand on 3+ agreeing rows; when both cells disagree with each other's usual partner,
      the row's other columns vote (the state settles pincode vs city), and a tie is listed with no value
      and never applied. A proposal that is the same letters plus junk ('ARCADIA' -> 'ARCADIA-*') is never
      made: on tax, whole zip groups carried the same injected junk
- [x] Impossible: ages below 0 or over 120, negative counts (header words or Part 1's 'count'; skipped if
      the column has many negatives), dates before 1900 or more than a year ahead (unless the header says
      due/expiry/planned...). Proposed: empty
- [x] Outliers: robust z over 5 (log scale for positive numbers) on measures, money and counts; flagged,
      never changed
- [x] Also mechanical (Step 3): an apostrophe escaped twice on its way out of a database ('O''Haver')
- [x] Dev: typo 1/1, conflicts 3/3, impossible 5/5 found and right when confirmed; outlier 1/1 flagged;
      no false proposal; traps 53/53 (101-year-old, a rare real city, a huge real bill); nothing right
      made wrong. My own trap file (codes one character apart, Ana/Anna/Ann, negative temperatures,
      age 0, a rare real city) gives exactly one proposal: the real typo
- [x] Raha build half (not applied, measured as proposals): entity conflicts 600 of 600 right (the wrong
      states, each with the right state); the doubled-apostrophe fix 948 of tax's errors, all right;
      nothing right made wrong in tax; rayyan unchanged (2 cells, '-' as missing)
- [x] Found while building: answers to cleaning questions never reached Step 4 (clean() passed them only
      to Part 1's interview, which keeps its own questions); fixed. Speed: conflicts and typos are
      looked up, not compared pairwise (typo index by letters deleted: same proposals, 36 s -> 6.6 s on
      5,000 tax rows)

## Step 5 — ask the person
- [x] Proposals grouped (one question per pattern, not per cell), each with evidence, examples, the
      number of rows and a default (`analyst/clean_ask.py`). Patterns: each misspelling, or all of a
      column's misspellings when there are more than 5; all rows where one column disagrees with another;
      all impossible values of a column. The default is always "no": nothing changes without a yes
- [x] `clean_with_person(path, ask)`: Part 1's questions first, then the cleaning questions, with the same
      `ask` (terminal, re-asking unclear replies, or a saved answers file). Every question, answer and
      whether it was confirmed is kept in `asked`; conflicts the table can't settle are listed, not asked
- [x] Step 4 split into finding and applying, so answers can come after the questions are seen
- [x] Working check on real files: Titanic, the owner's RBI file and Raha rayyan get no cleaning questions;
      the 5,000-row tax slice gets one ('AK-*' -> 'AK', 4 rows). The same check showed the outlier flags
      were noise (311 on the 63-row RBI file, 140 on Titanic): heavy-tailed columns are now one note
      each, cells are flagged only when at most 1 (or 0.5% of rows) is far out, on a log(1+x) scale for
      non-negative numbers spread over orders of magnitude (99th percentile at least 10x the median: a
      test caught a log scale making 0 look extreme in an even 0-590 column). Now 0 cell flags on those
      files; the planted huge bill is still flagged
- Tests: 506 of 507 passed in the full run; the one failure was the false flag above, fixed; the 111
  cleaning tests pass after it

## Step 6 — output
- [x] `python -m analyst clean <file>` (Part 1's questions, cleaning, the cleaning questions; `--answers`,
      `--defaults`, `--out`): one folder in output/clean/ per file with table.parquet (types kept: dates,
      date-times, times, whole numbers, decimals, yes/no), table.csv, changes.csv, cleaning.json (fixed
      schema, checked on writing and loading; refuses a table changed after writing) and intake.json
- [x] Same input, same bytes: the table and log files are byte-identical across runs (tested)
- [x] Every original value comes back from the clean table, the change log and `origin`, checked against
      what the reader saw on every dev file; a broken log (a line dropped, a wrong 'before', rows mixed
      up) fails that test (3 of 3 caught). Removed rows are kept whole in the steps
- [x] Found while building: the person's Part 1 answer about personal columns was not acted on (the
      cleaned table and log held real names). Now 'mask' (the default) gives each person a stable code
      (full_name_0001), 'leave out' drops the column, 'keep' keeps it; the log never quotes those values;
      names are never proposed as fixes. The grader plays a person who keeps them (it measures values)
- [x] A column whose readings are a small one-to-one mapping (Yes -> true, No -> false) records the mapping
      once instead of a line per cell: irrigation's change log went from 630,000 lines (42 MB) to none,
      and every value still comes back. Several spellings for one value (Y, yes, TRUE) keep their lines
- [x] Working run: `clean` with no questions on all 37 Part 1 files and the owner's 3 RBI files, every
      output written and read back: 0 problems. Titanic's 2 changes are stray spaces in (masked) names;
      each RBI file has one ('JIO PAYMENTS BANK ' had a trailing space)
- 519 tests pass. Speed, honestly: the machine was heavily loaded on 2026-10-07 (the test suite took
  3.5 h against 4 min on an idle day; the dev grade 43 s against 5-15 s), so the 630k-row file's 20 min
  that day says little; on 2026-10-06 the same work took about 11 min
## Measured, with targets set now
- Harm: 0 right cells made wrong on the generated dev files; on Raha, at least 95% of applied changes right
- Mechanical errors (formats, missing codes, units, types) fixed: at least 90% on generated files and
  Raha beers-type errors. Typos and conflicts: reported, no target. Source conflicts (flights): expected
  near 0, reported
- Final exam: the generated holdout and the Raha check half, run once, rules written first

## Part 2 final exam (rules written 2026-10-08, before any run)
What Part 2 was never tuned on: the 3 generated holdout files (h1 combined 1,500 rows with dirt after
row 1,000; h2 look-alike traps; h3 European semicolon file) and Raha's check half (beers, flights,
hospital, movies), real dirty files with hand-cleaned answers.
- Suites, each run exactly once: `clean-holdout` (as a person who says yes to every proposal and keeps
  personal columns: measures what a confirmed cleaning gets right) and `raha-check` (no person:
  duplicates kept so rows line up, personal columns kept, judgement fixes proposed but not applied)
- Pass marks, from the targets above, decided before building and not changed now:
  1. Harm: holdout, right cells made wrong = 0 (kept_right 100%, traps 100%). Raha, applied changes
     at least 95% right (raha_changes_right), and kept_right per dataset reported
  2. Mechanical fixes (formats, missing codes, units, dates, yes/no, case, spaces) at least 90% on the
     holdout, each kind reported
  3. Reported, no mark: typos, conflicts, impossible values; Raha fixed per dataset (flights is mostly
     conflicting sources, expected near 0); Raha proposals' precision
- The first numbers are the result and are written here unchanged. Only then are misses looked at;
  any fix afterwards is marked "after the exam", and these files stop counting as unseen
- Said now: 3 generated files and 4 real ones is a small exam; Raha's check half holds the
  format-heavy beers file and the typo-heavy hospital file, which nothing so far was tuned on

### Exam result (first and only blind run, 2026-10-08; raw output in results/exam/clean-holdout.txt, raha-check.txt)
| Measure | Holdout (3 generated files) | Raha check half (4 real files) |
|---|---|---|
| Right cells kept right (harm) | 7,900/7,900 | beers 22,148/22,148; flights 11,713/11,713; hospital 19,491/19,491; movies 118,629/118,629 |
| Traps left alone | 305/305 | - |
| Changes that were right | 400/400 | 6,198/6,198 (target 95%) |
| Cells emptied that really were wrong | - | 1,200/1,200 |
| Dates / case / missing codes / yes-no | 185/185, 56/56, 37/37, 60/60 | - |
| Number formats | **60/160 = 37.5%** | - |
| Units recorded | **1/2** | - |
| Typos (found, fixed when confirmed) | 2/2, 2/2 | proposals: 72 of 72 flagged cells wrong, 71 of 72 values right |
| Entity conflicts (proposals) | - | 317/388 = **81.7%** right |
| Errors fixed, no person | - | beers 38.9%, flights 0% (expected), hospital 0%, movies 78.6% |
By the marks written before the run:
1. Harm: **passed** on both (nothing right made wrong; every applied change right)
2. Mechanical fixes at least 90% on the holdout: **failed**. All kinds at 100% except number formats,
   37.5%, which brings the holdout's mechanical total to 398/498 = 79.9%. Beers: 38.9% of all its
   errors fixed; how many of those are mechanical is looked at below
3. Reported: typos proposed right on real data (71/72); conflicts less precise on real data (81.7%,
   against 600/600 on the build half)

### The misses, and what was done after the exam (these files no longer count as unseen)
- Holdout number formats (100 misses, one column): h1's amounts are almost all different, so Part 1
  called the column an id ("unique short codes containing digits"), and cleaning never turns ids into
  numbers. [x] Fixed in Part 1: values that are numbers once ₹, %, units or grouping are removed, with a
  currency/unit on some or fractions on most, are money / percent / measure, never ids. After: number
  formats 160/160, units 2/2, the whole holdout 100%
- Beers can sizes ('12.0 ounce', '16.0 oz.'): [x] spelled-out units are the same unit (ounce = oz,
  litre = l, ...); [x] Part 1's unit rule counted spellings, not rows (17 of 25 spellings, but 94% of
  rows): now rows, the same lesson as Step 3's '12x'. Still kept as text by cleaning, on purpose: 6% of
  the rows carry a product name after the unit ('12.0 oz. Alumi-Tek'), under the 95% bar, and the log
  says so. Lowering the bar would empty more cells to force it through
- Beers 'Aurora IN' in city with the state cell empty: a value that spilled into the next column. A new
  kind of fix; not built. Hospital: typos where letters became 'x' were proposed 72 times, 71 right,
  and not applied (no person in this run: by design); typos inside numbers (phone, zip) are not
  looked for. Movies and flights: different sources disagree; out of reach, as expected
- Entity conflicts were 81.7% right on real data: a city name is not an entity (Springfield is in
  several states), and a few Alaska rows in an Alabama file are real. [x] No proposal when the same
  combination appears in 2+ rows, or when another strong fact of the table backs the current value
  (the brewery's state, the hospital's state). After: unseen half 294/321 = 91.6%, build half 373/373.
  The cost, honestly: fewer right proposals (build 600 -> 373, unseen 317 -> 294)
- The grader had to be made fair on units, and checked before trusting it: Raha's answers turn beers'
  '12.0 oz' into '12' but keep movies' '109 min' as written. Reading units everywhere would have hidden
  2,963 real beers errors (measured); not reading them counted 6,901 movies cells as harmed when the
  cleaner had turned '109 min' into 109 with the unit 'min'. Now whether a cell is an error is decided
  from the text as written, whether an output is right by meaning, and a cell counts as fixed only if
  the output changed
- After all of the above (not blind): holdout 100% on every measure (number formats 160/160, units 2/2,
  harm 0, traps 305/305). Raha check half: right cells kept right on all four (beers 22,148, flights
  11,713, hospital 19,491, movies 118,629), changes right 13,099/13,099, emptied cells that were wrong
  1,307/1,307, typo proposals 71/71, conflicts 294/321 = 91.6%; fixed without a person: beers 38.9%,
  movies 78.6%, flights 0%, hospital 0% (its typos wait for a yes). Build half: tax unharmed, conflicts
  373/373. Part 1 benchmarks unchanged. 519 tests pass

## Part 2 status
Done. `python -m analyst clean <file>` gives a typed, logged, reversible cleaning that never made a right
cell wrong on any test or benchmark file. Known limits Part 3 must not trust blindly: judgement fixes
are only proposals (hospital-style typos stay until someone says yes); values spilled into the next
column ('Aurora IN'), typos inside numbers, and different sources disagreeing are not handled; a column
with more than 5% unreadable values stays text (beers can sizes); anything listed in open questions

---

## Part 2, after its exam: fixes from the owner's own file (2026-10-14)
The exam result above stands as it was. These came from a real 187,531-row property file the owner tested:
- [x] Amounts written with Indian words: '85 Lac' = 85,00,000, '1.42 Cr' = 1,42,00,000 (exact, no rounding);
      also lakh/crore/thousand/k/million/billion. Part 1 now counts scale words as evidence of an amount
- [x] A word among numbers ('Call for Price', 5% of rows) is a missing-value code, when such words are few
      (at most 3) and a small minority (at most 20% of rows), and never a yes/no word. Caught by the existing
      tests while building: 'abc' in two thirds of rows must stay text; 'Yes'/'No' among 1/0 are answers
- [x] Another unit in the same column is converted when its size is fixed (sq yd, sq m, acre, hectare,
      cent, ground; kg/g/lb; km/m/ft; l/ml), each cell logged ('unit converted'). Regional land units
      (marla, kanal, bigha, biswa) differ by state: emptied and flagged, never guessed
- [x] Open-ended values ('> 10', '10+', 'up to 7') kept as their bound and flagged, no longer emptied
- [x] Speed: the property file took 994 s; now 302 s. Long texts skip the number patterns (a number is never
      40+ characters), free text and never-repeating columns skip the value-disagreement check, a phone number
      is never longer than 24 characters
- [x] Checked after: 631 tests pass; the clean suite has no line worse than its baseline
- [x] From the owner's feedback (2026-10-14): '66 Covered' was proposed as a typo of '6 Covered,'. Now a value
      whose numbers differ is never a misspelling. 'Values that disagree' on his file: 112 proposals, nearly all
      noise ('price per sqft decides ownership', 'title decides furnishing'). Now a measurement never decides a
      category, and free text (50+ characters and at least 10% of rows different) is skipped
- [x] Caught by the Raha check half, which I had not run after the first fixes: the placeholder rule emptied 167
      real hospital values, and a 'twentyfold' strength rule and a rare-value rule dropped real fixes (hospital
      has rules like city -> state where one state dominates, the same shape as Freehold in the property file).
      Placeholders now need a 'no value' word (call, request, price, not available, ...) in an amount column;
      the strength and rare-value rules were removed. Every suite back at or above baseline: 639 tests; clean,
      raha, raha-check (disagreements 297/324, emptied 1307/1307, hospital kept 19491/19491), openml, sotab,
      explore, features. Left as it is: 42 proposals on the property sample (society -> transaction), questions
      only, never applied without a yes
- [x] Lesson: run the check halves after every cleaning change, not just the build halves

---

# Part 3 (exploration) — definition of done
Written 2026-10-11, before building. Research: docs/research/notes/exploration.md. Input: the clean,
typed table and records from Part 2 (`output/clean/<file>/`), and the person's goal from Part 1.

## Rules (decided now; the owner can overrule any of them)
1. The plan is fixed by rules before results are seen: the goal type (descriptive, diagnostic,
   predictive, prescriptive, causal) and the column types decide which summaries and comparisons run.
   Nothing is added because it "looks interesting"
2. Every relationship tested is counted; the false discovery rate is held at 5% across all of them
3. Predictive goals: split first (by time if there is a time column, else at random, 80/20, fixed seed),
   explore the training part only, record the split for Part 5. Other goals use all rows
4. Every number carries its count; every comparison an effect size and a 95% interval
5. A relationship is reported only after checks: a rank-based measure agrees, it survives without the
   most extreme 1% of rows, it does not reverse inside the groups of a likely confounder; small groups
   (under 30 rows) are labelled
6. Words follow the design: "goes with", never "causes", except for a randomised experiment
7. Missing values are described (how many, and whether they go with other columns), never filled
8. Everything stays on this computer

## Step 1 — test tables with planted findings
- [x] `testdata/build_explore_cases.py` -> `testdata/explore/`: 12 dev and 4 holdout tables with planted
      findings (group difference, correlations, category association, trend, yearly cycle, a randomised
      A/B effect, missing values that go with a district, a churn target with two real drivers) and
      traps (Simpson's reversal with the real kidney-stone counts, a correlation made by one row, ice
      cream and drownings through temperature, noise tables with 66 and 325 pairs); reference numbers
      for every column. Deterministic
- [x] Every key proved true of its table with textbook formulas in numpy, independent of the explorer
      (planted: p < 0.001 and the right direction; must-nots weak; traps really traps; noise tables:
      nothing survives a 5% false discovery rate). The checks found three wrong keys while being
      written, all fixed: my first Simpson table did not reverse at all, the A/B effect was too small
      for its size in this draw (p = 0.025), and a 13-week smoothing erased the yearly cycle it was
      meant to reveal. Broken keys: 6 of 6 caught
- [x] Titanic's published figures checked against the file: women 233/314, men 109/577; classes 136/216,
      87/184, 119/491
- [x] Grader (`tools/explore_grading.py`, `grade.py --suite explore|explore-holdout`): planted findings
      with the right direction or group, no false claims, traps noticed (a trap counts only if the pair
      was looked at, not merely left alone), numbers equal to the reference. Fair both ways: an ideal
      output scores 100%, finding nothing scores 0 on findings, traps and numbers, and a naive explorer
      that reports everything plainly fails the traps. The floor (`analyst/explore.py`) is the baseline

## Step 2 — profile every column
- [x] `analyst/explore_profile.py`: numbers (count, missing, distinct, mean, median, sd, min, max,
      quartiles, zeros, negatives, unit), categories and yes/no (top values with counts and shares; ties
      alphabetical), dates (first, last, span). Describes the whole cleaned table: a description, not a
      search for patterns (the training-only rule applies to relationships, Steps 3-5)
- [x] Every number equal to the independent reference on all 12 dev tables: 380 of 380 (n, missing,
      distinct, top, top count, mean, median, sd, min, max, quartiles)
- [x] Found by reading real profiles: a 'mean passenger id' of 446 and a 'mean class' of 2.3 are true
      and mean nothing. Each column now carries Part 1's meaning; ids, place codes and number-coded
      categories get a note not to average them, and codes get their counts per value
- [x] scipy 1.17.1 installed in the project's .venv with the owner's OK (2026-10-12), in requirements.txt

## Step 3 — relationships
- [x] `analyst/explore_relations.py`: number x number correlation (Pearson r, Fisher interval, Spearman
      check); group x number gap (two groups: Welch t, gap with its interval, Cohen's d, or Cohen's h for a
      yes/no outcome; more groups: ANOVA, eta squared with a resampled interval, the Olkin-Finn interval above
      20,000 rows); group x group association (chi-square, Cramér's V with a resampled interval; for a
      yes/no outcome the share of yes in each group); time: yearly cycle (Kruskal-Wallis by month after the
      trend is removed) and trend (Theil-Sen slope with Kendall's test, after any cycle is removed); gaps that
      go with a group. One Benjamini-Hochberg correction at 5% over every test; Cohen's 'small' is the floor
- [x] Proved: Cramér's V equal to scipy on 200 random tables; Welch p and gap equal to scipy;
      Benjamini-Hochberg checked by hand
- [x] Noise: `tools/explore_noise.py` makes 200 tables of independent columns (40 to 2,000 rows, 3 to
      14 columns, 3,958 tests): 9 reported anything, **4.5%** (limit 5%). It sits near the limit by design:
      a 5% false discovery rate allows about that on pure noise
- [x] Speed: the resampled intervals took 160 s on Titanic (scipy's chi-square called 8,000 times); now
      vectorised, about 7 s on top of reading and cleaning

## Step 4 — checks before reporting
- [x] Before a result is reported: a rank-only test agrees; it survives without the most extreme 1% of
      rows; a two-group comparison does not reverse inside another grouping column (Simpson, by a weighted
      within-group gap); a correlation does not vanish with a third number held fixed (partial
      correlation); groups under 30 rows are marked. Anything about the goal is checked even when not
      significant, because the person reads it anyway
- [x] Held-back results stay listed with the reason in words, the most telling reason first
- [x] Found and fixed while building: the checks first named yes/no groups 1/0 while findings named them
      True/False, so on Titanic 'survivors paid more' was wrongly held back; the gap is now taken between
      groups of at least 30 rows, so a 3-row group sets no record; tied peak months are all named
      (electricity: May, June and July within noise of each other)

## Step 5 — the goal decides the plan
- [x] The plan is made from the goal type and column roles before any result: predictive and
      prescriptive goals with a target test the target against every column on the training part only
      (80/20, by time when there is a time column, else random with a fixed seed; the held-out rows are
      recorded with a hash so Part 5 rebuilds the same split); other goals test every usable pair; time
      columns add cycle and trend; columns with gaps are tested against every group
- [x] A randomised experiment is checked first: if its groups differ on anything recorded (p < 0.01 and
      at least a small effect) they were not assigned at random. The kidney-stone table has a 'treatment'
      column but treatment goes with stone size (V 0.52), so it is treated as observational. Only a real
      experiment's finding may say 'caused'; a test checks that nothing else does

## Step 6 — findings and output
- [x] Findings in plain words with their numbers and caveats, ranked: reported first, then about the goal,
      then by strength; gaps after relationships. `analyst/explore_output.py`: exploration.json with a
      checked schema (every test listed, reported or not). `python -m analyst explore <file>`
- [x] Analyst Studio step 5 'Findings': about your goal, other things that stand out, gaps that go with
      groups, and everything held back with its reason; a chart for each (bars, scatter, trend line,
      months, table); 'how to read this' in plain words
- [x] Results on dev (`grade.py --suite explore`): every line 100% — planted findings 12/12 with the
      right group or direction, no false claims 7/7, traps 3/3 (Simpson, one point, confounded), profile
      numbers 425/425. Titanic: women 233/314, men 109/577, classes 136/216, 87/184, 119/491, exactly

## Final exam (rules written 2026-10-13, before the run; run once)
- Run `grade.py --suite explore-holdout` once on the 4 holdout tables, never looked at while building
- Pass: planted findings with the right direction at least 90%; no false claims 100%; every trap caught;
  numbers 100%. Whatever comes out is written here as it is; a miss is fixed only afterwards, and the fix
  is checked on new tables, not by re-running the exam until it passes
- [x] Result, run once on 2026-10-13: planted findings 6/6 (correlation 1/1, group difference 2/2,
      association 1/1, trend 1/1, yearly cycle 1/1), the Simpson trap 1/1, no false claims 2/2, profile
      numbers 335/335. **Passed.** Caveat, honestly: 4 tables is a small exam; the
      noise run (200 tables) and Titanic are the broader evidence

## Measured, with targets set now
- Numbers: 100% equal to independent reference computations on the dev tables
- Planted findings found with the right direction: at least 90% on dev
- Pure noise: tables where any relationship is reported, at most 5% (that is what a 5% rate allows)
- Traps: Simpson reversals and one-point correlations caught, at least 90% each
- Titanic's published survival figures reproduced exactly
- Final exam: the generated holdout, run once, rules written first

---

# Part 4 (features) — definition of done
Written 2026-10-14, before building. Research: docs/research/notes/features.md. Input: the cleaned table
(Part 2), the exploration record with the goal, target and split (Part 3). Output: a feature table and a
recipe that rebuilds the same features on new rows, for Part 5.

## Rules (decided now; the owner can overrule any of them)
1. Features are made by rules from column types and meanings, never chosen by looking at results
2. Anything learned (fills, level lists, frequencies) is fitted on the training rows only and applied to
   the rest; the recipe is saved and replays exactly
3. Never features: ids and row numbers, free text as it is, personal info (unless the person said keep),
   the target itself, and leakage columns the person confirmed. A column that, multiplied or divided by
   one other column, reproduces the target (r at least 0.98 on the log scale, on training rows) is held
   out as a likely leak, with the reason (price per sqft x area = price)
4. Packed cells are split by rules proven on real cells: "2 out of 4", "1 Covered, 2 Open", comma lists
   of options, a leading count in a title ("3 BHK ..."); dates become year, month, day of week and age
5. Categories: up to 15 levels one yes/no column each; rarer than 1% of training rows fold into
   "Other"; more levels: how common the level is (frequency). No target encoding in version 1
6. Gaps: an "is missing" yes/no column when 5% or more of training rows are empty; numbers filled with
   the training median, categories with "Missing"; both recorded
7. Heavily skewed amounts (99th percentile at least 10 times the median, none negative) also get a log
8. Everything stays on this computer

## Steps
- [x] Step 1: test cases — `testdata/build_feature_cases.py` -> `testdata/features/`: 5 dev and 2 holdout tables
      (packed cells, rare levels, a 60-kind category, gaps, dates, an id, a person's name, free text, a column
      recorded after the outcome, a rate x quantity = total leak), each with an answer key. Grader:
      `tools/feature_grading.py`, `grade.py --suite features|features-holdout`
- [x] Step 2: the column plan (`analyst/features.py`, plan_columns): each column feature / target / left out,
      with the reason in words, from its type and meaning only
- [x] Step 3: splitters (`analyst/feature_split.py`): 'x out of y' (Ground = 0, basements below 0), counts by
      kind, option lists, a leading count in free text. Structured patterns are tried first, even in a
      column Part 1 called free text (a floor column with many values was called text, and the leading-count
      rule latched onto 'N out')
- [x] Step 4: fit on training rows only (fit_recipe reads nothing else), apply to all, replay from JSON.
      Two leak checks on training rows: one column alone predicting the target (at least 99.5%; a refund
      flag that mirrors churn, which Part 1 missed because it only checks columns with 3+ values), and a
      column that times/divided by another reproduces the target (r at least 0.98 on the log scale).
      A target with a date column splits by time even when Part 1 named no time column (not birth dates)
- [x] Step 5: `analyst/features_output.py` (features.parquet with target and train/test part, recipe.json,
      features.json with a checked schema); `python -m analyst features <file>`; Analyst Studio step 6
      'Features' with a columns-to-features map
- [x] Dev results: every line 100% (columns 24/24, values 16/16, never 9/9, leak 1/1, fill 1/1, training-rows
      only 5/5, replay 5/5); 8 tests
- [x] The property file (187,531 rows, Parts 1, 2 and 4 in 227 s): floor number 100%, building height 99.97%,
      covered and open parking 100%, overlooking options 100%, BHK 99.51% of the cells that hold them.
      price_in_rupees (price per sqft) held out: times super_area it gives the price (r = 0.9999996)

## Final exam (rules written 2026-10-14, before the run; run once)
- `grade.py --suite features-holdout` once on the 2 holdout tables, never looked at while building
- Pass: every expected column present; never-features 100%; the planted leak held out; training-rows-only
  and replay 100%. Whatever comes out is written here as it is; a miss is fixed afterwards and checked on
  new cases, not by re-running the exam
- [x] Result, run once on 2026-10-14: expected columns 12/12, never-features 4/4, the derived leak held out
      1/1 (price per sqft x area = price), training-rows only 2/2, replay 2/2. **Passed.** Honestly: 2 tables
      is a small exam; the property file (187,531 rows) is the broader evidence

## Measured, with targets set now
- Planted cases: every expected feature present with the right values (100%)
- Leakage: changing every held-out row changes no fitted value (100%); the planted leak, ids, free text
  and personal info never appear as features (100%)
- Replay: the saved recipe rebuilds byte-identical features from the cleaned table (100%)
- The property file: floor, building height, covered and open parking, BHK and the overlooking options
  extracted for at least 99% of the cells that hold them
- Final exam: held-out generated cases, run once, rules written first

---

# Toolbox — what we may add, and when (decided 2026-10-14)
Rule: a tool is installed into the project's .venv only when a part needs it, after measuring that it helps,
and with the owner's OK. Nothing is installed ahead of need.

| Tool | For | Decide at | Notes |
|---|---|---|---|
| scikit-learn | Part 5: training and fairly testing models | **installed 2026-10-15** (1.5.2, owner's OK) | in requirements.txt; local |
| Kaggle CLI | public datasets into external/ for testing and benchmarks | when wanted | the owner creates his own API token; data only comes in |
| LightGBM | faster boosted trees on CPU | Part 5 | installed 2026-10-17 as part of FLAML; not used by the analyst yet |
| FLAML 2.7.0 (+ LightGBM 4.7.0, XGBoost 2.1.4) | comparing our Part 5 with a standard automatic model search | **installed 2026-10-17** (owner's OK) | used only by tools/compare_flaml.py; no existing package changed |
| DuckDB / Polars | faster loading and grouping of huge files | if measured | today's slow parts were our own Python logic, not loading |
| Ollama (local AI) | nicer wording in the final report | Part 7 | stays on this computer |
| Free GPU (Kaggle notebooks, Colab) | heavy training: text/image models, TabPFN on big files | only when a task needs it | owner's OK 2026-10-16 for public data; a copy of anything sent stays in this folder for future training. Today's models are CPU models: a GPU would not speed them up |
| TabPFN (pre-trained model for tables) | small files (up to ~10k rows) | if measured | large download |

---

# Part 5 (modelling) — definition of done
Written 2026-10-15, before building. Research: docs/research/notes/modelling.md. Input: Part 4's feature
table, recipe and split (training / held-out rows), and the target. Output: the chosen model, its honest
score against a baseline, what drives it, and a function that predicts new rows (recipe + model).

## Rules (decided now; the owner can overrule any of them)
1. The held-out rows are scored once, for the chosen model only; choosing uses 5-fold cross-validation on
   training rows (forward-chaining folds when the split was by time)
2. Candidates fixed now: baseline (mean / most common class), regularised linear (ridge / logistic),
   random forest (300 trees), histogram gradient boosting (2 fixed settings). Seed fixed. No wide search.
   For a heavily skewed positive amount (99th percentile at least 10 times the median) the tree models are
   also tried on the log of the target. Choosing: regression by MAE, two classes by ROC AUC, more classes by
   balanced accuracy. Cross-validation uses at most 20,000 training rows (a fixed random sample) so a big
   file stays practical on this CPU; the chosen model is then trained on all training rows
3. The chosen model is the best by cross-validation; 'clearly better than the baseline' means better in all
   5 folds (1 chance in 32 by luck) or a paired 95% interval above zero; if not, the report says so plainly
4. Regression: MAE in the target's units (the headline), RMSE, R squared, and percentage error for amounts;
   classification: balanced accuracy (headline), ROC AUC, log loss. Every test number with a bootstrap 95%
   interval
5. R squared above 0.99 or AUC above 0.999 on held-out rows is flagged as a likely leak
6. What drives it: permutation importance on held-out rows, grouped back to the owner's columns
7. Saved: model.joblib, model.json (choice, scores, settings, why), predictions on held-out rows; a
   predict(new rows) that replays the Part 4 recipe then the model. Everything on this computer

## Steps
- [x] Step 1: `testdata/build_model_cases.py` -> `testdata/models/`: 5 dev and 2 holdout tables (a straight line, a
      wave with an interaction, unequal classes, pure noise, trend + season over time); the best possible score
      of each computed from how it was made. Grader `tools/model_grading.py`, `grade.py --suite models`
- [x] Step 2: `analyst/model.py`: 5-fold cross-validation on training rows only (forward-chaining for time), the
      fixed candidates, 'clearly better' = better in all 5 folds or a paired interval above zero
- [x] Step 3: the chosen model trained on all training rows, scored once on the held-out rows with bootstrap
      intervals; R squared above 0.99 or AUC above 0.999 flagged as a leak. Twins: held-out rows whose features
      equal a training row's are counted; if over 5% and the model is far better on them (half the error, or 10
      points), the headline uses the twin-free rows and says why
- [x] Step 4: importance by the owner's columns (all of a column's features shuffled together), shown only when
      the model beats the baseline, and only drops above twice their own wobble; model.joblib, model.json,
      predictions.csv; predict() replays recipe + model on new rows
- [x] Step 5: Analyst Studio step 7 'Model'; `python -m analyst model <file>`
- [x] Found while building, and fixed at the source:
      - Part 1 suggested removing 'exact duplicates' even without an ID: on the classes case that deleted 814 of
        2,000 rows (41%) of real, different people. Now: with an ID, or rows that match even in free text, repeats
        are copies (suggest remove); otherwise they are probably different records that happen to match (suggest keep)
      - a named row number ('Index', 'Sr No') hid repeats: the owner's property file has 119,339 rows (64%) that
        repeat another apart from 'Index'; the model's 'typical miss of 0.01%' came from those twins. Part 1 now
        recognises a named row number and looks for repeats without it
      - Part 4 dates also give the season as a point on a circle (sine/cosine of the day of the year), so a
        straight-line model can follow a yearly cycle; trees can't carry a trend forward, a line can
- [x] Dev results (`grade.py --suite models`): near best 4/4 (straight line 0.924 of 0.931, wave 0.949 of 0.969,
      classes 0.735 of 0.748, over time 0.840 of 0.832), baseline call 5/5 (noise called noise), held-out rows
      untouched 5/5, no false leak 5/5; 8 tests. Titanic: balanced accuracy 0.805 (0.743-0.864), AUC 0.87;
      drivers sex, class, fare, age
- [x] Checked after: 646 tests; dev, table, goals, clean, raha, raha-check, features, explore at or above baseline
- [x] The property file (owner's, 187,531 rows): before removing repeats the score was flattered by twins
      ('typical miss 0.01%'). With the 119,339 repeats removed (68,192 distinct listings; 54,554 train, 13,638
      unseen): gradient boosting on the log of the price, typical miss 19% (18.6-19.4%), average miss Rs 30.6 L
      against Rs 78.1 L for guessing the average; R squared 0.07 (0.02-0.79), dragged by a few Rs 10-40 Cr
      flats. Drivers: location 31%, super area 19%, carpet area 19%, BHK from the title 13%, floor 6%.
      It took 1,772 s end to end on this CPU: too slow; the next thing worth fixing
- [x] After Part 5 (2026-10-16): a number target that stands for groups was treated as an amount (a 0/1/2 plant
      type predicted as 1.4). Now Part 1's meaning decides: categories, and code-like numbers with at most 20
      repeated values, are predicted as classes; ordered levels (a 1-5 rating) and counts stay numbers, since
      being off by one level is smaller than being off by three. 4 tests

## Final exam (rules written 2026-10-15, before the run; run once)
- `grade.py --suite models-holdout` once on the 2 holdout tables, never looked at while building
- Pass: held-out R squared / AUC at least 90% of the best possible on both; both called better than the
  baseline; held-out rows untouched; no false leak. Written here as it comes out; a miss is fixed afterwards and
  checked on new cases, not by re-running the exam
- [x] Result, run once on 2026-10-15: near best 2/2, baseline call 2/2, held-out rows untouched 2/2, no false
      leak 2/2. **Passed.** Honestly: 2 tables is a small exam; Titanic and the property file are the broader evidence

## Measured, with targets set now
- Signal cases: the chosen model reaches at least 90% of the best possible score (R squared or AUC)
- Noise case: reported as no better than the baseline (100%)
- Held-out rows never touched before the final score (a test that changes them and checks the choice)
- Titanic: held-out balanced accuracy in the published range for this dataset (about 0.75-0.85)
- The property file: the error on held-out rows, in rupees and percent, reported with its interval
- Final exam: held-out generated cases, run once, rules written first

---

# Speed on big files (2026-10-15, the owner's request)
Measured on the property file (187,531 rows; Parts 1, 2, 4 and 5) before changing anything:
read+understand 124 s, clean 174 s, features 83 s, model 1,298 s (random forests 753 s of it): ~28 min.
- [x] Recording 119,339 removed duplicate rows one row lookup at a time took 169 s; one table operation now
- [x] Edit distance for typos computed only in the band that can stay under the limit: 7.5x faster on 60-character
      text, identical to the full version on 40,000 random pairs (kept as a test)
- [x] Random forests: 200 trees, half the features per split, leaves of 3: 2.9x faster for a 1.5-3% higher error
      on the property file, where the forest was not the winner anyway; models suite still 100%
- [x] Analyst Studio keeps the last 3 results (same file unchanged on disk, same sheet, same answers): moving
      between Findings, Features and Model no longer reads and cleans the file again; a clock in the busy box
- [x] After: read+understand 113 s, clean 96 s, features 68 s, model 676 s: ~16 min end to end, and each step
      once per set of answers in the Studio. 648 tests; dev, table, goals, clean, raha, raha-check, features,
      explore, models all at or above baseline
- [ ] Still slow: the model step (~11 min) on 68,000 rows on this CPU. Next candidates, to be measured first: skip the
      random forest above some size (it never won on big data here), or LightGBM (the toolbox rule: only if measured)

---

# Part 6 (review) — definition of done
Written 2026-10-16, before building. A second pair of eyes, like a senior analyst checking a junior's work
before anyone trusts it. Input: everything Parts 1-5 produced (intake, cleaning, findings, features, model).
Output: a list of checks, each pass / caution / problem in plain words with its number, and one overall
verdict: **ready to use**, **use with care**, or **don't use yet**. Review changes nothing; it only reports.
No new tools: scikit-learn and scipy are enough.

## Rules (decided now; the owner can overrule any of them)
1. Every check has a fixed bar written here before building, and says what it measured and on how many rows
2. Checks only look at training rows and the once-scored held-out predictions; nothing is re-tuned on held-out rows
3. 'Problem' only when the evidence is clear (an interval, not one number); otherwise 'caution' or 'pass'
4. Overall verdict: any problem -> don't use yet; any caution -> use with care; else ready to use
5. On tables with a real signal and nothing planted, the review raises a problem on at most 5% of them
   (false alarms). Pure noise is a planted problem: 'not better than guessing' must be raised there

## The checks
- Not better than guessing: the model was not clearly better than the baseline (Part 5's own rule) -> problem
- Leak: Part 4 left out a leak, or Part 5 flagged a near-perfect score -> caution, with the column named
- Unseen rows unlike training rows: a model trained to tell training rows from held-out rows (AUC over 0.70,
  interval above it) -> caution; the score may not hold on new data. Expected when the split is by time; then
  the columns that changed most are named
- Weak spots: for each category column, the error in each group of 30+ held-out rows; a group whose error is
  clearly worse (interval) than the rest, by at least 1.5 times -> caution, naming the group
- Size of the miss grows with the value (regression): the error in the top 10% of actual values vs the rest ->
  caution when 2 times or more, so the owner knows where it is weak (the expensive flats)
- Impossible predictions: a count or amount predicted below zero, or a share outside 0-100% -> caution, how many
- Chances that don't match reality (classification): predicted chance vs how often it happened, in 10 bins;
  off by more than 10 points on average -> caution
- A simpler model is as good: the straight-line model's cross-validated score within the chosen one's interval
  -> note: prefer the simpler one (easier to explain, less to go wrong)
- Unsteady: the chosen model's score varies a lot across the 5 folds (spread more than a quarter of its gain over
  the baseline) -> caution. (After the exam: a note, see below)
- Drivers agree with the findings: a column Part 3 found strongly related to the outcome but with no importance
  in the model, or the reverse -> note, both named (not a problem: other columns may carry the same information)
- Few rows: under 200 training rows or under 50 held-out rows -> caution
- Cleaning left a lot unsure: proposals left unanswered or flags on the target column -> note with the count

## Steps
- [x] Step 1: `testdata/build_review_cases.py` -> `testdata/review/`: 10 dev and 6 holdout tables, each with one
      planted problem (drift between training and unseen rows, a group where the model fails, errors growing with
      value, negative predictions, wrong chances, noise, too few rows) and clean tables with none; the expected
      checks written with each. Grader `tools/review_grading.py`, `grade.py --suite review`; false alarms on many
      clean tables: `tools/review_noise.py`
- [x] Step 2: `analyst/review.py` review_modelled(m, explored) -> Reviewed(checks, verdict); each check a small
      function. Decided while building, before the exam:
      - weak groups, for classes: a group whose answers sit nearer 50/50 always has more wrong picks, so a raw
        error comparison called a fine group weak (m03: plan = basic, 1.7x). Classes are judged by ranking skill
        (AUC) inside the group against the rest, bootstrap, gap at least 0.10; numbers by the miss (rank test,
        ratio of medians at least 1.5). Both under the 5% false discovery rate across all groups
      - misses growing with the value are compared by the predicted value, not the actual one (choosing rows by
        their actual value picks rows with big misses by construction)
      - drift on a time split leaves out the date column's own features (they always tell later from earlier)
- [x] Found by the review in Part 5, fixed there (after Part 5's exam, so marked): the classifiers weighted the
      rarer answer more ('balanced'), which made their chances wrong: on the 20%-leave case, chances were 20
      points too high. Now no weights; the answer is picked by its chance relative to how common it is in
      training, so rare answers are still found and the chances are real. Chances off by 3 points (was 20).
      Titanic: balanced accuracy 0.810 (was 0.805), AUC 0.878 (was 0.87). models suite: see below
- [x] Step 3: review.json saved with the rest; `python -m analyst review <file>`
- [x] Step 4: Analyst Studio step 8 'Review': the verdict on top with counts, flagged checks as cards titled by
      what is wrong (a bar chart of the miss by group, chances against what happened, columns that differ), the
      passed checks folded away. Checked in the browser on r05 and r08: no console errors
- [x] Step 5, Titanic: ready to use (10 checks); notes: a straight-line model does about as well as the forest;
      the findings link parch and embarked to survival but the model barely uses them
- [x] Step 5, the property file (owner's, 68,192 distinct listings; 1,527 s on a slow day, review itself 121 s):
      **use with care**.
      - a group where it does badly: Nagpur (miss 1.8x the rest's, as a share of the price, 59 rows) and Navi
        Mumbai (1.5x, 65 rows), out of 85 location groups compared
      - bigger misses for bigger values: above Rs 1.89 Cr predicted, the miss is Rs 1.08 Cr against Rs 22 L
        (4.9x); as a share of the price 21% against 19%. The 'off by Rs 30.6 L on average' headline hides this
      - passed: no drift (told apart 58%: unseen-only societies get frequency 0, a small effect of fitting the
        encoding on training rows), no negative prices, steady, enough rows; price_in_rupees already left out
      - note that found a **Part 3 flaw**: the model leans on super_area and carpet_area, but Part 3 reported no
        link between area and price (Pearson r 0.0004 and -0.0002, then 'comes from a few extreme rows').
        Pearson's r is swamped by a few huge areas (typos in the millions of sq ft); a rank measure (Spearman,
        already computed but not used to decide) would see it. To fix in Part 3 next, with its own checks
- [x] Found by running a study: one false-alarm run stalled for 45 minutes on its first table while the machine
      was slow (gradient boosting 5-7 s on 1,190 rows); the study now prints one line per table

## Final exam (rules written now, before building; run once)
- `grade.py --suite review-holdout` once on holdout tables never looked at while building
- Pass: every planted problem found (as caution or problem) and no problem raised on the clean tables; written
  here as it comes out; a miss is fixed afterwards and checked on new cases, not by re-running the exam
- [x] Result, run once on 2026-10-16: found 4/5, no false problem 6/6, no false caution 6/6, verdict 5/6.
      **Failed** on one case: h3 (online orders grow from 10% to 80% of rows over time; split by time) came out
      'ready to use': the drift check passed it. Caught: the weak branch (classes, by ranking skill), growing
      misses, noise ('don't use yet'), negative predictions; the clean table raised nothing

## Part 6, after its exam (fixes marked as such; checked on new cases, never by re-running the exam)
- [x] Why h3 was missed: online orders went from 39% of the training rows to 75% of the unseen rows, but one
      yes/no column can only be told apart row by row about 66-68% of the time, under the model-based bar (0.70).
      Added, per column in its own values: a category whose share moves by 20 points or more, or a number whose
      median moves by half its training IQR or more, each clearly more than chance (5% false discovery rate
      across columns). Said in words: 'mode = UPI went from 15% of the rows to 74%'
- [x] Found while checking that fix on new cases: a group's miss was compared as a share of the value for
      amounts, so a cheaper group (UPI payments) looked 1.5x worse for the same Rs 60 miss. Now each unseen row's
      miss is divided by how much the outcome varies within its own group (training rows): is the model worse
      at telling rows apart inside this group than inside the others? Scale no longer decides
- [x] New dev cases, written after the miss and before running them: r11 (UPI grows from 15% to 75%), r12 (the
      typical age rises by 10 years), r13 (split by time, nothing drifts)
- [x] Found on r06 with the new group rule: villas (twice the price) are missed by the same share of their price
      as flats, but against their own spread looked 1.5x worse. For amounts a group is now weak only if it is
      weak both ways (against its own spread and as a share of the value); stricter, so it only removes flags
- [x] Found by the false-alarm study: 'unsteady' was a caution on 6 of the first 30 clean tables (20%): on small
      or noisy tables the score always moves between the 5 samples. Now a note; whether the gain is real is
      already settled by 'better than guessing'

## Measured, with targets set now
- Planted problems found: 100% on dev, all on holdout
- False alarms: 'problem' on at most 5% of 200 clean tables with a real signal (as Part 3's noise test)
- Time: the review adds under 10% to the model step on the property file
- [x] False alarms (`tools/review_noise.py`, clean tables with a real signal, random split): **62 tables, not the
      200 planned** — the machine was slow that day (one table 80-250 s even on 3 workers), so the run was stopped
      after 4 hours; every table is an independent draw, so the 62 are a fair sample. 'Problem' on 0 (bar: at most
      5%). Cautions under the final rules: 1 of 62 (1.6%): a random forest's chances, which really are pulled
      towards 50/50. (Run before the last two group-rule changes, which only remove flags: no group caution came
      up anyway; and before 'unsteady' became a note: it had 8 cautions)
- [ ] Time on the property file: the review took 121 s and 204 s on two runs, against 980 s and 794 s for
      features and model (12% and 26%). **Over the 10% target**: the drift model on 10,000 rows and the group
      comparisons over 85 locations are most of it. Written down as it is; to speed up later if it matters

## Part 6 status
- [x] **Part 6 built; exam failed on 1 of 5 planted problems, fixed after and checked on new cases.** Final dev
      run (13 tables, after all fixes): found 9/9, no false problem 13/13, no false caution 13/13, verdict 13/13
      (saved as the review baseline). False alarms: 'problem' on 0 of 62 clean tables. 664 tests pass
- [x] The property file under the final rules: **use with care** — Nagpur (1.8x worse, both as a share of the
      price and against Nagpur's own spread) and Navi Mumbai (1.5x); misses 4.9x bigger in rupees above Rs 1.89 Cr
      predicted, the same as a share. Its notes found the Part 3 area/price flaw (next)
- Holdout cases h1-h6 are now spent: they are no longer unseen

---

# Part 3, after Part 6: a few extreme values must not hide a link (written 2026-10-17, before building)
Found by Part 6 on the owner's property file: the model leans on area, but Part 3 reported no link between area
and price (Pearson r 0.0004), and bathrooms/balconies against price were held back as 'a few extreme rows'.
Pearson's r and averages are swamped when a handful of values are huge (areas typed in the millions of sq ft,
Rs 40 Cr flats). The standard answer, in every statistics textbook: compare ranks, and medians, not raw values.

## Rule (decided now; the owner can overrule it)
- A number column is **heavy-tailed** when it has at least 20 different values and its most extreme 1% of
  values (furthest from the median) carry more than half of its spread (sum of squared distances from the mean).
  On normal data that 1% carries about 10%; on the property file's areas, almost all of it
- Two numbers, either heavy-tailed: the measure is Spearman's rho (ranks), with its 95% interval and test; Pearson's
  r is kept alongside. The extreme-rows and third-column checks use ranks too
- Groups against a heavy-tailed number: the test is on ranks (Mann-Whitney / Kruskal-Wallis), the size is eta
  squared on ranks (same 'small' bar, 0.01), groups are compared by their middle value (median), the gap is between
  medians with a bootstrap interval; the Simpson check uses ranks
- Said in words: 'compared by rank, because a few very large values would swamp the average'
- Nothing changes for columns that are not heavy-tailed

## Checks before it counts as done
- [x] Tests: a planted link hidden by a few huge typos is found (rank 0.6+ where r < 0.1); a table with no link still
      reports nothing; groups with 30 absurd prices in the cheaper group are still ordered right by median
- [x] Explore suite (dev): 100% on every line, the traps included (the one-point trap is now held back as 'only a few
      extreme rows make it look linked: compared by rank, there is no clear link')
- [ ] Noise test, seed 7 (the usual 200 tables): 11 reported something, **5.5%, over the 5% bar** (before this fix: 9,
      4.5%). The 2 extra are both rank findings on skewed columns that crossed the heavy-tail rule. The rank test is
      exact on noise; the old measure's extra checks used to block a few more. Decided before looking further: one
      fresh set of 200 tables (seed 8), run once; the combined 400-table rate is the evidence, whatever it is
- [x] Seed 8: 9 of 200 (4.5%). **Combined: 20 of 400 = 5.0%, at the bar.** Honestly: right at the limit, where the
      design puts it (a 5% false discovery rate per table); the old measure sat a little under it only because its
      extra checks blocked some
- [x] Titanic's published figures still exact (all 891 rows: no column is heavy-tailed there). Corrected later the
      same day: with a prediction goal Part 3 explores only the 713 training rows, and there fare **is** heavy-tailed,
      so fare against survival is compared by median (26.0 against 10.5). My first note here said no Titanic column
      switches; that was checked on all rows only
- [x] The property file: **super area and price, rank 0.78; carpet area, 0.70** (r was 0.00 for both), reported.
      Balconies, view, new vs resale and furnishing against price reported by median. Bathrooms were first held back
      as 'without the most extreme 522 rows it is not there', which was false: the link stays, only the top group
      moved from 10 bathrooms to 6. With several groups on ranks, the check now asks whether the link survives
      (still clear and big enough), not whether the same group stays on top. Bathrooms then reported; the explore
      suite and both noise sets unchanged (11 and 9 tables)

---

# Comparison with a standard tool: FLAML (written 2026-10-17, before running)
The owner's idea: learn what leading tools do, measure the gap, build our own version of the ideas that matter.
FLAML 2.7.0 (Microsoft's free automatic model search; with LightGBM 4.7.0 and XGBoost 2.1.4) installed with his OK,
used only by `tools/compare_flaml.py`, not by the analyst. Everything stays on this computer.

## Rules (fair to both)
- Same input: Part 4's feature table, the same training rows and the same held-out rows. FLAML picks its model by
  5-fold cross-validation on the training rows only, like ours; held-out rows are scored once, for both
- FLAML optimises the same thing ours picks by: MAE (numbers), ROC AUC (two classes). Its answers are picked the
  same way as ours (chance against how common each answer is), so balanced accuracy compares like with like
- Time: FLAML gets about as long as our model step took on that file (measured in the same run), at least 60 s
- Files: the 5 dev model cases (their best possible score is known), Titanic, the property file
- Verdict per file: **a gap worth closing** when FLAML's held-out error is lower by 5% or more (AUC: higher by 0.01
  or more) and a paired bootstrap interval of the difference excludes zero; otherwise **ours holds up**
- Then: what FLAML chose (model and settings), and what idea we take from it, in our own words

## Results (run once, 2026-10-17; results/compare_flaml.json)
| File | Ours (held-out) | FLAML (held-out) | Verdict |
|---|---|---|---|
| m01 straight line | ridge, MAE 0.805 | extra trees, 0.829 | ours holds up |
| m02 wave + interaction | gradient boosting, MAE 0.466 | tuned LightGBM, 0.427 (8.4% lower; interval excludes 0) | **a gap worth closing** |
| m03 unequal classes | logistic, AUC 0.738 | XGBoost, 0.716 | ours holds up (ours better, interval excludes 0) |
| m04 noise | ridge, MAE 7.88 | XGBoost, 7.91 | ours holds up (both = guessing) |
| m05 trend + season, split by time | ridge, MAE 6.25 | XGBoost, 22.5 | ours holds up (trees can't carry a trend forward; our season features + a line can) |
| Titanic | random forest, AUC 0.878, balanced 81.0% | LightGBM, 0.879, 81.3% | ours holds up (a tie) |
| Property file | boosting on log price, MAE Rs 30.6 L, typical miss 19% | LightGBM on raw price, Rs 48.3 L, 31% | ours holds up (ours 37% lower error) |
Honestly: FLAML had about as long as ours took (60-240 s); with much longer it could do better on the big file,
and it optimised the raw price where ours also tries the log of it, the idea that wins on prices.
- What FLAML does that we don't: it **searches the settings** of boosted trees (number of rounds, learning rate,
  leaf size) instead of trying two fixed settings; on m02 it chose 309 rounds at a learning rate of 0.019 and 19
  leaves. The idea, in our words: let boosting find how many rounds it needs (stop when the training rows' own
  check stops improving) and try a few leaf sizes. Not built yet: to be measured first on all model cases
- What we do that it doesn't: the log of skewed amounts, season features with a straight line for time, and
  answers picked by chance against how common they are

## Measuring FLAML's idea in our own words (rules written 2026-10-17, before measuring)
Idea: let boosting find how many rounds it needs (stop when a part of the training rows held aside stops
improving) and try two tree sizes, instead of two fixed settings. Two candidates added to Part 5's fixed list:
- 'gradient boosting, finds its own rounds': learning rate 0.03, up to 2,000 rounds, early stopping (15% of the
  training rows, 30 rounds without gain), 31 leaves, at least 10 rows a leaf
- the same with 15 leaves
(on skewed amounts, both also on the log of the target, as the others are)
**Kept only if all hold:** on m02 the held-out error closes at least half the gap to FLAML (MAE 0.447 or lower);
no dev model case gets worse by more than 2%; the property file's held-out error is not worse; its model step
takes at most 25% longer. Otherwise not added, and written down here.

---

# Part 7 (report) — definition of done
Written 2026-10-17, before building. Input: what Parts 1-6 produced (intake, cleaning, findings, features, model,
review). Output: one report a person can read without the Studio, and share: **report.html** (one file, works
offline, prints well) and **report.md** (plain text). Nothing new is analysed here: the report only says, in order
and in plain words, what the parts found. No AI writes it: every sentence is built from the parts' own numbers.

## Rules (decided now; the owner can overrule any of them)
1. Every number in the report comes from a part's record, and the report keeps where (a test checks each one)
2. The order an analyst's report has:
   1. **The answer**: 3-5 sentences on the goal: the clearest findings, the model in one line, the review's verdict
   2. **The data**: what the file is, rows and columns, what one row is, the period it covers
   3. **What was done to it**: values fixed, rows removed and why, decisions taken, questions left open
   4. **What goes with what**: findings about the goal first, each with its numbers and its caveats; how many
      comparisons were run, how many held back and why (counted)
   5. **The model** (when there is an outcome): how far off it is, against guessing; what drives it
   6. **Can you trust it**: the review's verdict and every caution, in plain words
   7. **Limits and next steps**: what this can't tell (cause and effect, unless a randomised experiment), open
      questions, what would make it better
3. Honesty: 'caused' only for a randomised experiment (Part 3's rule); a model that is not better than guessing
   says so in the first section; every Part 6 caution or problem appears in the first section too
4. Plain words; money in Rs lakh / crore; a technical term only with its meaning next to it
5. Missing parts are said, not hidden: no outcome chosen -> no model sections, and the report says why
6. Studio step 'Report' shows it with a download button; `python -m analyst report <file>`; saved with the rest.
   Everything on this computer

## Steps
- [x] Step 1: `analyst/report.py`: build_report(records) -> Report (sections of statements, each statement with its
      sources: a part, a path in its record, how it is shown); to_markdown, to_html (inline styles, a bar chart of
      what the predictions lean on, no links out, dark mode, prints well). The cleaning and model records became
      functions (cleaning_record, model_record) so the saved files and the report read the same thing
- [x] Step 2: tests/test_report.py (8): every number traced, and a planted wrong number or an unsourced one is
      caught; no cause words in claims outside an experiment (Part 3's 'so a few values drive it' was reworded:
      'drive' is kept for cause); every caution in the answer; 'not better than guessing' in the answer; the
      experiment may say 'caused'; no outcome said plainly; one offline HTML file and markdown; the command
- [x] Titanic read by hand: found and fixed a sentence with the rank note in its middle, the model section repeating
      the headline (now the ranking skill, 0.88), and my own wrong note in Part 3's section (see there)
- [x] Step 3: CLI `report`; report.html and report.md saved with the rest; Studio step 9 'Report' (checked in the
      browser: no console errors). Two sentences made clearer after reading it there
- [x] Step 4 (`tools/report_all.py`): 61 reports (explore, features, models, review tables, dev and spent holdout, and
      the cleaning files with no outcome): **61 of 61 pass every check** on the final code (every number traces, no
      cause words in claims outside the experiment, every caution and 'not better than guessing' in the answer)
- [x] Step 5, Titanic: read by hand (fixes above). The property file, read by hand; found and fixed:
      - the answer led with 'amount goes with price_in_rupees': a column Part 4 left out as giving the answer away
        (price per sq ft). Such findings are now never in the answer, and listed last with a note saying why
      - money was written two ways (Rs 5,15,00,000 and Rs 30.64 L): lakh / crore everywhere now, Part 3 included
      - the 119,339 removed repeats were missing from 'What was done to it' (the record keeps them as a list)
      - the command crashed printing the rupee sign into a pipe (cp1252) after saving; every command now writes
        UTF-8 into pipes and never crashes on a console (a test reproduces the old crash)
      Its answer now: area goes with price (rank 0.78 and 0.70), 10 bathrooms Rs 5.15 Cr against Rs 25.80 L, the
      model's miss of Rs 30.64 L (19%), use with care: Nagpur and Navi Mumbai; bigger misses above Rs 1.89 Cr
      Known small gap, left for the owner's reading: a column left out as a leak is now not mentioned anywhere when
      it falls past the 8 findings shown

## Final exam (rules written now)
- Automatic: Step 4's checks on every file, 100% (a single untraceable number fails it)
- **The owner reads the two reports (Titanic and his property file)** and marks anything wrong, unclear or missing
  with the Feedback button. Done when his notes are answered
- [x] Automatic part: 61 of 61 (above). 679 tests pass
- [ ] The owner's reading: waiting for him. Reports: output/clean/titanic_train.csv.7d118fef/report.html and
      output/clean/house_prices.csv.ed1e6a1a/report.html (both made from the final code)
- [x] Measured 2026-10-17, stopped once the bar was settled: the two new candidates were **never chosen** on the dev
      cases (cross-validation preferred the existing models every time), so held-out errors stayed exactly the same
      (m02: 0.466, the bar was 0.447), while the model step took 4-110% longer (m01 186 s -> 393 s, m02 120 -> 152,
      m03 53 -> 85, m04 46 -> 50; other jobs were running, so the times are rough). **Not added.** FLAML's 8% on m02
      came from more than 'find the rounds': its LightGBM search also tunes leaf sizes, row limits and penalties
      together. Not worth chasing now: on the owner's real files ours already does as well or better.
      `tools/measure_boosting.py` kept for a later try

## Independent check of the property report (2026-10-17, the owner asked "how do I know it's legit?")
Recomputed with plain pandas from the original CSV and the saved outputs, **without the analyst's code** (own
readers for '42 Lac' and '1300 sqft'):
- [x] Rows 187,531; after removing exact repeats ignoring Index, 68,192 left and 119,339 removed: **exact**
- [x] Area against price, rank correlation: super area 0.79 (report 0.78), carpet area 0.69 (0.70), on the sqft
      rows only; ordinary r 0.01 for carpet area, where values like 709,222 sq ft swamp it: **matches**
- [x] All 65,255 'Lac / Cr' amounts in changes.csv re-read with my own reader: **0 disagree**
- [x] Model, from predictions.csv: average miss Rs 30.64 L, typical miss 19.0%, half the unseen flats within 19%;
      Nagpur 1.77x and Navi Mumbai 1.50x the typical miss elsewhere; top 10% of predictions 4.9x (Rs 1.08 Cr against
      Rs 22.04 L): **exact**
- [x] Titanic, all rows: women 74.2%, men 18.9% survived (published about 74% / 19%; report on training rows 73% / 20%)
- [x] **Found a real problem:** 'bathroom 10: Rs 5.15 Cr'. The file has 12 flats with exactly 10 bathrooms and 33
      with '> 10'; cleaning keeps '> 10' as the bound 10 (flagged), so the group called '10' was mostly mansions with
      more. Exactly 10: Rs 2.75 Cr; '> 10': Rs 6.5 Cr. The report's Rs 5.15 Cr is right arithmetic (median of 32 such
      flats in the training rows, ranging Rs 0.1-80 Cr) but the label hid what the group was. Fixed in Part 3:
      compared as groups, an open-ended value reads '10 or more' (test added; no test file has open-ended values,
      so the 61 report checks and the explore suite are unaffected: explore still 100%)
