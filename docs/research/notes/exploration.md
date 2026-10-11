# Exploration (Part 3): what the evidence says, and the rules that follow

Sources checked 2026-10-11.

- **Choices made after seeing the data create false findings, even with one test.** Gelman and Loken's
  "garden of forking paths": when which comparison to run, which rows to exclude or how to group is
  decided after looking, the analysis has hidden multiple comparisons even if only one test is run
  ([Wikipedia summary](https://en.wikipedia.org/wiki/Forking_paths_problem); remedies discussed:
  pre-registration, multiverse analysis, exploratory and confirmatory halves).
  -> The plan of analyses is fixed by rules from the goal type and the column types, before results
  are seen. Every relationship that is tested is counted, and the false discovery rate is controlled
  across all of them (Benjamini and Hochberg, 1995).
- **Exploring before splitting leaks into prediction.** Practitioner guidance agrees, though no single
  formal standard exists: for prediction, split first and explore only the training part; data-quality
  checks (missing, types, duplicates) may use all rows; never explore the validation or test part
  ([UW-Madison IAML slides](https://dionysus.psych.wisc.edu/iaml/slides/d02_exploratory_data_analysis.html);
  [Towards Data Science, data leakage](https://towardsdatascience.com/how-data-leakage-affects-model-performance-claims-841eb01276bb/);
  [Microsoft Learn, nuances of test sets](https://learn.microsoft.com/en-us/training/modules/test-machine-learning-models/6-nuance-tests)).
  For time-ordered data, the split is by time, not at random.
  -> For predictive goals Part 3 splits (by time when there is a time column), explores the training
  part only, and records the split for Part 5. Descriptive and diagnostic goals describe this table, so
  they use all rows.
- **A summary can hide the shape.** Anscombe's quartet (1973): four datasets with the same means,
  variances and correlation and very different pictures. Simpson's paradox: a relationship can reverse
  inside every group (the 1973 Berkeley admissions data, Bickel et al. 1975).
  -> A reported relationship is checked: does a rank-based measure agree, does it survive without the
  most extreme 1% of rows, does it hold inside the groups of a likely confounder.
- **Association is not causation** unless the groups were assigned at random (Part 1's causal warning).
  -> Findings say "goes with", never "causes", except for a randomised experiment.
