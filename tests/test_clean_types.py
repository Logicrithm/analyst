"""Part 2, Step 3: values to types. The parsers read what people write (₹1,23,456.50, 1.234,56 €,
12.5%, 24.9 kg, 2:30 p.m., Y/N) and refuse what is unclear; columns convert only when nearly all
values read; nothing is emptied without a log line and a flag; the person's answers are obeyed."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.clean import clean  # noqa: E402
from analyst.clean_types import header_unit  # noqa: E402
from analyst.values import date_formats, date_order, parse_bool, parse_date, parse_number, parse_time  # noqa: E402

FILES = ROOT / "testdata" / "clean" / "files"


@pytest.mark.parametrize("text,decimal,want", [
    ("₹1,23,456.50", None, (123456.5, "INR", False)), ("Rs. 12,000", None, (12000, "INR", True)),
    ("INR 500.00", None, (500.0, "INR", False)), ("12,000/-", None, (12000, None, True)),
    ("12.5%", None, (12.5, "%", False)), ("0.061%", ",", (0.061, "%", False)),
    ("24.9 kg", None, (24.9, "kg", False)), ("12.0 oz.", None, (12.0, "oz", False)),
    ("1.234,56 €", None, (1234.56, "EUR", False)), ("1.234", ",", (1234, None, True)),
    ("(1,200)", None, (-1200, None, True)), ("-99", None, (-99, None, True)),
    ("1,234.5", None, (1234.5, None, False)), ("12,34,567.5", None, (1234567.5, None, False)),
])
def test_numbers_people_write(text, decimal, want):
    assert parse_number(text, decimal) == want


@pytest.mark.parametrize("text,decimal", [
    ("12,5", None), ("1,2,3", None), ("0,123", None), ("1,23,456", ","), ("abc", None), ("1e5", None),
    ("12.0 oz. Alumi-Tek", None), ("₹12 kg", None), ("1.5.6", None), ("", None),
    ("€", None), ("%", None), ("-", None), ("+", None), ("EUR", None), ("Rs.", None), ("()", None),
])
def test_unclear_numbers_are_refused(text, decimal):
    assert parse_number(text, decimal) is None


def test_dates_times_and_yes_no():
    f = date_formats("day first")
    assert parse_date("04/03/2025", f) == dt.date(2025, 3, 4) and parse_date("4 Mar 2025", f) == dt.date(2025, 3, 4)
    assert parse_date("04/03/2025", date_formats("month first")) == dt.date(2025, 4, 3)
    assert parse_date("27/05/2025 11:45", f) == dt.datetime(2025, 5, 27, 11, 45)
    assert parse_date("31/31/2025", f) is None
    assert date_order(["13/04/2025", "01/02/2025"]) == "day first" and date_order(["04/13/2025"]) == "month first"
    assert date_order(["01/02/2025"]) is None and date_order(["13/04/2025", "04/13/2025"]) is None
    assert parse_time("2:30 p.m.") == dt.time(14, 30) and parse_time("12:05 a.m.") == dt.time(0, 5)
    assert parse_time("14:30") == dt.time(14, 30) and parse_time("25:00") is None and parse_time("13:00 pm") is None
    assert [parse_bool(x) for x in ["Y", "no", "TRUE", "f", "maybe"]] == [True, False, True, False, None]


def test_header_units():
    assert header_unit("Revenue (Rs.)") == "INR" and header_unit("Amount ₹") == "INR"
    assert header_unit("Weight (kg)") == "kg" and header_unit("Check in time") is None
    assert header_unit("Amount") is None


def test_money_formats_case_types_units_and_log():
    c = clean(FILES / "c01_money_formats.csv")
    assert str(c.frame["amount"].dtype) == "Float64" and c.units == {"amount": "INR", "discount": "%", "weight": "kg"}
    first = next(x for x in c.changes if x["column"] == "amount")
    assert first["before"] == "₹11,362.98" and first["after"] == 11362.98 and first["origin"] == 0
    plain = [x for x in c.changes if x["column"] == "amount" and x["before"].replace(".", "").isdigit()]
    assert not plain, "plain readings are not logged cell by cell"


def test_a_column_that_mostly_does_not_read_stays_text_and_one_odd_value_is_flagged(tmp_path):
    path = tmp_path / "t.csv"
    rows = [f"R{i},{i * 10},{'12x' if i == 7 else (i % 10) * 3}\n" for i in range(60)]
    path.write_text("id,amount,score\n" + "".join(rows), encoding="utf-8")
    c = clean(path)
    assert str(c.frame["score"].dtype) == "Int64" and c.frame["score"].isna().sum() == 1
    assert [(f["row"], f["column"], f["flag"]) for f in c.flags] == [(7, "score", "unreadable")]
    assert any(x["before"] == "12x" and x["after"] is None and x["rule"] == "unreadable" for x in c.changes)
    mostly_words = [f"R{i},{i * 10},{'abc' if i % 3 else (i % 10) * 3}\n" for i in range(60)]
    path.write_text("id,amount,score\n" + "".join(mostly_words), encoding="utf-8")
    c = clean(path)
    assert c.frame["score"].dtype == object and not c.flags


def test_a_missing_code_found_by_part1_is_emptied_with_a_log_line(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("id,score\n" + "".join(f"R{i},{'pending' if i in (7, 30) else (i % 10) * 3}\n" for i in range(60)),
                    encoding="utf-8")
    c = clean(path)
    assert c.frame["score"].isna().sum() == 2
    assert sum(x["before"] == "pending" and x["rule"] == "missing-value code" for x in c.changes) == 2


def test_the_persons_answers_are_obeyed():
    kept = clean(FILES / "c02_missing_codes.csv", answers={"missing:head_age": "no"})
    assert -99 in set(kept.frame["head_age"].dropna())
    default = clean(FILES / "c02_missing_codes.csv")
    assert -99 not in set(default.frame["head_age"].dropna())
    raw_dates = clean(FILES / "c03_dates_times.csv", answers={"formats:order_date": "no"})
    assert raw_dates.frame["order_date"].dtype == object and isinstance(raw_dates.frame["order_date"][0], str)


def test_month_first_answer_changes_ambiguous_dates(tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("id,when\n" + "".join(f"{i},0{1 + i % 9}/0{1 + i % 8}/2025\n" for i in range(30)), encoding="utf-8")
    day = clean(path)
    month = clean(path, answers={f"date_order:when": "month first"})
    assert day.frame["when"][1] == dt.date(2025, 2, 2) and day.frame["when"][2] == dt.date(2025, 3, 3)
    assert day.frame["when"][9] == dt.date(2025, 2, 1) and month.frame["when"][9] == dt.date(2025, 1, 2)


def test_excel_dates_come_from_typed_cells():
    c = clean(FILES / "c10_excel_mixed.xlsx")
    assert all(isinstance(v, dt.date) and not isinstance(v, dt.datetime) for v in c.frame["order_date"])
    assert str(c.frame["qty"].dtype) == "Int64" and c.units.get("amount") == "INR"
