"""Part 3, Steps 3-6: the measures against textbook values, the checks on the planted traps, the words,
the record and the split. Planted findings and traps as a whole are graded by tools/grade.py --suite explore."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from analyst import explore_relations as rel
from analyst.explore import explore
from analyst.explore_output import exploration_record

ROOT = Path(__file__).parents[1]
EXPLORE = ROOT / "testdata" / "explore"


def _run(name):
    key = json.loads((EXPLORE / "expected" / f"{name}.json").read_text(encoding="utf-8"))
    return explore(EXPLORE / "files" / key["file"], answers=key["answers"])


@pytest.fixture(scope="module")
def dev():
    return {k: _run(k) for k in ("d06_experiment", "d08_simpson", "d09_one_point", "d11_confounded", "d12_predictive")}


def test_benjamini_hochberg_by_hand():
    # p sorted: .01 .02 .03 .5 with m = 4 -> .04 .04 .04 .5 (each p*m/rank, then the running minimum from the top)
    assert rel.benjamini_hochberg([0.03, 0.5, 0.01, 0.02]) == pytest.approx([0.04, 0.5, 0.04, 0.04])
    assert rel.benjamini_hochberg([]) == []


def test_cramers_v_matches_scipy_on_random_tables():
    rng = np.random.default_rng(1)
    for _ in range(100):
        t = rng.integers(1, 40, size=(rng.integers(2, 6), rng.integers(2, 6)))
        chi2 = stats.chi2_contingency(t, correction=False)[0]
        assert rel._cramers_v(t) == pytest.approx(np.sqrt(chi2 / (t.sum() * (min(t.shape) - 1))), abs=1e-12)


def test_correlation_and_welch_gap_match_textbook():
    rng = np.random.default_rng(3)
    x = rng.normal(size=200)
    y = 0.5 * x + rng.normal(size=200)
    c = rel.correlation(x, y)
    assert c["effect"]["value"] == pytest.approx(stats.pearsonr(x, y)[0])
    lo, hi = c["effect"]["ci"]
    assert lo < c["effect"]["value"] < hi
    import pandas as pd
    g = pd.Series(["a"] * 100 + ["b"] * 100)
    v = np.r_[rng.normal(1, 1, 100), rng.normal(0, 2, 100)]
    d = rel.group_difference(g, v)
    assert d["p"] == pytest.approx(stats.ttest_ind(v[:100], v[100:], equal_var=False).pvalue)
    assert d["gap"]["value"] == pytest.approx(v[:100].mean() - v[100:].mean())


def test_titanic_published_figures_exactly():
    e = explore(ROOT / "external" / "real" / "titanic_train.csv",
                answers={"goal": "Why did some passengers survive and others not?", "pii": "keep", "target": "Survived"})
    assert e.split is None                                   # a 'why' question describes every row
    by = {tuple(f["columns"]): f for f in e.findings}
    sex = {r["group"]: (r["yes"], r["n"]) for r in by[("sex", "survived")]["rates"]}
    cls = {r["group"]: (r["yes"], r["n"]) for r in by[("pclass", "survived")]["rates"]}
    assert sex == {"female": (233, 314), "male": (109, 577)}
    assert cls == {"1": (136, 216), "2": (87, 184), "3": (119, 491)}
    assert by[("sex", "survived")]["reported"] and by[("survived", "fare")]["reported"]


def test_experiment_is_an_effect_only_when_randomised(dev):
    ab = dev["d06_experiment"]
    assert ab.goal["randomised"]
    eff = next(f for f in ab.findings if f["kind"] == "experiment_effect")
    assert eff["reported"] and eff["high"] == "B" and "caused" in eff["summary"]
    stones = dev["d08_simpson"]
    assert not stones.goal["randomised"] and "stone_size" in stones.goal["not_randomised"]
    assert not any(f["kind"] == "experiment_effect" for f in stones.findings)


def test_only_a_randomised_experiment_says_cause(dev):
    for e in dev.values():
        for f in e.findings:
            if f["kind"] != "experiment_effect":
                assert "caus" not in f["summary"].lower(), f["summary"]


def test_traps_are_held_back_with_the_reason_in_words(dev):
    simpson = next(f for f in dev["d08_simpson"].findings if f["columns"] == ["treatment", "success"])
    assert not simpson["reported"] and "stone_size" in simpson["why_not"] and "+4 points" in simpson["why_not"]
    one = next(f for f in dev["d09_one_point"].findings if f["kind"] == "correlation")
    assert not one["reported"] and "extreme" in one["why_not"]
    conf = next(f for f in dev["d11_confounded"].findings if set(f["columns"]) == {"ice_cream_sales", "drownings"})
    assert not conf["reported"] and "temperature_c" in conf["why_not"]


def test_predictive_goal_explores_the_training_part_only(dev):
    e = dev["d12_predictive"]
    s = e.split
    assert s["method"] == "random" and s["explored_rows"] + s["held_out_rows"] == len(e.cleaned.frame)
    assert len(e.rows) == s["explored_rows"]
    assert all(f["n"] <= s["explored_rows"] for f in e.findings)
    again = _run("d12_predictive").split                        # the same split every time: Part 5 rebuilds it
    assert again["held_out_sha"] == s["held_out_sha"]


def test_the_record_lists_every_test_and_is_plain_json(dev):
    for e in dev.values():
        rec = exploration_record(e)
        text = json.dumps(rec, allow_nan=False)
        assert rec["tests"] == len(rec["findings"]) == e.tests and "NaN" not in text
        assert all(f["reported"] == (f["why_not"] is None) for f in rec["findings"])


def test_headlines_are_short_and_name_the_numbers(dev):
    from analyst.explore import _months
    assert [_months(m) for m in (["January", "November", "December"], ["May", "June", "July"], ["March"])] == ["Nov–Jan", "May–Jul", "Mar"]
    ab = next(f for f in dev["d06_experiment"].findings if f["kind"] == "experiment_effect")
    assert ab["headline"] == "Converted: 14% for B vs 8.7% for A"      # one rounding rule: a decimal under 10%
    for e in dev.values():
        for f in e.findings:
            assert f["headline"] and len(f["headline"]) <= 90 and "_" not in f["headline"].split(":")[0], f["headline"]


# ---------------------------------------------------------------- a few huge values must not hide a link

def _flats(rng, n=3000, link=True):
    """Areas and prices like the owner's file: price follows area, and 1% of areas were typed in the millions."""
    area = rng.uniform(500, 3000, n)
    price = (6000 * area if link else rng.uniform(3e6, 1.8e7, n)) * np.exp(rng.normal(0, 0.3, n))
    typed = area.copy()
    typos = rng.choice(n, n // 100, replace=False)
    typed[typos] = area[typos] * 1000                  # '1200' typed as '1200000'
    return typed, price


def test_heavy_tails_are_told_apart_from_ordinary_spread():
    rng = np.random.default_rng(11)
    assert not rel.heavy_tailed(rng.normal(50, 10, 3000))
    assert not rel.heavy_tailed(rng.integers(0, 2, 3000).astype(float))          # yes/no: never
    typed, _ = _flats(rng)
    assert rel.heavy_tailed(typed)


def test_a_link_hidden_by_a_few_huge_typos_is_found_on_ranks():
    rng = np.random.default_rng(12)
    typed, price = _flats(rng)
    assert abs(stats.pearsonr(typed, price)[0]) < 0.1                            # the ordinary measure sees nothing
    res = rel.correlation(typed, price)
    assert res["on_ranks"] and res["effect"]["name"] == "rho" and res["effect"]["value"] > 0.6 and res["p"] < 1e-10
    assert res["effect"]["ci"][0] < res["effect"]["value"] < res["effect"]["ci"][1]
    none, price0 = _flats(rng, link=False)
    nothing = rel.correlation(none, price0)
    assert nothing["on_ranks"] and abs(nothing["effect"]["value"]) < 0.1


def test_groups_against_a_heavy_tailed_number_are_compared_by_their_middle():
    rng = np.random.default_rng(13)
    g = rng.choice(["2 bath", "3 bath"], 4000)
    y = np.where(g == "3 bath", 1.5e7, 0.8e7) * np.exp(rng.normal(0, 0.3, 4000))
    few = np.flatnonzero(g == "2 bath")[:30]
    y[few] = 4e9                                        # 30 absurd prices in the cheaper group flip the averages
    assert y[g == "2 bath"].mean() > y[g == "3 bath"].mean()
    res = rel.group_difference(__import__("pandas").Series(g), y)
    assert res["on_ranks"] and res["high"] == "3 bath" and res["effect"]["name"] == "eta2_rank"
    assert res["gap"]["ci"][0] > 0 and res["p"] < 1e-10


def test_the_property_like_table_reports_area_and_price(tmp_path):
    rng = np.random.default_rng(14)
    typed, price = _flats(rng)
    path = tmp_path / "flats.csv"
    import pandas as pd
    pd.DataFrame({"super_area": typed.round(0), "rooms": rng.integers(1, 5, len(typed)), "price": price.round(-3)}).to_csv(path, index=False)
    e = explore(path, answers={"goal": "What goes with the price?", "target": "price", "pii": "keep"})
    f = next(x for x in e.findings if x["kind"] == "correlation" and set(x["columns"]) == {"super_area", "price"})
    assert f["reported"]
    # the areas typed 1000 times too big are orders of magnitude off the rest: left out before the analysis
    screen = e.cleaned.screen
    assert screen["left_out"] >= 30 and any(r["column"] == "super_area" and r["rows"] >= 30 for r in screen["rules"])


def test_a_real_but_rare_value_is_not_left_out(tmp_path):
    """Eight times the usual rain on one day is rare, not impossible: it stays. 1000 times is a typo: it goes."""
    import pandas as pd
    from analyst.clean import clean
    from analyst.screen import screen
    rng = np.random.default_rng(21)
    rain = rng.normal(50, 12, 400).clip(5)
    rain[7], rain[9] = 400, 50_000
    pd.DataFrame({"day": range(400), "rainfall_mm": rain.round(1), "yield_kg": (200 + rain.clip(0, 100)).round(0)}) \
        .to_csv(tmp_path / "rain.csv", index=False)
    s = screen(clean(tmp_path / "rain.csv", answers={"goal": "What goes with yield?", "pii": "keep"})).screen
    assert s["left_out"] == 1 and s["rules"][0]["column"] == "rainfall_mm"


def test_an_open_ended_value_is_a_group_of_that_many_or_more(tmp_path):
    """The property file: '> 10' bathrooms were kept as 10 (a bound) and the group was called '10': most of it was
    more. Compared as groups it reads '10 or more'."""
    import pandas as pd
    rng = np.random.default_rng(15)
    kinds = [str(k) for k in range(1, 11)] + ["> 10"]                 # counted 1 to 10, as in the property file
    baths = rng.choice(kinds, 3000, p=[0.3, 0.25, 0.15, 0.1, 0.06, 0.04, 0.03, 0.02, 0.01, 0.02, 0.02])
    level = {**{str(k): 30 * k for k in range(1, 11)}, "> 10": 600}
    price = np.array([level[b] for b in baths]) * np.exp(rng.normal(0, 0.3, 3000))
    pd.DataFrame({"bathroom": baths, "price_lakh": price.round(1)}).to_csv(tmp_path / "baths.csv", index=False)
    e = explore(tmp_path / "baths.csv", answers={"goal": "What goes with the price?", "target": "price_lakh", "pii": "keep"})
    f = next(x for x in e.findings if x["kind"] == "group_difference" and x["columns"] == ["bathroom", "price_lakh"])
    names = {g["group"] for g in f["groups"]}
    assert "10 or more" in names and "10" not in names and "3" in names
    assert "10 or more" in f["summary"] and "bathroom 10 or more" in f["headline"].lower()
