"""Analyst Studio: a local page for trying Parts 1 and 2 by hand.

    .venv/Scripts/python app/server.py            then open http://127.0.0.1:8765

Runs only on this computer: it listens on 127.0.0.1 (no other machine can reach it), loads nothing from
the internet, and writes only inside the project folder (uploads in output/uploads/, results in
output/intake/ and output/clean/). Every request from the page carries a token made at start-up, so
another web page in the same browser can't drive it.

One request does the work: /api/analyze runs Part 1 (understand) and Part 2 (clean) with the person's
answers so far and returns everything the page shows, already grouped: the summary, what was noticed,
every column with its profile and a small chart, the questions, the fixes grouped by what they did, the
decisions that need a yes, and the cleaned table.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import uuid
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst.ask import from_answers  # noqa: E402
from analyst.clean import clean_record  # noqa: E402
from analyst.clean_ask import cleaning_questions  # noqa: E402
from analyst.clean_output import save_cleaning  # noqa: E402
from analyst.clean_suspicious import apply_proposals  # noqa: E402
from analyst.explore import explore_cleaned, meanings, strength  # noqa: E402
from analyst.explore_output import chart, finding_record, save_exploration  # noqa: E402
from analyst.features import features_cleaned  # noqa: E402
from analyst.features_output import save_features  # noqa: E402
from analyst.model import model_featured, save_model  # noqa: E402
from analyst.review import review_modelled, save_review  # noqa: E402
from analyst.report import build_report, records_of, save_report  # noqa: E402
from analyst.sales import for_goal, sales_review  # noqa: E402
from analyst.features_output import summary as feature_summary  # noqa: E402
from analyst.explore_profile import profile_table  # noqa: E402
from analyst.intake import _plain, _understand, build_record_and_table, save_record  # noqa: E402

STATIC = Path(__file__).parent / "static"
OUTPUT = ROOT / "output"
UPLOADS = OUTPUT / "uploads"
CHECKED = OUTPUT / "checked"            # every file opened here: a log, and a copy of files kept elsewhere
FEEDBACK = OUTPUT / "feedback" / "feedback.jsonl"
NL = chr(10)                            # one JSON object per line
LOG = True                              # off with --no-log (a developer's preview must not fill the owner's log)
TOKEN = secrets.token_urlsafe(18)
PREVIEW_ROWS = 100
MAX_CHANGES = 3000
DATA_SUFFIXES = {".csv", ".txt", ".tsv", ".xlsx", ".xls", ".json", ".jsonl", ".parquet", ".gz"}

GROUPS = [
    ("uploads", "Files you opened", UPLOADS, None),
    ("rbi", "Your RBI files", ROOT / "external" / "manual", None),
    ("clean", "Practice: messy data to clean", ROOT / "testdata" / "clean" / "files", ROOT / "testdata" / "clean" / "expected"),
    ("read", "Practice: tricky files to read", ROOT / "testdata" / "files", ROOT / "testdata" / "expected"),
    ("real", "Real datasets", ROOT / "external" / "real", None),
]


def list_files() -> list[dict]:
    groups = []
    for key, title, folder, keys in GROUPS:
        if not folder.exists():
            continue
        items = []
        for p in sorted(folder.iterdir()):
            if not p.is_file() or not any(p.name.lower().endswith(s) for s in DATA_SUFFIXES):
                continue
            hint = None
            if keys is not None and (keys / f"{p.name}.json").exists():
                hint = json.loads((keys / f"{p.name}.json").read_text(encoding="utf-8")).get("trap")
            items.append({"name": p.name, "path": str(p), "size": p.stat().st_size, "hint": hint})
        groups.append({"key": key, "title": title, "files": items})
    return groups


def _str(v) -> str:
    v = _plain(v)
    return "" if v is None else str(v)


def _preview(frame, rows=PREVIEW_ROWS) -> dict:
    head = frame.head(rows)
    return {"columns": [str(c) for c in head.columns],
            "rows": [[_str(v) for v in r] for r in head.itertuples(index=False, name=None)],
            "total": int(len(frame))}


def _histogram(s: pd.Series, prof: dict) -> dict | None:
    """A small chart for a column: number ranges for amounts and measures, months (or days) for dates."""
    present = s.dropna()
    if present.empty:
        return None
    if prof["type"] == "number":
        if prof.get("note") or prof["distinct"] <= 10:
            return None                                  # ids, codes and small counts get value bars instead
        x = present.astype(float).to_numpy()
        x = x[np.isfinite(x)]
        # Leave values off the chart only when they are far out (beyond 3 times the middle half's width).
        q1, q3 = np.quantile(x, [0.25, 0.75])
        lo, hi = max(x.min(), q1 - 3 * (q3 - q1)), min(x.max(), q3 + 3 * (q3 - q1))
        if q3 == q1:
            lo, hi = x.min(), x.max()
        inside = x[(x >= lo) & (x <= hi)]
        if inside.size == 0 or lo == hi:
            return None
        counts, edges = np.histogram(inside, bins=16, range=(lo, hi))
        return {"kind": "range", "counts": counts.tolist(), "edges": [float(e) for e in edges],
                "outside": int(x.size - inside.size)}
    if prof["type"] == "date":
        days = pd.to_datetime(pd.Series(list(present)), errors="coerce").dropna()
        if days.empty:
            return None
        span = (days.max() - days.min()).days
        key = days.dt.strftime("%Y-%m") if span > 62 else days.dt.strftime("%Y-%m-%d")
        counts = key.value_counts().sort_index()
        if len(counts) > 60:                             # long series: by year
            counts = days.dt.strftime("%Y").value_counts().sort_index()
        return {"kind": "time", "labels": counts.index.tolist(), "counts": [int(c) for c in counts]}
    return None


# What an answer changes, so the page can say so (tests/test_app.py flips each answer and checks):
#   cleaning - the cleaned table;  columns - what a column is taken to be;
#   noted    - written into the record only;  later - kept for the analysis after cleaning.
EFFECTS = {"date_order": "cleaning", "missing": "cleaning", "missing_codes": "cleaning", "formats": "cleaning", "text_numbers": "cleaning",
           "duplicates": "cleaning", "reshape": "cleaning", "sections": "cleaning", "pii": "cleaning",
           "sheet": "cleaning", "codes": "columns", "order": "columns", "order_fix": "columns",
           "totals": "noted", "tables": "noted", "headers": "noted"}


def effect_of(qid: str) -> str:
    return EFFECTS.get(qid.split(":")[0], "later")


BINS = 60                               # the cleaning page's strips: where in the table the changes are


def _bin(row: int, rows: int) -> int:
    return min(BINS - 1, row * BINS // max(rows, 1))


def _change_groups(cleaned, types: dict) -> list[dict]:
    """Every change, grouped by column and what it did, with a few before -> after examples, and how many
    fell in each of BINS equal slices of the table, top to bottom."""
    groups, rows = {}, len(cleaned.frame)
    for x in cleaned.changes:
        g = groups.setdefault((x["column"], x["rule"]), {"column": x["column"], "rule": x["rule"], "count": 0,
                                                         "examples": [], "seen": set(), "bins": [0] * BINS})
        g["count"] += 1
        g["bins"][_bin(x["row"], rows)] += 1
        pair = (_str(x["before"]), _str(x["after"]))
        if pair not in g["seen"] and len(g["examples"]) < 4:
            g["seen"].add(pair)
            g["examples"].append({"before": pair[0], "after": pair[1], "row": x["origin"] + 1})
    out = [{k: v for k, v in g.items() if k != "seen"} for g in groups.values()]
    for col, t in types.items():                          # one-to-one readings recorded once per column
        if t.get("mapping"):
            present = np.flatnonzero(cleaned.frame[col].notna().to_numpy()) if col in cleaned.frame.columns else []
            bins = [0] * BINS
            for r in present:
                bins[_bin(int(r), rows)] += 1
            out.append({"column": col, "rule": f"{t['type']} written as text", "count": len(present),
                        "examples": [{"before": _str(a), "after": _str(b), "row": None} for a, b in t["mapping"][:4]],
                        "mapping": True, "bins": bins})
    return sorted(out, key=lambda g: -g["count"])


def _fixed(frame, ds, to_clean) -> list[str]:
    """Columns that describe where or what a row is (latitude; a number that never changes within a state)."""
    from types import SimpleNamespace
    from analyst.table import fixed_per_thing
    info = SimpleNamespace(kind=ds["kind"], key=[to_clean.get(k, k) for k in ds["key"]],
                           time_column=to_clean.get(ds["time_column"], ds["time_column"]))
    try:
        return sorted(fixed_per_thing(info, frame))
    except Exception:
        traceback.print_exc()
        return []


def _base(path: str, sheet: str | None, answers: dict) -> dict:
    """Parts 1 and 2 and everything the page shows about them. Slow on a big file, so cached by analyze()."""
    record, res = build_record_and_table(path, sheet=sheet or None, ask=from_answers(answers), understand=understood)
    cleaned = clean_record(record, res=res)              # nothing judged is applied yet
    questions, unclear = cleaning_questions(cleaned)
    asked = []
    for q in questions:
        given = answers.get(q.id)
        answer = given if given in (q.options or []) else q.default
        mine = [p for p in cleaned.proposals if q.id in (p.get("family"), p.get("group"))
                and (p["proposed"] is not None or p["kind"] == "impossible")]          # impossible: emptied
        asked.append({"id": q.id, "question": q.text, "why": q.why, "options": q.options, "answer": answer,
                      "default": q.default, "confirmed": given in (q.options or []), "column": q.column,
                      "count": len(mine),
                      "examples": [{"row": p["row"] + 1, "before": _str(p["value"]), "after": _str(p["proposed"]),
                                    **_entity_key(cleaned, p)} for p in mine[:5]]})
    apply_proposals(cleaned, {a["id"]: a["answer"] for a in asked})
    cleaned.asked = asked
    frame = cleaned.frame

    types = next((s for s in cleaned.steps if s["step"] == "types" and s.get("done")), {"columns": {}})["columns"]
    means = meanings(cleaned)
    profile = profile_table(frame, cleaned.units, means)
    by_file = {c["name"]: c for c in record["columns"]}
    columns = []
    for col in frame.columns:
        src = cleaned.names.get(col)
        first = src[0] if isinstance(src, list) else src
        ic = by_file.get(first, {})
        columns.append({"name": col, "source": src, "meaning": means.get(col), "type": types.get(col, {}).get("type"),
                        "unit": cleaned.units.get(col), "profile": profile[col],
                        "chart": _histogram(frame[col], profile[col]),
                        "flags": ic.get("flags", []), "why": ic.get("meaning_evidence"),
                        "missing_tokens": [t for t in ic.get("missing_tokens", []) if t],
                        "levels": ic.get("levels")})

    cells = int(frame.size)
    missing_cells = int(frame.isna().sum().sum())
    changed = {}
    for col, t in types.items():          # a one-to-one reading is logged once per column: undo it per cell
        if t.get("mapping") and col in frame.columns:
            back = {_str(after): _str(before) for before, after in t["mapping"]}
            for i, v in enumerate(frame[col].head(PREVIEW_ROWS)):
                if _str(v) in back:
                    changed.setdefault(str(i), {})[col] = [back[_str(v)], _str(v), f"{t['type']} written as text"]
    for x in cleaned.changes:
        if x["row"] < PREVIEW_ROWS:
            changed.setdefault(str(x["row"]), {})[x["column"]] = [_str(x["before"]), _str(x["after"]), x["rule"]]
    steps = []
    for s in cleaned.steps:
        if s["step"] in ("types", "suspicious") and s.get("done"):
            continue
        brief = {k: v for k, v in s.items() if k != "removed_rows"}
        if "removed_rows" in s:
            brief["removed"] = len(s["removed_rows"])
            brief["examples"] = [{"row": r["row"] + 1, "values": [_str(v) for v in r["values"] if _str(v)][:6]}
                                 for r in s["removed_rows"][:5]]
        steps.append(brief)

    ds, f, rd = record["dataset"], record["file"], record["reading"]
    to_clean = {src: col for col, src in cleaned.names.items() if isinstance(src, str)}   # file name -> page name
    pii = record["person"]["pii"] or {}
    out = {
        "file": {"name": f["name"], "path": f["path"], "sha256": f["sha256"], "format": f["format"], "encoding": f["encoding"],
                 "dialect": f["dialect"], "sheet": f["sheet"], "sheets": rd["sheets"], "size": f["size_bytes"]},
        "reading": {"header_row": rd["header_row"], "header_rows": rd["header_rows"], "footer_lines": rd["footer_lines"],
                    "section_rows": len(rd["section_rows"]), "rows_read": rd["n_rows"],
                    "columns_read": len(record["columns"])},
        "table": {"rows": int(len(frame)), "columns": int(len(frame.columns)), "grain": ds["grain"],
                  "kind": ds["kind"], "key": [to_clean.get(k, k) for k in ds["key"]], "time_column": to_clean.get(ds["time_column"], ds["time_column"]), "frequency": ds["frequency"],
                  "missing_periods": ds["n_missing_periods"], "duplicates": ds["duplicate_rows"],
                  "layout": ds["layout"], "targets": [to_clean.get(t["column"], t["column"]) for t in ds["target_candidates"]],
                  "leakage": ds["leakage_columns"], "facts": ds["functional_dependencies"],
                  "fixed": _fixed(frame, ds, to_clean)},
        "health": {"cells": cells, "missing_cells": missing_cells,
                   "complete": round(1 - missing_cells / cells, 4) if cells else 1.0,
                   "columns_with_missing": int((frame.isna().sum() > 0).sum()),
                   "personal": [to_clean.get(c, c) for c in pii.get("columns", [])],
                   "personal_handling": pii.get("handling")},
        "warnings": [{"flag": w["flag"], "where": ("column:" + to_clean.get(w["where"][7:], w["where"][7:]))
                      if w["where"].startswith("column:") else w["where"]} for w in record["warnings"]],
        "columns": columns,
        "fixes": {"groups": _change_groups(cleaned, types), "total": len(cleaned.changes)},
        "decisions": asked,
        "unclear": [{"row": p["origin"] + 1, "column": p["column"], "value": p["value"], "evidence": p["evidence"]}
                    for p in unclear],
        "proposals": {"total": len(cleaned.proposals), "applied": sum(p["applied"] for p in cleaned.proposals)},
        "steps": steps,
        "flags": cleaned.flags[:500],
        "preview": _preview(frame), "changed": changed,
        "original": _preview(res.frame, 50),
    }
    dq = next((q for q in record["person"].get("asked", []) if q.get("id") == "duplicates"), None)
    skip = re.findall(r"except (?:the row number )?'([^']+)'", dq["question"]) if dq else []
    out["duplicate_examples"] = _duplicate_examples(res.frame, skip=skip)
    out.update(_person_parts(record, cleaned, out))
    out["checked"] = log_checked(record, len(frame), len(frame.columns))
    return {"record": record, "cleaned": cleaned, "out": out}


def _entity_key(cleaned, p) -> dict:
    """For a value that disagrees with other rows: the column and value those rows share, to say it plainly."""
    group = str(p.get("group") or "")
    if not group.startswith("entity:"):
        return {}
    a, b = group[7:].split("->", 1)
    key = a if p["column"] == b else b
    try:
        return {"key": key, "key_value": _str(cleaned.frame.at[p["row"], key])}
    except (KeyError, ValueError):
        return {}


def _duplicate_examples(frame, groups=3, skip=()) -> list:
    """A few rows that are copies of each other, as in the file (skip: a row-number column that differs), so
    the question about them shows them."""
    cols = [c for c in frame.columns if str(c) not in set(skip)]
    try:
        dup = frame[frame.duplicated(subset=cols, keep=False)]
        keys = pd.util.hash_pandas_object(dup[cols], index=False)
    except TypeError:                                      # a column of unhashable values: no examples
        return []
    out = []
    for _, g in dup.groupby(keys.to_numpy(), sort=False):
        out.append({"rows": [int(i) + 2 for i in g.index[:4]], "copies": int(len(g)),     # +2: header line, count from 1
                    "values": {str(c): _str(g.iloc[0][c])[:60] for c in cols if _str(g.iloc[0][c]) != ""}})
        if len(out) >= groups:
            break
    return out


def _person_parts(record, cleaned, out) -> dict:
    """What the page shows that depends on the goal, the outcome and the other answers that don't change the
    cleaning: worked out again in a moment when only those answers change."""
    to_clean = {src: col for col, src in cleaned.names.items() if isinstance(src, str)}
    target = to_clean.get(record["person"].get("target"), record["person"].get("target"))
    return {"person": {k: record["person"][k] for k in ("goal", "analysis_type", "causal_warning", "target",
                                                        "population", "pii")},
            "questions": [{**q, "effect": effect_of(q["id"])} for q in record["person"]["asked"]],
            "trend": _trend(cleaned.frame, out["table"]["time_column"], meanings(cleaned), cleaned.units, target)}


TREND_MEANINGS = ("currency", "measure", "count")     # the main amount first, then a measurement, then a count
MAX_PERIODS = 36


def _trend(frame, time_col, means, units, target=None) -> dict | None:
    """The overview's chart: the main amount's typical (middle) value per month, from a dated table. The
    median, not the sum: a month with more rows is not a month with bigger values. None when there is no date
    column or no amount, or fewer than 3 months."""
    if not time_col or time_col not in frame.columns:
        return None
    from analyst.explore_relations import as_time
    when = as_time(frame[time_col])                       # dates may be stored as plain date objects
    if when.notna().mean() < 0.5:
        return None
    col = target if (target in frame.columns and target != time_col and means.get(target) in TREND_MEANINGS
                     and pd.api.types.is_numeric_dtype(frame[target])) else None    # what the person asked about, first
    for meaning in TREND_MEANINGS:
        if col:
            break
        col = next((c for c in frame.columns if means.get(c) == meaning and c != time_col
                    and pd.api.types.is_numeric_dtype(frame[c])), None)
    if not col:
        return None
    rows = pd.DataFrame({"when": when, "value": pd.to_numeric(frame[col], errors="coerce")}).dropna()
    if rows.empty:
        return None
    by = rows.groupby(rows["when"].dt.to_period("M"))["value"]
    med, size = by.median(), by.size()
    if len(med) < 3:
        return None
    med, size = med.tail(MAX_PERIODS), size.tail(MAX_PERIODS)
    return {"column": col, "by": time_col, "unit": units.get(col), "how": "median",
            "labels": [str(x) for x in med.index], "values": [float(v) for v in med.values], "rows": [int(v) for v in size.values]}


# ---------------------------------------------------------------- remembering work, and doing it ahead

# Reading a big file takes seconds: each file (unchanged on disk) is read and sized up once.
UNDERSTOOD: dict = {}
# Cleaning depends only on the cleaning answers: changing the goal, the outcome or "is this a sample?" reuses it.
CLEANED: dict = {}
# Everything after cleaning depends on every answer: one state per file, sheet and set of answers.
CACHE: dict = {}
CACHE_SIZE = 3
CACHE_LOCK = threading.RLock()
BASE_LOCK = threading.Lock()            # one file is read and cleaned at a time: it is CPU-heavy
LATER = {"goal", "analysis_type", "target", "grain", "population", "last_period", "leakage", "after"}   # don't change cleaning
STEPS = ["insights", "explained", "explored", "featured", "report"]          # the analysis, made in the background
NO_TARGET_STEPS = ["insights", "explained", "explored", "report"]           # without an outcome there is nothing to feature
ON_DEMAND = ["modelled", "reviewed"]                           # a model only when someone opens its page
ALL_STEPS = STEPS + ON_DEMAND
STEP_WORDS = {"insights": "Insights", "explained": "Plain explanations", "explored": "Findings", "featured": "Features", "modelled": "Model", "reviewed": "Review",
              "report": "Report"}
LATEST: dict = {}                       # file -> the answers last asked about: older background work stops
BACKGROUND_WAIT = 1.0                   # seconds: answers applied one after another start one background job


def _file_key(path, sheet):
    st = Path(path).stat()
    return (str(Path(path).resolve()), st.st_mtime_ns, st.st_size, sheet or "")


def _key(path, sheet, answers):
    return (*_file_key(path, sheet), json.dumps(answers, sort_keys=True))


def _clean_key(path, sheet, answers):
    return _key(path, sheet, {k: v for k, v in answers.items() if k.split(":")[0] not in LATER})


# ---- the cleaned file kept on disk, so opening it again (even after a restart) skips reading and cleaning.
# Keyed by the file (path, size, time it changed), the answers that change cleaning, and the code itself: an
# update to the analyst never serves a cleaning made by older code. Only this computer's own files; pickle is
# Python's save format for whole objects (the cleaning's record is not a table, so Parquet can't hold it).
DISK = ROOT / "output" / "cache"
DISK_KEEP = 5
CODE_STAMP = None


def _code_stamp() -> str:
    global CODE_STAMP
    if CODE_STAMP is None:
        import hashlib
        h = hashlib.sha256()
        for f in sorted((ROOT / "analyst").glob("*.py")) + [Path(__file__)]:
            h.update(f.read_bytes())
        CODE_STAMP = h.hexdigest()[:16]
    return CODE_STAMP


def _disk_name(ck) -> Path:
    import hashlib
    return DISK / (hashlib.sha256(json.dumps([*ck, _code_stamp()], default=str).encode()).hexdigest()[:24] + ".pkl")


def _disk_load(ck):
    import pickle
    f = _disk_name(ck)
    if not f.exists():
        return None
    try:
        with open(f, "rb") as fh:
            base = pickle.load(fh)
        f.touch()                                          # recently used: kept longest
        return base
    except Exception:                                      # a half-written or old file: made again
        f.unlink(missing_ok=True)
        return None


def _disk_save(ck, base) -> None:
    import pickle
    try:
        DISK.mkdir(parents=True, exist_ok=True)
        tmp = _disk_name(ck).with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            pickle.dump(base, fh, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(_disk_name(ck))
        old = sorted(DISK.glob("*.pkl"), key=lambda p: p.stat().st_mtime)[:-DISK_KEEP]
        for p in old:
            p.unlink(missing_ok=True)
    except Exception:                                      # the cache is a speed-up, never a reason to fail
        traceback.print_exc()


def _remember(store, key, value, size=CACHE_SIZE):
    with CACHE_LOCK:
        store.pop(key, None)
        store[key] = value                                 # most recent last
        while len(store) > size:
            store.pop(next(iter(store)))
    return value


def understood(path, sheet=None):
    """intake's _understand, once per file: the Studio reads a file again only when it changed on disk."""
    k = _file_key(path, sheet)
    with CACHE_LOCK:
        hit = UNDERSTOOD.get(k)
    if hit is not None:
        return hit
    got = _remember(UNDERSTOOD, k, _understand(Path(path), sheet), size=3)
    actual = got[0].table.get("sheet")
    if not sheet and actual:                               # the same table under its sheet's name
        _remember(UNDERSTOOD, _file_key(path, actual), got, size=3)
    return got


def _state_for(path, sheet, answers) -> dict:
    key = _key(path, sheet, answers)
    with CACHE_LOCK:
        state = CACHE.get(key)
    if state is not None:
        return _remember(CACHE, key, state)
    with BASE_LOCK:
        with CACHE_LOCK:
            state = CACHE.get(key)
        if state is not None:
            return state
        ck = _clean_key(path, sheet, answers)
        with CACHE_LOCK:
            base = CLEANED.get(ck)
        if base is None:
            base = _disk_load(key)                         # the same file with the same answers, opened before
            if base is None:
                base = _base(path, sheet, answers)
                _disk_save(key, base)
            base = _remember(CLEANED, ck, base, size=2)
            record, cleaned, out = base["record"], base["cleaned"], dict(base["out"])
            reused = False
        else:                                              # same cleaning, other goal or outcome: no new cleaning
            record, _ = build_record_and_table(path, sheet=sheet or None, ask=from_answers(answers),
                                               understand=understood)
            cleaned = copy.copy(base["cleaned"])
            cleaned.intake = record
            cleaned._screened = None                       # the screen depends on the outcome: made again
            out = dict(base["out"])
            out.update(_person_parts(record, cleaned, out))
            reused = True
        state = {"key": key, "record": record, "cleaned": cleaned, "out": out, "reused_cleaning": reused, "base": base,
                 "locks": {s: threading.Lock() for s in ALL_STEPS}, "done": set(), "errors": {},
                 "progress": {s: "idle" for s in ALL_STEPS}, "seconds": {}, "background": False}
        actual = (record.get("file") or {}).get("sheet")
        if not sheet and actual:
            # The first request names no sheet; the page then asks with the sheet's name. Both mean the same
            # table, so both find this work instead of reading the workbook a second time.
            _remember(CACHE, _key(path, actual, answers), state)
            _remember(CLEANED, _clean_key(path, actual, answers), base, size=2)
        return _remember(CACHE, key, state)


def _has_target(state) -> bool:
    return bool(state["record"]["person"].get("target"))


def ensure(state, step) -> None:
    """Make one step (and what it needs) once. The background job and a click on the page share the work:
    whoever comes second waits for the first and then uses its result."""
    needs = {"modelled": ["featured"], "reviewed": ["explored", "modelled"],
             "explained": ["insights"],
             "report": ["insights", "explained", "explored"] + (["featured"] if _has_target(state) else [])}
    for before in needs.get(step, []):
        ensure(state, before)
    if step in state["done"]:
        return
    with state["locks"][step]:
        if step in state["done"]:
            return
        state["progress"][step] = "running"
        start = time.time()
        try:
            if step == "insights":
                state["insights_page"] = _insights(state)
            elif step == "explained":
                state["explained"] = _explain(state)
                if state["explained"] is None:
                    state["progress"][step] = "skipped"
            elif step == "explored":
                state["explored"] = explore_cleaned(state["cleaned"])
                state["explore_page"] = explore_page(state["explored"])
            elif step == "featured":
                state["featured"] = features_cleaned(state["cleaned"])
                state["features_page"] = features_page(state["featured"])
            elif step == "modelled":
                if state["featured"].target is None:
                    state["progress"][step] = "skipped"
                else:
                    try:
                        state["modelled"] = model_featured(state["featured"])
                        state["model_page"] = model_page(state["modelled"])
                    except ValueError as exc:                # too few rows, no outcome: said on the page
                        state["model_page"] = {"error": str(exc)}
            elif step == "reviewed":
                if state.get("modelled") is None:
                    state["progress"][step] = "skipped"
                else:
                    state["reviewed"] = review_modelled(state["modelled"], state.get("explored"))
                    state["review_page"] = review_page(state["reviewed"])
            elif step == "report":
                missing = (state.get("model_page") or {}).get("error")
                state["report"] = build_report(records_of(state["cleaned"], state.get("explored"), state.get("featured"),
                                                          state.get("modelled"), state.get("reviewed"),
                                                          f"No model: {missing}" if missing else None,
                                                          drivers=state.get("drivers"), pick=state.get("pick")))
                state["report_page"] = report_page(state["report"])
            if state["progress"][step] == "running":
                state["progress"][step] = "done"
        except Exception as exc:
            state["progress"][step] = "error"
            state["errors"][step] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            state["seconds"][step] = round(time.time() - start, 1)
            state["done"].add(step)


def _sales(state):
    """The sales review depends only on the cleaning: made once per cleaned table, shared by every goal."""
    base = state["base"]
    with base.setdefault("sales_lock", threading.Lock()):
        if "sales" not in base:
            try:
                base["sales"] = sales_review(base["cleaned"])
            except Exception:                              # not sales data, or a shape it can't read
                traceback.print_exc()
                base["sales"] = None
    return for_goal(base["sales"], {"person": state["record"]["person"]})


def _insights(state) -> dict:
    """The main screen: the review that answers this file (insights.choose): sales, a time series, a chosen
    outcome, or a description. The same pick feeds the report."""
    from analyst.insights import choose
    sales = _sales(state)
    target = _clean_target(state)
    f = d = explored = None
    if sales and (target is None or target in {sales["roles"].get(k) for k in ("amount", "quantity", "price")}):
        pick = {"kind": "sales", "sales": sales, "target": target}
    else:
        if target is not None:
            ensure(state, "featured")
            f = state["featured"]
            if f.target is not None:
                from analyst.drivers import drivers_featured
                state["drivers"] = d = drivers_featured(f)
        else:
            ensure(state, "explored")
            explored = state.get("explored")
        pick = choose(state["cleaned"], f, d, explored, sales=False)
    state["pick"] = pick
    out = {"kind": pick["kind"]}
    for k in ("sales", "time", "outcome", "describe"):
        if pick.get(k):
            out[k] = json.loads(json.dumps(pick[k], default=float))
    if d is not None and d.record:
        out["drivers"] = json.loads(json.dumps(d.record, default=float))
    if pick["kind"] == "none":
        out["why"] = ("Nothing to explain yet: choose the column that matters most on the Overview."
                      if target is None else "That column can't be explained from this file.")
    return out


MODEL = os.environ.get("ANALYST_MODEL", "qwen2.5:7b")       # a local model in Ollama; none running: built-in words


def _explain(state):
    """Each finding's meaning from the local model, when one is running; checked by the gate (analyst/explain.py).
    The Insights page and the report then show the model's words where they passed."""
    from analyst.explain import explain_with_model, model_ready
    pick = state.get("pick") or {}
    if not pick.get("kind") or not model_ready():
        return None
    frame = state["cleaned"].frame
    codes = {c: [str(v) for v in frame[c].dropna().unique()[:12]] for c in frame.columns if frame[c].nunique() <= 12}
    goal = state["record"]["person"].get("goal")
    done = explain_with_model(pick, goal, MODEL, OUTPUT / "explain_cache.json", codes)
    k = pick["kind"]
    if state.get("insights_page") and pick.get(k):
        state["insights_page"][k] = json.loads(json.dumps(pick[k], default=float))
    return {"model": MODEL, **done}


def _clean_target(state):
    from analyst.explore import _clean_name
    t = _clean_name(state["cleaned"], state["record"]["person"].get("target"))
    return t if t in state["cleaned"].frame.columns else None


def _background(state) -> None:
    """Every step, in order, while the person reads the overview. Stops when the answers change (a newer
    job takes over) or the file is closed."""
    time.sleep(BACKGROUND_WAIT)
    for step in (STEPS if _has_target(state) else NO_TARGET_STEPS):
        if LATEST.get(state["key"][0]) != state["key"]:
            for s in ALL_STEPS:
                if state["progress"][s] == "waiting":
                    state["progress"][s] = "stopped"
            return
        try:
            ensure(state, step)
        except Exception:                                  # kept in state["errors"]; the page shows it
            traceback.print_exc()


def progress_of(state) -> dict:
    steps = [{"step": s, "name": STEP_WORDS[s], "state": state["progress"][s], "seconds": state["seconds"].get(s)}
             for s in STEPS]
    return {"steps": steps, "background": state["background"],
            "finished": all(x["state"] not in ("waiting", "running") for x in steps),
            "errors": state["errors"], "reused_cleaning": state["reused_cleaning"]}


def progress(path, sheet, answers) -> dict:
    with CACHE_LOCK:
        state = CACHE.get(_key(path, sheet, answers))
    return {"known": False} if state is None else {"known": True, **progress_of(state)}


def analyze(path: str, sheet: str | None, answers: dict, save: bool = False, explore: bool = False,
            features: bool = False, modelling: bool = False, reviewing: bool = False, reporting: bool = False,
            background: bool = False, insights: bool = False) -> dict:
    """What the page shows. Parts already made (by an earlier click or the background job) come along; the
    asked-for parts are made now if they aren't ready. background=True starts the job that makes the rest."""
    if reporting or save:                                  # the report needs the analysis, not a model
        explore = True
    modelling = modelling or reviewing
    state = _state_for(path, sheet, answers)
    LATEST[state["key"][0]] = state["key"]
    if background and not state["background"]:
        # Before the person has said which column matters, only the parts that don't need it are made.
        state["background"] = True
        for s in (STEPS if "target" in answers else NO_TARGET_STEPS):
            if state["progress"][s] == "idle":
                state["progress"][s] = "waiting"
        threading.Thread(target=_background, args=(state,), daemon=True).start()
    if insights:
        ensure(state, "insights")
    if explore or reviewing or save:                       # the review compares drivers with findings
        ensure(state, "explored")
    if features or modelling or (save and _has_target(state)):
        ensure(state, "featured")
    if modelling and state["featured"].target is not None:     # a model only when its page asks for one
        ensure(state, "modelled")
    if reviewing and state.get("modelled") is not None:
        ensure(state, "reviewed")
    if reporting or save:
        ensure(state, "report")

    record, cleaned = state["record"], state["cleaned"]
    out = dict(state["out"])
    ready = lambda s: s in state["done"]
    if ready("insights") and "insights_page" in state:
        out["insights"] = state["insights_page"]
    if ready("explored") and "explore_page" in state:
        out["explore"] = state["explore_page"]
    if ready("featured") and "features_page" in state:
        out["features"] = state["features_page"]
    if ready("modelled") and "model_page" in state:
        out["model"] = state["model_page"]
    if ready("reviewed") and "review_page" in state:
        out["review"] = state["review_page"]
    elif reviewing:
        out["review"] = {"error": (out.get("model") or {}).get("error") or "Choose what to predict first (the outcome, in 'Your answers')."}
    if ready("report") and "report_page" in state:
        out["report"] = state["report_page"]
    out["progress"] = progress_of(state)
    if save:
        explored, featured = state.get("explored"), state.get("featured")
        modelled, reviewed, rep = state.get("modelled"), state.get("reviewed"), state.get("report")
        intake_path = save_record(record)
        folder = save_cleaning(cleaned)
        names = ["table.csv", "table.parquet", "changes.csv", "cleaning.json", "intake.json"]
        if explored is not None:
            save_exploration(explored, folder)
            names.append("exploration.json")
        if featured is not None:
            save_features(featured, folder)
            names += ["features.parquet", "recipe.json", "features.json"]
        if modelled is not None:
            save_model(modelled, folder)
            names += ["model.joblib", "model.json", "predictions.csv"]
        if reviewed is not None:
            save_review(reviewed, folder)
            names.append("review.json")
        if rep is not None:
            save_report(rep, folder)
            names += ["report.html", "report.md"]
        out["saved"] = {"folder": str(folder), "intake": str(intake_path),
                        "files": [{"name": n, "url": f"/api/download?file={quote(str((folder / n).relative_to(OUTPUT)))}"}
                                  for n in names]}
    return _plain(out)


def report_page(rep) -> dict:
    """Part 7 for the page: the same sections the saved report has, as text with their kinds."""
    from analyst.report import to_html
    return {"title": rep.title, "verdict": rep.verdict, "html": to_html(rep),
            "sections": [{"title": s["title"], "items": [{"text": it["text"], "kind": it["kind"]} for it in s["items"]]}
                         for s in rep.sections]}


def review_page(r) -> dict:
    """Part 6 for the page: the verdict, then every check, problems first."""
    from analyst.review import summary as review_summary
    return review_summary(r)


def model_page(m) -> dict:
    """Part 5 for the page: the headline, every candidate's cross-validated score, the held-out scores,
    what drives it, and a sample of predictions against the truth."""
    preds = m.predictions
    sample = preds.sample(min(400, len(preds)), random_state=1) if len(preds) else preds
    unit = m.featured.cleaned.units.get(m.target)
    return {"task": m.task, "target": m.target, "unit": unit, "chosen": m.chosen, "headline": m.headline,
            "beats": m.beats_baseline, "leak": m.leak, "notes": m.notes, "test": m.test, "baseline": m.baseline_test,
            "candidates": [{k: c[k] for k in ("name", "score", "ci", "metrics", "seconds")} for c in m.candidates],
            "importance": m.importance, "twins": m.twins, "classes": m.classes, "trained_on": int(len(m.featured.train)),
            "held_out": int(len(preds)),
            "sample": {"actual": [None if pd.isna(v) else (float(v) if m.task == "regression" else str(v)) for v in sample["actual"]],
                       "predicted": [float(v) if m.task == "regression" else str(v) for v in sample["predicted"]]}}


def features_page(f) -> dict:
    """Part 4 for the page: each column and what it became (or why not), the notes, and a preview."""
    s = feature_summary(f)
    t = f.table
    stats = {c: {"min": float(t[c].min()), "max": float(t[c].max()), "mean": float(t[c].mean()),
                 "yesno": bool(set(t[c].dropna().unique()) <= {0.0, 1.0})} for c in t.columns}
    head = t.head(40)
    # One real example per column: a row where the column has a value, and what its features became there.
    src = f.cleaned.frame.reset_index(drop=True)
    for item in s["plan"]:
        col, feats = item["column"], item["features"]
        if col not in src.columns:                         # made from two columns ("a or b"): no single source
            continue
        filled = src[col].notna() & src[col].astype(str).str.strip().ne("")
        if not filled.any():
            continue
        good = filled & (t[feats].sum(axis=1) > 0) if feats else filled     # one that shows something
        i = int((good if good.any() else filled).idxmax())
        item["example"] = {"value": _str(src[col].iloc[i]), "features": {c: float(t[c].iloc[i]) for c in feats}}
    return {"target": f.target_name, "rows": int(len(t)), "features": int(t.shape[1]), "train": int(len(f.train)),
            "test": int(len(f.test)), "split": f.split, "notes": f.notes, "plan": s["plan"], "stats": stats,
            "preview": {"columns": list(head.columns), "rows": [[None if pd.isna(v) else float(v) for v in r] for r in head.itertuples(index=False)]}}


MAX_HELD = 80                          # held-back results listed on the page (all are in exploration.json)


def explore_page(e) -> dict:
    """Part 3 for the page: every finding about the goal or clear enough to report, with a chart; the rest
    in a short list with the reason they were held back."""
    shown, held = [], []
    for f in e.findings:
        rec = finding_record(f)
        if f["reported"] or f["about_goal"]:
            rec["chart"] = chart(f, e.rows, e.roles)
            shown.append(rec)
        elif len(held) < MAX_HELD:
            held.append({k: rec[k] for k in ("kind", "columns", "headline", "summary", "why_not")})
    return {"goal": e.goal, "tests": e.tests, "split": e.split, "roles": e.roles, "rows": int(len(e.rows)),
            "reported": sum(f["reported"] for f in e.findings), "findings": shown, "held": held,
            "held_total": sum(not f["reported"] and not f["about_goal"] for f in e.findings),
            # every test, for the relationship map: which pairs were compared, how strong, reported or not
            "map": [{"columns": f["columns"], "kind": f["kind"], "strength": round(float(strength(f)), 4),
                     "reported": bool(f["reported"]), "headline": f["headline"]} for f in e.findings]}


# ---------------------------------------------------------------- what was checked, and feedback

def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def log_checked(record: dict, rows: int, cols: int) -> dict:
    """Note every file opened in the app, and keep a copy of files that live outside the project, so the
    same version can be analysed later even if the original is changed or moved. Same file, one copy."""
    f = record["file"]
    if not LOG:
        return {"copy": None, "kept_in_project": None, "logged": False}
    src = Path(f["path"]).resolve()
    inside = ROOT.resolve() in src.parents
    copy = None
    if not inside:
        target = CHECKED / "files" / f"{f['sha256'][:12]}_{f['name']}"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        copy = str(target)
    CHECKED.mkdir(parents=True, exist_ok=True)
    entry = {"time": _now(), "name": f["name"], "path": f["path"], "sha256": f["sha256"], "size": f["size_bytes"],
             "rows": rows, "columns": cols, "copy": copy}
    with open(CHECKED / "log.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + NL)
    return {"copy": copy, "kept_in_project": inside}


def _read_feedback() -> list[dict]:
    if not FEEDBACK.exists():
        return []
    return [json.loads(line) for line in FEEDBACK.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_feedback(data: dict) -> dict:
    verdict = data.get("verdict")
    if verdict not in ("right", "wrong", "idea"):
        raise ValueError("feedback needs a verdict: right, wrong or idea")
    entry = {"id": uuid.uuid4().hex[:12], "time": _now(),
             "file": {k: (data.get("file") or {}).get(k) for k in ("name", "path", "sha256")},
             "view": data.get("view"), "about": data.get("about") or {"kind": "general"},
             "verdict": verdict, "text": str(data.get("text") or "").strip()[:5000],
             "context": data.get("context"), "answers": data.get("answers") or {}}
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    with open(FEEDBACK, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_plain(entry), ensure_ascii=False) + NL)
    return entry


def list_feedback(sha256: str | None) -> list[dict]:
    return [e for e in _read_feedback() if not sha256 or e["file"].get("sha256") == sha256]


def delete_feedback(fid: str) -> bool:
    entries = _read_feedback()
    keep = [e for e in entries if e["id"] != fid]
    FEEDBACK.write_text("".join(json.dumps(e, ensure_ascii=False) + NL for e in keep), encoding="utf-8")
    return len(keep) < len(entries)


# ---------------------------------------------------------------- the server

class Handler(BaseHTTPRequestHandler):
    server_version = "AnalystStudio/2"

    def log_message(self, fmt, *args):                  # quiet: no request log in the terminal
        pass

    def _send(self, code, body: bytes, kind="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, data):
        def clean(o):
            if isinstance(o, float) and not math.isfinite(o):
                return None
            if isinstance(o, dict):
                return {k: clean(v) for k, v in o.items()}
            if isinstance(o, list):
                return [clean(v) for v in o]
            return o
        self._send(code, json.dumps(clean(data), ensure_ascii=False, allow_nan=False, default=str).encode("utf-8"))

    def _token_ok(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            page = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", TOKEN)
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        if url.path.startswith("/static/"):
            p = (STATIC / url.path[len("/static/"):]).resolve()
            if STATIC.resolve() in p.parents and p.is_file():
                kind = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                return self._send(200, p.read_bytes(), kind)
            return self._send(404, b"not found", "text/plain")
        if url.path == "/api/files":
            if not self._token_ok():
                return self._json(403, {"error": "missing token"})
            return self._json(200, {"groups": list_files()})
        if url.path == "/api/download":
            q = parse_qs(url.query)
            if q.get("token", [""])[0] != TOKEN:
                return self._send(403, b"missing token", "text/plain")
            p = (OUTPUT / unquote(q.get("file", [""])[0])).resolve()
            if OUTPUT.resolve() not in p.parents or not p.is_file():     # only files this app wrote
                return self._send(404, b"not found", "text/plain")
            return self._send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                              {"Content-Disposition": f'attachment; filename="{p.name}"'})
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        url = urlparse(self.path)
        if not self._token_ok():
            return self._json(403, {"error": "missing token"})
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        try:
            if url.path == "/api/upload":
                name = Path(unquote(self.headers.get("X-File-Name", "upload.csv"))).name
                if not any(name.lower().endswith(s) for s in DATA_SUFFIXES):
                    return self._json(400, {"error": f"{name} is not a kind of file this can read (CSV, Excel, "
                                                     "JSON, Parquet or a .gz of one of them)"})
                UPLOADS.mkdir(parents=True, exist_ok=True)
                target = UPLOADS / name
                target.write_bytes(body)
                return self._json(200, {"path": str(target), "name": name, "size": len(body)})
            data = json.loads(body or b"{}")
            if url.path == "/api/feedback":
                return self._json(200, save_feedback(data))
            if url.path == "/api/feedback/list":
                return self._json(200, {"items": list_feedback(data.get("sha256"))})
            if url.path == "/api/feedback/delete":
                return self._json(200, {"deleted": delete_feedback(str(data.get("id", "")))})
            path = data.get("path", "")
            if not path or not Path(path).is_file():
                return self._json(400, {"error": f"There is no file at {path or '(empty path)'}"})
            if url.path == "/api/analyze":
                return self._json(200, analyze(path, data.get("sheet"), data.get("answers") or {},
                                               bool(data.get("save")), bool(data.get("explore")),
                                               bool(data.get("features")), bool(data.get("model")),
                                               bool(data.get("review")), bool(data.get("report")), background=True,
                                               insights=bool(data.get("insights"))))
            if url.path == "/api/progress":
                return self._json(200, progress(path, data.get("sheet"), data.get("answers") or {}))
            return self._json(404, {"error": "unknown request"})
        except Exception as exc:                          # show the problem on the page, keep running
            return self._json(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-2500:]})


def main(port: int = 8765) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Analyst Studio is running on this computer only: http://127.0.0.1:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--no-log"]
    LOG = "--no-log" not in sys.argv[1:]
    main(int(args[0]) if args else 8765)
