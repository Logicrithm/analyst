"""Indian amounts in words (42 Lac, 1.2 Cr), areas in several units, and open-ended values ('> 10'), as
found in a real property file (187,531 rows): read exactly, converted only when a unit has one fixed size,
and every change logged."""
from __future__ import annotations

import pandas as pd
import pytest

from analyst.clean import clean
from analyst.values import convert_unit, parse_number, parse_open


@pytest.mark.parametrize("text, value, unit", [
    ("85 Lac ", 8_500_000, None), ("1.42 Cr", 14_200_000, None), ("₹ 3.5 lakh", 350_000, "INR"),
    ("Rs. 2 Crore", 20_000_000, "INR"), ("12.5 Lacs", 1_250_000, None), ("2.5 million", 2_500_000, None),
    ("50k", 50_000, None), ("1,200 sqft", 1200, "sqft"), ("300 sq yd", 300, "sqyrd"),
])
def test_scale_words_and_units(text, value, unit):
    got = parse_number(text)
    assert got[0] == value and isinstance(got[0], int) and got[1] == unit


def test_not_numbers_stay_not_numbers():
    for text in ["Call for Price", "12x", "1.2 Cr kg", "2 bhk", "a long sentence with 42 Lac inside it somewhere"]:
        assert parse_number(text) is None, text


def test_open_ended_values_read_as_their_bound():
    assert parse_open("> 10")[:2] == (10, None) and parse_open("10+")[0] == 10 and parse_open("up to 7")[0] == 7
    assert parse_open("10") is None and parse_open("x+") is None


def test_units_convert_only_when_their_size_is_fixed():
    assert convert_unit(300, "sqyrd", "sqft") == 2700
    assert convert_unit(1, "sqm", "sqft") == pytest.approx(10.7639, abs=1e-4)
    assert convert_unit(1, "acre", "sqft") == 43560
    assert convert_unit(5, "marla", "sqft") is None            # 225 or 272.25 sqft, depending on the state
    assert convert_unit(1, "kg", "sqft") is None               # different things are never converted


@pytest.fixture()
def property_file(tmp_path):
    rows = ["id,Amount(in rupees),Carpet Area,Bathroom"]
    for i in range(60):
        rows.append(f"{i},{40 + i} Lac ,{900 + i} sqft,{1 + i % 4}")
    rows += ["60,1.42 Cr ,100 sqyrd,> 10", "61,Call for Price,10 sqm,2", "62,2 Cr ,5 marla,3", "63,Call for Price,,1"]
    path = tmp_path / "property.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_a_property_file_reads_as_numbers(property_file):
    c = clean(property_file)
    f = c.frame
    assert str(f["amount_in_rupees"].dtype) == "Int64" and c.units["amount_in_rupees"] == "INR"
    got = f["amount_in_rupees"].tolist()[60:64]
    assert got[0] == 14_200_000 and got[2] == 20_000_000 and pd.isna(got[1]) and pd.isna(got[3])
    assert f["carpet_area"].tolist()[60] == 900 and f["carpet_area"].tolist()[61] == pytest.approx(107.639, abs=1e-3)
    assert f["carpet_area"].isna().tolist()[62]                 # the marla: emptied and flagged, never guessed
    assert c.units["carpet_area"] == "sqft"
    assert f["bathroom"].tolist()[60] == 10
    rules = {(x["column"], x["rule"]) for x in c.changes}
    assert {("carpet_area", "unit converted"), ("bathroom", "open-ended value"),
            ("amount_in_rupees", "missing-value code"), ("carpet_area", "unreadable")} <= rules
    flags = {(x["row"], x["flag"]) for x in c.flags}
    assert (60, "open_ended") in flags and (62, "unreadable") in flags
