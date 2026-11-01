"""Part 2, Step 5: asking about the proposed fixes. One question per pattern, default "no", the yeses
applied and logged, unanswered ones left alone and marked, works from the terminal and a saved file."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.ask import from_answers  # noqa: E402
from analyst.clean_ask import MAX_SEPARATE, clean_with_person  # noqa: E402

FILES = ROOT / "testdata" / "clean" / "files"


def test_nothing_changes_without_a_yes_and_it_is_marked():
    c = clean_with_person(FILES / "c04_categories.csv", from_answers({}))
    assert [a["id"] for a in c.asked] == ["typo:city:Bangaluru"]
    assert c.asked[0]["answer"] == "no" and not c.asked[0]["confirmed"]
    assert c.frame.at[23, "city"] == "Bangaluru"
    assert [a["id"] for a in c.intake["person"]["asked"]][:2] == ["goal", "analysis_type"]   # Part 1 first


def test_a_yes_is_applied_and_logged():
    c = clean_with_person(FILES / "c04_categories.csv", from_answers({"typo:city:Bangaluru": "y"}))
    assert c.frame.at[23, "city"] == "Bengaluru" and c.asked[0]["confirmed"]
    assert any(x["rule"] == "typo (confirmed)" and x["after"] == "Bengaluru" for x in c.changes)


def test_one_question_per_pattern():
    c = clean_with_person(FILES / "c05_entity_conflicts.csv", from_answers({"entity:pincode->city": "yes"}))
    assert [a["id"] for a in c.asked] == ["entity:pincode->city"] and c.asked[0]["question"].startswith("3 rows have a different city from the rest of their pincode")
    assert list(c.frame.loc[[11, 37, 58], "city"]) == ["Chennai", "Bhubaneswar", "Bengaluru"]
    i = clean_with_person(FILES / "c06_impossible_values.csv", from_answers({"impossibles:age": "yes"}))
    assert [a["id"] for a in i.asked] == ["impossibles:age", "impossibles:visits", "impossibles:admit_date"]
    assert i.frame["age"].isna().sum() == 2 and i.frame.at[17, "visits"] == -3       # only what was agreed
    assert "2099-01-01" in i.asked[2]["question"] and "datetime" not in i.asked[2]["question"]


def test_many_misspellings_in_a_column_become_one_question(tmp_path):
    cities = ["Chennai", "Mumbai", "Kolkata", "Lucknow", "Bhopal", "Nagpur", "Indore"]
    typos = ["Chenai", "Mumbaii", "Kolkatta", "Luckno", "Bhopall", "Nagpurr", "Indor"]
    rows = ["id,city"] + [f"R{i},{cities[i % 7]}" for i in range(700)] + [f"T{j},{t}" for j, t in enumerate(typos)]
    path = tmp_path / "many.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    c = clean_with_person(path, from_answers({"typos:city": "yes"}))
    assert len(typos) > MAX_SEPARATE and [a["id"] for a in c.asked] == ["typos:city"]
    assert set(c.frame["city"]) == set(cities)


def test_terminal(monkeypatch):
    replies = iter(["sell more", "", "", "", "", "", "", "maybe", "yes"])  # Part 1's questions, then a typo, then yes
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))
    c = clean_with_person(FILES / "c04_categories.csv", __import__("analyst.ask", fromlist=["x"]).ask_in_terminal)
    assert c.asked[0]["confirmed"] and c.frame.at[23, "city"] == "Bengaluru"
