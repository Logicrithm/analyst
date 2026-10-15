"""Test tables for Part 5 (modelling), each with the best score any model could reach, computed from how
the table was made (the noise that no model can predict).

    python testdata/build_model_cases.py      writes testdata/models/files/*.csv and expected/*.json

Deterministic. Dev cases are for building; holdout cases are the final exam, run once.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent / "models"
CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def _auc(y, p):
    """Probability that a random positive gets a higher score than a random negative (ties count half)."""
    order = np.argsort(p)
    ranks = np.empty(len(p))
    ranks[order] = np.arange(1, len(p) + 1)
    pos = y == 1
    return float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2) / (pos.sum() * (~pos).sum()))


def finish(name, df, split, target, task, best, beats_baseline, note):
    (OUT / "files").mkdir(parents=True, exist_ok=True)
    (OUT / "expected").mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "files" / f"{name}.csv", index=False)
    key = {"name": name, "file": f"{name}.csv", "split": split, "task": task, "target": target,
           "answers": {"goal": f"Predict {target}", "target": target, "analysis_type": "predictive", "pii": "keep"},
           "best": round(best, 4), "beats_baseline": beats_baseline, "note": note}
    (OUT / "expected" / f"{name}.json").write_text(json.dumps(key, indent=2), encoding="utf-8")


@case
def linear(rng):
    n = 1200
    x1, x2, x3 = rng.normal(size=n), rng.normal(size=n), rng.normal(size=n)
    signal = 3 * x1 - 2 * x2
    y = signal + rng.normal(0, 1, n)
    best = 1 - 1 / np.var(y)                                     # the noise (variance 1) is all that's left
    finish("m01_linear", pd.DataFrame({"x1": x1.round(4), "x2": x2.round(4), "unrelated": x3.round(4), "y": y.round(4)}),
           "dev", "y", "regression", best, True, "y = 3 x1 - 2 x2 + noise; a straight line is enough")


@case
def nonlinear(rng):
    n = 1500
    x1, x2 = rng.uniform(-3, 3, n), rng.uniform(-3, 3, n)
    signal = 3 * np.sin(2 * x1) + 2 * (x2 > 0) * x1
    y = signal + rng.normal(0, 0.5, n)
    best = 1 - 0.25 / np.var(y)
    finish("m02_nonlinear", pd.DataFrame({"x1": x1.round(4), "x2": x2.round(4), "y": y.round(4)}), "dev", "y",
           "regression", best, True, "a wave and an interaction: a straight line misses it, trees find it")


@case
def unequal_classes(rng):
    n = 2000
    age, visits = rng.integers(18, 80, n), rng.poisson(3, n)
    plan = rng.choice(["basic", "plus", "pro"], n, p=[0.5, 0.3, 0.2])
    logit = -3.2 + 0.04 * (age - 40) + 0.35 * visits + np.where(plan == "basic", 0.9, 0.0)
    p = 1 / (1 + np.exp(-logit))
    y = (rng.random(n) < p).astype(int)
    best = _auc(y, p)                                            # the true probabilities are the best ranking
    finish("m03_classes", pd.DataFrame({"age": age, "visits": visits, "plan": plan, "left": np.where(y == 1, "Yes", "No")}),
           "dev", "left", "classification", best, True, f"about {y.mean():.0%} leave: unequal classes")


@case
def noise(rng):
    n = 800
    df = pd.DataFrame({f"x{i}": rng.normal(size=n).round(4) for i in range(6)})
    df["group"] = rng.choice(["a", "b", "c"], n)
    df["y"] = rng.normal(50, 10, n).round(3)
    finish("m04_noise", df, "dev", "y", "regression", 0.0, False, "y has nothing to do with the rest")


@case
def over_time(rng):
    n = 730
    day = pd.date_range("2023-01-01", periods=n, freq="D")
    t = np.arange(n)
    promo = rng.choice(["yes", "no"], n, p=[0.2, 0.8])
    signal = 200 + 0.2 * t + 25 * np.sin(2 * np.pi * day.dayofyear / 365.25) + np.where(promo == "yes", 30, 0)
    y = signal + rng.normal(0, 8, n)
    best = 1 - 64 / np.var(y[int(n * 0.8):])                    # judged on the last 20% (the split is by time)
    finish("m05_time", pd.DataFrame({"date": day.strftime("%Y-%m-%d"), "promo": promo, "sales": y.round(2)}),
           "dev", "sales", "regression", best, True, "trend, season and promotions; split by time")


@case
def holdout_mixed(rng):
    n = 1500
    area = rng.uniform(400, 3000, n)
    city = rng.choice(["Pune", "Delhi", "Kochi", "Agra"], n)
    floor = rng.integers(0, 20, n)
    lift = {"Pune": 1.2, "Delhi": 1.6, "Kochi": 1.0, "Agra": 0.8}
    signal = area * 5 * np.array([lift[c] for c in city]) + 150 * np.minimum(floor, 10)
    y = signal + rng.normal(0, 800, n)
    best = 1 - 800 ** 2 / np.var(y)
    finish("h1_mixed", pd.DataFrame({"area": area.round(0), "city": city, "floor": floor, "price": y.round(0)}),
           "holdout", "price", "regression", best, True, "exam: area times a city factor, plus floor")


@case
def holdout_classes(rng):
    n = 1800
    income = rng.lognormal(10, 0.6, n)
    late = rng.poisson(1, n)
    logit = -1.0 - 0.8 * np.log(income / 22000) + 0.6 * late
    p = 1 / (1 + np.exp(-logit))
    y = (rng.random(n) < p).astype(int)
    df = pd.DataFrame({"income": income.round(0), "late_payments": late, "branch": rng.choice(list("ABCD"), n),
                       "default": np.where(y == 1, "Y", "N")})
    finish("h2_classes", df, "holdout", "default", "classification", _auc(y, p), True, "exam: income and late payments")


def main():
    for i, fn in enumerate(CASES):
        fn(np.random.default_rng(500 + i))
    print(f"{len(CASES)} cases written to {OUT}")


if __name__ == "__main__":
    main()
