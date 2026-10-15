"""Part 2, Step 4: suspicious values. Proposed with evidence, applied only when confirmed; outliers
flagged, never changed; look-alikes that are right are left alone."""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.clean import clean  # noqa: E402
from analyst.clean_suspicious import _distance  # noqa: E402

FILES = ROOT / "testdata" / "clean" / "files"


def _found(c):
    return {(p["row"], p["column"], p["value"], p["proposed"]) for p in c.proposals}


def test_distance():
    assert _distance("bangaluru", "bengaluru", 2) == 1 and _distance("mumbia", "mumbai", 2) == 1
    assert _distance("hyderbad", "hyderabad", 2) == 1 and _distance("pune", "delhi", 1) == 2


def test_typo_is_proposed_not_applied_until_confirmed():
    c = clean(FILES / "c04_categories.csv")
    assert _found(c) == {(23, "city", "Bangaluru", "Bengaluru")}           # Shillong (real, rare) left alone
    assert c.frame.at[23, "city"] == "Bangaluru" and not c.proposals[0]["applied"]
    yes = clean(FILES / "c04_categories.csv", answers={"typo:city:Bangaluru": "yes"})
    assert yes.frame.at[23, "city"] == "Bengaluru" and yes.proposals[0]["applied"]
    assert any(x["rule"] == "typo (confirmed)" and x["before"] == "Bangaluru" for x in yes.changes)


def test_entity_conflicts_use_the_rows_other_columns_to_decide():
    c = clean(FILES / "c05_entity_conflicts.csv", confirm_all=True)
    assert _found(c) == {(11, "city", "Pune", "Chennai"), (37, "city", "Mumbai", "Bhubaneswar"),
                         (58, "city", "Delhi", "Bengaluru")}
    vote = next(p for p in c.proposals if p["row"] == 37)
    assert "other columns agree with pincode in 1 and with city in 0" in vote["evidence"]
    assert "np.int64" not in vote["evidence"]


def test_impossible_values_and_outliers():
    c = clean(FILES / "c06_impossible_values.csv", confirm_all=True)
    assert {(p["row"], p["column"]) for p in c.proposals} == {(9, "age"), (30, "age"), (17, "visits"),
                                                             (52, "admit_date"), (66, "admit_date")}
    assert c.frame.at[44, "age"] == 101                                     # rare but possible
    assert [(f["row"], f["column"]) for f in c.flags if f["flag"] == "outlier"] == [(71, "bill")]
    assert c.frame.at[71, "bill"] == 2950000.0                              # flagged, never changed


def test_look_alikes_that_are_right_are_left_alone(tmp_path):
    rng = random.Random(7)
    rows = ["product_code,first_name,temperature_c,age,city"]
    for i in range(150):
        city = "Kohima" if i == 40 else "Chenai" if i == 90 else rng.choice(["Chennai", "Delhi", "Pune"])
        age = 0 if i % 15 == 0 else rng.randint(1, 80)
        rows.append(f"XY-{201 + i % 40},{['Ana', 'Anna', 'Ann'][i % 3]},{rng.uniform(-9, 12):.1f},{age},{city}")
    path = tmp_path / "traps.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    c = clean(path, confirm_all=True)
    assert _found(c) == {(90, "city", "Chenai", "Chennai")}
    assert not [f for f in c.flags if f["flag"] == "outlier"]


def test_an_unclear_conflict_is_listed_but_never_applied(tmp_path):
    # zip and city each disagree with the other's usual partner, and no other column can settle it
    rows = ["shop,zip,city"] + [f"S{i},{z},{c}" for i, (z, c) in enumerate(
        [("110001", "Delhi")] * 12 + [("400001", "Mumbai")] * 12 + [("110001", "Mumbai")])]
    path = tmp_path / "unclear.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    c = clean(path, confirm_all=True)
    p = [p for p in c.proposals if p["kind"] == "entity_conflict"]
    assert p and all(x["proposed"] is None and not x["applied"] for x in p)
    assert c.frame.at[24, "city"] == "Mumbai" and c.frame.at[24, "zip"] == 110001


def test_the_banded_edit_distance_matches_the_full_one():
    import random
    from analyst.clean_suspicious import _distance, _distance_full
    random.seed(7)
    for _ in range(3000):
        a = "".join(random.choice("abc ") for _ in range(random.randint(0, 25)))
        b = list(a)
        for _ in range(random.randint(0, 3)):
            if b and random.random() < 0.5:
                b.pop(random.randrange(len(b)))
            else:
                b.insert(random.randrange(len(b) + 1), random.choice("abc "))
        b = "".join(b)
        for limit in (1, 2):
            assert min(_distance(a, b, limit), limit + 1) == min(_distance_full(a, b, limit), limit + 1), (a, b, limit)
