"""Part 2: cleaning.

    cleaned = clean(path, answers={...})          # runs the intake (Part 1) first, then cleans
    cleaned = clean_record(record)                # from an intake record

The original file is never changed. Every step that changes the table's shape is logged in
`steps` with what it removed, so nothing is lost; every changed cell will be logged in `changes`.

Step 2 (table shape), in this order:
  1. section rows ('North Zone' alone on a line) become a 'section' column    (if not answered "no")
  2. empty columns are dropped
  3. column names become lowercase snake_case and unique; the file's names are kept in `names`
  4. exact duplicate rows are removed                                         (if answered "yes")
  5. wide tables become long: one row per id per period, with a 'value' column (if answered "yes")
Totals rows and footer notes are already left out by the reader (Part 1).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .ask import from_answers
from .clean_suspicious import find_suspicious
from .clean_types import convert_types
from .intake import build_record_and_table, open_table


@dataclass
class Cleaned:
    frame: pd.DataFrame                                 # the clean table: clean names, typed values
    units: dict = field(default_factory=dict)          # column -> unit removed from its values ("%", "kg", "INR")
    names: dict = field(default_factory=dict)          # clean name -> the file's name(s) it came from
    steps: list[dict] = field(default_factory=list)    # shape changes, with everything they removed
    changes: list[dict] = field(default_factory=list)  # every changed cell: row, column, before, after, rule, evidence
    proposals: list[dict] = field(default_factory=list)  # judgement fixes: row, column, value, proposed, kind, evidence, applied
    flags: list[dict] = field(default_factory=list)    # row, column, flag, evidence (outliers: flagged, never changed)
    origin: list = field(default_factory=list)         # for each clean row, the reader's row it came from
    raw: pd.DataFrame | None = field(default=None, repr=False)   # typed cells (Excel, JSON, Parquet), same shape
    asked: list[dict] = field(default_factory=list)    # cleaning questions: id, question, answer, confirmed
    intake: dict | None = field(default=None, repr=False)        # the intake record this cleaning started from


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


def clean(path, answers: dict | None = None, confirm_all: bool = False, sheet: str | None = None) -> Cleaned:
    record, res = build_record_and_table(path, sheet=sheet, ask=from_answers(answers or {}))
    return clean_record(record, confirm_all=confirm_all, res=res, answers=answers)


def clean_record(record: dict, confirm_all: bool = False, res=None, answers: dict | None = None) -> Cleaned:
    """res: the reader's result the record was just made from; otherwise the file is reopened and checked."""
    res = res if res is not None else open_table(record)
    out = Cleaned(frame=res.frame.reset_index(drop=True).astype(object),
                  raw=None if res.raw is None else res.raw.reset_index(drop=True).astype(object),
                  origin=list(range(len(res.frame))))
    out.names = {c: c for c in out.frame.columns}
    out.intake = record
    _shape(out, record, res)
    convert_types(out, record)
    # Answers to cleaning questions (typo:..., entity:...) come straight from the person, not the intake.
    find_suspicious(out, record, confirm_all=confirm_all, answers={**record["person"]["followups"], **(answers or {})})
    _personal(out, record)
    return out


def _personal(out: Cleaned, record: dict) -> None:
    """Act on the person's Part 1 answer about personal columns: 'mask' replaces each value with a
    stable code (customer_0001, same person same code), 'leave out' drops the column, 'keep' keeps it.
    Either way the change log stops quoting those values."""
    pii = record["person"]["pii"]
    if not pii or pii.get("handling") == "keep":
        return
    files = set(pii.get("columns", []))
    cols = [c for c in out.frame.columns if out.names.get(c) in files]
    for x in out.changes:
        if x["column"] in cols:
            x["before"], x["after"] = "[personal data]", "[personal data]"
    if pii["handling"] == "leave out":
        out.frame = out.frame.drop(columns=cols)
        for c in cols:
            out.names.pop(c, None)
        out.steps.append({"step": "personal", "done": True, "columns": cols,
                          "why": "the person said leave personal columns out"})
        return
    for c in cols:
        codes = {}
        for v in out.frame[c]:
            if v is not None and not (isinstance(v, float) and v != v) and v not in codes:
                codes[v] = f"{c}_{len(codes) + 1:04d}"
        out.frame[c] = pd.Series([codes.get(v) if v is not None else None for v in out.frame[c]], dtype=object)
    out.steps.append({"step": "personal", "done": True, "columns": cols,
                      "why": "masked as the person said: each value replaced by a code, the same value by the same code"})


# ---------------------------------------------------------------- Step 2: table shape

def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and v.strip() == "") or v is pd.NA


def _keep_rows(out: Cleaned, keep: list[int]) -> None:
    out.frame = out.frame.iloc[keep].reset_index(drop=True)
    if out.raw is not None:
        out.raw = out.raw.iloc[keep].reset_index(drop=True)
    out.origin = [out.origin[i] for i in keep]


def _section_positions(frame: pd.DataFrame, res) -> list[int] | None:
    """Where the reader's section rows sit in the frame. Lines map to rows from data_start; each match
    must have text in the first cell only. None if they can't all be matched (then nothing is moved)."""
    lines = res.table.get("section_rows") or []
    start = res.table.get("data_start")
    if not lines or start is None:
        return None
    first, rest = frame.columns[0], frame.columns[1:]

    def only_first(i):
        return 0 <= i < len(frame) and not _blank(frame.at[i, first]) and all(_blank(frame.at[i, c]) for c in rest)

    by_line = [line - start for line in lines]
    if all(only_first(i) for i in by_line):
        return by_line
    found = [i for i in range(len(frame)) if only_first(i)]       # blank lines inside the table shift rows
    return found if len(found) == len(lines) else None


def _shape(out: Cleaned, record: dict, res) -> None:
    said = record["person"]["followups"]
    frame = out.frame

    # 1. Section rows become a column.
    if res.table.get("section_rows") and said.get("sections", "yes") != "no":
        pos = _section_positions(frame, res)
        if pos is None:
            out.steps.append({"step": "sections", "done": False,
                              "why": "the section rows could not be matched to table rows; left as rows"})
        else:
            first = frame.columns[0]
            labels, current = [], None
            for i in range(len(frame)):
                if i in pos:
                    current = str(frame.at[i, first]).strip()
                labels.append(current)
            removed = [{"row": out.origin[i], "values": list(frame.iloc[i])} for i in pos]
            # A heading straight above another heading ('Scheduled Commercial Banks' over 'Public Sector
            # Banks') labels no row itself, and the file doesn't show where it ends: kept in the log only.
            over = [str(frame.at[i, first]).strip() for i in pos if i + 1 in pos]
            keep = [i for i in range(len(frame)) if i not in set(pos)]
            for f in ("frame", "raw"):
                t = getattr(out, f)
                if t is not None:
                    t.insert(0, "section", labels)
            out.names["section"] = None                    # made by cleaning, not in the file
            _keep_rows(out, keep)
            out.steps.append({"step": "sections", "done": True, "removed_rows": removed, "headings_over_headings": over,
                              "why": f"{len(pos)} rows name a group for the rows under them; now a 'section' column"
                                     + (f". Not in any row: {over} (a heading over other headings; where it "
                                        "ends can't be read from the file)" if over else "")})

    # 2. Empty columns go.
    empty = [c for c in out.frame.columns
             if (out.frame[c].isna() | out.frame[c].astype(str).str.strip().eq("")).all()]
    if empty and len(empty) < len(out.frame.columns):
        out.frame = out.frame.drop(columns=empty)
        if out.raw is not None:
            out.raw = out.raw.drop(columns=empty)
        out.steps.append({"step": "empty_columns", "done": True, "columns": [str(c) for c in empty],
                          "why": "no value in any row"})
        for c in empty:
            out.names.pop(c, None)

    # 3. Clean, unique names; the file's names are kept.
    old = list(out.frame.columns)
    new = _unique([c if c == "section" and out.names.get(c, "") is None else clean_name(c) for c in old])
    out.names = {n: out.names.get(o, o) for n, o in zip(new, old)}
    out.frame.columns = new
    if out.raw is not None:
        out.raw.columns = new
    renamed = {o: n for o, n in zip(old, new) if o != n}
    if renamed:
        out.steps.append({"step": "names", "done": True, "renamed": {str(k): v for k, v in renamed.items()},
                          "why": "lowercase snake_case, unique"})

    # 4. Exact duplicate rows go, if the person agreed (the intake's suggestion is "yes").
    index = {c for c, src in out.names.items() if isinstance(src, str)
             and "leftover_index" in next((x["flags"] for x in record["columns"] if x["name"] == src), [])}
    dup = out.frame.duplicated(subset=[c for c in out.frame.columns if c not in index] or None, keep="first")
    if dup.any():
        if said.get("duplicates", "yes") == "yes":
            gone = [i for i, d in enumerate(dup.tolist()) if d]
            # One table operation, not one row lookup per copy: 119,339 copies took 169 s row by row.
            rows = out.frame.iloc[gone].to_numpy(dtype=object).tolist()
            removed = [{"row": out.origin[i], "values": v} for i, v in zip(gone, rows)]
            _keep_rows(out, [i for i, d in enumerate(dup) if not d])
            out.steps.append({"step": "duplicates", "done": True, "removed_rows": removed,
                              "why": f"{len(gone)} rows are exact copies of an earlier row"})
        else:
            out.steps.append({"step": "duplicates", "done": False, "why": "the person said keep them"})

    # 4b. Total rows inside the data ('Grand Total' under a country's companies) go, but only when their
    #     numbers really are the sum of the other rows of their group: otherwise everything is counted twice.
    totals = total_rows(out.frame)
    if totals:
        rows = out.frame.iloc[totals].to_numpy(dtype=object).tolist()
        removed = [{"row": out.origin[i], "values": v} for i, v in zip(totals, rows)]
        drop = set(totals)
        _keep_rows(out, [i for i in range(len(out.frame)) if i not in drop])
        out.steps.append({"step": "totals", "done": True, "removed_rows": removed,
                          "why": f"{len(totals)} rows are totals of the other rows in their group (their numbers add "
                                 "up exactly): kept out so nothing is counted twice"})

    # 5. Wide to long, if the person agreed.
    plan = record["dataset"]["reshape"]
    if plan and said.get("reshape", "yes") == "yes":
        to_clean = {v: k for k, v in out.names.items() if v is not None}
        ids = [to_clean[c] for c in plan["id_columns"] if c in to_clean]
        values = [to_clean[c] for c in plan["value_columns"] if c in to_clean]
        var = clean_name(plan["variable_name"])
        if len(values) == len(plan["value_columns"]) and var not in ids and "value" not in ids:
            def melt(t):
                rows = [[*(t.at[i, c] for c in ids), out.names[v], t.at[i, v]] for i in range(len(t)) for v in values]
                return pd.DataFrame(rows, columns=ids + [var, "value"], dtype=object)
            origin = [o for o in out.origin for _ in values]
            out.frame = melt(out.frame)
            out.raw = None if out.raw is None else melt(out.raw)
            out.origin = origin
            out.names = {**{c: out.names[c] for c in ids}, var: None, "value": [out.names[v] for v in values]}
            out.steps.append({"step": "reshape", "done": True, "id_columns": ids, "period_columns": list(plan["value_columns"]),
                              "why": plan["why"] + "; now one row per " + ", ".join(ids) + f" per {var}"})
        else:
            out.steps.append({"step": "reshape", "done": False, "why": "the planned columns are no longer all there"})


MISSING_WORDS = {"nan", "none", "na", "n/a", "#n/a", "null", "-", "--", "?", "", "<na>", "nat"}
TOTAL_LABEL = re.compile(r"^\s*(grand\s+|sub\s*-?\s*)?totals?\s*:?\s*$|^\s*(sum|overall|all)\s*$", re.I)


def _as_number(col: pd.Series) -> pd.Series:
    return pd.to_numeric(col.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")


def total_rows(frame: pd.DataFrame) -> list[int]:
    """Rows labelled 'Total' / 'Grand Total' whose numbers equal the sum of the other rows in their group
    (the rows sharing their other labels and their year). A label alone is not enough: 'Total' can be a name."""
    if len(frame) < 3:
        return []
    nums = {c: _as_number(frame[c]) for c in frame.columns}
    filled = {c: frame[c].map(lambda v: not _blank(v) and str(v).strip().lower() not in MISSING_WORDS) for c in frame.columns}
    numeric = [c for c, v in nums.items() if filled[c].any() and v[filled[c]].notna().mean() >= 0.95]
    labels = [c for c in frame.columns if c not in numeric]
    if not labels or len(numeric) < 2:
        return []
    yearish = [c for c in numeric if (v := nums[c].dropna()).size and (v == v.round()).all() and v.between(1800, 2100).all()]
    sums = [c for c in numeric if c not in yearish]
    found = []
    for L in labels:
        text = frame[L].map(str)
        hits = np.flatnonzero(text.str.match(TOTAL_LABEL).to_numpy())
        if not len(hits) or len(hits) > 0.34 * len(frame):
            continue
        keys = [c for c in labels if c != L] + yearish
        key = pd.Series("", index=frame.index)
        for c in keys:
            key = key + "|" + frame[c].map(str)
        values = pd.DataFrame({c: nums[c] for c in sums})
        said = text.str.strip().str.lower()
        for word in sorted(set(said.iloc[hits])):  # 'grand total' rows against every other row of their group
            mine = np.flatnonzero((said == word).to_numpy())
            is_total = np.zeros(len(frame), dtype=bool)
            is_total[mine] = True
            body, bkey = values[~is_total], key[~is_total]
            sum_by = body.groupby(bkey).sum(min_count=1)
            first_by = body.groupby(bkey).agg(["min", "max"])
            size = bkey.value_counts()
            found += [int(i) for i in mine if _adds_up(i, key.iloc[i], sums, nums, sum_by, first_by, size)]
    return sorted(set(found))


def _adds_up(i, k, sums, nums, sum_by, first_by, size) -> bool:
    if k not in sum_by.index:
        return False
    ok = checked = 0
    for c in sums:
        v = nums[c].iloc[i]
        if v != v:
            continue
        if size[k] >= 2 and first_by.at[k, (c, "min")] == v == first_by.at[k, (c, "max")]:
            continue                                   # the same in every row of the group (volunteers): not a sum
        checked += 1
        ok += abs(sum_by.at[k, c] - v) <= 0.005 * max(1.0, abs(v)) + 0.5
    return checked >= 2 and ok >= max(2, 0.67 * checked)
