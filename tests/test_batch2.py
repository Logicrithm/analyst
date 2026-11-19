"""Batch 2 shapes, on made-up files whose answers are known: total rows inside the data, a running total per
place per day, an outcome with several answers, words in free text, a long tail that is real, and years."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.clean import clean, total_rows
from analyst.explore import explore_cleaned
from analyst.features import features_cleaned
from analyst.drivers import drivers_featured
from analyst.insights import choose
from analyst.outcome import _bins, text_words
from analyst.screen import _isolated


def _clean(df, tmp_path, answers, name="f.csv"):
    path = tmp_path / name
    df.to_csv(path, index=False)
    return clean(path, answers={"pii": "keep", **answers})


def test_total_rows_go_only_when_they_add_up():
    rows = []
    for country in ("A", "B"):
        parts = [("X", 3, 4), ("Y", 5, 1), ("Z", 1, 0), ("W", 0, 2), ("Total", 2, 2)]   # 'Total' here is a company
        rows += [{"country": country, "year": 2020, "company": c, "pet": p, "pp": q, "all": p + q} for c, p, q in parts]
        rows.append({"country": country, "year": 2020, "company": "Grand Total", "pet": 11, "pp": 9, "all": 20})
    frame = pd.DataFrame(rows).astype(object)
    found = total_rows(frame)
    assert [frame.at[i, "company"] for i in found] == ["Grand Total", "Grand Total"]
    frame.at[5, "pet"] = 99                                          # no longer adds up: kept
    assert len(total_rows(frame)) == 1


def test_a_running_total_per_place_uses_the_latest_value(tmp_path):
    days = pd.date_range("2020-03-01", "2020-06-30")
    rows = []
    for k, place in enumerate(["Kerala", "Maharashtra", "Delhi", "Goa", "Punjab", "Bihar", "Assam", "Sikkim", "Odisha",
                               "Haryana", "Gujarat", "Rajasthan", "Tripura", "Manipur"]):
        total = 0
        for d in days:
            total += (k + 1) * (2 if d.month == 5 else 1)
            rows.append({"date": d.date().isoformat(), "state": place, "total_confirmed_cases": total})
    c = _clean(pd.DataFrame(rows), tmp_path, {"goal": "How did cases grow?", "target": "none"})
    pick = choose(c, None, None, explore_cleaned(c))
    s = pick["time"]["series"][0]
    assert pick["kind"] == "time" and s["running"] and s["leaders"][0]["entity"] == "Manipur"
    assert s["total"] == sum((k + 1) * (len(days) + 31) for k in range(14))       # May counts double
    assert any(f["title"] == "Busiest month: May 2020" for f in pick["time"]["findings"])


def test_an_outcome_with_several_answers_names_the_kind_each_group_mostly_is(tmp_path):
    rng = np.random.default_rng(5)
    n = 600
    island = rng.choice(["North", "South", "East"], n)
    kind = np.where(island == "North", "Alpha", np.where(rng.random(n) < 0.5, "Beta", "Gamma"))
    df = pd.DataFrame({"island": island, "weight": rng.normal(10, 2, n).round(1), "kind": kind})
    c = _clean(df, tmp_path, {"goal": "What tells the kinds apart?", "target": "kind"})
    f = features_cleaned(c)
    O = choose(c, f, drivers_featured(f))["outcome"]
    assert O["kind"] == "classes" and {x["kind"] for x in O["classes"]} == {"Alpha", "Beta", "Gamma"}
    g = next(g for g in O["groups"] if g["column"] == "island")
    assert next(r for r in g["rows"] if r["group"] == "North")["mix"] == {"Alpha": 1.0}


def test_words_in_free_text_that_go_with_a_higher_or_lower_score():
    rng = np.random.default_rng(6)
    n = 3000
    good = rng.random(n) < 0.3
    bad = ~good & (rng.random(n) < 0.3)
    text = pd.Series([("a rich and long finish with structure" if g else "a simple and thin wine for now" if b
                       else "a pleasant wine with fruit and some spice") for g, b in zip(good, bad)])
    y = pd.Series(np.where(good, 92, np.where(bad, 84, 88)) + rng.normal(0, 1, n))
    W = text_words(text, y)
    assert {"rich", "finish", "structure", "long"} & {w["word"] for w in W["up"]}
    assert {"simple", "thin"} & {w["word"] for w in W["down"]}


def test_a_long_real_tail_stays_and_a_value_standing_far_apart_goes():
    rng = np.random.default_rng(7)
    x = pd.Series(np.concatenate([rng.lognormal(1, 1.5, 2000), [900, 1500, 2600, 4200, 6443.0, 8671.0, 15221.0]]))
    assert not _isolated(x, (0.01, 4000)).any()                      # a smooth tail: nothing left out
    y = pd.Series(np.concatenate([rng.lognormal(1, 0.5, 2000), [5000.0]]))
    assert _isolated(y, (0.01, 300)).sum() == 1                      # alone, far off: left out


def test_years_are_grouped_by_five_and_written_without_a_comma():
    labels = [b[2] for b in _bins(np.arange(1990, 2018, dtype=float).repeat(10))]
    assert labels[0].startswith("before 19") and labels[-1].endswith("and later") and not any("," in l for l in labels)


def test_events_at_their_own_moments_are_not_a_panel(tmp_path):
    rng = np.random.default_rng(8)
    n = 800
    times = pd.Timestamp("2019-03-01") + pd.to_timedelta(rng.integers(0, 30 * 24 * 60, n), unit="min")
    times = times.tolist()
    times[1] = times[0]                                          # two trips that start in the same minute
    df = pd.DataFrame({"pickup": [t.isoformat() for t in times], "zone": rng.choice([f"Z{i}" for i in range(40)], n),
                       "fare": rng.uniform(5, 50, n).round(2)})
    df["tip"] = (df.fare * rng.uniform(0, 0.25, n)).round(2)
    c = _clean(df, tmp_path, {"goal": "What decides the tip?", "target": "tip"})
    f = features_cleaned(c)
    assert choose(c, f, drivers_featured(f))["kind"] == "outcome"


def test_where_a_place_is_is_never_the_thing_to_explain():
    from types import SimpleNamespace
    from analyst.table import fixed_per_thing
    rows = pd.DataFrame({"date": list(pd.date_range("2020-04-01", periods=5).astype(str)) * 3,
                         "state": ["Kerala"] * 5 + ["Goa"] * 5 + ["Assam"] * 5,
                         "area_sqkm": [38863] * 5 + [3702] * 5 + [78438] * 5,     # never changes within a state
                         "geo_lat": [10.8] * 5 + [15.3] * 5 + [26.2] * 5,
                         "cases": range(15)})
    info = SimpleNamespace(kind="panel", key=["date", "state"], time_column="date")
    assert fixed_per_thing(info, rows) == {"area_sqkm", "geo_lat"}


def test_columns_filled_after_the_outcome_are_named_and_can_be_kept(tmp_path):
    rng = np.random.default_rng(9)
    n = 600
    success = rng.random(n) < 0.4
    df = pd.DataFrame({"oxygen": np.where(rng.random(n) < np.where(success, 0.7, 0.3), "yes", "no"),
                       "age": rng.integers(20, 60, n),
                       "highpoint": np.where(success, rng.uniform(7000, 8800, n),
                                             np.where(rng.random(n) < 0.5, rng.uniform(5000, 8500, n), np.nan)).round(),
                       "success": np.where(success, "yes", "no")})
    from analyst.after import after_outcome
    assert [c for c, _ in after_outcome(df.astype(object), "success")] == ["highpoint"]
    out = _clean(df, tmp_path, {"goal": "What goes with success?", "target": "success"})
    asked = {q["id"]: q for q in out.intake["person"]["asked"]}
    assert "highpoint" in asked["after"]["question"]
    f = features_cleaned(out)
    assert next(p for p in f.plan if p["column"] == "highpoint")["use"] == "left out"
    kept = features_cleaned(_clean(df, tmp_path, {"goal": "x", "target": "success", "after": "no"}, "k.csv"))
    assert next(p for p in kept.plan if p["column"] == "highpoint")["use"] == "feature"     # the person's call


def test_the_report_explains_its_own_words():
    from analyst.report import _glossary
    words = _glossary([{"items": [{"text": "At the same contract, fibre goes with +13 points (95% confidence interval +9 to +17)."}]}])
    names = [w["text"].split(":")[0] for w in words]
    assert names[:3] == ["Alike in every other column (taken into account)", "95% confidence interval", "Points"] and "Running total" not in names


def test_a_gap_is_real_partly_a_side_effect_or_flips():
    from analyst.outcome import _verdict
    assert _verdict(-40, -17, True) == "partly"          # two-year against monthly: real, but smaller
    assert _verdict(-34, -26, True) == "real"
    assert _verdict(-28, -6, True) == "side"             # e-check: it comes with the contract
    assert _verdict(-27, -9, False) == "side"            # what is left is not clear
    assert _verdict(-2.5, 4.7, True) == "flips"          # streaming TV: a small gap that turns round once alike
    assert _verdict(-0.5, 4.7, True) == "real"           # nothing at first sight: only what is left counts
    assert _verdict(-12, 5, True) == "flips"
