# The intake record (schema version 1)

Part 1's single output. One JSON file per dataset, made by

    python -m analyst intake <file>              # asks in the terminal
    python -m analyst intake <file> --defaults   # asks nothing; every suggestion kept, marked not confirmed
    python -m analyst intake <file> --answers a.json

and saved in `output/intake/<file name>.<first 8 of sha256>.intake.json` (inside the project folder,
git-ignored). Later parts read it with `analyst.intake.load_record(path)`, which refuses a record that
breaks the schema, and get the data back with `open_table(record)`, which refuses if the file changed
since the record was made. The schema is fixed in code (`analyst/intake.py`, `SCHEMA`): every key is
always present (null or empty when it doesn't apply) and no other keys appear.

| Section | What it holds |
|---|---|
| `schema_version`, `created`, `analyst_commit` | version 1; UTC time; the code version that made it (`+uncommitted` if the code had changes) |
| `file` | path, name, size, sha256, format, compression, encoding, dialect (separator, quote, decimal, thousands), sheet |
| `reading` | where the table sits. **Row numbers count from 0 = the first line of the file or first row of the sheet.** header_row(s), data_start, section_rows, footer_lines, n_rows, the filled sheets (fullest first), other tables found, and every reading guess with its confidence, runner-up and evidence |
| `columns` | in file order: name, storage (integer, float, boolean, string, date, datetime), meaning (Step 3b label), its evidence, ordinal levels, missing tokens, counts, date format, flags, evidence |
| `dataset` | rows, columns, duplicates, key and why, grain, kind and why, layout and reshape plan, time column, entity column, frequency, missing periods (count, and the first 1,000), facts that belong to an entity, target suggestions (strong, then weak), leakage suspects |
| `person` | the goal, question type (and the words it came from), causal warning, target, grain confirmed, all or sample, personal-data handling, last period complete, follow-up answers, every question asked with its answer and whether the person confirmed it |
| `warnings` | every flag raised, with where: `file`, `dataset` or `column:<name>` |
| `open_questions` | the questions whose suggestion was kept without the person confirming it. Later parts should treat these as assumptions and say so in the report |

Personal data: unless the person answered "keep", the record quotes no values from personal columns
(names, emails, phones, Aadhaar, PAN); their evidence keeps counts and reasons only.

Changing the schema means raising `SCHEMA_VERSION`; `load_record` refuses other versions.
