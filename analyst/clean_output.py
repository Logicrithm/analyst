"""Part 2, Step 6: write the cleaning down.

One folder per cleaned file, inside the project (output/clean/<file name>.<first 8 of sha256>/):
    table.parquet   the clean table with its types (dates as dates, numbers as numbers)
    table.csv       the same table as text, for anything that can't read Parquet
    changes.csv     every changed cell: clean row, file row, column, before, after, rule, evidence
    cleaning.json   the cleaning record (fixed schema, below): what was done, asked, proposed, flagged
    intake.json     the intake record the cleaning started from

The data files are byte-for-byte the same when the same file is cleaned with the same answers.
The original file is never touched; with `origin` and the change log every original value can be
given back (tests/test_clean_output.py checks this on every test file).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import pandas as pd

from .intake import ROOT, SCHEMA_VERSION as INTAKE_VERSION, _commit, _plain, check_record, save_record

SCHEMA_VERSION = 1
OUT_DIR = ROOT / "output" / "clean"

SCHEMA = {
    "schema_version": int,
    "created": str,
    "analyst_commit": (str, None),
    "file": {"path": str, "name": str, "sha256": str},
    "intake": {"path": str, "schema_version": int},
    "table": {"n_rows": int, "n_columns": int,
              "columns": [{"name": str, "from": object, "type": str, "unit": (str, None), "missing": int}]},
    "steps": [dict],
    "counts": {"changes": int, "proposals": int, "applied": int, "flags": int, "questions": int,
               "not_confirmed": int},
    "proposals": [dict],
    "flags": [dict],
    "asked": [dict],
    "open_questions": [{"id": str, "question": str, "kept": (str, None)}],
    "outputs": {"parquet": {"path": str, "sha256": str}, "csv": {"path": str, "sha256": str},
                "changes": {"path": str, "sha256": str}},
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _type(s: pd.Series) -> str:
    d = str(s.dtype)
    if d == "Int64":
        return "integer"
    if d == "Float64":
        return "float"
    if d == "boolean":
        return "boolean"
    sample = next((v for v in s if v is not None and not (isinstance(v, float) and v != v)), None)
    if isinstance(sample, dt.datetime):
        return "datetime"
    if isinstance(sample, dt.date):
        return "date"
    if isinstance(sample, dt.time):
        return "time"
    return "string"


def _text(v) -> str:
    """One cell for the CSV: empty when missing, ISO for dates and times, true/false for yes/no."""
    if v is None or v is pd.NA or (isinstance(v, float) and v != v):
        return ""
    if hasattr(v, "item") and not hasattr(v, "isoformat"):
        v = v.item()                          # numpy scalars first: np.True_ is not a Python bool
    if isinstance(v, bool):
        return "true" if v else "false"
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
    return repr(v) if isinstance(v, float) else str(v)


def folder_for(cleaned, out_dir: Path | None = None) -> Path:
    f = cleaned.intake["file"]
    return Path(out_dir or OUT_DIR) / f"{f['name']}.{f['sha256'][:8]}"


def save_cleaning(cleaned, out_dir: Path | None = None) -> Path:
    """Write the five files; return the folder."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    if cleaned.intake is None:
        raise ValueError("the cleaning has no intake record (use clean() or clean_with_person())")
    folder = folder_for(cleaned, out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    frame = cleaned.frame.reset_index(drop=True)

    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), folder / "table.parquet")
    text = pd.DataFrame({c: [_text(v) for v in frame[c]] for c in frame.columns}, columns=list(frame.columns))
    text.to_csv(folder / "table.csv", index=False, lineterminator="\n", encoding="utf-8")
    log = pd.DataFrame([{k: (_text(x[k]) if k in ("before", "after") else x[k])
                         for k in ("row", "origin", "column", "before", "after", "rule", "evidence")}
                        for x in cleaned.changes],
                       columns=["row", "origin", "column", "before", "after", "rule", "evidence"])
    log.to_csv(folder / "changes.csv", index=False, lineterminator="\n", encoding="utf-8")
    intake_path = save_record(cleaned.intake, folder / "intake.json")

    outputs = {k: {"path": str(folder / name), "sha256": _sha(folder / name)}
               for k, name in (("parquet", "table.parquet"), ("csv", "table.csv"), ("changes", "changes.csv"))}
    record = cleaning_record(cleaned, intake_path, outputs)
    problems = check_record(record, SCHEMA)
    if problems:                           # a bug here, not in the data: fail loudly
        raise AssertionError("cleaning record breaks its schema: " + "; ".join(problems[:5]))
    (folder / "cleaning.json").write_text(json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False),
                                          encoding="utf-8")
    return folder


def cleaning_record(cleaned, intake_path=None, outputs=None) -> dict:
    """What cleaning did, as saved in cleaning.json (the report reads the same record)."""
    frame = cleaned.frame.reset_index(drop=True)
    asked = cleaned.asked or []
    return _plain({
        "schema_version": SCHEMA_VERSION,
        "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "analyst_commit": _commit(),
        "file": {k: cleaned.intake["file"][k] for k in ("path", "name", "sha256")},
        "intake": {"path": str(intake_path) if intake_path else None, "schema_version": INTAKE_VERSION},
        "table": {"n_rows": len(frame), "n_columns": len(frame.columns),
                  "columns": [{"name": c, "from": cleaned.names.get(c), "type": _type(frame[c]),
                               "unit": cleaned.units.get(c), "missing": int(frame[c].isna().sum())}
                              for c in frame.columns]},
        "steps": cleaned.steps,
        "counts": {"changes": len(cleaned.changes), "proposals": len(cleaned.proposals),
                   "applied": sum(p["applied"] for p in cleaned.proposals), "flags": len(cleaned.flags),
                   "questions": len(asked), "not_confirmed": sum(not a["confirmed"] for a in asked)},
        "proposals": cleaned.proposals,
        "flags": cleaned.flags,
        "asked": asked,
        "open_questions": [{"id": a["id"], "question": a["question"], "kept": a["answer"]}
                           for a in asked if not a["confirmed"]],
        "outputs": outputs or {},
    })


def load_cleaning(folder) -> tuple[dict, pd.DataFrame]:
    """The cleaning record and the typed table; refuses a record that breaks its schema or a table
    that is not the one the record wrote."""
    import pyarrow.parquet as pq
    folder = Path(folder)
    record = json.loads((folder / "cleaning.json").read_text(encoding="utf-8"))
    problems = check_record(record, SCHEMA)
    if problems or record.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{folder} is not a valid cleaning record: " + "; ".join(problems[:5]))
    table = folder / "table.parquet"
    if _sha(table) != record["outputs"]["parquet"]["sha256"]:
        raise ValueError(f"{table} has changed since the cleaning wrote it")
    return record, pq.read_table(table).to_pandas()
