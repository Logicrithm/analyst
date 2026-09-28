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

## Step 3 — understand the columns
- [ ] Storage type correct for every column in every test file
- [ ] Missing-value codes found in file 09
- [ ] Semantic label correct for at least 90% of columns; every miss is written down with a reason
- [ ] Code can overrule an AI label that the numbers contradict

## Step 4 — understand the whole table
- [ ] Key correct for every file
- [ ] Dataset kind correct for every file
- [ ] Every expected flag is raised, and no unexpected ones

## Step 5 — ask the person
- [ ] Fixed questions: goal, question type, which column to predict, may the data leave this machine
- [ ] Follow-up questions only for flagged items
- [ ] The goal is mapped to an analysis type (descriptive / diagnostic / predictive / prescriptive / causal)

## Step 6 — one summary file
- [ ] One intake record per dataset, with a fixed schema, that later parts read
- [ ] `python -m analyst intake <file>` runs end to end on all 21 test files
