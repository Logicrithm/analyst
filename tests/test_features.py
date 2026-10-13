"""Part 4 (features): splitters on real cells, the plan, both leak checks, training-rows-only fitting,
exact replay and the saved files. The generated cases as a whole are graded by grade.py --suite features."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analyst import feature_split as fs
from analyst.features import apply_recipe, features, fit_recipe
from analyst.features_output import save_features

ROOT = Path(__file__).parents[1]
CASES = ROOT / "testdata" / "features"


def _run(name):
    key = json.loads((CASES / "expected" / f"{name}.json").read_text(encoding="utf-8"))
    return features(CASES / "files" / key["file"], answers=key["answers"])


@pytest.fixture(scope="module")
def dev():
    return {k: _run(k) for k in ("f01_packed", "f03_never", "f04_derived_leak", "f05_dates")}


def test_splitters_on_cells_from_the_property_file():
    floor = pd.Series(["2 out of 4", "Ground out of 10", "Upper Basement out of 3", "Lower Basement out of 9", "7", None] * 5)
    spec = fs.detect(floor)
    out = fs.split(floor, spec, "floor")
    assert out["floor_number"].tolist()[:5] == [2, 0, -1, -2, 7] and out["floor_total"].tolist()[:4] == [4, 10, 3, 9]
    assert pd.isna(out["floor_total"].iloc[4]) and pd.isna(out["floor_number"].iloc[5])
    park = pd.Series(["1 Covered", "2 Covered,", "1 Open", "3 Covered, 2 Open", None] * 6)
    out = fs.split(park, fs.detect(park), "car_parking")
    assert out["car_parking_covered"].tolist()[:4] == [1, 2, 0, 3] and out["car_parking_open"].tolist()[:4] == [0, 0, 1, 2]
    assert pd.isna(out["car_parking_open"].iloc[4])               # an empty cell is unknown, not zero
    view = pd.Series(["Main Road", "Garden/Park, Main Road", "Pool", "Garden/Park, Pool, Main Road", None] * 6)
    out = fs.split(view, fs.detect(view), "overlooking")
    assert out["overlooking_main_road"].tolist()[:4] == [True, True, False, True]
    title = pd.Series(["3 BHK Ready to Occupy Flat", "1 BHK Flat for sale", "Studio Apartment", "> 10 BHK Villa"] * 8)
    out = fs.split(title, fs.detect(title, free_text=True), "title")
    assert out["title_bhk"].tolist()[:4][:2] == [3, 1] and pd.isna(out["title_bhk"].iloc[2]) and out["title_bhk"].iloc[3] == 10


def test_splitters_do_not_fire_on_ordinary_columns():
    for values in (["Pune", "Delhi", "Kochi"] * 10, ["1,200", "3,400", "560"] * 10, [f"note {i} about it" for i in range(30)]):
        assert fs.detect(pd.Series(values)) is None


def test_never_features_and_the_single_column_leak(dev):
    f = dev["f03_never"]
    used = {c["column"] for c in f.recipe["columns"]}
    assert used == {"tenure_months"}
    why = {p["column"]: p["why"] for p in f.plan}
    assert "leak" in why["refund_issued"] and "personal" in why["name"] and "identifier" in why["customer_id"]


def test_the_derived_leak_is_held_out_with_its_reason(dev):
    f = dev["f04_derived_leak"]
    assert "rate_inr" not in {c["column"] for c in f.recipe["columns"]}
    assert any("quantity times rate_inr" in n for n in f.notes)


def test_fitting_reads_the_training_rows_only(dev):
    f = dev["f01_packed"]
    frame = f.cleaned.frame.reset_index(drop=True).copy()
    frame.loc[f.test, "price"] = -1.0                              # the target and every held-out cell scrambled
    for c in frame.columns:
        vals = frame[c].to_numpy(dtype=object).copy()
        vals[f.test] = vals[f.train[: len(f.test)]]
        frame[c] = pd.Series(vals, dtype=frame[c].dtype)
    again = fit_recipe(frame, f.plan, f.train, f.split)
    assert json.dumps(again["columns"], sort_keys=True, default=str) == json.dumps(f.recipe["columns"], sort_keys=True, default=str)


def test_the_recipe_replays_exactly_through_json(dev):
    for f in dev.values():
        replayed = apply_recipe(f.cleaned.frame, json.loads(json.dumps(f.recipe, default=str)))
        assert replayed.equals(f.table)


def test_a_time_column_splits_by_time(dev):
    f = dev["f05_dates"]
    assert f.split["method"] == "by time"
    t = pd.to_datetime(f.cleaned.frame["date"].astype(str))
    assert t.iloc[f.test].min() >= t.iloc[f.train].max() - pd.Timedelta(days=1)


def test_saved_files(dev, tmp_path):
    f = dev["f04_derived_leak"]
    paths = save_features(f, tmp_path)
    table = pd.read_parquet(paths[0])
    assert (table["part"] == "test").sum() == len(f.test) and "target__total_inr" in table.columns
    summary = json.loads(paths[2].read_text(encoding="utf-8"))
    assert summary["features"] == f.table.shape[1] and all(p["why"] for p in summary["plan"])
    assert json.loads(paths[1].read_text(encoding="utf-8"))["columns"]
