"""Columns that look filled in after the outcome was known, for the outcome the person chose.

    found = after_outcome(frame, target)     # [(column, plain reason), ...]

Three signs, each one a column the analysis leaves out unless the person says to keep it:
  empty    empty exactly when the outcome is one answer: the highest point reached is blank for every climber
           who turned back (filled in once the result is known)
  few      filled in for under 15% of rows: death height, cause of death (it describes the rows where
           something happened)
  rare     a yes/no that is true for under 3% of rows: died, injured (what happened during the outcome)
The same rules are applied by features.py; this module only names them, so the person can be asked.
"""
from __future__ import annotations

import pandas as pd

MISSING = {"", "na", "n/a", "nan", "none", "null", "-", "--", "?", "#n/a"}


def _filled(s: pd.Series) -> pd.Series:
    return s.notna() & ~s.astype("string").str.strip().str.lower().isin(MISSING)


def after_outcome(frame: pd.DataFrame, target: str) -> list[tuple[str, str]]:
    if frame is None or target not in frame.columns or len(frame) < 30:
        return []
    y = frame[target].where(_filled(frame[target])).astype("string").str.strip()
    out = []
    for c in frame.columns:
        if c == target:
            continue
        has = _filled(frame[c])
        share = float(has.mean())
        if share < 0.15:
            out.append((c, f"filled in for only {share:.0%} of rows"))
            continue
        vals = frame.loc[has, c].astype("string").str.strip().str.lower()
        vc = vals.value_counts(normalize=True)
        if len(vc) == 2 and vc.iloc[-1] < 0.03:
            out.append((c, f"'{vc.index[-1]}' for only {vc.iloc[-1]:.1%} of rows"))
            continue
        known = y.notna()
        empty = ~has & known
        if 0.05 <= empty.sum() / max(known.sum(), 1) <= 0.95 and y.nunique() <= 20:
            e = y[empty].value_counts(normalize=True)
            f = y[has & known].value_counts(normalize=True)
            if len(e) and e.iloc[0] >= 0.99 and f.get(e.index[0], 0) <= e.iloc[0] - 0.2:
                out.append((c, f"empty in {empty.sum() / known.sum():.0%} of rows, and there {target} is always "
                               f"'{e.index[0]}'"))
    return out
