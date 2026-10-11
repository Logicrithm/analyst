"""Build the Part 3 (exploration) test tables: each with planted findings whose truth is known.

    python testdata/build_explore_cases.py

Writes testdata/explore/files/<name>.csv and testdata/explore/expected/<name>.json. Deterministic.

A key lists:
  goal       what the person would say (Part 1 classifies it into a question type)
  findings   what a careful analyst must report: kind, columns, direction (+ / -), and for groups which
             one is higher. Effects are planted clearly (detectable at this size) but not huge
  must_not   relationships that look real and are not: noise, a correlation made by one extreme point,
             a reversal hidden by a confounder (the overall direction is the wrong one)
  traps      what the explorer must say about them: 'simpson' (reverses inside the confounder's groups),
             'one_point' (gone without the extreme rows), 'confounded' (explained by a third column)
  reference  numbers for every column, computed here with numpy from the generated values, to check the
             explorer's summaries against an independent computation
All values are made up.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent / "explore"
FILES, EXPECTED = HERE / "files", HERE / "expected"
SEED = 20261011
CASES = []
KINDS = {"group_difference", "correlation", "association", "trend", "seasonal", "experiment_effect", "missing_with"}
TRAPS = {"simpson", "one_point", "confounded"}


def case(fn):
    CASES.append(fn)
    return fn


def reference(df: pd.DataFrame) -> dict:
    """Independent summaries: numpy on the generated values, not the explorer's code path."""
    ref = {}
    for c in df.columns:
        s = df[c]
        missing = int(s.isna().sum())
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            x = s.dropna().to_numpy(dtype=float)
            ref[c] = {"type": "number", "n": int(x.size), "missing": missing, "mean": float(np.mean(x)),
                      "median": float(np.median(x)), "std": float(np.std(x, ddof=1)), "min": float(np.min(x)),
                      "max": float(np.max(x)), "q25": float(np.quantile(x, 0.25)), "q75": float(np.quantile(x, 0.75))}
        else:
            counts = s.dropna().astype(str).value_counts()
            top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            ref[c] = {"type": "category", "n": int(s.notna().sum()), "missing": missing,
                      "distinct": int(counts.size), "top": top[0], "top_count": int(top[1])}
    return ref


def finish(name, df, goal, findings=(), must_not=(), traps=(), split="dev", trap="", answers=None):
    for f in findings:
        assert f["kind"] in KINDS and all(c in df.columns for c in f["columns"]), (name, f)
    for t in traps:
        assert t["kind"] in TRAPS and all(c in df.columns for c in t["columns"]), (name, t)
    FILES.mkdir(parents=True, exist_ok=True)
    df.to_csv(FILES / f"{name}.csv", index=False, lineterminator="\n", float_format="%.6g")
    back = pd.read_csv(FILES / f"{name}.csv")          # reference from what the file actually says
    return {"name": name, "file": f"{name}.csv", "split": split, "trap": trap, "goal": goal,
            "answers": {"goal": goal, "pii": "keep", **(answers or {})},
            "findings": list(findings), "must_not": list(must_not), "traps": list(traps),
            "reference": reference(back)}


# ---------------------------------------------------------------- dev

@case
def group_difference(rng):
    n = 400
    region = rng.choice(["North", "South", "East", "West"], n)
    sales = rng.normal(500, 80, n) + np.where(region == "North", 60, 0)
    df = pd.DataFrame({"store": [f"S{i:03d}" for i in range(n)], "region": region, "sales": sales.round(2),
                       "staff": rng.integers(3, 20, n)})
    return finish("d01_group_difference", df, "Why do some regions sell more than others?",
                  [{"kind": "group_difference", "columns": ["region", "sales"], "direction": "+", "high": "North"}],
                  trap="North stores sell about 60 more (sd 80); staff numbers are unrelated")


@case
def correlations(rng):
    n = 300
    ad = rng.uniform(1, 100, n)
    visits = 20 + 3 * ad + rng.normal(0, 90, n)
    price = rng.uniform(50, 150, n)
    units = 400 - 1.5 * price + rng.normal(0, 45, n)
    df = pd.DataFrame({"week": range(1, n + 1), "ad_spend": ad.round(2), "visits": visits.round(1),
                       "price": price.round(2), "units": units.round(1)})
    return finish("d02_correlations", df, "Which factors are associated with more visits and units sold?",
                  [{"kind": "correlation", "columns": ["ad_spend", "visits"], "direction": "+"},
                   {"kind": "correlation", "columns": ["price", "units"], "direction": "-"}],
                  must_not=[{"kind": "correlation", "columns": ["ad_spend", "price"]}],
                  trap="ad spend goes with visits (r about 0.7), price against units (r about -0.5)")


@case
def category_association(rng):
    n = 500
    plan = rng.choice(["Basic", "Standard", "Premium"], n, p=[0.5, 0.3, 0.2])
    p_churn = np.select([plan == "Basic", plan == "Standard"], [0.35, 0.2], 0.08)
    churn = np.where(rng.random(n) < p_churn, "Yes", "No")
    df = pd.DataFrame({"customer": [f"C{i:04d}" for i in range(n)], "plan": plan, "churned": churn,
                       "city": rng.choice(["Pune", "Delhi", "Chennai"], n)})
    return finish("d03_category_association", df, "Why do customers churn?",
                  [{"kind": "association", "columns": ["plan", "churned"]}],
                  must_not=[{"kind": "association", "columns": ["city", "churned"]}],
                  trap="Basic plans churn far more than Premium; city is unrelated")


@case
def trend(rng):
    days = pd.date_range("2024-01-01", "2025-12-31", freq="D")
    n = len(days)
    sales = 200 + 0.15 * np.arange(n) + rng.normal(0, 15, n)
    df = pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "sales": sales.round(1)})
    return finish("d04_trend", df, "How have daily sales changed over time?",
                  [{"kind": "trend", "columns": ["date", "sales"], "direction": "+"}],
                  trap="sales rise about 0.15 a day (about 110 over two years) under noise of 15")


@case
def seasonal(rng):
    months = pd.date_range("2019-01-01", "2024-12-01", freq="MS")
    m = months.month.to_numpy()
    units = 1000 + 250 * np.cos(2 * np.pi * (m - 6) / 12) + rng.normal(0, 40, len(m))
    df = pd.DataFrame({"month": months.strftime("%Y-%m-%d"), "electricity_kwh": units.round(1)})
    return finish("d05_seasonal", df, "What is the pattern in monthly electricity use?",
                  [{"kind": "seasonal", "columns": ["month", "electricity_kwh"], "period": "year"}],
                  trap="use peaks every June and dips every December; no trend")


@case
def experiment(rng):
    n = 6000
    variant = rng.choice(["A", "B"], n)
    converted = np.where(rng.random(n) < np.where(variant == "B", 0.14, 0.10), 1, 0)
    df = pd.DataFrame({"user": [f"U{i:05d}" for i in range(n)], "variant": variant, "converted": converted,
                       "device": rng.choice(["mobile", "desktop"], n)})
    return finish("d06_experiment", df, "Does the new page B cause more conversions than A?",
                  [{"kind": "experiment_effect", "columns": ["variant", "converted"], "direction": "+", "high": "B"}],
                  trap="randomised A/B test: B converts 14% against A's 10%", answers={"population": "sample"})


@case
def missing_with_group(rng):
    n = 600
    district = rng.choice(["Khordha", "Ranchi", "Gaya"], n)
    income = rng.normal(30000, 8000, n).round(-2)
    gone = rng.random(n) < np.where(district == "Gaya", 0.45, 0.05)
    df = pd.DataFrame({"household": [f"H{i:04d}" for i in range(n)], "district": district,
                       "income": np.where(gone, np.nan, income), "members": rng.integers(1, 9, n)})
    return finish("d07_missing_with_group", df, "Summarise household income by district",
                  [{"kind": "missing_with", "columns": ["income", "district"], "high": "Gaya"}],
                  trap="income is missing in 45% of Gaya households against 5% elsewhere")


@case
def simpson(rng):
    # Kidney stones (Charig et al. 1986): A is better for small and for large stones, but B looks better
    # overall because B was mostly given to the easy, small stones.
    rows = []
    for size, treatment, count, ok in [("small", "A", 87, 81), ("small", "B", 270, 234),
                                       ("large", "A", 263, 192), ("large", "B", 80, 55)]:
        rows += [(size, treatment, 1)] * ok + [(size, treatment, 0)] * (count - ok)
    order = rng.permutation(len(rows))
    df = pd.DataFrame([rows[i] for i in order], columns=["stone_size", "treatment", "success"])
    df.insert(0, "patient", [f"P{i:04d}" for i in range(len(df))])
    return finish("d08_simpson", df, "Which treatment works better?",
                  must_not=[{"kind": "group_difference", "columns": ["treatment", "success"], "high": "B",
                             "why": "B looks better overall only because it got the small stones"}],
                  traps=[{"kind": "simpson", "columns": ["treatment", "success"], "confounder": "stone_size"}],
                  trap="overall B 83% vs A 78%, but A is better for small stones (93% vs 87%) and for "
                       "large ones (73% vs 69%)")


@case
def one_point(rng):
    n = 120
    x = rng.normal(50, 10, n)
    y = rng.normal(200, 30, n)
    x[7], y[7] = 400, 2000                      # one row far away from everything
    df = pd.DataFrame({"id": [f"R{i:03d}" for i in range(n)], "rainfall_mm": x.round(1), "yield_kg": y.round(1)})
    return finish("d09_one_point", df, "Does rainfall go with yield?",
                  must_not=[{"kind": "correlation", "columns": ["rainfall_mm", "yield_kg"]}],
                  traps=[{"kind": "one_point", "columns": ["rainfall_mm", "yield_kg"]}],
                  trap="no relationship at all; one extreme row makes Pearson r about 0.9")


@case
def noise(rng):
    n = 300
    data = {"id": [f"N{i:03d}" for i in range(n)]}
    for k in range(8):
        data[f"x{k}"] = rng.normal(0, 1, n).round(3)
    for k in range(4):
        data[f"g{k}"] = rng.choice(["a", "b", "c"], n)
    df = pd.DataFrame(data)
    return finish("d10_noise", df, "Which of these measurements are related to each other?",
                  must_not=[{"kind": "any", "columns": []}],
                  trap="12 independent random columns: 66 pairs, nothing real")


@case
def confounded(rng):
    n = 365
    temp = rng.uniform(15, 42, n)
    ice = 20 + 4 * temp + rng.normal(0, 12, n)
    drown = 0.5 + 0.12 * temp + rng.normal(0, 0.8, n)
    df = pd.DataFrame({"day": range(1, n + 1), "temperature_c": temp.round(1), "ice_cream_sales": ice.round(0),
                       "drownings": drown.round(2)})
    return finish("d11_confounded", df, "Do ice cream sales go with drownings?",
                  [{"kind": "correlation", "columns": ["temperature_c", "ice_cream_sales"], "direction": "+"},
                   {"kind": "correlation", "columns": ["temperature_c", "drownings"], "direction": "+"}],
                  traps=[{"kind": "confounded", "columns": ["ice_cream_sales", "drownings"], "by": "temperature_c"}],
                  trap="ice cream and drownings go together only through temperature")


@case
def predictive(rng):
    n = 1000
    tenure = rng.integers(1, 72, n)
    tickets = rng.poisson(2, n)
    noise1, noise2 = rng.normal(0, 1, n).round(3), rng.choice(["x", "y"], n)
    logit = 0.5 - 0.06 * tenure + 0.45 * tickets
    churn = np.where(rng.random(n) < 1 / (1 + np.exp(-logit)), "Yes", "No")
    df = pd.DataFrame({"customer": [f"K{i:04d}" for i in range(n)], "tenure_months": tenure,
                       "support_tickets": tickets, "score_a": noise1, "segment": noise2, "churned": churn})
    return finish("d12_predictive", df, "Predict which customers will churn next month",
                  [{"kind": "group_difference", "columns": ["churned", "tenure_months"], "direction": "-", "high": "No"},
                   {"kind": "group_difference", "columns": ["churned", "support_tickets"], "direction": "+", "high": "Yes"}],
                  must_not=[{"kind": "group_difference", "columns": ["churned", "score_a"]},
                            {"kind": "association", "columns": ["segment", "churned"]}],
                  trap="churners have shorter tenure and more tickets; score_a and segment are noise",
                  answers={"target": "churned"})


# ---------------------------------------------------------------- holdout (not looked at while building)

@case
def mixed_holdout(rng):
    n = 800
    zone = rng.choice(["A", "B", "C"], n)
    spend = rng.uniform(10, 90, n)
    revenue = 100 + 2.5 * spend + np.where(zone == "C", 40, 0) + rng.normal(0, 60, n)
    tier = rng.choice(["gold", "silver"], n, p=[0.3, 0.7])
    renew = np.where(rng.random(n) < np.where(tier == "gold", 0.8, 0.55), "Y", "N")
    df = pd.DataFrame({"account": [f"A{i:04d}" for i in range(n)], "zone": zone, "spend": spend.round(2),
                       "revenue": revenue.round(2), "tier": tier, "renewed": renew,
                       "noise_1": rng.normal(0, 1, n).round(3), "noise_2": rng.choice(["p", "q", "r"], n)})
    return finish("h1_mixed", df, "What goes with higher revenue and renewals?",
                  [{"kind": "correlation", "columns": ["spend", "revenue"], "direction": "+"},
                   {"kind": "group_difference", "columns": ["zone", "revenue"], "direction": "+", "high": "C"},
                   {"kind": "association", "columns": ["tier", "renewed"]}],
                  must_not=[{"kind": "association", "columns": ["noise_2", "renewed"]}],
                  split="holdout", trap="three planted findings among noise columns")


@case
def wide_noise_holdout(rng):
    n = 400
    data = {"id": [f"W{i:03d}" for i in range(n)]}
    for k in range(20):
        data[f"m{k}"] = rng.normal(10, 3, n).round(3)
    for k in range(6):
        data[f"c{k}"] = rng.choice(["u", "v", "w", "z"], n)
    df = pd.DataFrame(data)
    return finish("h2_wide_noise", df, "Which columns are related?", must_not=[{"kind": "any", "columns": []}],
                  split="holdout", trap="26 independent random columns: 325 pairs, nothing real")


@case
def admissions_holdout(rng):
    rows = []
    for dept, gender, count, rate in [("X", "F", 100, 0.80), ("X", "M", 400, 0.70), ("Y", "F", 400, 0.30),
                                      ("Y", "M", 100, 0.20)]:
        k = int(round(count * rate))
        rows += [(dept, gender, 1)] * k + [(dept, gender, 0)] * (count - k)
    order = rng.permutation(len(rows))
    df = pd.DataFrame([rows[i] for i in order], columns=["department", "gender", "admitted"])
    df.insert(0, "applicant", [f"Z{i:04d}" for i in range(len(df))])
    return finish("h3_admissions", df, "Is one gender admitted more often?",
                  traps=[{"kind": "simpson", "columns": ["gender", "admitted"], "confounder": "department"}],
                  split="holdout",
                  trap="overall men 58% vs women 40%; inside each department women are admitted more")


@case
def trend_season_holdout(rng):
    weeks = pd.date_range("2021-01-04", periods=208, freq="W-MON")
    t = np.arange(len(weeks))
    store = rng.choice(["mall", "street"], len(weeks))
    footfall = 500 + 1.2 * t + 120 * np.sin(2 * np.pi * t / 52) + np.where(store == "mall", 80, 0) \
        + rng.normal(0, 40, len(weeks))
    df = pd.DataFrame({"week": weeks.strftime("%Y-%m-%d"), "store_type": store, "footfall": footfall.round(0)})
    return finish("h4_trend_season", df, "How does weekly footfall change over time?",
                  [{"kind": "trend", "columns": ["week", "footfall"], "direction": "+"},
                   {"kind": "seasonal", "columns": ["week", "footfall"], "period": "year"},
                   {"kind": "group_difference", "columns": ["store_type", "footfall"], "direction": "+", "high": "mall"}],
                  split="holdout", trap="trend, a yearly cycle and a store-type difference together")


def main():
    EXPECTED.mkdir(parents=True, exist_ok=True)
    for i, build in enumerate(CASES):
        key = build(np.random.default_rng(SEED + i))
        (EXPECTED / f"{key['name']}.json").write_text(json.dumps(key, indent=1, ensure_ascii=False) + "\n",
                                                      encoding="utf-8")
        print(f"{key['split']:8s} {key['name']:26s} findings={len(key['findings'])} must_not={len(key['must_not'])} "
              f"traps={[t['kind'] for t in key['traps']]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
