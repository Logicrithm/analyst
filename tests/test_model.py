"""Part 5 (modelling): the right model family wins where it should, noise is called noise, held-out rows
are untouched until the end, a leak is flagged, and a saved model predicts new rows. The generated cases as
a whole are graded by grade.py --suite models."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analyst.features import features
from analyst.model import model_featured, predict, save_model

ROOT = Path(__file__).parents[1]
CASES = ROOT / "testdata" / "models"


def _featured(name):
    key = json.loads((CASES / "expected" / f"{name}.json").read_text(encoding="utf-8"))
    return key, features(CASES / "files" / key["file"], answers=key["answers"])


@pytest.fixture(scope="module")
def linear():
    key, f = _featured("m01_linear")
    return key, model_featured(f)


def test_a_straight_line_is_found_and_scored_against_the_baseline(linear):
    key, m = linear
    assert m.chosen.startswith("straight-line") and m.beats_baseline and m.leak is None
    assert m.test["r2"]["value"] >= 0.9 * key["best"]
    lo, hi = m.test["mae"]["ci"]
    assert lo < m.test["mae"]["value"] < hi and m.test["mae"]["value"] < m.baseline_test["mae"]
    assert [i["column"] for i in m.importance if i["clear"]] == ["x1", "x2"]          # 'unrelated' is not a driver


def test_noise_is_called_noise():
    key, f = _featured("m04_noise")
    m = model_featured(f)
    assert not m.beats_baseline and m.importance == [] and any("not clearly better" in n for n in m.notes)


def test_held_out_outcomes_are_not_read_before_the_end(linear):
    _, m = linear
    f = m.featured
    vals = f.target.to_numpy(dtype=float).copy()
    vals[f.test] = 1e6                                   # every held-out outcome made absurd
    again = model_featured(type(f)(**{**f.__dict__, "target": pd.Series(vals, index=f.target.index)}))
    assert [c["score"] for c in again.candidates] == [c["score"] for c in m.candidates] and again.chosen == m.chosen
    assert again.test["mae"]["value"] > 1e5              # only the final, once-only score sees them


def test_a_column_that_copies_the_answer_is_held_out_before_modelling(tmp_path):
    rng = np.random.default_rng(3)
    x = rng.normal(size=400)
    y = 5 * x + 1 + rng.normal(0, 1, 400)                              # x predicts y well, but not perfectly
    path = tmp_path / "leaky.csv"
    pd.DataFrame({"x": x.round(5), "copy_of_y_times_two": (2 * y).round(5), "y": y.round(5)}).to_csv(path, index=False)
    f = features(path, answers={"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"})
    why = {q["column"]: q for q in f.plan}
    assert why["copy_of_y_times_two"]["use"] == "left out" and "leak" in why["copy_of_y_times_two"]["why"]
    assert why["x"]["use"] == "feature"                                # a strong honest driver stays
    m = model_featured(f)
    assert m.leak is None and m.test["r2"]["value"] < 0.99              # honest score once the copy is gone


def test_a_saved_model_predicts_new_rows(linear, tmp_path):
    _, m = linear
    save_model(m, tmp_path)
    rec = json.loads((tmp_path / "model.json").read_text(encoding="utf-8"))
    assert rec["chosen"] == m.chosen and rec["held_out_rows"] == len(m.predictions)
    frame = m.featured.cleaned.frame.reset_index(drop=True)
    rows = frame.iloc[m.featured.test[:5]]
    got = predict(tmp_path, rows)
    want = m.predictions.set_index("row").loc[m.featured.test[:5], "predicted"].to_numpy()
    assert np.allclose(got, want)


def test_classes_get_yes_no_and_unequal_classes_are_handled():
    key, f = _featured("m03_classes")
    m = model_featured(f)
    assert m.classes == ["no", "yes"] and m.test["auc"]["value"] >= 0.9 * key["best"]
    assert m.test["balanced_accuracy"]["value"] > 0.6                 # not just 'always no'


def test_a_near_copy_of_the_outcome_is_caught(tmp_path):
    """A column that is the outcome plus a little noise: Part 4 holds it out (the outcome plus other amounts check)."""
    rng = np.random.default_rng(4)
    x = rng.normal(size=500)
    y = 5 * x + 1 + rng.normal(0, 1, 500)
    near = y + rng.normal(0, 0.4, 500)                  # r about 0.997: under Part 4's 0.999 bar
    path = tmp_path / "near.csv"
    pd.DataFrame({"x": x.round(5), "near_copy": near.round(5), "y": y.round(5)}).to_csv(path, index=False)
    f = features(path, answers={"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"})
    item = next(q for q in f.plan if q["column"] == "near_copy")
    assert item["use"] == "left out" and "leak" in item["why"]



@pytest.mark.parametrize("name, task", [("plant_type", "classification"), ("species_code", "classification"),
                                        ("rating", "regression"), ("children", "regression")])
def test_numbers_that_stand_for_groups_are_predicted_as_groups(tmp_path, name, task):
    """0/1/2 meaning three kinds of plant are classes; a 1-5 rating and a count stay numbers."""
    rng = np.random.default_rng(1)
    x1, x2 = rng.normal(size=600), rng.normal(size=600)
    y = {"plant_type": np.where(x1 > 0.5, 2, np.where(x1 < -0.5, 0, 1)),
         "species_code": np.where(x1 > 0.5, 2, np.where(x1 < -0.5, 0, 1)),
         "rating": np.clip(np.round(3 + x2 + rng.normal(0, 0.5, 600)), 1, 5).astype(int),
         "children": rng.poisson(1.2 + 0.5 * (x1 > 0), 600)}[name]
    path = tmp_path / f"{name}.csv"
    pd.DataFrame({"length_cm": x1.round(3), "width_cm": x2.round(3), name: y}).to_csv(path, index=False)
    f = features(path, answers={"goal": f"Predict {name}", "target": name, "analysis_type": "predictive", "pii": "keep"})
    m = model_featured(f)
    assert m.task == task
    if task == "classification":
        assert m.classes == ["0", "1", "2"] and m.beats_baseline and m.test["balanced_accuracy"]["value"] > 0.8
