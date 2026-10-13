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
    assert ab["headline"] == "Converted: 14% for B vs 9% for A"
    for e in dev.values():
        for f in e.findings:
            assert f["headline"] and len(f["headline"]) <= 90 and "_" not in f["headline"].split(":")[0], f["headline"]
