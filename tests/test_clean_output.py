"""Part 2, Step 6: the cleaning written down. Valid record, the same bytes for the same input, every
original value recoverable from the clean table + change log + origin, personal data handled as the
person said and never copied into the log, and the command line works."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.__main__ import main  # noqa: E402
from analyst.clean import clean  # noqa: E402
from analyst.clean_output import _text, load_cleaning, save_cleaning  # noqa: E402
from analyst.read import read_file  # noqa: E402

FILES = ROOT / "testdata" / "clean" / "files"
KEYS = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "testdata" / "clean" / "expected").glob("*.json")}
DEV = sorted(k["name"] for k in KEYS.values() if k["split"] == "dev" and not k["reshaped"])


def _same(value, text, raw) -> bool:
    """Does a recovered value say what the file said? Plain readings compare by meaning ('12' = 12)."""
    t = "" if text is None or (isinstance(text, float) and text != text) else str(text).strip()
    if value is None or value is pd.NA or (isinstance(value, float) and value != value):
        return t == "" and (raw is None or pd.isna(raw) if not isinstance(raw, str) else raw.strip() == "")
    if isinstance(value, str):
        return value.strip() == t
    if raw is not None and not isinstance(raw, str) and not pd.isna(raw):
        if isinstance(value, dt.date):
            return pd.Timestamp(value) == pd.Timestamp(raw)
        return float(value) == float(raw)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return float(t) == float(value)
        except ValueError:
            return False
    return _text(value) == t


@pytest.mark.parametrize("name", DEV)
def test_every_original_value_comes_back(name):
    key = KEYS[name]
    out = clean(FILES / name, answers={"pii": "keep", **key["answers"]}, confirm_all=True)
    res = read_file(str(FILES / name))
    raw = res.raw.reset_index(drop=True) if res.raw is not None else None
    text = res.frame.reset_index(drop=True)
    log = {}
    for x in out.changes:
        log.setdefault((x["row"], x["column"]), []).append(x)
    types = next(st for st in out.steps if st["step"] == "types" and st["done"])["columns"]
    back = {c: {repr(v): t for t, v in t_["mapping"]} for c, t_ in types.items() if t_.get("mapping")}
    checked = 0
    for col, source in out.names.items():
        if not isinstance(source, str):
            continue                                        # 'section' is made by cleaning
        for r in range(len(out.frame)):
            v = out.frame.at[r, col]
            if col in back and not log.get((r, col)) and repr(v.item() if hasattr(v, "item") else v) in back[col]:
                v = back[col][repr(v.item() if hasattr(v, "item") else v)]     # a column-level mapping
            for x in reversed(log.get((r, col), [])):
                v = x["before"] if x["before"] != "" else None
            o = out.origin[r]
            assert _same(v, text.at[o, source], None if raw is None else raw.at[o, source]), (name, r, col, v)
            checked += 1
    for step in out.steps:                                  # rows taken out are kept whole in the log
        for gone in step.get("removed_rows", []):
            assert [str(v) for v in gone["values"]] == [str(v) for v in text.iloc[gone["row"]]][-len(gone["values"]):] \
                or step["step"] == "sections"
    assert checked > 0


def test_same_input_same_bytes_and_a_valid_record(tmp_path):
    a = save_cleaning(clean(FILES / "c03_dates_times.csv"), tmp_path / "a")
    b = save_cleaning(clean(FILES / "c03_dates_times.csv"), tmp_path / "b")
    for f in ("table.parquet", "table.csv", "changes.csv"):
        assert (a / f).read_bytes() == (b / f).read_bytes(), f
    record, table = load_cleaning(a)
    assert record["table"]["columns"][1] == {"name": "order_date", "from": "order_date", "type": "date", "unit": None,
                                             "missing": 0}
    assert isinstance(table["order_date"][0], dt.date) and str(table["delivered_at"].dtype).startswith("datetime64")
    (a / "table.parquet").write_bytes((a / "table.parquet").read_bytes() + b"x")
    with pytest.raises(ValueError, match="changed"):
        load_cleaning(a)


def test_personal_data_masked_by_default_and_never_in_the_log(tmp_path):
    path = tmp_path / "people.csv"
    names = ["Aarav Sharma", "Diya Nair", "Aarav Sharma", " Kabir Rao", "Diya Nair"] * 8
    path.write_text("id,full_name,city\n" + "".join(f"P{i},{n},Pune\n" for i, n in enumerate(names)), encoding="utf-8")
    c = clean(path)
    assert list(c.frame["full_name"][:4]) == ["full_name_0001", "full_name_0002", "full_name_0001", "full_name_0003"]
    folder = save_cleaning(c, tmp_path / "out")
    written = "".join((folder / f).read_text(encoding="utf-8") for f in ("table.csv", "changes.csv", "cleaning.json"))
    assert not any(n.strip() in written for n in names)
    assert clean(path, answers={"pii": "keep"}).frame["full_name"][0] == "Aarav Sharma"
    assert "full_name" not in clean(path, answers={"pii": "leave out"}).frame.columns


def test_command_line(tmp_path, capsys):
    answers = tmp_path / "a.json"
    answers.write_text(json.dumps({"typo:city:Bangaluru": "yes", "goal": "where do tickets come from"}), encoding="utf-8")
    assert main(["clean", str(FILES / "c04_categories.csv"), "--answers", str(answers), "--out", str(tmp_path)]) == 0
    folder = next(tmp_path.glob("c04_categories.csv.*"))
    record, table = load_cleaning(folder)
    assert table.at[23, "city"] == "Bengaluru" and record["counts"]["applied"] == 1
    assert record["asked"][0]["confirmed"] and "Saved in" in capsys.readouterr().out
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert main(["clean", str(empty), "--defaults", "--out", str(tmp_path)]) == 1
