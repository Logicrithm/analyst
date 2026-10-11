"""Part 3, Step 1: the exploration answer keys are true of their tables.

Checked with textbook large-sample formulas in numpy (Fisher's z for correlations, a normal test for
differences of means and rates, Wilson-Hilferty for chi-square), independent of the explorer's code:
every planted finding is strong (p < 0.001) and points the way the key says; every 'must not' is
weak; each trap really is a trap; the noise tables hold nothing that survives a 5% false discovery
rate; Titanic's published figures are what the file says; the reference numbers match the files.
"""
from __future__ import annotations

import json
import math
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[1]
HERE = ROOT / "testdata" / "explore"
KEYS = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((HERE / "expected").glob("*.json"))]


def _table(key):
    return pd.read_csv(HERE / "files" / key["file"])


def _normal_p(z):
    return math.erfc(abs(z) / math.sqrt(2))


def p_correlation(x, y):
    ok = ~(np.isnan(x) | np.isnan(y))
    r = np.corrcoef(x[ok], y[ok])[0, 1]
    return r, _normal_p(math.atanh(min(max(r, -0.999999), 0.999999)) * math.sqrt(ok.sum() - 3))


def p_means(a, b):
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    d = a.mean() - b.mean()
    return d, _normal_p(d / math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)))


def p_chi2(a, b):
    t = pd.crosstab(a, b).to_numpy(float)
    e = t.sum(1, keepdims=True) * t.sum(0, keepdims=True) / t.sum()
    x, k = ((t - e) ** 2 / e).sum(), (t.shape[0] - 1) * (t.shape[1] - 1)
    z = ((x / k) ** (1 / 3) - (1 - 2 / (9 * k))) / math.sqrt(2 / (9 * k))      # Wilson-Hilferty
    return x, 0.5 * math.erfc(z / math.sqrt(2))


def _numeric(s) -> bool:
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)   # pandas 3 text is 'str'


def _rank(x):
    return pd.Series(x).rank().to_numpy()


def _as_number(s):
    return s.to_numpy(float) if _numeric(s) else s.map({"Yes": 1, "No": 0, "Y": 1, "N": 0}).to_numpy(float)


@pytest.mark.parametrize("key", KEYS, ids=[k["name"] for k in KEYS])
def test_planted_findings_are_strong_and_point_the_right_way(key):
    df = _table(key)
    for f in key["findings"]:
        a, b = f["columns"]
        if f["kind"] == "correlation":
            r, p = p_correlation(df[a].to_numpy(float), df[b].to_numpy(float))
            assert p < 1e-3 and np.sign(r) == (1 if f["direction"] == "+" else -1), (f, r, p)
        elif f["kind"] == "group_difference":
            means = df.groupby(a)[b].mean()
            assert means.idxmax() == f["high"], (f, means)
            d, p = p_means(df.loc[df[a] == f["high"], b].to_numpy(float), df.loc[df[a] != f["high"], b].to_numpy(float))
            assert p < 1e-3, (f, d, p)
        elif f["kind"] == "association":
            _, p = p_chi2(df[a], df[b])
            assert p < 1e-3, (f, p)
        elif f["kind"] == "trend":
            y = df[b].to_numpy(float)
            r, p = p_correlation(np.arange(len(y), dtype=float), y)
            assert p < 1e-3 and np.sign(r) == (1 if f["direction"] == "+" else -1)
        elif f["kind"] == "seasonal":
            month = pd.to_datetime(df[a]).dt.month if "month" in a else pd.to_datetime(df[a]).dt.isocalendar().week // 5
            t = np.arange(len(df), dtype=float)
            y = df[b] - np.polyval(np.polyfit(t, df[b].to_numpy(float), 1), t)   # take a straight trend out first
            _, p = p_chi2(month, pd.qcut(y, 3, labels=False))
            assert p < 1e-3, (f, p)
        elif f["kind"] == "experiment_effect":
            d, p = p_means(df.loc[df[a] == f["high"], b].to_numpy(float), df.loc[df[a] != f["high"], b].to_numpy(float))
            assert d > 0 and p < 1e-2, (f, d, p)
        elif f["kind"] == "missing_with":
            gone = df[a].isna()
            assert gone.groupby(df[b]).mean().idxmax() == f["high"]
            _, p = p_chi2(gone, df[b])
            assert p < 1e-3


@pytest.mark.parametrize("key", KEYS, ids=[k["name"] for k in KEYS])
def test_must_nots_are_weak_and_noise_tables_hold_nothing(key):
    df = _table(key)
    for m in key["must_not"]:
        if m["kind"] == "any":
            ps = []
            cols = [c for c in df.columns if c != df.columns[0]]
            for a, b in combinations(cols, 2):
                na, nb = _numeric(df[a]), _numeric(df[b])
                if na and nb:
                    ps.append(p_correlation(df[a].to_numpy(float), df[b].to_numpy(float))[1])
                elif not na and not nb:
                    ps.append(p_chi2(df[a], df[b])[1])
                else:
                    g, v = (a, b) if not na else (b, a)
                    groups = [df.loc[df[g] == k, v].to_numpy(float) for k in sorted(df[g].unique())]
                    ps.append(min(p_means(groups[0], np.concatenate(groups[1:]))[1] * len(groups), 1.0))
            ps = np.sort(ps)
            survives = ps <= 0.05 * np.arange(1, len(ps) + 1) / len(ps)              # Benjamini-Hochberg
            assert not survives.any(), (key["name"], ps[:5])
        elif m["kind"] == "correlation":
            x, y = df[m["columns"][0]].to_numpy(float), df[m["columns"][1]].to_numpy(float)
            assert p_correlation(_rank(x), _rank(y))[1] > 0.01                     # weak by ranks
        elif m["kind"] == "association":
            assert p_chi2(df[m["columns"][0]], df[m["columns"][1]])[1] > 0.01
        elif m["kind"] == "group_difference" and "why" not in m:
            g, v = m["columns"]
            levels = sorted(df[g].unique())
            assert p_means(df.loc[df[g] == levels[0], v].to_numpy(float),
                           df.loc[df[g] != levels[0], v].to_numpy(float))[1] > 0.01


@pytest.mark.parametrize("key", [k for k in KEYS if k["traps"]], ids=[k["name"] for k in KEYS if k["traps"]])
def test_traps_are_traps(key):
    df = _table(key)
    for t in key["traps"]:
        a, b = t["columns"]
        if t["kind"] == "simpson":
            y = _as_number(df[b])
            overall = pd.Series(y).groupby(df[a]).mean()
            inside = pd.Series(y).groupby([df[t["confounder"]], df[a]]).mean().unstack()
            best_overall = overall.idxmax()
            assert (inside.idxmax(axis=1) != best_overall).all(), (overall, inside)   # reverses in every group
        elif t["kind"] == "one_point":
            x, y = df[a].to_numpy(float), df[b].to_numpy(float)
            assert p_correlation(x, y)[0] > 0.5                                     # looks strong...
            assert abs(np.corrcoef(_rank(x), _rank(y))[0, 1]) < 0.2                # ...not by ranks
            keep = (x < np.quantile(x, 0.99)) & (y < np.quantile(y, 0.99))
            assert abs(np.corrcoef(x[keep], y[keep])[0, 1]) < 0.2                   # gone without the extremes
        elif t["kind"] == "confounded":
            x, y, z = (df[c].to_numpy(float) for c in (a, b, t["by"]))
            rxy, rxz, ryz = np.corrcoef(x, y)[0, 1], np.corrcoef(x, z)[0, 1], np.corrcoef(y, z)[0, 1]
            partial = (rxy - rxz * ryz) / math.sqrt((1 - rxz ** 2) * (1 - ryz ** 2))
            assert rxy > 0.5 and abs(partial) < 0.15, (rxy, partial)


@pytest.mark.parametrize("key", KEYS, ids=[k["name"] for k in KEYS])
def test_reference_numbers_match_the_file(key):
    df = _table(key)
    for c, ref in key["reference"].items():
        s = df[c]
        assert int(s.isna().sum()) == ref["missing"]
        if ref["type"] == "number":
            x = s.dropna().to_numpy(float)
            for k, v in [("mean", x.mean()), ("median", np.median(x)), ("std", x.std(ddof=1)), ("min", x.min()),
                         ("max", x.max()), ("q25", np.quantile(x, 0.25)), ("q75", np.quantile(x, 0.75))]:
                assert math.isclose(ref[k], float(v), rel_tol=1e-9, abs_tol=1e-9), (c, k)
        else:
            assert ref["top_count"] == int(s.astype(str).value_counts().max())


def test_titanic_published_figures():
    path = ROOT / "external" / "real" / "titanic_train.csv"
    if not path.exists():
        pytest.skip("Titanic is not on this machine")
    df = pd.read_csv(path)
    by_sex = df.groupby("Sex")["Survived"].agg(["sum", "count"])
    by_class = df.groupby("Pclass")["Survived"].agg(["sum", "count"])
    assert by_sex.loc["female"].tolist() == [233, 314] and by_sex.loc["male"].tolist() == [109, 577]
    assert by_class.loc[1].tolist() == [136, 216] and by_class.loc[2].tolist() == [87, 184]
    assert by_class.loc[3].tolist() == [119, 491]


def test_the_grader_is_fair_both_ways():
    """An ideal explorer scores 100%; finding nothing, or reporting everything plainly, does not."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    from explore_grading import grade_case
    from grade import Card

    class Out:
        def __init__(self, profile, findings):
            self.profile, self.findings = profile, findings

    for key in KEYS:
        ideal = [{**f, "reported": True, "caveats": []} for f in key["findings"]]
        for t in key["traps"]:
            caveat = {"kind": t["kind"], "by": t.get("confounder") or t.get("by")}
            ideal.append({"kind": "correlation", "columns": t["columns"], "reported": False, "caveats": [caveat]})
        card = Card()
        grade_case(card, key, Out(key["reference"], ideal))
        assert all(v == 1.0 for v in card.scores().values()), (key["name"], card.scores())

        floor = Card()
        grade_case(floor, key, Out({}, []))
        assert all(v == 0.0 for k, v in floor.scores().items() if k.startswith(("found:", "trap:", "numbers:")))

        if key["must_not"] or key["traps"]:                       # a naive explorer that reports everything
            naive = [{**m, "kind": m["kind"] if m["kind"] != "any" else "correlation",
                      "columns": m["columns"] or ["x0", "x1"], "reported": True, "caveats": []}
                     for m in key["must_not"]]
            naive += [{"kind": "correlation", "columns": t["columns"], "reported": True, "caveats": []}
                      for t in key["traps"]]
            card = Card()
            grade_case(card, key, Out(key["reference"], naive))
            failed = [k for k, v in card.scores().items() if (k.startswith(("trap:", "no_false")) and v < 1.0)]
            assert failed, key["name"]
