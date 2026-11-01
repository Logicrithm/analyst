"""Blanks that explain themselves: a column empty only where another column has one value.

    blank_notes(frame) -> [{"column", "rows", "other", "value", "every": bool}, ...]

totalcharges is empty in 11 rows, and all 11 have tenure = 0: brand-new customers, not yet billed. Not missing data,
and worth saying in the report instead of 'Most gaps: totalcharges, empty in 11 rows'.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MISSING = {"", "na", "n/a", "nan", "none", "null", "-", "--", "?", "#n/a", "<na>", "nat"}


def _empty(s: pd.Series) -> np.ndarray:
    return (s.isna() | s.astype("string").str.strip().str.lower().isin(MISSING)).to_numpy(dtype=bool)


def blank_notes(frame: pd.DataFrame, most: int = 3) -> list[dict]:
    """For a column empty in a few rows (at least 5, under 20%), another column whose value is the same in all of
    them and rare elsewhere (the blanks are at least half of that value's rows)."""
    n = len(frame)
    out = []
    if n < 30:
        return out
    for c in frame.columns:
        e = _empty(frame[c])
        k = int(e.sum())
        if k < 5 or k > 0.2 * n:
            continue
        for o in frame.columns:
            if o == c:
                continue
            vals = frame[o][e]
            if _empty(vals).any() or vals.astype(str).nunique() != 1:
                continue
            v = vals.iloc[0]
            of_value = int((frame[o].astype(str) == str(v)).sum())
            if k >= 0.5 * of_value:
                out.append({"column": str(c), "rows": k, "other": str(o), "value": str(v), "every": k == of_value})
                break
        if len(out) >= most:
            break
    return out
