"""The reviews behind the Insights page, on made-up files whose answers are known: a churn list (outcome), a
monthly series in two columns (time), a survey with ratings and 'NA' answers (describe), salaries in two
currencies, country names written several ways, and a total that contains the outcome."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst.clean import clean
from analyst.features import features_cleaned
from analyst.drivers import drivers_featured
from analyst.explore import explore_cleaned
from analyst.insights import choose


def _clean(df, tmp_path, answers, name="f.csv"):
    path = tmp_path / name
    df.to_csv(path, index=False)
    return clean(path, answers={"pii": "keep", **answers})


def test_a_churn_list_gives_rates_by_group_and_where_to_start(tmp_path):
    rng = np.random.default_rng(1)
    n = 3000
    contract = rng.choice(["Monthly", "Yearly"], n, p=[0.6, 0.4])
    tenure = rng.integers(1, 72, n)
    p = np.where(contract == "Monthly", 0.4, 0.05) * np.where(tenure < 12, 1.5, 0.8)
    df = pd.DataFrame({"customer_id": [f"C{i}" for i in range(n)], "contract": contract, "tenure": tenure,
                       "colour": rng.choice(["red", "blue"], n), "churn": np.where(rng.random(n) < p, "Yes", "No")})
    c = _clean(df, tmp_path, {"goal": "Why do customers leave?", "target": "churn"})
    f = features_cleaned(c)
    pick = choose(c, f, drivers_featured(f))
    O = pick["outcome"]
    assert pick["kind"] == "outcome" and O["kind"] == "rate" and abs(O["overall"] - (df.churn == "Yes").mean()) < 1e-9
    g = next(g for g in O["groups"] if g["column"] == "contract")
    assert g["high"]["group"] == "Monthly" and g["high"]["value"] > 0.3 > 0.1 > g["low"]["value"]
    a = O["actions"][0]                                  # a what-if on the contract, from monthly to yearly
    assert a.get("lever") == "contract" and "from Monthly to Yearly" in a["title"]
    assert "colour" not in [g["column"] for g in O["groups"][:2]]          # noise is not a finding


def test_year_and_month_in_two_columns_make_a_monthly_series(tmp_path):
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"]
    rows = [{"year": y, "month": m, "visitors": int(100 * 1.1 ** (y - 2010) * (1.5 if m in ("July", "August") else 1))}
            for y in range(2010, 2016) for m in months]
    c = _clean(pd.DataFrame(rows), tmp_path, {"goal": "How have visitors grown?", "target": "visitors"})
    pick = choose(c, features_cleaned(c))
    T = pick["time"]
    s = T["series"][0]
    assert pick["kind"] == "time" and T["grain"] == "month" and {"July", "August"} <= set(s["season"]["top"])
    assert abs(s["growth"]["times"] - 1.1 ** 5) < 0.02 and s["agg"] == "sum"


def test_a_survey_is_described_ratings_compared_and_na_read_as_empty(tmp_path):
    rng = np.random.default_rng(2)
    n = 400
    df = pd.DataFrame({"age": rng.choice(["18-24", "25-34", "35-44"], n, p=[0.2, 0.6, 0.2]),
                       "favorite": rng.choice(["Latte", "Espresso", "NA"], n, p=[0.5, 0.3, 0.2]),
                       "tea_a_rating": rng.integers(1, 4, n), "tea_b_rating": rng.integers(3, 6, n),
                       "tea_c_rating": rng.integers(2, 5, n),
                       "notes": rng.choice(["NA", "nice"], n), "city": rng.choice(["NA", "Pune", "Delhi"], n)})
    c = _clean(df, tmp_path, {"goal": "Which tea do people rate best?", "target": "none"})
    pick = choose(c, None, None, explore_cleaned(c))
    D = pick["describe"]
    titles = " | ".join(f["title"] for f in D["findings"])
    assert pick["kind"] == "describe" and "B scores highest" in titles
    assert c.frame["favorite"].isna().sum() == (df.favorite == "NA").sum()       # 'NA' in 3 columns: a missing code


def test_salaries_in_two_currencies_are_not_mixed(tmp_path):
    rng = np.random.default_rng(3)
    n = 600
    cur = rng.choice(["USD", "EUR"], n, p=[0.8, 0.2])
    df = pd.DataFrame({"salary": np.where(cur == "USD", rng.normal(80000, 9000, n), rng.normal(50000, 6000, n)).round(),
                       "currency": cur, "level": rng.choice(["junior", "senior"], n)})
    c = _clean(df, tmp_path, {"goal": "What decides salary?", "target": "salary"})
    f = features_cleaned(c)
    O = choose(c, f, drivers_featured(f))["outcome"]
    assert O["currency"]["kept"] == "USD" and O["known"] == (cur == "USD").sum() and abs(O["overall"] - 80000) < 2500


def test_one_country_written_several_ways_is_one_country(tmp_path):
    names = ["United States"] * 40 + ["USA"] * 30 + ["U.S."] * 10 + ["us"] * 5 + ["Canada"] * 20
    c = _clean(pd.DataFrame({"country": names, "x": range(len(names))}), tmp_path, {"goal": "describe"})
    assert set(c.frame["country"]) == {"United States", "Canada"}


def test_a_total_that_contains_the_outcome_is_left_out(tmp_path):
    rng = np.random.default_rng(4)
    n = 500
    fare = rng.uniform(5, 50, n).round(2)
    tip = (fare * rng.uniform(0, 0.3, n)).round(2)
    tolls = rng.choice([0, 0, 0, 6.12], n)
    df = pd.DataFrame({"fare": fare, "tip": tip, "tolls": tolls, "total": (fare + tip + tolls + 0.5).round(2),
                       "distance": (fare / 3).round(1)})
    c = _clean(df, tmp_path, {"goal": "What decides the tip?", "target": "tip"})
    f = features_cleaned(c)
    assert any(p["column"] == "total" and "leak" in str(p.get("why")) for p in f.plan)
