# Cleaning (Part 2): what the evidence says, and the rules that follow

Sources checked 2026-10-03.

- **No detector finds most errors.** Abedjan et al. ran several error-detection tools on five real
  datasets with known errors: each tool's coverage was "well below 100%", and even run together in the
  best order they did not reach acceptable coverage; domain-specific checks and outside data helped.
  ([PVLDB 9(12), 2016](https://elmi.hbku.edu.qa/en/publications/detecting-data-errors-where-are-we-and-what-needs-to-be-done/))
  -> Detection uses several independent checks, each with its own evidence, and the person settles
  what the data can't.
- **Cleaning is not automatically good for the analysis.** CleanML (14 real datasets, five error
  types, seven models) studied the effect of cleaning on classification; the effect depends on the
  error type, the cleaning method and the model, and is not always positive.
  ([Li et al., ICDE 2021](https://arxiv.org/pdf/1904.09483))
  -> Mechanical fixes (formats, codes, types) are safe; judgement fixes (typos, outliers, filling gaps)
  are proposed with evidence, not applied silently.
- **The test data.** Raha/Baran's benchmark pairs real dirty tables with their cleaned versions
  (hospital, flights, beers, rayyan, movies, tax), already in `external/raha`. Measured here on
  2026-10-03: beers is mostly formats (`'12.0 oz.'` -> 12, `'0.061%'` -> 0.061, `'N/A'` -> empty);
  hospital is typos fixable from values repeated elsewhere (`'prxprietary'`); flights is mostly
  conflicting sources (`'10:28 p.m.'` -> `'10:30 p.m.'`), which no rule can recover. So the score that
  matters first is harm (right cells made wrong), then how much is fixed, per error type.
- **Filling missing values belongs to modelling.** An imputer fitted on all rows lets the test rows
  shape the training data. Standard practice (e.g. scikit-learn pipelines) fits it on training rows
  only. -> Part 2 marks missing values and never fills them.
- **Tidy data** (Wickham, *Tidy Data*, JSS 2014): one variable per column, one observation per row,
  one kind of observation per table. -> The table-shape fixes: section rows to a column, wide to
  long, totals and notes out.
