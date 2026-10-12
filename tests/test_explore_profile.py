"""Part 3, Step 2: the profile. Every number equals an independent computation; ties, missing shares,
dates, units, yes/no and edge cases behave; ids and codes are marked so nobody averages them."""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.explore import explore  # noqa: E402
from analyst.explore_profile import profile_column  # noqa: E402

HERE = ROOT / "testdata" / "explore"
DEV = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((HERE / "expected").glob("d*.json"))]


@pytest.mark.parametrize("key", DEV, ids=[k["name"] for k in DEV])
def test_every_number_equals_the_reference(key):
    e = explore(HERE / "files" / key["file"], answers=key["answers"])
    for col, ref in key["reference"].items():
        got = e.profile[col]
        assert got["n"] == ref["n"] and got["missing"] == ref["missing"], col
        if ref["type"] == "number":
            for k in ("mean", "median", "std", "min", "max", "q25", "q75"):
                assert math.isclose(got[k], ref[k], rel_tol=1e-9, abs_tol=1e-9), (col, k)
        else:
            assert got["top_count"] == ref["top_count"] and got["distinct"] == ref["distinct"], col


def test_ties_missing_dates_and_yes_no():
    s = pd.Series(["b", "a", "b", "a", None], dtype=object)
    p = profile_column(s)
    assert p["top"] == "a" and p["top_count"] == 2 and p["missing"] == 1 and p["missing_share"] == 0.2
    d = profile_column(pd.Series([dt.date(2025, 1, 5), dt.date(2025, 3, 1), None], dtype=object))
    assert d["type"] == "date" and d["first"] == "2025-01-05" and d["last"] == "2025-03-01" and d["span_days"] == 55
    b = profile_column(pd.Series([True, False, True, None], dtype="boolean"))
    assert b["type"] == "yes/no" and math.isclose(b["true_share"], 2 / 3, rel_tol=1e-6)


def test_edge_cases_do_not_break():
    empty = profile_column(pd.Series([None, None], dtype="Float64"))
    assert empty["n"] == 0 and empty["missing"] == 2 and "mean" not in empty
    one = profile_column(pd.Series([5], dtype="Int64"))
    assert one["mean"] == 5.0 and one["std"] is None
    assert profile_column(pd.Series([], dtype=object))["n"] == 0


def test_units_and_meanings_are_carried():
    e = explore(ROOT / "testdata" / "clean" / "files" / "c01_money_formats.csv", answers={"pii": "keep"})
    assert e.profile["amount"]["unit"] == "INR" and e.profile["weight"]["unit"] == "kg"
    assert e.profile["invoice_id"]["meaning"] == "id"


def test_ids_and_codes_are_marked_not_to_be_averaged():
    path = ROOT / "external" / "real" / "titanic_train.csv"
    if not path.exists():
        pytest.skip("Titanic is not on this machine")
    p = explore(path, answers={"pii": "keep"}).profile
    assert "nothing" in p["passengerid"]["note"]
    assert [x["value"] for x in p["pclass"]["most_common"]] == [3, 1, 2] and "don't average" in p["pclass"]["note"]
    assert "share of yes" in p["survived"]["note"] and math.isclose(p["survived"]["mean"], 342 / 891)
    assert all(isinstance(x["share"], float) for x in p["sex"]["most_common"])
