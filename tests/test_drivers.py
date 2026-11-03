"""What drives the outcome (drivers.py), the fair bar (rule.py), the category's typical outcome (features 'level'),
near-copies kept on one side of the split, and the report built on them. Synthetic flats with known answers:
price = city rate x area x (1.10 if furnished), and new flats sit in the dear cities but cost no more."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst import report as rp
from analyst.clean import clean
from analyst.drivers import drivers_featured
from analyst.explore import near_copies
from analyst.features import features_cleaned
from analyst.model import model_featured

RATE = {"Mumbai": 25000, "Pune": 9000, "Delhi": 12000, "Indore": 4000, "Bhiwadi": 2500, "Nagpur": 4500,
        "Surat": 4200, "Jaipur": 5000, "Kochi": 6000, "Agra": 3500, "Patna": 4800, "Goa": 7000,
        "Thane": 15000, "Noida": 7500, "Vapi": 2800, "Ranchi": 3800}
ANSWERS = {"goal": "What goes with the price of a flat?", "target": "price", "pii": "keep"}


def _flats(n=4000, seed=5):
    rng = np.random.default_rng(seed)
    cities = np.array(list(RATE))
    # same number of flats in each city, as a capped scraper gives: how common a city is says nothing
    city = np.repeat(cities, n // len(cities))
    rng.shuffle(city)
    area = rng.uniform(400, 2500, len(city)).round(0)
    dear = np.array([RATE[c] for c in city]) >= 9000
    new = np.where(rng.random(len(city)) < np.where(dear, 0.7, 0.15), "New Property", "Resale")
    furnished = np.where(rng.random(len(city)) < 0.3, "Furnished", "Unfurnished")
    price = np.array([RATE[c] for c in city]) * area * np.where(furnished == "Furnished", 1.10, 1.0) \
        * np.exp(rng.normal(0, 0.15, len(city)))
    return pd.DataFrame({"city": city, "area_sqft": area, "transaction": new, "furnishing": furnished,
                         "price": price.round(-3)})


@pytest.fixture(scope="module")
def flats(tmp_path_factory):
    path = tmp_path_factory.mktemp("flats") / "flats.csv"
    _flats().to_csv(path, index=False)
    cleaned = clean(path, answers=ANSWERS)
    featured = features_cleaned(cleaned)
    return path, cleaned, featured, drivers_featured(featured).record


def _effect(d, column, level):
    return next(e for e in d["effects"] if e.get("column") == column and e.get("level") == level)


def test_a_gap_from_the_city_is_not_the_columns_own(flats):
    d = flats[3]
    e = _effect(d, "transaction", "New Property")
    assert e["raw"] > 40                                    # new flats look much dearer at first
    assert abs(e["fair"]) < 3 and not e["clear"]            # at the same city and size: no difference
    assert e["misleading"]


def test_a_real_difference_survives_the_fair_comparison(flats):
    e = _effect(flats[3], "furnishing", "Furnished")
    assert e["clear"] and 7 < e["fair"] < 13 and e["low"] < 10 < e["high"]


def test_size_and_city_are_what_matters(flats):
    d = flats[3]
    assert d["main"] == "city" and d["size"] == "area_sqft"
    size = next(e for e in d["effects"] if e["kind"] == "size")
    assert 1.9 < size["double"] < 2.1                       # price grows in step with area
    assert d["together"] > 0.9
    g = d["groups"]
    assert g["by"] == "rate" and g["highest"] == "Mumbai" and g["lowest"] == "Bhiwadi"
    assert 8 < g["ratio"] < 12                              # 25,000 / 2,500 per sqft, with noise


def test_each_city_gets_its_own_level_even_when_counts_are_equal(flats):
    f = flats[2]
    step = next(c for c in f.recipe["columns"] if c["column"] == "city")["step"]
    assert step["kind"] == "level"
    v = step["values"]
    assert v["Mumbai"] > v["Pune"] > v["Bhiwadi"]           # frequency would give every city the same number
    # training rows get out-of-fold values: never their own outcome
    col = f.table["city__level"].to_numpy()
    assert not np.allclose(col[f.train], f.replay["city__level"].to_numpy()[f.train])
    assert np.allclose(col[f.test], f.replay["city__level"].to_numpy()[f.test])


def test_the_model_is_compared_with_the_best_simple_rule(flats):
    m = model_featured(flats[2])
    assert m.rule and m.rule["group"] == "city" and m.rule["size"] == "area_sqft"
    assert m.rule["test"]["pct"] < 0.2                      # city rate x area is already good here
    assert m.test["r2"]["value"] > 0.85


def test_the_report_leads_with_what_matters_and_traces_every_number(flats):
    rep = rp.report(flats[0], answers=ANSWERS)
    assert rp.untraced(rep) == []
    first = " ".join(it["text"] for s in rep.sections if s["title"] == "Summary" for it in s["items"])
    assert "Mumbai" in first and "Bhiwadi" in first and "per" in first          # places compared per unit of size
    titles = [s["title"] for s in rep.sections]
    assert titles[:3] == ["Summary", "About the data", "What we found"] and "Fair comparisons" in titles
    page = rp.to_html(rep)
    assert "<details><summary>Fair comparisons</summary>" in page            # the details stay, folded away


def test_near_copies_stay_together():
    rng = np.random.default_rng(2)
    base = pd.DataFrame({"city": rng.choice(["A", "B", "C"], 400), "area": rng.uniform(300, 3000, 400).round(1),
                         "price": rng.uniform(1e6, 9e6, 400).round(-3)})
    copies = base.sample(60, random_state=1)
    frame = pd.concat([base, copies]).reset_index(drop=True)
    frame["text"] = [f"listing number {i} with its own words" for i in range(len(frame))]
    g = near_copies(frame)
    assert g is not None and (pd.Series(g).value_counts() == 2).sum() == 60
    # columns too coarse to say 'copy' (only a category): no groups at all
    assert near_copies(frame[["city", "text"]]) is None


def test_made_of_is_judged_on_held_back_rows():
    """A built-up number (total = months x monthly) leaves the fair comparison; a related but separate one (engine
    size next to horsepower) stays, even in a small file with many columns where an in-sample fit flatters itself."""
    from analyst.drivers import _drop_made_of
    rng = np.random.default_rng(5)
    n = 205
    months, monthly = rng.uniform(1, 72, n), rng.uniform(20, 120, n)
    total = months * monthly
    power = rng.normal(100, 30, n)
    engine = power * 1.2 + rng.normal(0, 12, n)             # close, not the same
    noise = rng.normal(size=(n, 30))                        # many other columns, as in the car file
    cols = [np.ones(n), months, monthly, total, power, engine] + list(noise.T)
    names = ["(intercept)", "months", "monthly", "total", "power", "engine"] + [f"z{i}" for i in range(30)]
    info = [{"column": c, "kind": "number", "logged": False, "index": i} for i, c in enumerate(names) if i]
    X = np.column_stack(cols)
    _, kept, _, made = _drop_made_of(X, names, info)
    gone = [m["column"] for m in made]                   # on the log scale any one of the three is the other two
    assert len(gone) == 1 and gone[0] in ("months", "monthly", "total")
    assert "engine" in kept and "power" in kept
