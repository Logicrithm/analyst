"""Checks that every answer key in testdata/expected/ is actually true of its file.

These tests don't test Stage 0. They test the answer keys that Stage 0 will be
graded against, so a wrong answer key can't make a wrong detector look right.
"""
from __future__ import annotations

import gzip
import re
import sys
import zipfile
from functools import cache
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).parents[1] / "testdata"))
from build_cases import verhoeff_valid  # noqa: E402
from truth import (EXPECTED, FILES, FLAGS, FORMATS, KINDS, LAYOUTS, SEMANTIC, SPLITS,  # noqa: E402
                   STORAGE, load_expected, path_of, raw_lines, read_with_truth)

# Real files are read from where they already live; skip them if they've moved.
CASES = [pytest.param(c, id=c["name"], marks=pytest.mark.skipif(not path_of(c).exists(), reason="real file not on this machine"))
         for c in load_expected()]
ALL = [p.values[0] for p in CASES]


def case(prefix: str) -> dict:
    return next(c for c in ALL if c["name"].startswith(prefix))


@cache
def _read(name: str) -> pd.DataFrame:
    return read_with_truth(case(name))


def df_of(exp: dict) -> pd.DataFrame:
    return _read(exp["name"])


def by_flag(flag):
    return [c for c in ALL if flag in c["flags"]]


def test_there_are_enough_cases():
    assert len(ALL) >= 30
    assert {c["split"] for c in ALL} == SPLITS


@pytest.mark.parametrize("exp", CASES)
def test_answer_key_uses_known_vocabulary(exp):
    assert path_of(exp).exists()
    assert exp["split"] in SPLITS
    assert exp["format"] in FORMATS
    assert exp["kind"] in KINDS
    assert exp["layout"] in LAYOUTS
    assert set(exp["flags"]) <= FLAGS, set(exp["flags"]) - FLAGS
    assert set(exp.get("must_not_flag", [])) <= FLAGS
    assert not set(exp["flags"]) & set(exp.get("must_not_flag", []))
    assert exp["trap"] and exp["grain"]
    names = [c["name"] for c in exp["columns"]]
    assert len(names) == len(set(names))
    for c in exp["columns"]:
        assert c["storage"] in STORAGE, c
        assert c["semantic"] in SEMANTIC, c
    assert set(exp["key"]) <= set(names)
    assert set(exp["target_candidates"]) <= set(names)


@pytest.mark.parametrize("exp", CASES)
def test_file_reads_to_expected_shape(exp):
    df = df_of(exp)
    assert list(df.columns) == [c["name"] for c in exp["columns"]]
    assert len(df) == exp["table"]["n_rows"]


def _storage_ok(s: pd.Series, spec: dict) -> bool:
    s = s.dropna()
    kind = spec["storage"]
    if kind == "integer":
        if pd.api.types.is_bool_dtype(s):
            return False
        if pd.api.types.is_integer_dtype(s):
            return True
        return pd.api.types.is_float_dtype(s) and bool((s == s.round()).all())  # ints with gaps read as float
    if kind == "float":
        return pd.api.types.is_float_dtype(s)
    if kind == "boolean":
        return pd.api.types.is_bool_dtype(s)
    if kind == "string":
        return s.map(lambda v: isinstance(v, str)).all()
    if kind in ("date", "datetime"):
        if pd.api.types.is_datetime64_any_dtype(s):
            return True
        pd.to_datetime(s.astype(str), format=spec["date_format"], errors="raise")
        return True
    raise AssertionError(kind)


@pytest.mark.parametrize("exp", CASES)
def test_storage_types_are_true(exp):
    df = df_of(exp)
    for spec in exp["columns"]:
        assert _storage_ok(df[spec["name"]], spec), spec


@pytest.mark.parametrize("exp", CASES)
def test_key_is_unique_and_complete(exp):
    key = exp["key"]
    if not key:
        assert exp["key_note"]  # a file with no key must say why
        return
    df = df_of(exp)
    if exp.get("duplicate_rows"):
        assert df.duplicated().sum() == exp["duplicate_rows"]
        assert df.duplicated(subset=key).sum() == exp["duplicate_rows"]  # the key breaks only because of the copies
        df = df.drop_duplicates()
    assert not df[key].isna().any().any()
    assert not df.duplicated(subset=key).any()
    # And no smaller subset of the key is already unique, so the key is minimal.
    for col in key if len(key) > 1 else []:
        assert df.duplicated(subset=[k for k in key if k != col]).any()


@pytest.mark.parametrize("exp", [c for c in ALL if c.get("functional_dependencies")], ids=lambda c: c["name"])
def test_functional_dependencies_hold(exp):
    df = df_of(exp)
    for fd in exp["functional_dependencies"]:
        assert (df.groupby(fd["from"])[fd["to"]].nunique() == 1).all()


@pytest.mark.parametrize("exp", [p for p in CASES if any("missing_tokens" in s for s in p.values[0]["columns"])])
def test_missing_tokens_really_occur(exp):
    raw = read_with_truth({**exp, "columns": [{**c, "storage": "string", "missing_tokens": []} for c in exp["columns"]]})
    for spec in exp["columns"]:
        for token in spec.get("missing_tokens", []):
            assert (raw[spec["name"]] == token).sum() >= 2, (spec["name"], token)


@pytest.mark.parametrize("exp", CASES)
def test_missing_code_flag_matches_the_columns(exp):
    """A file gets 'missing_sentinel' exactly when some column hides missing values behind a
    code. An empty cell is not a code, so it doesn't count."""
    has_code = any(set(c.get("missing_tokens", [])) - {""} for c in exp["columns"])
    assert has_code == ("missing_sentinel" in exp["flags"]), exp["name"]


@pytest.mark.parametrize("exp", [p for p in CASES if any("levels" in s for s in p.values[0]["columns"])])
def test_ordinal_values_are_within_levels(exp):
    df = df_of(exp)
    for spec in exp["columns"]:
        if "levels" in spec:
            assert set(df[spec["name"]].dropna()) == set(spec["levels"])


# ---------- one check per trap: the trap is really in the file ----------

def test_bom_is_present():
    for exp in by_flag("bom"):
        assert path_of(exp).read_bytes().startswith(b"\xef\xbb\xbf")


def test_non_utf8_files_fail_strict_utf8():
    cases = by_flag("non_utf8_encoding")
    assert cases
    for exp in cases:
        with pytest.raises(UnicodeDecodeError):
            path_of(exp).read_bytes().decode("utf-8")


def test_cp1252_file_uses_the_0x80_0x9f_range():
    data = (FILES / "04_cp1252_encoding.csv").read_bytes()
    assert any(0x80 <= b <= 0x9F for b in data)  # the bytes that tell cp1252 apart from Latin-1


def test_utf16_file_has_bom():
    assert (FILES / "06_utf16_tab_export.txt").read_bytes()[:2] in (b"\xff\xfe", b"\xfe\xff")


@pytest.mark.parametrize("exp", [c for c in by_flag("totals_row") if c["format"] == "delimited"], ids=lambda c: c["name"])
def test_title_rows_and_totals_row(exp):
    lines = raw_lines(exp)
    start, n = exp["table"]["header_row"], exp["table"]["n_rows"]
    assert all(exp["dialect"]["delimiter"] not in line for line in lines[:start])  # title lines hold no table
    assert len(lines) - (start + 1 + n) == exp["table"]["footer_lines"]
    assert re.match(r"(Total|Summe)\b", lines[start + 1 + n])


def test_ambiguous_dates_really_are_ambiguous():
    for exp in by_flag("ambiguous_date_format"):
        df = df_of(exp)
        parts = df["txn_date"].str.split("-", expand=True).astype(int)
        assert (parts[0] <= 12).all() and (parts[1] <= 12).all()


def test_decidable_dates_have_a_deciding_value():
    df = df_of(case("02_"))
    assert (df["order_date"].str[:2].astype(int) > 12).any()


def test_leading_zeros_exist():
    df = df_of(by_flag("leading_zeros")[0])
    assert df["branch_code"].str.startswith("0").all()


def test_indian_grouping_is_present():
    text = "\n".join(raw_lines(by_flag("indian_grouping")[0]))
    assert re.search(r"\b\d{1,2},\d{2},\d{3}\b", text)


def test_wide_layout_reshapes_to_long():
    exp = by_flag("wide_layout")[0]
    df = df_of(exp)
    r = exp["reshape"]
    long = df.melt(id_vars=r["id_columns"], var_name=r["variable_name"], value_name=r["value_name"])
    assert len(long) == len(df) * (len(df.columns) - 1)
    pd.to_datetime(long[r["variable_name"]], format=r["variable_format"], errors="raise")


def test_time_gaps_match_answer_key():
    exp = by_flag("irregular_time_gaps")[0]
    dates = pd.to_datetime(df_of(exp)["date"])
    full = pd.date_range(dates.min(), dates.max(), freq="D")
    assert sorted(d.date().isoformat() for d in full.difference(dates)) == exp["missing_periods"]


def test_pii_values_are_well_formed():
    df = df_of(case("17_"))
    assert df["aadhaar"].str.fullmatch(r"[2-9]\d{3} \d{4} \d{4}").all()
    assert df["aadhaar"].str.replace(" ", "").map(verhoeff_valid).all()
    assert df["pan"].str.fullmatch(r"[A-Z]{3}P[A-Z]\d{4}[A-Z]").all()
    assert df["email"].str.endswith("@example.com").all()
    assert df["mobile"].str.replace(r"[\s-]", "", regex=True).str.fullmatch(r"(\+91)?[6-9]\d{9}").all()


def test_leakage_column_really_leaks():
    exp = by_flag("leakage_suspect")[0]
    df = df_of(exp)
    assert ((df["days_past_due"] > 90) == df["defaulted"]).all()


def test_nested_fields_are_nested_in_the_raw_file():
    for exp in by_flag("nested_fields"):
        assert any("." in c["name"] for c in exp["columns"]) or exp["table"]["record_path"]


def test_single_column_file_has_no_candidate_delimiter():
    exp = by_flag("single_column")[0]
    body = "\n".join(raw_lines(exp))
    assert not any(ch in body for ch in ",;\t|")


def test_excel_sheets_and_lookup_join():
    exp = by_flag("multiple_sheets")[0]
    xl = pd.ExcelFile(FILES / exp["name"])
    assert xl.sheet_names == ["ReadMe", "Data", "Lookup"]
    lookup = pd.read_excel(xl, "Lookup")
    data = read_with_truth(exp)
    assert set(data["customer_code"]) <= set(lookup["customer_code"])
    assert lookup["customer_code"].is_unique


def _content(path: Path) -> bytes | dict:
    # .xlsx: compare what the workbook holds, not how its XML is spelled. Its zip entries carry the write
    # time, openpyxl stamps the save time into docProps/core.xml, and openpyxl/lxml versions spell the same XML
    # differently ("/>" or " />"), so byte equality failed on another machine with identical content.
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path)
        return {ws.title: ([[(c.value, c.number_format) for c in row] for row in ws.iter_rows()],
                           sorted(str(m) for m in ws.merged_cells.ranges)) for ws in wb.worksheets}
    if path.suffix == ".parquet":                  # the writer stamps its own version into the file
        import pyarrow.parquet as pq
        t = pq.read_table(path)
        # the kind of each column, not its storage width: pyarrow versions write string or large_string,
        # timestamp[ns] or timestamp[ms] for the same values
        kind = lambda ty: "string" if "string" in str(ty) else "timestamp" if str(ty).startswith("timestamp") else str(ty)
        return {"schema": [(f.name, kind(f.type)) for f in t.schema], "rows": t.to_pydict()}
    if path.suffix == ".gz":                       # the gzip header records the writing OS (byte 9)
        import gzip
        return gzip.decompress(path.read_bytes())
    if path.suffix == ".json":                     # answer keys: git may check them out with CRLF on Windows
        return path.read_bytes().replace(b"\r\n", b"\n")
    return path.read_bytes()


def test_build_is_deterministic(tmp_path, monkeypatch):
    """Re-running the generator must give identical files and answer keys."""
    import build_cases

    monkeypatch.setattr(build_cases, "FILES", tmp_path / "files")
    monkeypatch.setattr(build_cases, "EXPECTED", tmp_path / "expected")
    build_cases.main()
    for folder, committed in (("files", FILES), ("expected", EXPECTED)):
        fresh = sorted((tmp_path / folder).iterdir())
        assert [p.name for p in fresh] == sorted(p.name for p in committed.iterdir())
        for p in fresh:
            assert _content(p) == _content(committed / p.name), p.name


# ---------- batch 2 traps ----------

def test_messy_headers_are_really_messy():
    exp = case("22_")
    header = raw_lines(exp)[0].split(",")
    assert header[0] == "" and header[1] != header[1].strip()
    assert header.count("Date") == 2 and not header[5].isascii()
    assert (df_of(exp)["Unnamed: 0"] == range(exp["table"]["n_rows"])).all()


def test_multiline_fields_break_line_counting():
    exp = case("23_")
    assert len(raw_lines(exp)) > exp["table"]["n_rows"] + 1
    df = df_of(exp)
    assert df["address"].str.contains("\n").any() and df["remark"].str.contains('"').any()


def test_trailing_delimiter_on_every_line():
    exp = by_flag("trailing_delimiter")[0]
    assert all(line.endswith("|") for line in raw_lines(exp))


def test_compressed_file_is_gzip():
    for exp in by_flag("compressed"):
        data = path_of(exp).read_bytes()
        assert data[:2] == b"\x1f\x8b"
        gzip.decompress(data)


def test_late_surprises_are_really_late():
    exp = by_flag("late_type_break")[0]
    late = exp["late_rows"]
    data = path_of(exp).read_bytes()
    first_non_ascii = next(i for i, b in enumerate(data) if b > 0x7F)
    data_row = data[:first_non_ascii].count(b"\n")  # line 0 is the header, so this is the 1-based data row
    assert data_row == late["first_non_ascii_row"] > 20_480
    raw = pd.read_csv(path_of(exp), encoding="cp1252", dtype=str, keep_default_na=False)
    assert raw.index[raw["amount"] == "pending"][0] + 1 == late["first_type_break_row"] > 20_480


def test_lookalikes_are_real_values_not_problems():
    df = df_of(case("28_"))
    assert (df["region_code"] == "NA").sum() >= 5 and df["region_code"].notna().all()
    assert (df["balance"] == -99.0).sum() == 1 and (df["balance"] < 0).sum() > 1
    assert df["bytes_transferred"].astype(str).str.fullmatch(r"[6-9]\d{9}").all()


def test_mixed_formats_really_mix():
    df = df_of(case("29_"))
    shapes = df["entry_date"].str.replace(r"\d", "9", regex=True).str.replace(r"[A-Za-z]+", "A", regex=True)
    assert shapes.nunique() >= 3
    assert df["price"].str.startswith("₹").any() and df["price"].str.startswith("Rs.").any()
    assert df["discount"].str.endswith("%").any() and df["discount"].str.startswith("0.").any()


def test_excel_numbers_really_stored_as_text():
    exp = by_flag("numbers_as_text")[0]
    ws = load_workbook(path_of(exp))[exp["table"]["sheet"]]
    assert all(ws.cell(row=r, column=c).data_type == "s" for r in range(2, 27) for c in (2, 3, 4))
    assert ws.cell(row=27, column=1).value == "Total" and str(ws.cell(row=27, column=2).value).startswith("=")


def test_two_tables_in_one_file():
    exp = by_flag("multiple_tables")[0]
    lines = raw_lines(exp)
    assert lines[exp["other_tables"][0]["header_row"]].startswith("metric,")
    assert lines[exp["table"]["header_row"] - 1] == ""


def test_real_titanic_matches_known_facts():
    exp = case("titanic")
    if not path_of(exp).exists():
        pytest.skip("real file not on this machine")
    df = df_of(exp)
    assert df["Age"].isna().sum() == 177 and df["Cabin"].isna().sum() == 687 and df["Embarked"].isna().sum() == 2
