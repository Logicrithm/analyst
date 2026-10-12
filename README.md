# analyst

An AI system that works like a real data analyst, built one part at a time.
Different models handle different jobs; code does the measuring.

## Parts

| Part | What it does | Status |
|---|---|---|
| 1. Pre-analysis | Works out what the data is before any analysis: file, columns, grain, goal | done |
| 2. Cleaning | Formats, missing codes and types fixed; typos, conflicts and impossible values proposed and applied only with your yes; every change logged | done |
| 3. Exploration | | not started |
| 4. Features | | not started |
| 5. Modelling | | not started |
| 6. Review | | not started |
| 7. Report | | not started |

The design for Part 1 comes from [docs/research/stage0-pre-analysis-research.md](docs/research/stage0-pre-analysis-research.md):
code measures, the AI only names and ranks (and code can overrule it), and the
person is asked only what the data can't show.

## Using it (Part 1)

```
python -m analyst intake data.csv          # reads it, works out what it is, asks you a few questions
python -m analyst intake data.csv --defaults   # no questions; every suggestion kept and marked "not confirmed"
python tools/show.py data.csv              # just print what it understood
python app/server.py                       # Analyst Studio: try Parts 1 and 2 in your browser (127.0.0.1:8765)
python -m analyst clean data.csv           # Part 1, then cleaning: asks, cleans, writes output/clean/<file>/
python -m analyst clean data.csv --defaults   # no questions: nothing judged is changed
```

The result is one intake record per file in `output/intake/`; its fixed schema is in
[docs/INTAKE.md](docs/INTAKE.md). Nothing leaves this computer.

## Reading a file (Part 1, Step 2)

```python
from analyst.read import read_file
res = read_file("data.csv")
res.format, res.encoding, res.dialect, res.table, res.flags   # what it found
res.guesses                                                   # every decision, with confidence and evidence
res.frame                                                     # the table, all cells as text
read_file("book.xlsx", sheet="Data")                          # Excel: choose the sheet yourself
```

Scores: `python tools/grade.py --suite dev|pollock|wrangling` (see DONE.md).

## Setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest
.venv/Scripts/python tools/fetch_benchmarks.py   # public benchmarks into external/
```

## Test data

`testdata/` holds 32 generated files, each hiding a known trap, plus 2 real
datasets already on this machine (Titanic, and a 630,000-row irrigation file).
The correct answers are in `testdata/expected/` and `testdata/expected_real/`.
See [testdata/CASES.md](testdata/CASES.md). Rebuild with `python testdata/build_cases.py`.

Three kinds of case: **dev** (build against it), **holdout** (don't look until
the end of Part 1) and **real** (the final exam).
