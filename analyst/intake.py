"""Step 6: one intake record per dataset.

Everything Part 1 learned about a file (how to read it, what each column is, what the
table is, what the person said) in one JSON record with a fixed schema. Later parts read
the record, never the steps' internals, and reopen the data with open_table(), which
refuses if the file changed since the record was made.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import math
import subprocess
from pathlib import Path

import pandas as pd

from .ask import Answers, _match_option, from_answers, interview
from .columns import profile_columns
from .meaning import label_columns
from .read import read_file
from .table import describe_table

SCHEMA_VERSION = 1
ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output" / "intake"     # inside the project folder, git-ignored
MAX_LISTED_PERIODS = 1000

# The fixed schema. A dict means exactly these keys; [spec] a list of spec; a tuple any of
# these types (None for null); dict/list/object a free-form value.
_STR_LIST = [str]
SCHEMA = {
    "schema_version": int,
    "created": str,
    "analyst_commit": (str, None),
    "file": {"path": str, "name": str, "size_bytes": int, "sha256": str, "format": str,
             "compression": (str, None), "encoding": (str, None), "dialect": (dict, None), "sheet": (str, None)},
    "reading": {"row_numbering": str, "header_row": (int, None), "header_rows": [int], "data_start": (int, None),
                "start_line": (int, None), "section_rows": [int], "footer_lines": int, "n_rows": int,
                "sheets": _STR_LIST, "record_path": (list, None), "empty_columns": _STR_LIST,
                "other_tables": [dict],
                "guesses": [{"field": str, "value": object, "confidence": (float, int), "runner_up": object,
                             "evidence": str}]},
    "columns": [{"position": int, "name": str, "storage": str, "meaning": (str, None),
                 "meaning_evidence": (str, None), "meaning_from": str, "levels": (list, None), "missing_tokens": _STR_LIST,
                 "n_values": int, "n_missing": int, "n_distinct": int, "date_format": (str, None),
                 "flags": _STR_LIST, "evidence": _STR_LIST}],
    "dataset": {"n_rows": int, "n_columns": int, "duplicate_rows": int, "key": _STR_LIST, "key_evidence": str,
                "grain": str, "kind": str, "kind_evidence": str, "layout": str, "reshape": (dict, None),
                "time_column": (str, None), "entity_column": (str, None), "frequency": (str, None),
                "n_missing_periods": int, "missing_periods": _STR_LIST, "functional_dependencies": [dict],
                "target_candidates": [dict], "target_guesses": [dict], "leakage_columns": _STR_LIST},
    "person": {"goal": str, "analysis_type": str, "analysis_type_evidence": _STR_LIST,
               "causal_warning": (str, None), "target": (str, None), "grain_confirmed": str, "population": str,
               "pii": dict, "last_period_complete": (str, None), "followups": dict, "columns": dict,
               "asked": [{"id": str, "question": str, "why": str, "options": (list, None), "answer": (str, None),
                          "confirmed": bool, "reply": (str, None)}],
               "not_confirmed": _STR_LIST},
    "warnings": [{"flag": str, "where": str}],
    "open_questions": [{"id": str, "question": str, "kept": (str, None)}],
}


class IntakeError(Exception):
    """The file can't be read, or no longer matches its record."""


def _plain(x):
    """Turn step results into plain JSON values (sets sorted, numpy to Python, NaN to null)."""
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return {f.name: _plain(getattr(x, f.name)) for f in dataclasses.fields(x)}
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (set, frozenset)):
        return sorted((_plain(v) for v in x), key=str)
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, Path):
        return str(x)
    if pd.api.types.is_scalar(x) and not isinstance(x, (str, bytes)) and pd.isna(x):   # NaN, NaT, pd.NA
        return None
    if hasattr(x, "isoformat"):                      # date, datetime, pandas Timestamp
        return x.isoformat()
    if hasattr(x, "item") and not isinstance(x, (str, bytes)):   # numpy scalar
        x = x.item()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if x is None or isinstance(x, (str, int, float, bool)):
        return x
    return str(x)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _commit() -> str | None:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "analyst"], cwd=ROOT, capture_output=True,
                               text=True, timeout=10).stdout.strip()
        return (sha + ("+uncommitted" if dirty else "")) or None
    except (OSError, subprocess.SubprocessError):
        return None


def _understand(path: Path, sheet=None):
    res = read_file(str(path), sheet=sheet)
    if res.error:
        raise IntakeError(f"could not read {path.name}: {res.error}")
    cols = profile_columns(res)
    label_columns(res, cols)
    return res, cols, describe_table(res, cols)


def _replay(previous: Answers, ask):
    """Ask again after a re-read, reusing every confirmed reply that still fits; ask the rest."""
    given = {a["id"]: a["reply"] for a in previous.asked if a["confirmed"]}

    def replay(q):
        if q.id in given and _match_option(given[q.id], q.options) is not None:
            return given[q.id]
        return ask(q)
    return replay


def build_record(path, sheet: str | None = None, ask=None) -> dict:
    """Run Part 1 on a file and return its intake record. ask=None keeps every suggestion (not confirmed)."""
    return build_record_and_table(path, sheet, ask)[0]


from .ask import OPTIONAL


def build_record_and_table(path, sheet: str | None = None, ask=None, understand=None):
    """The record and the reader's result it was made from, so a caller doesn't read the file twice.
    understand: how to read and size up the file (the Studio passes one that remembers files it has read)."""
    path = Path(path).resolve()
    ask = ask or from_answers({})
    understand = understand or _understand
    res, cols, info = understand(path, sheet)
    answers = interview(res, cols, info, ask)
    chosen = answers.followups.get("sheet")
    if chosen and chosen != res.table.get("sheet"):        # the person named another sheet: read that one
        res, cols, info = understand(path, chosen)
        answers = interview(res, cols, info, _replay(answers, ask))

    t = res.table
    flags_where = [(f, "file") for f in res.flags] + [(f, "dataset") for f in info.flags] + \
                  [(f, f"column:{c.name}") for c in cols for f in c.flags]
    record = {
        "schema_version": SCHEMA_VERSION,
        "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "analyst_commit": _commit(),
        "file": {"path": str(path), "name": path.name, "size_bytes": path.stat().st_size, "sha256": _sha256(path),
                 "format": res.format, "compression": res.compression, "encoding": res.encoding,
                 "dialect": res.dialect, "sheet": t.get("sheet")},
        "reading": {"row_numbering": "0 = the first line of the file (or the first row of the sheet)",
                    "header_row": t.get("header_row"), "header_rows": t.get("header_rows") or [],
                    "data_start": t.get("data_start"), "start_line": t.get("start_line"),
                    "section_rows": t.get("section_rows") or [], "footer_lines": t.get("footer_lines") or 0,
                    "n_rows": t.get("n_rows") or 0, "sheets": t.get("sheets") or [],
                    "record_path": t.get("record_path"), "empty_columns": t.get("empty_columns") or [],
                    "other_tables": res.other_tables, "guesses": res.guesses},
        "columns": [{"position": i, "name": c.name, "storage": c.storage, "meaning": c.semantic,
                     "meaning_evidence": c.semantic_evidence, "meaning_from": "data", "levels": c.levels,
                     "missing_tokens": c.missing_tokens, "n_values": c.n_values, "n_missing": c.n_missing,
                     "n_distinct": c.n_distinct, "date_format": c.date_format, "flags": c.flags,
                     "evidence": c.evidence} for i, c in enumerate(cols)],
        "dataset": {"n_rows": info.n_rows, "n_columns": len(cols), "duplicate_rows": info.duplicate_rows,
                    "key": info.key, "key_evidence": info.key_evidence, "grain": info.grain, "kind": info.kind,
                    "kind_evidence": info.kind_evidence, "layout": info.layout, "reshape": info.reshape,
                    "time_column": info.time_column, "entity_column": info.entity_column,
                    "frequency": info.frequency, "n_missing_periods": len(info.missing_periods),
                    "missing_periods": info.missing_periods[:MAX_LISTED_PERIODS],
                    "functional_dependencies": info.functional_dependencies,
                    "target_candidates": info.target_candidates, "target_guesses": info.target_guesses,
                    "leakage_columns": info.leakage_columns},
        "person": answers.to_dict(),
        "warnings": [{"flag": f, "where": w} for f, w in sorted(flags_where)],
        "open_questions": [{"id": a["id"], "question": a["question"], "kept": a["answer"]}
                           for a in answers.asked if not a["confirmed"] and a["id"] not in OPTIONAL],
    }
    record = _plain(record)
    _apply_person(record)
    _hide_personal_examples(record)
    problems = check_record(record)
    if problems:                      # a bug in this file, not in the data: fail loudly
        raise AssertionError("intake record breaks its schema: " + "; ".join(problems[:5]))
    return record, res


def _apply_person(record: dict) -> None:
    """What the person said about a column wins over what the data suggested, and says so."""
    said = record["person"]["columns"]
    for col in record["columns"]:
        if col["name"] in said:
            told = said[col["name"]]
            if told["meaning"] != col["meaning"] or told["levels"] != col["levels"]:
                col["meaning_evidence"] = (f"you said: {told['said']} (the data suggested {col['meaning']}"
                                           f"{', ' + ' < '.join(map(str, col['levels'])) if col['levels'] else ''})")
            else:
                col["meaning_evidence"] = f"you confirmed: {told['said']} ({col['meaning_evidence']})"
            col["meaning"], col["levels"], col["meaning_from"] = told["meaning"], told["levels"], "person"


HIDDEN = "[example values hidden: personal data]"


def _hide_personal_examples(record: dict) -> None:
    """Unless the person chose to keep personal columns, the record quotes none of their values.
    The record is the file later parts read and the one most easily shared, so it carries counts
    and reasons for these columns, not names, numbers or emails."""
    pii = record["person"]["pii"]
    if not pii or pii.get("handling") == "keep":
        return
    hidden = set(pii.get("columns", []))
    for col in record["columns"]:
        if col["name"] in hidden:
            col["evidence"] = [HIDDEN if ("'" in e or '"' in e) else e for e in col["evidence"]]
            col["levels"] = None


def check_record(record, spec=SCHEMA, where="record") -> list[str]:
    """Every way the record differs from the fixed schema (empty list = valid)."""
    if spec is object:
        return []
    if isinstance(spec, dict):
        if not isinstance(record, dict):
            return [f"{where}: expected an object"]
        problems = [f"{where}.{k}: missing" for k in spec if k not in record]
        problems += [f"{where}.{k}: not in the schema" for k in record if k not in spec]
        for k, sub in spec.items():
            if k in record:
                problems += check_record(record[k], sub, f"{where}.{k}")
        return problems
    if isinstance(spec, list):
        if not isinstance(record, list):
            return [f"{where}: expected a list"]
        return [p for i, item in enumerate(record) for p in check_record(item, spec[0], f"{where}[{i}]")]
    kinds = spec if isinstance(spec, tuple) else (spec,)
    for kind in kinds:
        if kind is None and record is None:
            return []
        if kind is not None and kind is not object and isinstance(record, kind) and \
                not (isinstance(record, bool) and kind in (int, float)):
            return []
        if kind is object:
            return []
    return [f"{where}: expected {' or '.join('null' if k is None else k.__name__ for k in kinds)}, "
            f"got {type(record).__name__}"]


def record_path(record: dict, out_dir: Path = OUT_DIR) -> Path:
    """Where a record is kept: by file name plus the start of its hash, so same-named files don't collide."""
    return Path(out_dir) / f"{record['file']['name']}.{record['file']['sha256'][:8]}.intake.json"


def save_record(record: dict, out: Path | None = None) -> Path:
    out = Path(out) if out else record_path(record)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return out


def load_record(path) -> dict:
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    if record.get("schema_version") != SCHEMA_VERSION:
        raise IntakeError(f"{path}: schema version {record.get('schema_version')}, expected {SCHEMA_VERSION}")
    problems = check_record(record)
    if problems:
        raise IntakeError(f"{path} is not a valid intake record: " + "; ".join(problems[:5]))
    return record


def open_table(record: dict):
    """Re-read the data exactly as the record says, refusing if the file is not the one recorded."""
    f = record["file"]
    path = Path(f["path"])
    if not path.exists():
        raise IntakeError(f"{f['name']} is no longer at {path}")
    if _sha256(path) != f["sha256"]:
        raise IntakeError(f"{f['name']} has changed since its intake record was made; run intake again")
    res = read_file(str(path), sheet=f["sheet"])
    names = [c["name"] for c in record["columns"]]
    if res.error or res.table.get("n_rows") != record["reading"]["n_rows"] or list(res.columns) != names:
        raise IntakeError(f"{f['name']} no longer reads the way its record says (the reader changed?); "
                          "run intake again")
    return res
