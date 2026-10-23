"""One thing written several ways in one column: merged when only the writing differs or a reference list says
they are the same; asked when it could change the meaning; never when numbers differ."""
from __future__ import annotations

import pandas as pd

from analyst.clean import clean
from analyst.variants import merge_plan, repair_encoding, writing_key


def _to(plan):
    return {k: v[0] for k, v in plan.items()}


def test_writing_differences_are_one_value_and_the_columns_own_spelling_wins():
    vals = ["Sales & Marketing"] * 5 + ["Sales and marketing"] * 2 + ["São Paulo"] * 3 + ["Sao Paulo"] + ["ECUADOR"] * 3 + ["Ecuador"] * 2
    assert _to(merge_plan(vals, "dept", None)) == {"Sales and marketing": "Sales & Marketing", "Sao Paulo": "São Paulo",
                                                   "ECUADOR": "Ecuador"}         # SHOUTING kept only if far more common


def test_numbers_and_doubts_are_never_merged_by_writing():
    assert merge_plan(["1.2.3", "123", "10-20", "1020"] * 3, "code", None) == {}
    assert writing_key("India?") != writing_key("India")
    assert merge_plan(["-", "--", "..", "/"] * 2, "city", None) == {}


def test_reference_names_by_what_the_column_holds():
    country = ["United States"] * 9 + ["USA"] * 4 + ["U.K."] * 2 + ["United Kingdom"] * 5 + ["Can"] + ["Canada"] * 3
    assert _to(merge_plan(country, "country", None)) == {"USA": "United States", "U.K.": "United Kingdom", "Can": "Canada"}
    states = ["Telangana"] * 5 + ["Telengana"] * 9 + ["Telangana***"] + ["Ladakh"] * 3 + ["Union Territory of Ladakh"]
    assert _to(merge_plan(states, "name_of_state_ut", "geo")) == {
        "Telengana": "Telangana", "Telangana***": "Telangana", "Union Territory of Ladakh": "Ladakh"}   # never the misspelling
    assert _to(merge_plan(["Bombay"] * 2 + ["Mumbai"] * 5, "city", None)) == {"Bombay": "Mumbai"}
    assert _to(merge_plan(["M"] * 6 + ["Male"] + ["F"] * 5 + ["Female"] * 2, "gender", None)) == {"Male": "M", "Female": "F"}
    # the same letters in a column that holds something else are left alone: 'IN' is not India in a 'status' column
    assert merge_plan(["IN"] * 4 + ["India"] * 2, "status", None) == {}


def test_a_code_with_two_meanings_is_left_alone():
    # UK is the United Kingdom, and Uttarakhand's code: in a column of places, it is not merged either way
    assert merge_plan(["UK"] * 3 + ["Uttarakhand"] * 2 + ["United Kingdom"], "place", "geo").get("UK") is None


def test_text_read_in_the_wrong_encoding_is_put_back():
    assert repair_encoding("AlaÃ§am") == "Alaçam" and repair_encoding("Driscollâ€™s") == "Driscoll’s"
    assert repair_encoding("Plain text") is None


def test_short_forms_are_asked_not_done(tmp_path):
    df = pd.DataFrame({"department": ["Human Resources"] * 30 + ["HR"] * 12 + ["Research and Development"] * 40
                       + ["R&D"] * 5 + ["Sales"] * 50, "pay": range(137)})
    path = tmp_path / "d.csv"
    df.to_csv(path, index=False)
    c = clean(path, answers={"goal": "x", "pii": "keep"})
    assert {(p["value"], p["proposed"]) for p in c.proposals} == {("HR", "Human Resources"), ("R&D", "Research and Development")}
    assert set(c.frame.department) == set(df.department)                 # nothing changed without a yes
    c2 = clean(path, answers={"goal": "x", "pii": "keep", "short:department:HR": "yes"})
    assert "HR" not in set(c2.frame.department) and "R&D" in set(c2.frame.department)
