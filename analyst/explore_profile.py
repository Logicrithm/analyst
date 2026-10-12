"""Part 3, Step 2: a profile of every column of the clean table.

Numbers: count, missing, distinct, mean, median, standard deviation (n - 1), min, max, quartiles (linear
interpolation), zeros, negatives, unit. Categories and yes/no: count, missing, distinct, the most common
value (ties: alphabetically first) and the five most common with their shares. Dates: count, missing,
distinct, first, last, span in days, most common. The profile describes the whole cleaned table: it is a
description of the data, not a search for patterns, so it may use every row (exploration notes).
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd


def _kind(s: pd.Series) -> str:
    d = str(s.dtype)
    if d in ("Int64", "Float64") or (pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)):
        return "number"
    if d == "boolean" or pd.api.types.is_bool_dtype(s):
        return "yes/no"
    sample = next((v for v in s if v is not None and not (isinstance(v, float) and v != v)), None)
    if isinstance(sample, (dt.date, pd.Timestamp)):
        return "date"
    return "category"


def _top(values: pd.Series):
    counts = values.value_counts()
    if counts.empty:
        return None, 0, []
    order = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
    total = int(counts.sum())
    five = [{"value": _plain(v), "count": int(c), "share": round(float(c) / total, 6)} for v, c in order[:5]]
    return _plain(order[0][0]), int(order[0][1]), five


def _plain(v):
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v.item() if hasattr(v, "item") else v


NOT_AMOUNTS = {"id": "an identifier: its average or total means nothing",
               "geo": "a place code: its average or total means nothing",
               "nominal": "category codes written as numbers: count them, don't average them",
               "boolean": "yes/no written as 1/0: the mean is the share of yes"}


def profile_column(s: pd.Series, unit: str | None = None, meaning: str | None = None) -> dict:
    kind = _kind(s)
    present = s.dropna()
    out = {"type": kind, "meaning": meaning, "n": int(present.size), "missing": int(s.isna().sum()),
           "missing_share": round(float(s.isna().mean()), 6) if len(s) else 0.0,
           "distinct": int(present.nunique())}
    if kind == "number":
        x = present.astype(float).to_numpy()
        if x.size:
            out.update(mean=float(np.mean(x)), median=float(np.median(x)),
                       std=float(np.std(x, ddof=1)) if x.size > 1 else None,
                       min=float(np.min(x)), max=float(np.max(x)),
                       q25=float(np.quantile(x, 0.25)), q75=float(np.quantile(x, 0.75)),
                       zeros=int((x == 0).sum()), negatives=int((x < 0).sum()), unit=unit)
        if meaning in NOT_AMOUNTS:
            out["note"] = NOT_AMOUNTS[meaning]
        if meaning in ("nominal", "ordinal", "boolean") or (out["distinct"] <= 10 and meaning != "id"):
            out["most_common"] = _top(present)[2]      # codes and small counts: show each value
        return out
    top, top_count, five = _top(present)
    out.update(top=top, top_count=top_count, most_common=five)
    if kind == "yes/no":
        out["true_share"] = round(float(present.astype(bool).mean()), 6) if present.size else None
    if kind == "date":
        days = pd.to_datetime(present)
        out.update(first=_plain(min(present)), last=_plain(max(present)),
                   span_days=int((days.max() - days.min()).days) if present.size else 0)
    return out


def profile_table(frame: pd.DataFrame, units: dict | None = None, meanings: dict | None = None) -> dict:
    units, meanings = units or {}, meanings or {}
    return {c: profile_column(frame[c], units.get(c), meanings.get(c)) for c in frame.columns}
