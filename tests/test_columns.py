"""Step 3a: storage types and missing-value codes. Each test pins a behaviour learned
from our trap files or from real OpenML data."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from analyst.columns import profile_columns  # noqa: E402
from analyst.read import read_file  # noqa: E402
from grade import grade_columns  # noqa: E402


def _cols(tmp_path, text: str, name="t.csv"):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return {c.name: c for c in profile_columns(read_file(f))}


def test_every_dev_column_is_typed_right():
    """Step 3a's own checks only; meaning (Step 3b) is tested in test_meaning.py."""
    card = grade_columns("dev")
    step3a = ("storage", "missing_tokens", "date_format", "flags", "no_false_alarm")
    wrong = {f: card.misses[f] for f in step3a if card.misses[f]}
    assert not wrong, wrong


def test_every_column_says_why(tmp_path):
    cols = _cols(tmp_path, "a,b,c\n1,x,2025-01-01\n2,y,2025-01-02\n3,z,?\n")
    for c in cols.values():
        assert c.evidence, c.name


def test_minus_one_codes_are_values_not_missing(tmp_path):
    """Real case (OpenML phishing data): features coded -1 / 0 / 1 and -1 / 1."""
    rows = "".join(f"{[-1, 0, 1][i % 3]},{[-1, 1][i % 2]}\n" for i in range(30))
    cols = _cols(tmp_path, "three,two\n" + rows)
    assert cols["three"].missing_tokens == [] and cols["two"].missing_tokens == []


def test_far_away_code_is_missing(tmp_path):
    ages = [23, 45, 31, -99, 52, 67, -99, 38, 29, 41]
    cols = _cols(tmp_path, "age\n" + "".join(f"{a}\n" for a in ages))
    assert cols["age"].missing_tokens == ["-99"] and cols["age"].storage == "integer"
    assert "missing_sentinel" in cols["age"].flags


def test_plus_minus_labels_are_values(tmp_path):
    """Real case (OpenML credit approval): the class column is '+' or '-'."""
    cols = _cols(tmp_path, "cls\n" + "".join(f"{'+-'[i % 2]}\n" for i in range(10)))
    assert cols["cls"].missing_tokens == []


def test_question_mark_among_words_is_missing(tmp_path):
    cols = _cols(tmp_path, "owns\n" + "".join(f"{['Y', 'N', '?'][i % 3]}\n" for i in range(9)))
    assert cols["owns"].missing_tokens == ["?"]


def test_na_and_none_depend_on_the_column(tmp_path):
    cols = _cols(tmp_path, "region,income,remark\n" + "".join(
        f"{['NA', 'EU', 'APAC'][i % 3]},{'NA' if i % 4 == 0 else 1000 + i},{['None', 'Call later', 'Urgent'][i % 3]}\n"
        for i in range(12)))
    assert cols["region"].missing_tokens == []          # North America
    assert cols["income"].missing_tokens == ["NA"]      # a placeholder among numbers
    assert cols["income"].storage == "integer"
    assert cols["remark"].missing_tokens == []          # "None" is a real answer in text


def test_european_date_is_not_a_number(tmp_path):
    cols = _cols(tmp_path, "d;amount\n25.02.2025;1.234,50\n27.03.2025;465,32\n14.11.2025;2.000,00\n")
    assert cols["d"].storage == "date" and cols["d"].date_format == "%d.%m.%Y"
    assert cols["amount"].storage == "float"


def test_leading_zeros_stay_text(tmp_path):
    cols = _cols(tmp_path, "code\n0071\n0105\n0342\n")
    assert cols["code"].storage == "string" and "leading_zeros" in cols["code"].flags


def test_ambiguous_day_month_is_flagged(tmp_path):
    cols = _cols(tmp_path, "d\n03-04-2025\n11-02-2025\n05-12-2025\n")
    assert cols["d"].date_format == "%d-%m-%Y" and "ambiguous_date_format" in cols["d"].flags


def test_mixed_number_formats_are_flagged(tmp_path):
    cols = _cols(tmp_path, "price\n₹1200\nRs. 850\n1200\n₹99\n")
    assert cols["price"].storage == "string" and "mixed_formats" in cols["price"].flags


def test_excel_text_cells_holding_numbers(tmp_path):
    wb = Workbook()
    wb.active.append(["qty", "amount"])
    for i in range(6):
        wb.active.append([str(i + 1), float(i) * 2.5])
    wb.save(tmp_path / "t.xlsx")
    cols = {c.name: c for c in profile_columns(read_file(tmp_path / "t.xlsx"))}
    assert cols["qty"].storage == "string" and "numbers_as_text" in cols["qty"].flags
    assert cols["amount"].storage == "float"


def test_late_type_break_is_found(tmp_path):
    rows = [f"{i}.5" for i in range(25_000)]
    rows[23_000] = "pending"
    cols = _cols(tmp_path, "amount\n" + "\n".join(rows) + "\n")
    assert cols["amount"].missing_tokens == ["pending"]
    assert "late_type_break" in cols["amount"].flags


def test_parquet_types_come_from_the_file(tmp_path):
    df = pd.DataFrame({"n": [1, 2, 3], "x": [1.5, None, 2.0], "d": pd.to_datetime(["2025-01-01"] * 3)})
    df.to_parquet(tmp_path / "t.parquet")
    cols = {c.name: c for c in profile_columns(read_file(tmp_path / "t.parquet"))}
    assert (cols["n"].storage, cols["x"].storage, cols["d"].storage) == ("integer", "float", "date")
    assert cols["x"].n_missing == 1
