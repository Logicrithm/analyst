"""Part 2, Step 1: the cleaning answer keys are true of their files, and the grader is fair.

Each key is checked against the file it describes, read with plain tools (csv, openpyxl): every
row the key keeps is in the file, written exactly as the key says, and the removed lines are the
only others. The generator itself refuses a key whose dirty cells and error kinds disagree.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "testdata"))

import build_clean_cases as build  # noqa: E402
from clean_grading import CLEAN, canon, grade_case, raha_norm  # noqa: E402
from grade import Card  # noqa: E402

KEYS = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((CLEAN / "expected").glob("*.json"))]


def _file_rows(key):
    path = CLEAN / "files" / key["file"]
    if path.suffix == ".xlsx":
        ws = load_workbook(path).active
        return [["" if v is None else v for v in row] for row in ws.iter_rows(values_only=True)]
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter=";" if key["name"].startswith("h3_") else ","))


def _texts(key):
    """The key's rows as the file writes them."""
    return key["texts"]


@pytest.mark.parametrize("key", KEYS, ids=[k["name"] for k in KEYS])
def test_key_is_true_of_its_file(key):
    rows = _file_rows(key)
    cols = key["columns"]
    removed = {x["line"] for x in key["removed"]}
    kept = [r for i, r in enumerate(rows) if i not in removed]
    raw = [c["raw"] for c in cols]
    if key["reshaped"]:
        header, body = kept[0], kept[1:]
        ids = [h for h in header if h in raw]
        melted = sorted((*(r[header.index(i)] for i in ids), h, r[j]) for r in body
                        for j, h in enumerate(header) if h not in raw)
        assert melted == sorted(tuple(str(v) for v in row) for row in key["rows"])
        return
    in_file = [i for i, c in enumerate(cols) if c["raw"]]          # the section column has no header
    if kept and [str(x) for x in kept[0]] == [raw[i] for i in in_file]:
        kept = kept[1:]
    assert len(kept) == len(key["rows"])
    for r, (line, want) in enumerate(zip(kept, _texts(key))):
        for pos, ci in enumerate(in_file):
            got = line[pos]
            if isinstance(got, float):          # an Excel number cell
                got = repr(got)
            elif not isinstance(got, str):      # an Excel date cell
                got = got.date().isoformat()
            assert got == want[ci], (key["name"], r, cols[ci]["name"])


@pytest.mark.parametrize("key", KEYS, ids=[k["name"] for k in KEYS])
def test_keys_follow_their_own_rules(key):
    names = [c["name"] for c in key["columns"]]
    assert len(set(names)) == len(names) and all(n == build.snake(n) for n in names)
    for r, c, kind, text in key["cells"]:
        assert kind in build.KINDS and 0 <= r < len(key["rows"]) and 0 <= c < len(names)
        assert key["texts"][r][c] == text
    assert len(key["texts"]) == len(key["rows"])
    for r, c, _ in key["keep"]:
        assert (r, c) not in {(x[0], x[1]) for x in key["cells"]}, "a trap can't also be an error"
    for row in key["rows"]:
        assert len(row) == len(names)


@pytest.mark.parametrize("key", KEYS, ids=[k["name"] for k in KEYS])
def test_saved_key_passes_the_generator_check(key):
    """Every text that isn't the plain form of its true value carries an error kind, and no other does."""
    cs = build.Case(key["name"], key["trap"])
    cs.columns, cs.rows, cs.text, cs.reshaped = key["columns"], key["rows"], key["texts"], key["reshaped"]
    cs.kinds = {(r, c): k for r, c, k, _ in key["cells"]}
    cs.check()


def test_the_true_table_gets_full_marks_and_the_dirty_text_does_not():
    """The grader is fair both ways: the answer itself scores 100%, doing nothing scores 0 on fixes."""
    import pandas as pd

    class Out:
        def __init__(self, frame, units):
            self.frame, self.units, self.proposals, self.flags = frame, units, [], []

    for key in KEYS:
        names = [c["name"] for c in key["columns"]]
        units = {c["name"]: c["unit"] for c in key["columns"] if c["unit"]}
        truth = Out(pd.DataFrame(key["rows"], columns=names, dtype=object), units)
        truth.flags = [{"row": r, "column": names[c], "flag": f} for r, c, f in key["flags"]]
        card = Card()
        grade_case(card, key, truth)
        assert all(s == 1.0 for s in card.scores().values()), (key["name"], card.scores())
        if key["reshaped"]:
            continue
        dirty = Out(pd.DataFrame(_texts(key), columns=names, dtype=object), {})
        card = Card()
        grade_case(card, key, dirty)
        fixes = {f: s for f, s in card.scores().items() if f.startswith("fix:") and f != "fix:missing_code"}
        assert all(s == 0.0 for s in fixes.values()), (key["name"], fixes)


def test_canon_and_raha_norm():
    assert canon("1,234", "integer") == ("raw", "1,234") and canon("12", "integer") == 12
    assert canon(12.0, "integer") == 12 and canon(True, "integer") == ("raw", "True")
    assert canon(float("nan"), "float") is None and canon("", "string") == ""
    assert raha_norm("10:30 p.m.") == "22:30" and raha_norm("12:05 a.m.") == "00:05"
    assert raha_norm("12") == raha_norm(12.0) == 12.0 and raha_norm("  ") is None


def test_generator_refuses_a_key_that_disagrees_with_its_file():
    cs = build.Case("x.csv", "test")
    cs.col("amount", "integer")
    cs.add([1200], ["1,200"])                     # dirty text with no error kind
    with pytest.raises(AssertionError, match="no kind"):
        cs.check()
    cs = build.Case("y.csv", "test")
    cs.col("amount", "integer")
    cs.add([1200], None, {0: "number_format"})    # an error kind on a plainly written cell
    with pytest.raises(AssertionError, match="but is plain"):
        cs.check()
