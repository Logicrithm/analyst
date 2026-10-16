# Try Parts 1 to 6 yourself

Everything runs on this computer; nothing is sent anywhere. Open a terminal and go to the project
folder first:

    cd D:/projects/analyst

Use any table file of your own (CSV, Excel, JSON, Parquet), anywhere on the computer. Put the path in
quotes if it has spaces. The test files below each hide a known problem, so you can see whether it is
caught.

## The easy way: Analyst Studio (a page in your browser)

    .venv/Scripts/python app/server.py

Then open http://127.0.0.1:8765 in your browser. Pick a test file (each says what it hides) or open any
file from your computer. Ten steps on the left:

1. **Overview** — the file in plain words (what it covers, its main numbers, how rows group, gaps), a few
   questions the data could answer (click one to make it your goal), and what was noticed.
2. **Columns** — every column explained; click one for its chart and details.
3. **Your answers** — grouped by what each answer changes: the cleaned table, how a column is
   understood, just a confirmation, or the analysis that comes next (your goal). Press *Apply my
   answers* and a green card says exactly what changed (with before → after examples), or that nothing
   in the table did because the answer is for the analysis.
4. **Cleaning** — the table before → after (each changed cell shows the old value crossed out above the
   new one; "Your file as it was" shows the original), each fix waiting for your yes with what it would
   change, what happened to the rows (with the rows taken out), where in each column values changed,
   and every fix with an example.
5. **Findings** — what goes with what (Part 3). Your goal decides what is compared; every comparison is
   counted and checked (extreme rows, groups that reverse it, a third column that explains it away)
   before it is shown. Held-back results are listed with the reason. A chart for each.
6. **Features** — your columns turned into numbers a model can learn from (Part 4): a map of each column
   and what it became, or why it was left out (ids, free text, personal info, and anything that gives the
   answer away). Choose what to predict in "Your answers" first.
7. **Model** — models learn to predict your outcome (Part 5), tested once on rows they never saw, against
   simply guessing; what drives the predictions.
8. **Review** — a second pair of eyes before you trust the model (Part 6): one verdict (ready to use / use
   with care / don't use yet), then each check that needs a look, with a chart.
9. **Download** — writes the same files as the commands below, plus exploration.json, features.parquet,
   recipe.json, features.json, the model and review.json.
10. **Your feedback** — the notes you saved for this file.

The page talks only to this computer; files you open from elsewhere are copied into output/uploads/.
Stop it with Ctrl+C in the terminal.

Feedback: the Feedback button at the top, or the small speech-bubble next to a note, a column (in its
details), a fix, a decision or a question. Choose "Looks right", "Something's wrong" or "An idea" and say
what you expected; it is saved with what the app showed you. Step 10 lists your notes for that file.
Everything stays in the project folder: notes in output/feedback/feedback.jsonl, a log of every file you
opened in output/checked/log.jsonl, and a copy of files opened from outside the project in
output/checked/files/ (so the same version can be checked later). `python tools/feedback_report.py`
prints it all, grouped by file.

The same, from the terminal:

## Part 1 — does it understand the file?

    .venv/Scripts/python tools/show.py "path/to/your file.csv"

Prints, in plain words, what it understood: format, separator, header row, every column's type and
meaning, what one row is, the key, the kind of data, likely target, warnings. Nothing is saved.

    .venv/Scripts/python -m analyst intake "path/to/your file.csv"

The same, then asks you a few questions (your goal, what one row is, personal data...). Press Enter
to keep the suggestion in [brackets]. Saves a record in `output/intake/`.

Check: are the column types and meanings right? Is "one row per ..." right? Are the warnings real?
Did it ask anything silly, or miss something it should have asked?

Test files with a known catch (in `testdata/files/`):
- `03_indian_amounts.csv` — amounts like 1,23,456
- `07_report_with_title_rows.csv` — title lines above the table, a total row below
- `12_ambiguous_dates.csv` — 03/04/2025: is it March or April? It should ask
- `17_pii_customers.csv` — names, phones, Aadhaar, PAN: it should notice personal data
- your RBI files in `external/manual/`

## Part 2 — does it clean the file correctly?

    .venv/Scripts/python -m analyst clean "path/to/your file.csv"

Runs Part 1 (with its questions), cleans, then asks about fixes that need judgement (typos, values
that disagree, impossible values). Nothing is changed unless you say yes. Your file is never touched;
the result goes to `output/clean/<file name>.<code>/`:
- `table.csv` — the cleaned table (open it in Excel)
- `changes.csv` — every cell that changed: before, after and why (open it in Excel)
- `cleaning.json` — the full record

Add `--defaults` to skip all questions (no judgement fix is applied then).

Check: in `table.csv`, are numbers, dates and yes/no right? In `changes.csv`, is any change wrong?
Was anything right made wrong? Did it miss obvious mess?

Test files with a known catch (in `testdata/clean/files/`):
- `c01_money_formats.csv` — ₹1,23,456.50, Rs. 12,000, 12.5%, 24.9 kg
- `c03_dates_times.csv` — dates written four ways, times like 2:30 p.m.
- `c04_categories.csv` — 'delhi' / 'DELHI', and one typo 'Bangaluru' (it should ask)
- `c05_entity_conflicts.csv` — a pincode that says Chennai in one row and Pune in another (it should ask)
- `c06_impossible_values.csv` — ages of -4 and 207 (it should ask), a real 101-year-old (must stay)
- `c07_report_shape.csv` — zone names as section rows: they should become a column

## Telling me what you found

For each problem: the file, the column (or row), what it did, and what you expected. If a file is
private, describe the problem instead of sharing the file.

## Part 3 — what goes with what

    .venv/Scripts/python -m analyst explore "path/to/your file.csv"

Parts 1 and 2 (with their questions), then the findings in plain words, each with its numbers; the ones
about your goal that were held back are listed with the reason. Writes exploration.json next to the
cleaned files.

Test tables with planted findings and traps (in `testdata/explore/files/`, the answer in
`testdata/explore/expected/`):
- `d08_simpson.csv` — overall treatment B looks better, but A is better for small and for large stones
- `d09_one_point.csv` — one extreme row makes two unrelated columns look linked
- `d11_confounded.csv` — ice cream and drownings go together only through temperature
- `d06_experiment.csv` — a real randomised A/B test: only here may it say "caused"

## Part 4 — features for a model

    .venv/Scripts/python -m analyst features "path/to/your file.csv"

Parts 1 and 2 (with their questions; say what to predict), then each column's plan in words and the
features made. Writes features.parquet (with the outcome and which rows are training or test), recipe.json
(repeats the same features on new data) and features.json. Test tables: `testdata/features/files/`.

## Part 5 — a tested model

    .venv/Scripts/python -m analyst model "path/to/your file.csv"

Parts 1, 2 and 4, then several models compared on the training rows; the best is tested once on rows it
never saw. Writes model.joblib, model.json and predictions.csv. Test tables: `testdata/models/files/`.

## Part 6 — can you trust it?

    .venv/Scripts/python -m analyst review "path/to/your file.csv"

Everything above, then the review: the verdict and every check in plain words. Writes review.json.
Test tables, each hiding one problem (in `testdata/review/files/`, the answer in `testdata/review/expected/`):
- `r03_noise.csv` — nothing to learn: it must say "don't use yet"
- `r04_drift.csv` — later rows have higher incomes than any the model learned from
- `r05_weak_group.csv` — the model is much worse in one city
- `r08_chances_shift.csv` — the share of "yes" jumps in the latest period, so its chances are off
