"""Test tables for Part 6 (review), each with one planted problem the review must find, or none.

    python testdata/build_review_cases.py      writes testdata/review/files/*.csv and expected/*.json

'planted' lists the check ids that must come out as caution or problem; every other check should pass.
Deterministic. Dev cases are for building; holdout cases are the final exam, run once.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent / "review"
CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def finish(name, df, split, target, planted, note):
    (OUT / "files").mkdir(parents=True, exist_ok=True)
    (OUT / "expected").mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "files" / f"{name}.csv", index=False)
    key = {"name": name, "file": f"{name}.csv", "split": split, "target": target, "planted": planted, "note": note,
           "answers": {"goal": f"Predict {target}", "target": target, "analysis_type": "predictive", "pii": "keep"}}
    (OUT / "expected" / f"{name}.json").write_text(json.dumps(key, indent=2), encoding="utf-8")


def _days(n, start="2022-01-01"):
    return pd.date_range(start, periods=n, freq="D").strftime("%Y-%m-%d")


@case
def clean_numbers(rng):
    n = 1500
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    city = rng.choice(["Pune", "Delhi", "Kochi"], n)
    y = 3 * x1 - 2 * x2 + np.select([city == "Pune", city == "Delhi"], [2, -1], 0) + rng.normal(0, 1, n)
    finish("r01_clean_numbers", pd.DataFrame({"x1": x1.round(4), "x2": x2.round(4), "city": city, "y": y.round(4)}),
           "dev", "y", [], "a straight line plus a city effect, even noise: nothing wrong")


@case
def clean_classes(rng):
    n = 2000
    age, visits = rng.integers(18, 80, n), rng.poisson(3, n)
    plan = rng.choice(["basic", "plus", "pro"], n)
    logit = -1.2 + 0.04 * (age - 40) + 0.3 * visits - np.where(plan == "pro", 0.8, 0.0)
    y = rng.random(n) < 1 / (1 + np.exp(-logit))
    finish("r02_clean_classes", pd.DataFrame({"age": age, "visits": visits, "plan": plan,
                                              "renewed": np.where(y, "yes", "no")}),
           "dev", "renewed", [], f"about {y.mean():.0%} yes; nothing wrong")


@case
def noise(rng):
    n = 900
    df = pd.DataFrame({f"x{i}": rng.normal(size=n).round(4) for i in range(5)})
    df["shop"] = rng.choice(["a", "b", "c"], n)
    df["sales"] = rng.normal(100, 15, n).round(2)
    finish("r03_noise", df, "dev", "sales", ["guessing"], "sales has nothing to do with the rest")


@case
def drift(rng):
    n = 900
    t = np.arange(n)
    income = 30_000 + 60 * t + rng.normal(0, 4000, n)               # incomes rise through the period
    y = 0.3 * income + rng.normal(0, 2000, n)
    df = pd.DataFrame({"date": _days(n), "income": income.round(0), "region": rng.choice(["N", "S"], n),
                       "spend": y.round(0)})
    finish("r04_drift", df, "dev", "spend", ["drift"], "later rows have higher incomes than any training row")


@case
def weak_group(rng):
    n = 2400
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    city = rng.choice(["Pune", "Delhi", "Kochi", "Agra"], n)
    noise_sd = np.where(city == "Kochi", 4.0, 1.0)                   # Kochi's outcome is mostly noise
    y = 3 * x1 + 2 * x2 + rng.normal(0, 1, n) * noise_sd
    finish("r05_weak_group", pd.DataFrame({"x1": x1.round(4), "x2": x2.round(4), "city": city, "y": y.round(4)}),
           "dev", "y", ["groups"], "the model is 4x worse in Kochi")


@case
def grows(rng):
    n = 2000
    size = rng.uniform(1, 4, n)
    kind = rng.choice(["flat", "villa"], n, p=[0.8, 0.2])
    value = 50 * size * np.where(kind == "villa", 2.0, 1.0)
    y = value * np.exp(rng.normal(0, 0.25, n)) + rng.normal(0, 3, n)          # misses grow with the value
    finish("r06_grows", pd.DataFrame({"size": size.round(3), "kind": kind, "value": np.abs(y).round(2)}),
           "dev", "value", ["grows"], "the bigger the value, the bigger the miss")


@case
def negative(rng):
    n = 2000
    xs = {f"x{i}": rng.normal(size=n) for i in range(8)}
    lin = 4 + sum(xs.values()) * 1.2
    y = np.maximum(lin + rng.normal(0, 1, n), 0)                      # never below zero: many zeros
    df = pd.DataFrame({k: v.round(4) for k, v in xs.items()})
    df["orders"] = y.round(3)
    finish("r07_negative", df, "dev", "orders", ["impossible"], "a straight line predicts below zero where orders are 0")


@case
def chances_shift(rng):
    n = 1500
    t = np.arange(n)
    age, calls = rng.integers(20, 70, n), rng.poisson(2, n)
    base = np.where(t >= 0.8 * n, 0.8, -1.6)                          # the unseen (latest) period: far more say yes
    logit = base + 0.03 * (age - 45) + 0.4 * (calls - 2)
    y = rng.random(n) < 1 / (1 + np.exp(-logit))
    df = pd.DataFrame({"date": _days(n), "age": age, "calls": calls, "bought": np.where(y, "yes", "no")})
    finish("r08_chances_shift", df, "dev", "bought", ["chances"], "the rate of 'yes' jumps in the last period")


@case
def few_rows(rng):
    n = 150
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    y = 2 * x1 + x2 + rng.normal(0, 1, n)
    finish("r09_few_rows", pd.DataFrame({"x1": x1.round(4), "x2": x2.round(4), "y": y.round(4)}),
           "dev", "y", ["rows"], "only 150 rows")


@case
def clean_time(rng):
    n = 730
    day = pd.date_range("2023-01-01", periods=n, freq="D")
    promo = rng.choice(["yes", "no"], n, p=[0.2, 0.8])
    y = 200 + 25 * np.sin(2 * np.pi * day.dayofyear / 365.25) + np.where(promo == "yes", 30, 0) + rng.normal(0, 8, n)
    finish("r10_clean_time", pd.DataFrame({"date": day.strftime("%Y-%m-%d"), "promo": promo, "sales": y.round(2)}),
           "dev", "sales", [], "season and promotions, split by time, nothing drifting")


# ---------------------------------------------------------------- holdout: the final exam, run once

@case
def holdout_weak_group(rng):
    n = 3000
    income, late = rng.lognormal(10, 0.5, n), rng.poisson(1, n)
    branch = rng.choice(list("ABCDE"), n)
    logit = -0.5 - 1.2 * np.log(income / 22000) + 0.8 * (late - 1)
    p = np.where(branch == "D", 0.5, 1 / (1 + np.exp(-logit)))        # branch D: a coin toss, nothing to learn
    y = rng.random(n) < p
    df = pd.DataFrame({"income": income.round(0), "late_payments": late, "branch": branch,
                       "default": np.where(y, "Y", "N")})
    finish("h1_weak_group", df, "holdout", "default", ["groups"], "exam: branch D can't be predicted")


@case
def holdout_grows(rng):
    n = 2500
    area = rng.uniform(300, 4000, n)
    city = rng.choice(["Mumbai", "Nagpur", "Surat"], n)
    rate = np.select([city == "Mumbai", city == "Nagpur"], [3.0, 1.0], 1.4)
    y = area * rate * np.exp(rng.normal(0, 0.3, n))
    finish("h2_grows", pd.DataFrame({"area": area.round(0), "city": city, "rent": y.round(0)}),
           "holdout", "rent", ["grows"], "exam: rent misses grow with the rent")


@case
def holdout_drift(rng):
    n = 1200
    t = np.arange(n)
    online = rng.random(n) < (0.1 + 0.7 * t / n)                       # online orders grow from 10% to 80%
    basket = rng.normal(500, 80, n) + np.where(online, 150, 0) + rng.normal(0, 40, n)
    df = pd.DataFrame({"date": _days(n), "channel": np.where(online, "online", "store"),
                       "items": rng.poisson(4, n), "basket": basket.round(1)})
    finish("h3_drift", df, "holdout", "basket", ["drift"], "exam: the channel mix changes over time")


@case
def holdout_clean(rng):
    n = 1800
    area, floor = rng.uniform(400, 3000, n), rng.integers(0, 20, n)
    city = rng.choice(["Pune", "Delhi", "Kochi", "Agra"], n)
    y = 4 * area + 100 * floor + np.select([city == "Delhi", city == "Pune"], [2500, 1200], 0) + rng.normal(0, 600, n)
    finish("h4_clean", pd.DataFrame({"area": area.round(0), "floor": floor, "city": city, "price": y.round(0)}),
           "holdout", "price", [], "exam: nothing wrong")


@case
def holdout_noise(rng):
    n = 1200
    df = pd.DataFrame({"age": rng.integers(18, 70, n), "visits": rng.poisson(3, n), "plan": rng.choice(["a", "b"], n),
                       "clicked": rng.choice(["yes", "no"], n, p=[0.3, 0.7])})
    finish("h5_noise", df, "holdout", "clicked", ["guessing"], "exam: clicks are random")


@case
def holdout_negative(rng):
    n = 2200
    xs = {f"f{i}": rng.uniform(-2, 2, n) for i in range(6)}
    y = np.maximum(3 + 1.5 * sum(xs.values()) + rng.normal(0, 1, n), 0)
    df = pd.DataFrame({k: v.round(4) for k, v in xs.items()})
    df["returns"] = y.round(3)
    finish("h6_negative", df, "holdout", "returns", ["impossible"], "exam: returns never go below zero")


# ---------------------------------------------------------------- after the exam: new cases for the drift fix
# The exam's h3 (one yes/no column whose share moved from 39% to 75%) was missed by the model-based check alone.
# These were written after that miss, before the fix was run on them; the exam case is not used to tune.

@case
def mix_shift(rng):
    n = 1200
    t = np.arange(n)
    upi = 0.15 + 0.6 * t / n
    mode = np.array([rng.choice(["UPI", "card", "cash"], p=[u, (1 - u) * 0.6, (1 - u) * 0.4]) for u in upi])
    amount = 800 + np.select([mode == "UPI", mode == "card"], [-150, 200], 0) + rng.normal(0, 60, n)
    df = pd.DataFrame({"date": _days(n), "mode": mode, "items": rng.poisson(3, n), "amount": amount.round(1)})
    finish("r11_mix_shift", df, "dev", "amount", ["drift"], "after the exam: UPI payments grow from 15% to 75%")


@case
def number_shift(rng):
    n = 1200
    t = np.arange(n)
    age = rng.normal(30 + 10 * t / n, 6, n)                      # customers get older through the period
    y = 2 * age + rng.normal(0, 8, n)
    df = pd.DataFrame({"date": _days(n), "age": age.round(1), "region": rng.choice(["N", "S", "E"], n),
                       "spend": y.round(1)})
    finish("r12_number_shift", df, "dev", "spend", ["drift"], "after the exam: the typical age rises by 10 years")


@case
def stable_mix(rng):
    n = 1100
    day = pd.date_range("2022-01-01", periods=n, freq="D")
    mode = rng.choice(["UPI", "card", "cash"], n, p=[0.5, 0.3, 0.2])
    age = rng.normal(35, 8, n)
    y = 500 + 3 * age + np.select([mode == "UPI", mode == "card"], [-40, 60], 0) + rng.normal(0, 30, n)
    df = pd.DataFrame({"date": day.strftime("%Y-%m-%d"), "mode": mode, "age": age.round(1), "amount": y.round(1)})
    finish("r13_stable_mix", df, "dev", "amount", [], "after the exam: split by time, nothing drifts")


def main():
    for i, fn in enumerate(CASES):
        fn(np.random.default_rng(700 + i))
    print(f"{len(CASES)} cases written to {OUT}")


if __name__ == "__main__":
    main()
