"""Step 6: the intake record. It must be valid against the fixed schema, survive a save and
load unchanged, say exactly what the steps found (nothing lost or moved), reopen the same
data, refuse a changed file, and quote no personal values unless the person said keep."""
from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testdata"))

from analyst.__main__ import main  # noqa: E402
from analyst.ask import from_answers  # noqa: E402
from analyst.columns import profile_columns  # noqa: E402
from analyst.intake import (HIDDEN, IntakeError, build_record, check_record, load_record,  # noqa: E402
                            open_table, save_record)
from analyst.meaning import label_columns  # noqa: E402
from analyst.read import read_file  # noqa: E402
from analyst.table import describe_table  # noqa: E402
from truth import load_expected, path_of  # noqa: E402

DEV = [c for c in load_expected(include_real=False) if c["split"] == "dev"]


def _case(prefix):
    return next(c for c in DEV if c["name"].startswith(prefix))


@pytest.mark.parametrize("exp", DEV, ids=[c["name"] for c in DEV])
def test_record_is_valid_round_trips_and_says_what_the_steps_found(exp, tmp_path):
    record = build_record(path_of(exp))
    assert check_record(record) == []
    out = save_record(record, tmp_path / "r.json")
    assert load_record(out) == record

    res = read_file(str(path_of(exp)))
    cols = profile_columns(res)
    label_columns(res, cols)
    info = describe_table(res, cols)
    assert record["file"]["format"] == res.format and record["file"]["encoding"] == res.encoding
    assert record["reading"]["n_rows"] == res.table["n_rows"] == record["dataset"]["n_rows"] == info.n_rows
    assert record["reading"]["header_row"] == res.table.get("header_row")
    assert [(c["name"], c["storage"], c["meaning"], c["date_format"]) for c in record["columns"]] == \
           [(c.name, c.storage, c.semantic, c.date_format) for c in cols]
    assert [c["n_missing"] for c in record["columns"]] == [c.n_missing for c in cols]
    assert record["dataset"]["key"] == info.key and record["dataset"]["kind"] == info.kind
    assert record["dataset"]["target_candidates"] == json.loads(json.dumps(info.target_candidates))
    every_flag = res.flags | info.flags | set().union(*(c.flags for c in cols))
    assert {w["flag"] for w in record["warnings"]} == every_flag
    assert [q["id"] for q in record["open_questions"]] == record["person"]["not_confirmed"]

    again = open_table(record)
    assert list(again.columns) == list(res.columns) and again.frame.equals(res.frame)


def test_a_changed_file_is_refused(tmp_path):
    src = path_of(_case("01_"))
    copy_ = tmp_path / src.name
    shutil.copy(src, copy_)
    record = build_record(copy_)
    with open(copy_, "a", encoding="utf-8") as f:
        f.write("C999,Someone,x\n")
    with pytest.raises(IntakeError, match="changed"):
        open_table(record)
    copy_.unlink()
    with pytest.raises(IntakeError, match="no longer at"):
        open_table(record)


def test_schema_check_catches_missing_extra_and_wrong_types():
    record = build_record(path_of(_case("02_")))
    for change, expected in [
        (lambda r: r["dataset"].pop("key"), "record.dataset.key: missing"),
        (lambda r: r["file"].update(extra=1), "record.file.extra: not in the schema"),
        (lambda r: r["reading"].update(n_rows="40"), "record.reading.n_rows: expected int"),
        (lambda r: r["reading"].update(n_rows=True), "record.reading.n_rows: expected int"),
        (lambda r: r["columns"][0].update(flags="pii"), "record.columns[0].flags: expected a list"),
        (lambda r: r["person"]["asked"][0].update(confirmed=None), "confirmed: expected bool"),
    ]:
        broken = copy.deepcopy(record)
        change(broken)
        problems = check_record(broken)
        assert any(expected in p for p in problems), (expected, problems)


def test_personal_values_are_not_copied_into_the_record_unless_kept():
    path = path_of(_case("17_"))
    res = read_file(str(path))
    pii = ["full_name", "email", "mobile", "aadhaar", "pan"]
    values = {v for c in pii for v in res.frame[c].dropna()}
    text = json.dumps(build_record(path), ensure_ascii=False)
    assert HIDDEN in text and not [v for v in values if v in text]
    kept = json.dumps(build_record(path, ask=from_answers({"pii": "keep"})), ensure_ascii=False)
    assert any(v in kept for v in values)          # the person's choice is respected both ways


def test_naming_another_sheet_rereads_and_keeps_earlier_answers():
    path = path_of(_case("08_"))
    record = build_record(path, ask=from_answers({"goal": "what is in the lookup", "sheet": "Lookup"}))
    assert record["file"]["sheet"] == "Lookup"
    assert record["person"]["goal"] == "what is in the lookup"
    assert "goal" not in record["person"]["not_confirmed"] and "sheet" not in record["person"]["not_confirmed"]
    assert record["dataset"]["n_rows"] == open_table(record).table["n_rows"]


def _col(record, name):
    return next(c for c in record["columns"] if c["name"] == name)


def test_what_the_person_says_about_codes_reaches_the_record():
    path = path_of(_case("10_"))
    record = build_record(path, ask=from_answers({"codes:store_type_code": "ordered", "codes:rating": "counts"}))
    store, rating = _col(record, "store_type_code"), _col(record, "rating")
    assert store["meaning"] == "ordinal" and store["meaning_from"] == "person"
    assert store["levels"] == sorted(store["levels"]) and len(store["levels"]) >= 2
    assert rating["meaning"] == "count" and rating["levels"] is None and "you said" in rating["meaning_evidence"]
    untouched = build_record(path)
    assert all(c["meaning_from"] == "data" for c in untouched["columns"])   # suggestions alone change nothing


def test_a_wrong_order_asks_for_the_right_one():
    path = path_of(_case("11_"))
    base = _col(build_record(path), "issue_priority")["levels"]
    right = " < ".join(reversed(base))
    record = build_record(path, ask=from_answers({"order:issue_priority": "no", "order_fix:issue_priority": right}))
    assert _col(record, "issue_priority")["levels"] == list(reversed(base))
    # an order that leaves out a value is not used: the column keeps the data's order, unconfirmed
    bad = build_record(path, ask=from_answers({"order:issue_priority": "no",
                                               "order_fix:issue_priority": " < ".join(base[:-1])}))
    assert _col(bad, "issue_priority")["levels"] == base and "order_fix:issue_priority" in bad["person"]["not_confirmed"]


def test_a_header_that_names_an_order_gets_the_order_asked(tmp_path):
    path = tmp_path / "crops.csv"
    stages = ["Sowing", "Vegetative", "Flowering", "Harvest"]
    path.write_text("plot,growth_stage,yield_kg\n" + "".join(f"P{i},{stages[i % 4]},{10 + i}\n" for i in range(40)),
                    encoding="utf-8")
    plain = build_record(path)
    assert _col(plain, "growth_stage")["meaning"] == "ordinal" and _col(plain, "growth_stage")["levels"] is None
    assert "order:growth_stage" in plain["person"]["not_confirmed"]
    told = build_record(path, ask=from_answers({"order:growth_stage": "sowing<vegetative<flowering<harvest"}))
    assert _col(told, "growth_stage")["levels"] == stages
    none = build_record(path, ask=from_answers({"order:growth_stage": "none"}))
    assert _col(none, "growth_stage")["meaning"] == "nominal"


def test_command_line_intake(tmp_path, capsys):
    out = tmp_path / "rec.json"
    assert main(["intake", str(path_of(_case("19_"))), "--defaults", "--out", str(out)]) == 0
    record = load_record(out)
    assert record["file"]["name"].startswith("19_") and "Saved" in capsys.readouterr().out
    bad = tmp_path / "empty.csv"
    bad.write_text("", encoding="utf-8")
    assert main(["intake", str(bad), "--defaults", "--out", str(tmp_path / "x.json")]) == 1
    assert not (tmp_path / "x.json").exists()
