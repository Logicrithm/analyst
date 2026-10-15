# Modelling (Part 5): what the evidence says, and the rules that follow

Written 2026-10-15 from established references (textbook, stable; not re-checked online today).

- **The test rows are used once.** Choosing a model by its test score and then reporting that score is
  selection bias: the number is optimistic (Cawley and Talbot, "On over-fitting in model selection and
  subsequent selection bias in performance evaluation", JMLR 2010; Hastie, Tibshirani and Friedman, The
  Elements of Statistical Learning, ch. 7).
  -> Models are compared by cross-validation on the training rows only. The held-out rows from Part 3/4
  are scored once, for the chosen model, at the end.
- **Time-ordered data needs time-ordered validation.** Random folds let the future teach the past
  (Hyndman and Athanasopoulos, Forecasting: Principles and Practice, "time series cross-validation").
  -> When Part 4 split by time, folds are forward-chaining (train on earlier, validate on later).
- **A model must beat a baseline, with its uncertainty.** A score means nothing without the score of
  predicting the average (regression) or the most common class (classification); a test score from a few
  hundred rows has a wide interval.
  -> Every result is shown against the baseline, with a bootstrap 95% interval on the test rows.
- **Strong defaults beat heavy tuning on tabular data at this size.** Gradient-boosted trees are the most
  reliable family for tabular data (Grinsztajn, Oyallon and Varoquaux, "Why do tree-based models still
  outperform deep learning on tabular data?", NeurIPS 2022); a regularised linear model is the honest
  simple reference.
  -> Candidates: the baseline, a regularised linear model, a random forest and histogram gradient
  boosting, each with a small fixed set of settings decided now. No search over hundreds of settings.
- **Metrics follow the question.** Regression: mean absolute error in the target's own units (what a
  person can read), plus RMSE and R squared; for amounts spread over several orders of magnitude the
  error is also reported in percent. Classification: balanced accuracy and ROC AUC (robust to unequal
  classes), plus log loss for how well the probabilities are calibrated.
- **Too good is a warning.** A near-perfect test score on real data usually means leakage (Kaufman et
  al., "Leakage in data mining", 2012).
  -> R squared above 0.99 or AUC above 0.999 is flagged as a likely leak, not celebrated.
- **What drives the predictions:** permutation importance on the held-out rows (Breiman 2001; scikit-
  learn's permutation_importance) measures how much the score drops when one feature is shuffled; it is
  model-agnostic and computed on unseen rows, so it reflects what generalises.
