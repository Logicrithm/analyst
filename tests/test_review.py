"""Part 6 (review): each check on predictions whose right answer is known by construction, the verdict
follows the worst check, and the whole review on a real file. The generated cases as a whole are graded
by grade.py --suite review; false alarms on many clean tables by tools/review_noise.py."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

from analyst import review as rv

ROOT = Path(__file__).parents[1]


def _cleaned(frame, target, meaning="measure"):
    names = {c: c for c in frame.columns}
    return NS(frame=frame, units={}, proposals=[], flags=[], names=names,
              intake={"columns": [{"name": c, "meaning": meaning if c == target else "nominal"} for c in frame.columns]})


def _regression(actual, predicted, groups=None, meaning="measure", train_y=None):
    n = len(actual)
    frame = pd.DataFrame({"city": groups if groups is not None else ["a"] * n, "y": actual})
    train_y = np.asarray(train_y if train_y is not None else actual)
    target = pd.Series(np.concatenate([train_y, actual]))
    # The predictions' 'row' points into the cleaned frame, which here holds just the scored rows.
    f = NS(train=np.arange(len(train_y)), test=np.arange(len(train_y), len(train_y) + n), target=target,
           cleaned=_cleaned(frame, "y", meaning),
           recipe={"columns": [{"column": "city", "name": "city", "step": {"kind": "onehot"}}]}, split=None, plan=[])
    preds = pd.DataFrame({"row": np.arange(n), "actual": actual, "predicted": predicted})
    return NS(task="regression", target="y", predictions=preds, featured=f, classes=None)


def test_a_group_where_the_model_fails_is_named_and_others_are_not():
    rng = np.random.default_rng(1)
    city = rng.choice(["Pune", "Delhi", "Kochi"], 3000)
    y = rng.normal(0, 10, 3000)
    miss = rng.normal(0, 1, 3000) * np.where(city == "Kochi", 4, 1)
    c = rv.weak_spots(_regression(y, y + miss, city), None)
    assert c["level"] == "caution" and [w["group"] for w in c["numbers"]["weak"]] == ["Kochi"]
    even = rv.weak_spots(_regression(y, y + rng.normal(0, 1, 3000), city), None)
    assert even["level"] == "pass" and even["numbers"]["tested"] == 3


def test_misses_that_grow_with_the_value_are_caught_and_even_misses_are_not():
    rng = np.random.default_rng(2)
    y = rng.uniform(10, 1000, 4000)
    grows = rv.error_grows(_regression(y, y * np.exp(rng.normal(0, 0.2, 4000))), None)
    assert grows["level"] == "caution" and grows["numbers"]["ratio"] >= 2
    even = rv.error_grows(_regression(y, y + rng.normal(0, 20, 4000)), None)
    assert even["level"] == "pass"


def test_impossible_predictions_only_when_the_outcome_cannot_be_negative():
    y = np.array([0.0, 1, 2, 5, 0, 3] * 20)
    pred = y - 1.5                                          # some below zero
    c = rv.impossible(_regression(y, pred, meaning="count"), None)
    assert c["level"] == "caution" and c["numbers"]["count"] == int((pred < 0).sum())
    signed = rv.impossible(_regression(y - 3, pred, train_y=y - 3), None)     # the outcome itself goes negative
    assert signed["level"] == "pass"


def _classes(chance, happened):
    preds = pd.DataFrame({"row": np.arange(len(chance)), "actual": np.where(happened, "yes", "no"),
                          "predicted": np.where(chance > 0.5, "yes", "no"), "chance_yes": chance})
    return NS(task="classification", target="t", predictions=preds, classes=["no", "yes"])


def test_chances_that_match_what_happened_pass_and_shifted_ones_do_not():
    rng = np.random.default_rng(3)
    chance = rng.uniform(0, 1, 3000)
    right = rv.calibration(_classes(chance, rng.random(3000) < chance), None)
    assert right["level"] == "pass" and right["numbers"]["gap"] < 0.05
    low = rv.calibration(_classes(chance, rng.random(3000) < np.minimum(1, chance + 0.3)), None)
    assert low["level"] == "caution" and "too low" in low["says"]


def test_the_verdict_follows_the_worst_check(monkeypatch):
    def make(level):
        return lambda m, e: rv._check(level, level.title(), level, "says")
    m = NS(target="y", task="regression")
    for levels, verdict in [(["pass", "note"], "ready to use"), (["pass", "caution", "note"], "use with care"),
                            (["caution", "problem"], "don't use yet")]:
        monkeypatch.setattr(rv, "CHECKS", [make(lv) for lv in levels])
        r = rv.review_modelled(m)
        assert r.verdict == verdict and r.checks[0]["level"] == max(levels, key=rv.LEVELS.index)


def test_the_whole_review_on_a_file_and_its_record(tmp_path):
    rng = np.random.default_rng(4)
    df = pd.DataFrame({f"x{i}": rng.normal(size=500).round(4) for i in range(3)})
    df["y"] = rng.normal(50, 5, 500).round(3)                   # nothing to learn
    path = tmp_path / "noise.csv"
    df.to_csv(path, index=False)
    r = rv.review(path, answers={"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"})
    assert r.verdict == "don't use yet" and r.checks[0]["id"] == "guessing"
    saved = json.loads(rv.save_review(r, tmp_path).read_text(encoding="utf-8"))
    assert saved["verdict"] == r.verdict and len(saved["checks"]) == len(r.checks)
    assert {c["level"] for c in saved["checks"]} <= set(rv.LEVELS)


class _Chances:
    """A stand-in model that returns given chances, row by row of the table."""
    def __init__(self, chance):
        self.chance, self.classes_ = chance, np.array(["no", "yes"])

    def predict_proba(self, X):
        c = self.chance[X[:, 0].astype(int)]
        return np.column_stack([1 - c, c])


def _classified(chance, happened, groups):
    n = len(chance)
    frame = pd.DataFrame({"branch": groups, "t": np.where(happened, "yes", "no")})
    f = NS(table=pd.DataFrame({"i": np.arange(n, dtype=float)}), cleaned=_cleaned(frame, "t"),
           recipe={"columns": [{"column": "branch", "name": "branch", "step": {"kind": "onehot"}}]})
    preds = pd.DataFrame({"row": np.arange(n), "actual": frame["t"], "predicted": "no"})
    return NS(task="classification", target="t", predictions=preds, featured=f, classes=["no", "yes"],
              estimator=_Chances(chance))


def test_classes_judge_a_group_by_skill_not_by_how_50_50_its_answers_are():
    rng = np.random.default_rng(5)
    branch = rng.choice(list("ABCD"), 4000)
    chance = 1 / (1 + np.exp(-rng.normal(0, 1.5, 4000) - np.where(branch == "A", 2.0, 0.0)))   # A: near 50/50 answers
    happened = rng.random(4000) < chance
    fair = rv.weak_spots(_classified(chance, happened, branch), None)
    assert fair["level"] == "pass"                      # more wrong picks in A, but the model ranks A just as well
    coin = happened.copy()
    coin[branch == "D"] = rng.random((branch == "D").sum()) < 0.5        # D: outcomes unrelated to the chances
    weak = rv.weak_spots(_classified(chance, coin, branch), None)
    assert weak["level"] == "caution" and [w["group"] for w in weak["numbers"]["weak"]] == ["D"]
