# Features (Part 4): what the evidence says, and the rules that follow

Written 2026-10-14 from established references (not re-checked online today; the claims below are
textbook and stable).

- **Anything learned from the data must be learned from the training rows only.** Fitting a scaler,
  an imputer's mean, the list of category levels or a target encoding on all rows lets the test rows
  shape the inputs, and the model's score is then optimistic. scikit-learn's guidance on data leakage
  ("Common pitfalls and recommended practices") and its Pipeline/ColumnTransformer design exist for
  exactly this; Kaufman, Rosset and Perlich, "Leakage in data mining" (KDD 2011 / TKDD 2012) catalogue
  the ways it happens.
  -> Every learned parameter is fitted on Part 3's training rows and only applied to the rest. A test
  changes the held-out rows and checks that nothing fitted moves.
- **Columns recorded after the outcome leak it.** A feature that is a consequence of the target (a
  refund flag when predicting churn) predicts perfectly in the data and uselessly in reality
  (Kaufman et al.). Part 1 already finds single columns that predict the target perfectly and asks.
  -> Leakage columns the person confirmed are dropped; ids, row numbers and free text never become
  features as they are.
- **Target encoding overfits unless done out of fold.** Replacing a category by the mean outcome of its
  rows (Micci-Barreca 2001) uses each row's own outcome; the standard fix is K-fold (out-of-fold)
  encoding with smoothing (Kuhn and Johnson, "Feature Engineering and Selection", 2019, ch. 5).
  -> Version 1 does not target-encode. Many-level categories get frequency encoding (how common the
  level is in training) and rare levels fold into "Other"; target encoding can come later, out of fold.
- **Missing is information.** Whether a value is missing often predicts the outcome (Kuhn and Johnson,
  ch. 8); filling it silently erases that.
  -> A column with gaps gets an "is missing" indicator, and the fill (training median, or a "Missing"
  level) is recorded.
- **Packed cells hold several facts.** "2 out of 4" is a floor and a building height; "1 Covered, 2 Open"
  is two counts; "Garden/Park, Main Road" is a list of yes/no facts; "3 BHK Flat for sale" starts with a
  room count. Models can't read these as text.
  -> Rule-based splitters, each proven on real cells, each recorded as a recipe.
