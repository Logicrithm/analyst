"""Part 2: cleaning.

    cleaned = clean(path, answers={...}, confirm_all=False)

Step 1 state: the interface and the floor. It reads the file and tidies the column names, and
changes no values. Steps 2-4 fill it in; tools/grade.py --suite clean|raha measures it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from .read import read_file


@dataclass
class Cleaned:
    frame: pd.DataFrame                                 # the clean table: clean names, typed values
    units: dict = field(default_factory=dict)          # column -> unit removed from its values ("%", "kg", "INR")
    names: dict = field(default_factory=dict)          # clean name -> name in the file
    changes: list[dict] = field(default_factory=list)  # every changed cell: row, column, before, after, rule, evidence
    proposals: list[dict] = field(default_factory=list)  # judgement fixes: row, column, value, proposed, kind, evidence, applied
    flags: list[dict] = field(default_factory=list)    # row, column, flag, evidence (outliers: flagged, never changed)


def clean_name(name: str) -> str:
    """'Revenue (Rs.)' -> 'revenue_rs'. Letters and digits (Hindi too) kept; everything else becomes '_'."""
    return re.sub(r"[^0-9a-zA-Zऀ-ॿ]+", "_", str(name)).strip("_").lower()


def _unique(names: list[str]) -> list[str]:
    seen, out = {}, []
    for n in names:
        n = n or "column"
        seen[n] = seen.get(n, 0) + 1
        out.append(n if seen[n] == 1 else f"{n}_{seen[n]}")
    return out


def clean(path, answers: dict | None = None, confirm_all: bool = False) -> Cleaned:
    res = read_file(str(path))
    if res.error:
        raise ValueError(f"could not read {path}: {res.error}")
    frame = res.frame.copy()
    new = _unique([clean_name(c) for c in frame.columns])
    names = dict(zip(new, frame.columns))
    frame.columns = new
    return Cleaned(frame=frame.reset_index(drop=True), names=names)
