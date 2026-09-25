# analyst

An AI system that works like a real data analyst, built one part at a time.
Different models handle different jobs; code does the measuring.

## Parts

| Part | What it does | Status |
|---|---|---|
| 1. Pre-analysis | Works out what the data is before any analysis: file, columns, grain, goal | **in progress** |
| 2. Cleaning | | not started |
| 3. Exploration | | not started |
| 4. Features | | not started |
| 5. Modelling | | not started |
| 6. Review | | not started |
| 7. Report | | not started |

The design for Part 1 comes from [docs/research/stage0-pre-analysis-research.md](docs/research/stage0-pre-analysis-research.md):
code measures, the AI only names and ranks (and code can overrule it), and the
person is asked only what the data can't show.

## Setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest
```

## Test data

`testdata/` holds 21 small files, each hiding one known trap, with the correct
answer for each in `testdata/expected/`. See [testdata/CASES.md](testdata/CASES.md).
Rebuild them with `python testdata/build_cases.py`.
