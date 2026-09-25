# Part 1 (pre-analysis) — definition of done

Written before building. Each box is checked by a test or by something you can see.

## Step 1 — test files
- [x] 21 files, each hiding one trap, covering CSV, TSV, Excel, JSON, JSONL and Parquet
- [x] The correct answer for every file is written in `testdata/expected/`
- [x] Tests prove each answer key is true of its file (`tests/test_cases.py`)
- [x] The generator is deterministic: re-running gives identical files

## Step 2 — read any file
- [ ] Every test file loads with the right format, encoding, delimiter, decimal mark and header row
- [ ] Nothing is guessed silently: every guess records its confidence and runner-up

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
