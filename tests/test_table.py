"""Step 4: the whole table. Each test pins a behaviour from the research or our trap files."""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from analyst.columns import profile_columns  # noqa: E402
from analyst.meaning import label_columns  # noqa: E402
from analyst.read import read_file  # noqa: E402
from analyst.table import describe_table  # noqa: E402
from grade import grade_table  # noqa: E402

# Judgement calls written down in DONE.md, not rules to fit:
KNOWN = {
    ("kind", "22_messy_headers.csv"),                        # nothing in its columns says "transactional"
    ("no_strong_target_expected", "06_utf16_tab_export.txt"),  # rainfall over time: a fair thing to forecast
    ("no_strong_target_expected", "21_api_response.json"),     # temperature over time: same
}


def _table(tmp_path, text: str):
    f = tmp_path / "t.csv"
    f.write_text(text, encoding="utf-8")
    res = read_file(f)
    cols = profile_columns(res)
    label_columns(res, cols)
    return describe_table(res, cols)


def test_dev_files_only_miss_the_known_judgement_calls():
    card = grade_table("dev")
    misses = {(field, case.split(" :: ")[0]) for field, rows in card.misses.items() for case, _, _ in rows}
    assert misses <= KNOWN, misses - KNOWN
    assert card.right["target_top1"] == card.total["target_top1"]


def test_duplicates_are_removed_before_the_key(tmp_path):
    rows = [f"ORD-{i},{i % 5},{10.5 * i:.2f}" for i in range(1, 21)]
    info = _table(tmp_path, "order_id,items,amount\n" + "\n".join(rows + rows[:3]) + "\n")
    assert info.duplicate_rows == 3 and "duplicate_rows" in info.flags
    assert info.key == ["order_id"]


def test_a_coincidence_is_not_a_key(tmp_path):
    """Random item x date pairs happen to be unique, but they are not a grid (file 30)."""
    rng = random.Random(1)
    items = ["Rice", "Atta", "Dal", "Sugar", "Tea", "Oil", "Salt"]
    rows = [f"{rng.choice(items)},2025-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d},{rng.randint(1, 9)}"
            for _ in range(25)]
    info = _table(tmp_path, "item,bill_date,qty\n" + "\n".join(dict.fromkeys(rows)) + "\n")
    assert info.key == []


def test_a_grid_is_a_key_and_entity_facts_are_found(tmp_path):
    stores = {f"S{i}": city for i, city in enumerate(["Pune", "Delhi", "Ranchi", "Pune"], 1)}
    rows = [f"{s},{c},2025-{m:02d},{1000 + 37 * m + i}" for i, (s, c) in enumerate(stores.items()) for m in range(1, 13)]
    info = _table(tmp_path, "store_id,city,month,sales\n" + "\n".join(rows) + "\n")
    assert sorted(info.key) == ["month", "store_id"] and info.kind == "panel" and info.frequency == "MS"
    assert {"from": ["store_id"], "to": "city"} in info.functional_dependencies
    assert info.grain == "one row per store per month"


def test_gaps_in_a_daily_series(tmp_path):
    days = [f"2025-01-{d:02d}" for d in range(1, 21) if d not in (5, 12)]
    aqi = [142, 97, 188, 151, 97, 203, 176, 120, 164, 131, 97, 210, 185, 142, 99, 158, 171, 133]
    info = _table(tmp_path, "date,aqi\n" + "".join(f"{d},{a}\n" for d, a in zip(days, aqi)))
    assert info.kind == "time_series" and info.frequency == "D"
    assert info.missing_periods == ["2025-01-05", "2025-01-12"] and "irregular_time_gaps" in info.flags


def test_experiment_outcomes_are_ambiguous_but_not_leaks(tmp_path):
    rows = [f"U{i},{'control' if i % 2 else 'treatment'},{i % 7},{int(i % 3 == 0)},{(i % 3 == 0) * 499.0:.2f}"
            for i in range(40)]
    info = _table(tmp_path, "user_id,variant,sessions,converted,revenue\n" + "\n".join(rows) + "\n")
    assert info.kind == "experiment"
    assert [d["column"] for d in info.target_candidates] == ["converted", "revenue"]
    assert "ambiguous_target" in info.flags and info.leakage_columns == []  # revenue is an outcome, not a feature


def test_a_perfect_single_predictor_is_a_leak(tmp_path):
    rows = [f"L{i},{i * 1000},{(95 + i) if i % 4 == 0 else i % 30},{'true' if i % 4 == 0 else 'false'}"
            for i in range(40)]
    info = _table(tmp_path, "loan_id,principal,days_past_due,defaulted\n" + "\n".join(rows) + "\n")
    assert info.target_candidates[0]["column"] == "defaulted"
    assert info.leakage_columns == ["days_past_due"] and "leakage_suspect" in info.flags


def test_weak_guesses_fill_the_list_when_evidence_is_thin(tmp_path):
    rows = [f"{i * 1.5:.1f},{i % 7},{(i * 3) % 11}" for i in range(30)]
    info = _table(tmp_path, "length,width,rings\n" + "\n".join(rows) + "\n")
    assert info.target_candidates == []                      # no strong evidence
    assert info.target_guesses[0]["column"] == "rings"       # the last column, marked weak


def test_wide_months_are_a_panel_to_reshape(tmp_path):
    months = ["Jan-2025", "Feb-2025", "Mar-2025", "Apr-2025"]
    rows = [f"{r}," + ",".join(str(100 * i + j) for j in range(4)) for i, r in enumerate(["North", "South", "East"])]
    info = _table(tmp_path, "region," + ",".join(months) + "\n" + "\n".join(rows) + "\n")
    assert info.layout == "wide" and info.kind == "panel" and "wide_layout" in info.flags
    assert info.reshape["id_columns"] == ["region"] and info.key == ["region"]
