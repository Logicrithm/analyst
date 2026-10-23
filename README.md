# analyst

A data analyst that runs on your own computer. Give it a table (CSV, Excel, JSON, Parquet) and the column you
care about, and it writes the report a careful analyst would: what matters most, fair comparisons, whether the
outcome can be predicted, how far to trust it, and the limits. Code does every calculation; every number in the
report is traced back to a saved record. Nothing leaves the computer.

## What the report answers, in this order

1. **The answer** – the few things that matter most, in plain words, with the cautions.
2. **Is the data fit to use** – copies removed, rows with impossible values left out (a ₹1,400 Cr "flat", an area
   of a billion sqft), two columns that are two definitions of one thing.
3. **What matters most** – how much each column explains on its own (measured on rows it did not see), and the
   main groups compared: per unit of size when the outcome grows in step with size (price per sqft), otherwise
   at the same size with everything else held equal.
4. **Fair comparisons** – each kind compared at the same main group and size, next to the raw gap a simple
   comparison shows. A raw gap that mostly comes from something else is flagged (diamonds of the worst colour look
   85% dearer; at the same carat they are 30% cheaper).
5. **Can it be predicted** – the model against the best one-line rule a person would use (city rate × area), not
   just against guessing the average; R squared and the share of predictions within 20%.
6. **Can you trust it** – ten checks on the model, with a verdict.
7. **Limits and next steps**, then the details: every cleaning step and every two-column link tested.

## Sales data

When the table is a list of sales (a date, quantities or amounts, usually invoices, products, customers), the
Studio's **Insights** page and the report become a sales review instead: sales month by month, busy months,
whether prices changed for the same product, how much the top customers and products bring, where sales come
from, returns and mistyped orders, and the days the shop is closed. Cancellations written as `C536379` are read
as cancellations, not emptied. With one year of data it says growth can't be judged yet; with two it compares
the same months.

## Analyst Studio

`python app/server.py`, then open the address it prints. Open a file, say what you want to find out and which
column matters, and the **Insights** page answers first: click a finding on the left to see its chart, point at
any bar for numbers, click a month for its detail. Cleaning and questions are under "Check the cleaning";
findings, features, the model and its review are folded under **Advanced**. Everything after the first two
answers runs in the background, so the other pages stay usable.

## Parts

| Part | What it does | Code |
|---|---|---|
| 1. Pre-analysis | What the file is: format, columns, grain, goal; asks only what the data can't show | `intake.py`, `read.py`, `columns.py`, `meaning.py`, `ask.py` |
| 2. Cleaning | Formats, missing codes, types; typos and conflicts fixed only with your yes; every change logged | `clean*.py` |
| 2b. Screen | Rows with a value orders of magnitude off the rest are left out of the analysis (kept in the files) | `screen.py` |
| 3. Exploration | Every two-column link, checked for luck, a few extreme rows, a third column, reversals | `explore*.py` |
| 4. Features | What each column becomes for a model; categories with many kinds get their typical outcome, learned out-of-fold | `features.py` |
| 3b. Drivers | What matters most, groups compared fairly, fair comparisons with 95% ranges | `drivers.py` |
| 5. Modelling | Candidates compared on training rows, scored once on unseen rows; near-copies kept on one side; the best simple rule as the bar | `model.py`, `rule.py` |
| 6. Review | Ten checks before anyone trusts the model | `review.py` |
| 7. Report | The report above, as report.html (charts, offline) and report.md | `report.py` |

## Using it

```
python -m analyst report data.csv                   # everything: asks a few questions, writes report.html and report.md
python -m analyst report data.csv --answers a.json  # answers from a file, e.g. {"goal": "...", "target": "price"}
python app/server.py                                # Analyst Studio in your browser (127.0.0.1:8765)
python -m analyst clean data.csv                    # just understand and clean
```

The most useful answer is the **target**: the column you care about (a price, sales, a yes/no result). Without it
the report can only list plain links between columns.

## How good is it

```
python tools/real_exam.py          # real public datasets, checked against facts experts agree on
.venv/Scripts/python -m pytest     # the test suite
```

`tools/real_exam.py` downloads public files (Titanic, diamonds, car mileage, penguins, tips, flights, taxis from
seaborn; telco churn and HR attrition from IBM; hotel bookings, a salary survey, a coffee survey and chocolate
ratings from TidyTuesday; Seattle weather and Iowa electricity from vega) into `external/real_exam/`, and runs your
own files if they are in `output/uploads/` (house prices, online retail, Superstore). Each file has facts checked by
hand against the raw data (the churn rate is 26.5%; month-to-month contracts churn 43%; salaries in several
currencies are not mixed; a taxi's total contains the tip, so it is left out; renewables went from 3.5% to 38.8%
of Iowa's electricity). Batch 2 added messier files: wine reviews (tasting notes), Himalayan climbers, plastic
waste counts (with "Grand Total" rows inside the data), San Francisco rents, India's daily covid counts per state
(running totals), mobile phone use per country per year, food CO2, and penguin species (an outcome with several
answers). When a new dataset shows a mistake, add it there with the fact that was wrong: that is how
the analyst gets better over time.

What the Insights page does with each kind of file:

| The file | What you get |
| --- | --- |
| Sales lines (date, amount, orders or products or customers) | Sales review: growth, busy months, prices, customers, products, places, returns |
| Rows that are periods (a month, a day, a year per row) | Growth, the season, the latest year, how the mix changed |
| One row per place per period (a state each day, a country each year) | Running totals read as running totals (the latest value, new per month), leaders and laggards, the middle place over time |
| A column you chose (churn, a price, a rating) | How often or how much, for which groups, whether it holds like for like, where to start; words in free text that go with it |
| A column with a few answers (a species, a plan) | Each answer's share, and which answer each group mostly is |
| Nothing chosen (a survey, a list) | Who has the most of the main amount, the parts of a total, who is in it, what most said, ratings compared, the strongest links |

Cleaning also makes one value of one thing written several ways (`USA`/`United States`, `Bombay`/`Mumbai`,
`Telengana`/`Telangana`, `São Paulo`/`Sao Paulo`), repairs letters damaged by a wrong text encoding, takes out
"Total" rows whose numbers add up to the rows around them, and asks before merging a short form (`HR` for Human
Resources) or fixing a likely typo. A file opened before opens again in under a second: the cleaned result is kept
in `output/cache/` (the last 5 files) and made again whenever the file or the code changes.

## Setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest
.venv/Scripts/python tools/fetch_benchmarks.py   # public benchmarks into external/ (some tests need them)
```

## Test data

`testdata/` holds generated files, each hiding a known trap, with the correct answers beside them. See
[testdata/CASES.md](testdata/CASES.md). A few tests read real files from `external/` and are skipped until
`tools/fetch_benchmarks.py` has run.

## Known gaps

- Outside sales data, trends over time are described (growth, season, running totals), not forecast.
- A workbook with the same table split over two sheets (one per year) is read one sheet at a time.
- Free text is read word by word (which words go with a higher or lower outcome), not for meaning.
- A column filled in after the outcome (the height a climber reached) can only be caught when you name it: the
  analyst can't tell "recorded after" from the data alone.
- The fair comparisons are a regression on the columns in the file: something not recorded can still be behind a
  link. They are links, not proof of cause.
