"""Test tables for Part 4 (features), each with an answer key: which features must exist, values they
must take on given rows, what must never become a feature, and which leaks must be caught.

    python testdata/build_feature_cases.py        writes testdata/features/files/*.csv and expected/*.json

Deterministic (fixed seeds). Dev cases are for building; holdout cases are the final exam, run once.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent / "features"
CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def finish(name, df, split, answers, expect, never, leaks=(), note=""):
    (OUT / "files").mkdir(parents=True, exist_ok=True)
    (OUT / "expected").mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "files" / f"{name}.csv", index=False)
    key = {"name": name, "file": f"{name}.csv", "split": split, "answers": answers, "note": note,
           "expect": expect, "never": list(never), "leaks": list(leaks)}
    (OUT / "expected" / f"{name}.json").write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")


@case
def packed(rng):
    n = 400
    floor = rng.integers(1, 15, n)
    total = floor + rng.integers(0, 10, n)
    floor_text = [f"{f} out of {t}" for f, t in zip(floor, total)]
    floor_text[0], floor_text[1], floor_text[2] = "Ground out of 4", "Lower Basement out of 9", "3"
    cov, opn = rng.integers(0, 3, n), rng.integers(0, 2, n)
    park = [", ".join([f"{c} Covered"] * int(c > 0) + [f"{o} Open"] * int(o > 0)) for c, o in zip(cov, opn)]
    park[0], park[1] = "2 Covered, 1 Open", ""
    views = [["Main Road", "Garden/Park", "Pool"][k] for k in range(3)]
    over = [", ".join(v for v in views if rng.random() < 0.4) for _ in range(n)]
    over[0], over[1] = "Garden/Park, Main Road", "Pool"
    bhk = rng.integers(1, 5, n)
    title = [f"{b} BHK Flat for sale in Area {i % 30}" for i, b in enumerate(bhk)]
    title[0], title[1] = "3 BHK Ready to Occupy Flat", "Studio Apartment for sale"
    price = np.round(30 + 12 * bhk + rng.normal(0, 5, n), 1)
    df = pd.DataFrame({"floor": floor_text, "car_parking": park, "overlooking": over, "title": title, "price": price})
    finish("f01_packed", df, "dev", {"goal": "Predict the price", "target": "price", "pii": "keep"},
           expect={"rows": {"0": {"floor_number": 0, "floor_total": 4, "car_parking_covered": 2, "car_parking_open": 1,
                                  "overlooking_garden_park": 1, "overlooking_main_road": 1, "overlooking_pool": 0, "title_bhk": 3},
                            "1": {"floor_number": -2, "floor_total": 9, "overlooking_pool": 1, "overlooking_main_road": 0,
                                  "car_parking__missing": 1}},
                   "columns": ["floor_number", "floor_total", "car_parking_covered", "car_parking_open", "overlooking_main_road",
                               "overlooking_garden_park", "overlooking_pool", "title_bhk"]},
           never=["price"], note="'2 out of 4' style cells, counts by kind, option lists, a count at the start of a title")


@case
def categories_and_gaps(rng):
    n = 1000
    city = rng.choice(["Pune", "Delhi", "Kochi", "Agra"], n, p=[0.4, 0.3, 0.2, 0.1]).astype(object)
    city[:4] = "Shimla"                                        # 0.4%: rarer than 1%, folds into 'other'
    store = [f"Store {k:03d}" for k in rng.integers(0, 60, n)]  # 60 kinds: frequency, not one column each
    size = np.round(rng.lognormal(6, 0.4, n), 0)
    size_text = [("" if rng.random() < 0.1 else str(int(s))) for s in size]   # 10% empty: a missing flag
    sales = np.round(size * 2 + rng.normal(0, 50, n), 1)
    df = pd.DataFrame({"city": city, "store": store, "size_sqft": size_text, "sales": sales})
    finish("f02_categories_gaps", df, "dev", {"goal": "Predict sales", "target": "sales", "pii": "keep"},
           expect={"columns": ["city__pune", "city__delhi", "city__kochi", "city__agra", "city__other", "store__freq",
                               "size_sqft", "size_sqft__missing"],
                   "absent": ["city__shimla"], "fill": {"size_sqft": "median"}},
           never=["sales"], note="levels under 1% fold into other; 60 kinds become a frequency; a 10%-empty number")


@case
def never_features(rng):
    n = 500
    names = rng.choice(["Asha Rao", "Vikram Shah", "Neha Gupta", "Rahul Iyer", "Priya Nair", "Arjun Das", "Meera Pillai"], n)
    tenure = rng.integers(1, 60, n)
    churned = (rng.random(n) < 1 / (1 + np.exp((tenure - 20) / 6))).astype(int)
    refund = np.where(churned == 1, "Yes", "No")             # recorded after the outcome: a perfect leak
    notes = [f"Customer called on day {rng.integers(1, 28)} about plan {rng.choice(['A', 'B', 'C'])} and asked many questions"
             for _ in range(n)]
    df = pd.DataFrame({"customer_id": [f"C{100000 + i}" for i in range(n)], "name": names, "tenure_months": tenure,
                       "support_notes": notes, "refund_issued": refund, "churned": np.where(churned == 1, "Yes", "No")})
    finish("f03_never", df, "dev", {"goal": "Predict which customers churn", "target": "churned", "pii": "mask",
                                     "leakage": "yes"},
           expect={"columns": ["tenure_months"]},
           never=["customer_id", "name", "support_notes", "refund_issued", "churned"],
           note="an id, a person's name, free text, a column recorded after the outcome, and the target")


@case
def derived_leak(rng):
    n = 600
    qty = rng.integers(1, 50, n)
    rate = np.round(rng.uniform(10, 90, n), 2)
    total = np.round(qty * rate, 2)
    region = rng.choice(["N", "S", "E", "W"], n)
    df = pd.DataFrame({"region": region, "quantity": qty, "rate_inr": rate, "discount_pct": rng.integers(0, 20, n),
                       "total_inr": total})
    finish("f04_derived_leak", df, "dev", {"goal": "Predict the order total", "target": "total_inr", "pii": "keep"},
           expect={"columns": ["quantity", "discount_pct"]}, never=["total_inr"], leaks=["rate_inr"],
           note="rate times quantity is the total: the rate (same unit as the target) is held out")


@case
def dates(rng):
    n = 500
    day = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 365, n), unit="D")
    day = day.sort_values()
    visits = np.round(100 + 20 * (day.dayofweek >= 5) + rng.normal(0, 5, n), 1)
    df = pd.DataFrame({"date": day.strftime("%Y-%m-%d"), "promo": rng.choice(["yes", "no"], n), "visits": visits})
    df.loc[0, "date"] = "2024-03-15"
    finish("f05_dates", df, "dev", {"goal": "Predict visits", "target": "visits", "pii": "keep"},
           expect={"columns": ["date__year", "date__month", "date__weekday", "date__days_before_latest", "promo"],
                   "rows": {"0": {"date__year": 2024, "date__month": 3, "date__weekday": 4}}},
           never=["visits"], note="a date becomes year, month, weekday and age; split by time")


@case
def holdout_mixed(rng):
    n = 700
    floors = rng.integers(0, 20, n)
    tot = floors + rng.integers(1, 6, n)
    floor_text = [("Ground" if f == 0 else str(f)) + f" of {t}" for f, t in zip(floors, tot)]
    amenities = [", ".join(a for a in ["Gym", "Lift", "Security"] if rng.random() < 0.5) for _ in range(n)]
    owner = rng.choice(["Self", "Agent", "Builder", "Bank"], n)
    area = np.round(rng.uniform(400, 2500, n))
    per_sqft = np.round(rng.uniform(3000, 9000, n))
    price = area * per_sqft
    df = pd.DataFrame({"listing_no": np.arange(1, n + 1), "floor": floor_text, "amenities": amenities, "seller": owner,
                       "area_sqft": area, "price_per_sqft_inr": per_sqft, "price_inr": price})
    finish("h1_mixed", df, "holdout", {"goal": "Predict the listing price", "target": "price_inr", "pii": "keep"},
           expect={"columns": ["floor_number", "floor_total", "amenities_gym", "amenities_lift", "amenities_security",
                               "seller__self", "area_sqft"],
                   "rows": {"0": {}}},
           never=["listing_no", "price_inr"], leaks=["price_per_sqft_inr"], note="exam: 'x of y', options, a derived leak")


@case
def holdout_gaps(rng):
    n = 800
    grade = rng.choice(["A", "B", "C", "D", "E", "F", "G", "H"], n)
    income = np.round(rng.lognormal(10, 1.2, n))
    income_text = ["" if rng.random() < 0.15 else str(int(v)) for v in income]
    late = (rng.random(n) < 0.2).astype(int)
    df = pd.DataFrame({"application": [f"APP-{i:05d}" for i in range(n)], "grade": grade, "income": income_text,
                       "joined": (pd.Timestamp("2020-01-01") + pd.to_timedelta(rng.integers(0, 1500, n), unit="D")).strftime("%d-%m-%Y"),
                       "late_payment": np.where(late == 1, "Y", "N")})
    finish("h2_gaps", df, "holdout", {"goal": "Predict late payment", "target": "late_payment", "pii": "keep",
                                       "date_order:joined": "day first"},
           expect={"columns": ["grade__a", "income", "income__missing", "income__log", "joined__year"]},
           never=["application", "late_payment"], note="exam: a skewed number with gaps, a day-first date")


def main():
    for i, fn in enumerate(CASES):
        fn(np.random.default_rng(1000 + i))
    print(f"{len(CASES)} cases written to {OUT}")


if __name__ == "__main__":
    main()
