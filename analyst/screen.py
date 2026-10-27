"""Between cleaning and analysis: rows left out because a value in them cannot be right.

    screened = screen(cleaned)          # a copy of the cleaning with those rows left out; cleaned is unchanged
    screened.screen                     # the record: what was left out, by which rule, with examples

Cleaning flags a far value and keeps it (a huge real bill is still real). An analyst still keeps such a row out
of averages, comparisons and the model, because one broken row can decide them: on the property file two
listings (a "flat" at ₹510 Cr, an area of 1.27 billion sqft) took the model's R squared from 0.75 to 0.07.
So the cleaned files keep every row, and the analysis works on this copy. The record says what was left out.

Rules, for positive numbers only (a measure, an amount or a count). A value is left out when it is orders of
magnitude off the rest, which is what an extra zero, a wrong unit or a typed-in code looks like:
  extreme   above FACTOR times the median and above TAIL times the 99th percentile; or below the median / FACTOR
            and below the 1st percentile / TAIL. On the property file: a "flat" at ₹1,400 Cr (2,000 times the
            median), an area of 1.27 billion sqft. A rare but real value (a wet day with eight times the usual
            rain) is far from both bounds and stays.
  rate      the same, for the target divided by a size column it grows with (price per sqft, cost per kg): each
            value alone can look possible while together they cannot both be right.
Zeros are never left out (a zero sale is a real value), and a column where more than MAX_SHARE of the rows
would go is heavy-tailed, not broken: nothing is left out for it, and the record says so.
Two size columns of the same kind that are never filled in the same row are noted as likely two definitions
of one thing (carpet area and super area): comparing across them mixes definitions.
"""
from __future__ import annotations

import copy
import math
import re

import numpy as np
import pandas as pd
from .numfmt import indian

FACTOR = 50.0            # this many times the median (or less than the median over it)
TAIL = 5.0               # and this many times the 99th percentile (or under the 1st over 2 * TAIL)
MIN_VALUES = 50
MAX_SHARE = 0.02          # more than 2% of a column 'far out' is the column's nature, not broken rows
RATE_CORR = 0.4           # the target must grow with the size column for their ratio to be a rate
EXAMPLES = 5
NUMERIC_MEANINGS = ("measure", "currency", "count")


def _target(cleaned):
    from .explore import _clean_name
    t = _clean_name(cleaned, (cleaned.intake or {}).get("person", {}).get("target"))
    return t if t in cleaned.frame.columns else None


def _positive(s: pd.Series) -> pd.Series:
    x = pd.to_numeric(s, errors="coerce").astype(float)
    return x.where(x > 0)


def _bounds(x: pd.Series):
    """(low, high): values outside are orders of magnitude off the rest. None with too few values."""
    v = x.dropna()
    if len(v) < MIN_VALUES:
        return None
    med, q01, q99 = float(v.median()), float(v.quantile(0.01)), float(v.quantile(0.99))
    return min(med / FACTOR, q01 / (2 * TAIL)), max(med * FACTOR, q99 * TAIL)


GAP = 3.0                # a far value is a mistake only when it stands apart: GAP times the nearest kept value


def _isolated(x: pd.Series, bounds, hard=None) -> np.ndarray:
    """Values outside the bounds that also stand apart from the rest. A long smooth tail (piece counts of 6,443,
    8,671, 15,221) is the column's nature; a broken value (an extra zero, a wrong unit) sits alone, far off."""
    v = x.to_numpy(dtype=float)
    lo, hi = bounds
    mask = np.zeros(len(v), dtype=bool)
    high, low = v > hi, v < lo
    inside = v[~np.isnan(v) & ~high & ~low]
    if not len(inside):
        return mask
    if high.any():
        tail = np.sort(v[high])
        edge = inside.max()                            # walk up the tail: the first big jump starts the mistakes
        steps = np.concatenate([[edge], tail])
        jump = np.flatnonzero(steps[1:] >= GAP * steps[:-1])
        if len(jump):
            mask |= v >= tail[jump[0]]
    if low.any():
        tail = np.sort(v[low])[::-1]
        edge = inside.min()
        steps = np.concatenate([[edge], tail])
        jump = np.flatnonzero(steps[1:] * GAP <= steps[:-1])
        if len(jump):
            mask |= v <= tail[jump[0]]
    if hard is not None:                               # so far out that no tail explains it: out regardless
        mask |= (v > hard[1]) | (v < hard[0])
    return mask


def _hard(x: pd.Series):
    v = x.dropna()
    if len(v) < MIN_VALUES:
        return None
    med, q01, q99 = float(v.median()), float(v.quantile(0.01)), float(v.quantile(0.99))
    return min(med / (FACTOR * 10), q01 / (8 * TAIL)), max(med * FACTOR * 10, q99 * TAIL * 4)


def _fmt(v, unit):
    if unit == "INR":
        return f"₹{v / 1e7:,.2f} Cr" if v >= 1e7 else f"₹{v / 1e5:,.2f} L" if v >= 1e5 else f"₹{indian(v)}"
    s = f"{indian(v)}" if v >= 100 else f"{v:,.3g}"
    return f"{s} {unit}" if unit else s


def screen(cleaned):
    """A copy of `cleaned` with the rows that hold an impossible value left out; `cleaned` itself is untouched.
    Calling it on a copy it made returns that copy."""
    if getattr(cleaned, "screen", None) is not None:
        return cleaned
    if getattr(cleaned, "_screened", None) is not None:      # made once, shared by every part that asks
        return cleaned._screened
    from .explore import meanings
    frame = cleaned.frame.reset_index(drop=True)
    means = meanings(cleaned)
    target = _target(cleaned)
    cols = [c for c in frame.columns if str(frame[c].dtype) in ("Int64", "Float64", "float64", "int64")
            and (means.get(c) in NUMERIC_MEANINGS or c == target)]
    rules, out = [], np.zeros(len(frame), dtype=bool)
    units = dict(cleaned.units or {})
    # Amounts in several currencies (a salary survey in USD, CAD, GBP...) can't be compared or averaged without
    # exchange rates: only the main currency's rows are analysed, and the record says how many were left.
    currency = None
    if target is not None and (means.get(target) in ("currency", "measure") or target in cols):
        cur_col = next((c for c in frame.columns if c != target and "currency" in str(c).lower()
                        and frame[c].nunique(dropna=True) >= 2), None)
        if cur_col is not None:
            vc = frame[cur_col].astype(str).str.strip().value_counts(normalize=True)
            if vc.iloc[0] >= 0.5:
                main_cur = vc.index[0]
                mask = (frame[cur_col].astype(str).str.strip() != main_cur).to_numpy()
                currency = {"column": cur_col, "kept": str(main_cur), "share": float(vc.iloc[0]),
                            "kinds": int(len(vc)), "left_out": int(mask.sum()),
                            "others": [str(k) for k in vc.index[1:6]]}
                rules.append({"kind": "currency", "column": target, "rows": int(mask.sum()),
                              "why": f"{target} is in {len(vc)} currencies ({cur_col}); only {main_cur} rows are "
                                     f"compared, since amounts in different currencies can't be compared",
                              "examples": [str(k) for k in vc.index[1:6]]})
                out |= mask
                if re.fullmatch(r"[A-Z]{3}", str(main_cur)):
                    units[target] = str(main_cur)

    def add(kind, column, mask, why, values, unit):
        n = int(mask.sum())
        if not n:
            return
        if n > MAX_SHARE * mask.size:
            rules.append({"kind": kind, "column": column, "rows": 0, "skipped": n,
                          "why": f"{indian(n)} values are far from the rest: the column is heavy-tailed, so none is left out"})
            return
        ex = sorted({float(v) for v in values[mask]}, key=lambda v: -abs(math.log(v)) if v > 0 else 0)[:EXAMPLES]
        rules.append({"kind": kind, "column": column, "rows": n, "why": why,
                      "examples": [_fmt(v, unit) for v in ex]})
        out[np.asarray(mask)] = True

    for c in cols:
        x = _positive(frame[c]).where(~out)
        bounds = _bounds(x)
        if bounds is None:
            continue
        mask = _isolated(x, bounds, _hard(x))
        u = units.get(c)
        add("extreme", c, mask, f"{c} below {_fmt(bounds[0], u)} or above {_fmt(bounds[1], u)}", x.to_numpy(), u)

    if target in cols:                                         # a rate: the target per unit of a size it grows with
        y = _positive(frame[target])
        for c in cols:
            if c == target or means.get(c) != "measure":
                continue
            s = _positive(frame[c])
            both = y.notna() & s.notna()
            if both.sum() < MIN_VALUES:
                continue
            r = float(np.corrcoef(np.log(y[both]), np.log(s[both]))[0, 1])
            if not r >= RATE_CORR:
                continue
            rate = y / s
            bounds = _bounds(rate)
            if bounds is None:
                continue
            mask = _isolated(rate, bounds, _hard(rate)) & ~out
            tu = units.get(target)
            per = f"{target} per {c}"
            add("rate", per, mask, f"{per} below {_fmt(bounds[0], tu)} or above {_fmt(bounds[1], tu)}",
                rate.to_numpy(), tu)

    notes = _two_definitions(frame, cols, means, units, target)
    keep = np.flatnonzero(~out)
    new = copy.copy(cleaned)
    new.frame = frame.iloc[keep].reset_index(drop=True)
    pos = {int(old): i for i, old in enumerate(keep)}
    new.flags = [{**f, "row": pos[f["row"]]} for f in cleaned.flags if f.get("row") in pos]
    new.origin = [cleaned.origin[i] for i in keep] if cleaned.origin else []
    if cleaned.raw is not None:
        new.raw = cleaned.raw.reset_index(drop=True).iloc[keep].reset_index(drop=True)
    new.units = units
    new.screen = {"rows_before": int(len(frame)), "rows_after": int(len(keep)), "left_out": int(out.sum()),
                  "currency": currency,
                  "impossible": int(out.sum()) - (currency["left_out"] if currency else 0),
                  "rules": rules, "notes": notes, "pairs": list(_two_definitions.pairs), "factor": FACTOR, "tail": TAIL,
                  "left_out_origin": [int(cleaned.origin[i]) if cleaned.origin else int(i) for i in np.flatnonzero(out)]}
    new._screened = None
    cleaned._screened = new
    return new


def _two_definitions(frame, cols, means, units, target) -> list[str]:
    """Two size columns of the same unit that never share a row: likely two definitions of one thing."""
    sizes = [c for c in cols if c != target and means.get(c) == "measure"]
    notes = []
    _two_definitions.pairs = []
    for i, a in enumerate(sizes):
        for b in sizes[i + 1:]:
            if (units.get(a) or "") != (units.get(b) or ""):
                continue
            fa, fb = frame[a].notna(), frame[b].notna()
            if fa.mean() >= 0.1 and fb.mean() >= 0.1 and not (fa & fb).any():
                _two_definitions.pairs.append([a, b])
                notes.append(f"{a} and {b} are never filled in the same row: they are likely two definitions of "
                             f"one thing, so comparing rows across them mixes definitions")
    return notes


def screen_record(screened) -> dict | None:
    return getattr(screened, "screen", None)
