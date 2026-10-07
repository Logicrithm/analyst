"""Grading for Part 2 (cleaning): compare a cleaner's output with the true clean table, cell by cell.

A cleaner is a function  cleaner(path, answers: dict, confirm_all: bool) -> Cleaned-like object with
    frame      the cleaned table (clean column names, typed values, one row per clean row, in order)
    units      {column: unit}
    proposals  [{"row", "column", "kind", ...}]   every judgement fix it proposed (applied or not)
    flags      [{"row", "column", "flag"}]
confirm_all=True plays a person who says yes to every proposal.

Scores (all higher-is-better, so the baseline ratchet works):
    kept_right      cells that were right in the file and are still right   (1 - harm)
    traps_kept      look-alikes, rare real values and legitimate extremes left alone
    fix:<kind>      error cells of that kind that now hold the true value
    found:<kind>    judgement errors that were proposed or fixed
    changes_right   of the cells the cleaner changed, the share now right
    (Raha only) raha_changes_right counts corrections that claim a value; raha_emptied_were_wrong
    counts cells emptied as missing or unreadable that really were wrong in the dirty file
    flags_found     expected flags (outliers) raised
    columns, units, rows   the table's shape
A case whose shape is wrong can't be compared cell by cell: all its cells count as wrong.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
from pathlib import Path

import pandas as pd

from analyst.values import parse_number

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "testdata" / "clean"
RAHA = ROOT / "external" / "raha" / "datasets"
RAHA_SETS = ["beers", "flights", "hospital", "movies_1", "rayyan", "tax"]
JUDGEMENT = {"typo", "entity_conflict", "impossible"}

_INT = re.compile(r"-?\d+")
_FLOAT = re.compile(r"-?\d+(\.\d+)?")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ISO_DT = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})")


def _missing(v) -> bool:
    if v is None:
        return True
    try:
        return bool(pd.isna(v)) if not isinstance(v, (list, dict, str)) else False
    except (TypeError, ValueError):
        return False


def canon(v, typ: str):
    """A value in comparable form for its true type; text that isn't plainly that type stays ('raw', text)."""
    if _missing(v):
        return None
    if hasattr(v, "item") and not isinstance(v, str):
        v = v.item()
    if typ == "string":
        return v if isinstance(v, str) else ("raw", str(v))
    if typ == "boolean":
        return bool(v) if isinstance(v, bool) else ("raw", str(v))
    if typ == "integer":
        if isinstance(v, bool):
            return ("raw", str(v))
        if isinstance(v, str):
            return int(v) if _INT.fullmatch(v) else ("raw", v)
        if isinstance(v, float):
            return int(v) if v.is_integer() else ("raw", repr(v))
        return int(v)
    if typ == "float":
        if isinstance(v, bool):
            return ("raw", str(v))
        if isinstance(v, str):
            return round(float(v), 6) if _FLOAT.fullmatch(v) else ("raw", v)
        return round(float(v), 6)
    if typ == "date":
        if isinstance(v, (dt.datetime, pd.Timestamp)):
            return v.strftime("%Y-%m-%d") if (v.hour, v.minute, v.second) == (0, 0, 0) else ("raw", str(v))
        if isinstance(v, dt.date):
            return v.isoformat()
        return v if isinstance(v, str) and _ISO_DATE.fullmatch(v) else ("raw", str(v))
    if typ == "datetime":
        if isinstance(v, (dt.datetime, pd.Timestamp)):
            return v.strftime("%Y-%m-%d %H:%M:%S")
        m = _ISO_DT.fullmatch(v) if isinstance(v, str) else None
        return f"{m.group(1)} {m.group(2)}" if m else ("raw", str(v))
    if typ == "time":
        if isinstance(v, dt.time):
            return v.strftime("%H:%M")
        return v[:5] if isinstance(v, str) and re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", v) else ("raw", str(v))
    raise ValueError(typ)


def load_keys(split: str) -> list[dict]:
    keys = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((CLEAN / "expected").glob("*.json"))]
    return [k for k in keys if k["split"] == split]


def _cell(frame, r, name):
    return frame[name].iloc[r]


def grade_case(card, key, out) -> None:
    name, cols, rows = key["name"], key["columns"], key["rows"]
    names = [c["name"] for c in cols]
    kinds = {(r, c): k for r, c, k, _ in key["cells"]}
    dirty = {(r, c): t for r, c, _, t in key["cells"]}
    keep = {(r, c) for r, c, _ in key["keep"]}
    frame = None if out is None else out.frame
    got_names = [] if frame is None else [str(c) for c in frame.columns]
    card.check("columns", name, names, got_names)
    for c in cols:
        if c["unit"]:
            card.check("units", f"{name} :: {c['name']}", c["unit"], None if out is None else out.units.get(c["name"]))
    card.check("rows", name, len(rows), None if frame is None else len(frame))
    shape_ok = frame is not None and len(frame) == len(rows) and set(names) <= set(got_names)

    if key["reshaped"]:
        want = sorted(tuple(str(canon(v, c["type"])) for v, c in zip(row, cols)) for row in rows)
        got = [] if not shape_ok else sorted(
            tuple(str(canon(_cell(frame, r, c["name"]), c["type"])) for c in cols) for r in range(len(frame)))
        card.check("reshape", name, True, want == got)
        return

    proposed = set()
    if out is not None:
        proposed = {(p["row"], p["column"]) for p in out.proposals}
    for r, row in enumerate(rows):
        for ci, (truth, c) in enumerate(zip(row, cols)):
            where = f"{name} :: row {r} {c['name']}"
            want = canon(truth, c["type"])
            got = canon(_cell(frame, r, c["name"]), c["type"]) if shape_ok else ("shape wrong",)
            kind = kinds.get((r, ci))
            if kind is None:
                card.check("kept_right", where, want, got)
            else:
                card.check(f"fix:{kind}", f"{where} {dirty[(r, ci)]!r}", want, got)
                if kind in JUDGEMENT:
                    card.check(f"found:{kind}", where, True, shape_ok and ((r, c["name"]) in proposed or got == want))
            if (r, ci) in keep:
                card.check("traps_kept", where, want, got)
            before = canon(key["texts"][r][ci], c["type"])         # what the file says
            if shape_ok and got != before:
                card.check("changes_right", f"{where} {before!r}", want, got)
    flags = set() if out is None else {(f["row"], f["column"], f["flag"]) for f in out.flags}
    for r, ci, flag in key["flags"]:
        card.check("flags_found", f"{name} :: row {r} {cols[ci]['name']}", True, (r, cols[ci]["name"], flag) in flags)


# ---------------------------------------------------------------- Raha (real dirty/clean pairs)

_TIME12 = re.compile(r"(\d{1,2}):(\d{2})\s*([ap])\.?\s*m\.?", re.I)


_YES, _NO = {"y", "yes", "true", "t"}, {"n", "no", "false", "f"}


def raha_norm(v, units: bool = False):
    """Raha's clean files are text; compare meaning, not spelling: numbers as numbers, '10:30 p.m.' as
    22:30, Y and True as yes, 'NaN' as missing, and case ignored (measured 2026-10-06: Raha corrects
    no error by case alone, 0 of 122,167 in the build half, so ignoring case hides no error there).
    units=True also reads '109 min' as 109: Raha is inconsistent about units (its beers answers turn
    '12.0 oz' into '12', its movies answers keep '109 min'), so whether a cell is an error is decided
    without units, and whether an output is right is decided with them."""
    if _missing(v):
        return None
    if hasattr(v, "item") and not isinstance(v, str):
        v = v.item()
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return round(float(v), 6) if math.isfinite(float(v)) else None
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return v.strftime("%Y-%m-%d %H:%M:%S") if (v.hour, v.minute, v.second) != (0, 0, 0) else v.strftime("%Y-%m-%d")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, dt.time):
        return v.strftime("%H:%M")
    s = str(v).strip()
    if s == "" or s.casefold() == "nan":
        return None
    if _FLOAT.fullmatch(s):
        return round(float(s), 6)
    m = _TIME12.fullmatch(s)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
        return f"{h:02d}:{m.group(2)}"
    with_unit = parse_number(s) if units else None      # '109 min' is 109 minutes, '$12' is 12 dollars
    if with_unit is not None and with_unit[1] is not None:
        return round(float(with_unit[0]), 6)
    folded = s.casefold()
    return "yes" if folded in _YES else "no" if folded in _NO else folded


def raha_jobs(half: str, half_of) -> list[str]:
    return [d for d in RAHA_SETS if (RAHA / d / "dirty.csv").exists() and half_of(d) == half]


def grade_raha(card, dataset: str, out, snake) -> None:
    """Defaults mode: no person, duplicates kept so rows line up with the clean file."""
    dirty = pd.read_csv(RAHA / dataset / "dirty.csv", dtype=str, keep_default_na=False)
    clean = pd.read_csv(RAHA / dataset / "clean.csv", dtype=str, keep_default_na=False)
    card.check("raha_rows", dataset, len(clean), None if out is None else len(out.frame))
    ok = out is not None and len(out.frame) == len(clean)
    names = {} if out is None else {str(c): c for c in out.frame.columns}
    for j, header in enumerate(dirty.columns):
        col = names.get(snake(header))
        d_col, c_col = dirty.iloc[:, j].tolist(), clean.iloc[:, j].tolist()
        o_col = out.frame[col].tolist() if ok and col is not None else d_col   # a dropped column changed nothing
        for d, c, o in zip(d_col, c_col, o_col if ok else d_col):
            nd, nc, no = raha_norm(d), raha_norm(c), raha_norm(o)
            uc, uo = raha_norm(c, units=True), raha_norm(o, units=True)     # right or not: by meaning
            if not ok:
                no = uo = ("shape wrong",)
            if nd == nc:
                card.check(f"raha_kept_right:{dataset}", dataset, uc, uo)
            else:                                 # an error is fixed only if the output changed
                card.check(f"raha_fixed:{dataset}", dataset, uc, uo if no != nd else ("unchanged", d))
            if no != nd and no is not None:      # a claimed correction: is it the right value?
                card.check("raha_changes_right", f"{dataset} :: {header} {d!r}", uc, uo)
            elif no != nd:                        # emptied (missing code or unreadable): was it really wrong?
                card.check("raha_emptied_were_wrong", f"{dataset} :: {header} {d!r}", True, nd != nc)
    if not ok:
        return
    # Step 4's proposals (not applied without a person): was the cell really wrong, and is the
    # proposed value the right one?
    by_name = {snake(h): j for j, h in enumerate(dirty.columns)}
    for p in out.proposals:
        j = by_name.get(p["column"])
        if j is None:
            continue
        d, c = dirty.iat[p["row"], j], clean.iat[p["row"], j]
        where = f"{dataset} :: {p['kind']} {p['column']} {d!r} -> {p['proposed']!r}"
        card.check(f"raha_proposed_cell_wrong:{p['kind']}", where, True, raha_norm(d) != raha_norm(c))
        if p["proposed"] is not None:
            card.check(f"raha_proposed_value_right:{p['kind']}", where, raha_norm(c, units=True),
                       raha_norm(p["proposed"], units=True))
