"""Part 2, Step 2: the table's shape. Section rows become a column, empty columns go, names are
clean and traceable, duplicates and wide tables change only as the person answered, every removed
row is kept in the log, and the original file is never touched."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.clean import clean, clean_name  # noqa: E402

FILES = ROOT / "testdata" / "clean" / "files"
KEYS = ROOT / "testdata" / "clean" / "expected"


def _key(name):
    return json.loads((KEYS / f"{name}.json").read_text(encoding="utf-8"))


def _step(c, name):
    return next(s for s in c.steps if s["step"] == name)


def test_section_rows_become_a_column_and_are_logged():
    name = "c07_report_shape.csv"
    c = clean(FILES / name)
    key = _key(name)
    assert list(c.frame.columns) == [col["name"] for col in key["columns"]]
    assert list(c.frame["section"]) == [row[0] for row in key["rows"]]
    step = _step(c, "sections")
    assert [r["values"][0] for r in step["removed_rows"]] == ["North Zone", "South Zone", "East Zone", "West Zone"]
    assert c.names["revenue_rs"] == "Revenue (Rs.)" and c.names["section"] is None
    kept = clean(FILES / name, answers={"sections": "no"})
    assert "section" not in kept.frame.columns and len(kept.frame) == len(key["rows"]) + 4


def test_duplicates_go_only_when_the_person_agrees():
    name = "c08_duplicates_whitespace.csv"
    gone = clean(FILES / name, answers={"duplicates": "yes"})
    assert len(gone.frame) == 50 and len(_step(gone, "duplicates")["removed_rows"]) == 4
    assert list(gone.frame["emp_code"]) == [row[0] for row in _key(name)["rows"]]       # leading zeros kept
    kept = clean(FILES / name, answers={"duplicates": "no"})
    assert len(kept.frame) == 54 and _step(kept, "duplicates")["done"] is False


def test_wide_becomes_long_only_when_the_person_agrees():
    name = "c09_wide_months.csv"
    long = clean(FILES / name)
    key = _key(name)
    assert list(long.frame.columns) == ["store_id", "city", "month", "value"]
    assert [list(map(str, r)) for r in long.frame.values.tolist()] == [list(map(str, r)) for r in key["rows"]]
    assert long.origin[:7] == [0, 0, 0, 0, 0, 0, 1]
    wide = clean(FILES / name, answers={"reshape": "no"})
    assert list(wide.frame.columns) == ["store_id", "city", "jan", "feb", "mar", "apr", "may", "jun"]


def test_empty_columns_go_and_names_are_unique(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("Amount (Rs.),Amount  Rs,Notes,City\n" + "".join(f"{i},{i * 2},,Pune\n" for i in range(12)),
                    encoding="utf-8")
    c = clean(path)
    assert list(c.frame.columns) == ["amount_rs", "amount_rs_2", "city"]
    assert c.names == {"amount_rs": "Amount (Rs.)", "amount_rs_2": "Amount  Rs", "city": "City"}
    assert _step(c, "empty_columns")["columns"] == ["Notes"]


def test_names():
    assert clean_name("Revenue (Rs.)") == "revenue_rs" and clean_name("  Units Sold ") == "units_sold"
    assert clean_name("शहर") == "शहर" and clean_name("TotalAmount") == "totalamount"


@pytest.mark.parametrize("name", sorted(p.name for p in FILES.iterdir()))
def test_the_original_file_is_never_changed(name):
    path = FILES / name
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    clean(path, confirm_all=True)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_owner_rbi_file_sections():
    files = sorted((ROOT / "external" / "manual").glob("*"))
    if not files:
        pytest.skip("the owner's RBI files are not on this machine")
    c = clean(files[0])
    assert c.frame["section"].notna().all()
    assert set(c.frame["section"]) >= {"Public Sector Banks", "Private Sector Banks", "Foreign Banks"}
    assert _step(c, "sections")["headings_over_headings"] == ["Scheduled Commercial Banks"]
