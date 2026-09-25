"""Checks that every answer key in testdata/expected/ is actually true of its file.

These tests don't test Stage 0. They test the answer keys that Stage 0 will be
graded against, so a wrong answer key can't make a wrong detector look right.
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "testdata"))
from build_cases import verhoeff_valid  # noqa: E402
from truth import (EXPECTED, FILES, FLAGS, FORMATS, KINDS, LAYOUTS, SEMANTIC, STORAGE,  # noqa: E402
                   load_expected, raw_lines, read_with_truth)

CASES = load_expected()
IDS = [c["name"] for c in CASES]


def by_flag(flag):
    return [c for c in CASES if flag in c["flags"]]


def test_there_are_enough_cases():
    assert len(CASES) >= 20


@pytest.mark.parametrize("exp", CASES, ids=IDS)
def test_answer_key_uses_known_vocabulary(exp):
    assert (FILES / exp["name"]).exists()
    assert exp["format"] in FORMATS
    assert exp["kind"] in KINDS
    assert exp["layout"] in LAYOUTS
    assert set(exp["flags"]) <= FLAGS, set(exp["flags"]) - FLAGS
    assert exp["trap"] and exp["grain"]
    names = [c["name"] for c in exp["columns"]]
    assert len(names) == len(set(names))
    for c in exp["columns"]:
        assert c["storage"] in STORAGE, c
        assert c["semantic"] in SEMANTIC, c
    assert set(exp["key"]) <= set(names)
    assert set(exp["target_candidates"]) <= set(names)


@pytest.mark.parametrize("exp", CASES, ids=IDS)
def test_file_reads_to_expected_shape(exp):
    df = read_with_truth(exp)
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


@pytest.mark.parametrize("exp", CASES, ids=IDS)
def test_storage_types_are_true(exp):
    df = read_with_truth(exp)
    for spec in exp["columns"]:
        assert _storage_ok(df[spec["name"]], spec), spec


@pytest.mark.parametrize("exp", CASES, ids=IDS)
def test_key_is_unique_and_complete(exp):
    df = read_with_truth(exp)
    key = exp["key"]
    assert not df[key].isna().any().any()
    assert not df.duplicated(subset=key).any()
    # And no smaller subset of the key is already unique, so the key is minimal.
    for col in key if len(key) > 1 else []:
        assert df.duplicated(subset=[k for k in key if k != col]).any()


@pytest.mark.parametrize("exp", [c for c in CASES if c.get("functional_dependencies")], ids=lambda c: c["name"])
def test_functional_dependencies_hold(exp):
    df = read_with_truth(exp)
    for fd in exp["functional_dependencies"]:
        assert (df.groupby(fd["from"])[fd["to"]].nunique() == 1).all()


@pytest.mark.parametrize("exp", [c for c in CASES if any("missing_tokens" in s for s in c["columns"])], ids=lambda c: c["name"])
def test_missing_tokens_really_occur(exp):
    raw = read_with_truth({**exp, "columns": [{**c, "storage": "string", "missing_tokens": []} for c in exp["columns"]]})
    for spec in exp["columns"]:
        for token in spec.get("missing_tokens", []):
            assert (raw[spec["name"]] == token).sum() >= 2, (spec["name"], token)


@pytest.mark.parametrize("exp", [c for c in CASES if any("levels" in s for s in c["columns"])], ids=lambda c: c["name"])
def test_ordinal_values_are_within_levels(exp):
    df = read_with_truth(exp)
    for spec in exp["columns"]:
        if "levels" in spec:
            assert set(df[spec["name"]].dropna()) <= set(spec["levels"])


# ---------- one check per trap: the trap is really in the file ----------

def test_bom_is_present():
    for exp in by_flag("bom"):
        assert (FILES / exp["name"]).read_bytes().startswith(b"\xef\xbb\xbf")


def test_non_utf8_files_fail_strict_utf8():
    cases = by_flag("non_utf8_encoding")
    assert cases
    for exp in cases:
        with pytest.raises(UnicodeDecodeError):
            (FILES / exp["name"]).read_bytes().decode("utf-8")


def test_cp1252_file_uses_the_0x80_0x9f_range():
    data = (FILES / "04_cp1252_encoding.csv").read_bytes()
    assert any(0x80 <= b <= 0x9F for b in data)  # the bytes that tell cp1252 apart from Latin-1


def test_utf16_file_has_bom():
    assert (FILES / "06_utf16_tab_export.txt").read_bytes()[:2] in (b"\xff\xfe", b"\xfe\xff")


def test_title_rows_and_totals_row():
    exp = next(iter(by_flag("totals_row")))
    lines = raw_lines(exp)
    start, n = exp["table"]["header_row"], exp["table"]["n_rows"]
    assert lines[start].startswith("region,")
    assert len(lines) - (start + 1 + n) == exp["table"]["footer_lines"]
    assert lines[start + 1 + n].startswith("Total")


def test_ambiguous_dates_really_are_ambiguous():
    for exp in by_flag("ambiguous_date_format"):
        df = read_with_truth(exp)
        parts = df["txn_date"].str.split("-", expand=True).astype(int)
        assert (parts[0] <= 12).all() and (parts[1] <= 12).all()


def test_decidable_dates_have_a_deciding_value():
    df = read_with_truth(next(c for c in CASES if c["name"].startswith("02_")))
    assert (df["order_date"].str[:2].astype(int) > 12).any()


def test_leading_zeros_exist():
    df = read_with_truth(by_flag("leading_zeros")[0])
    assert df["branch_code"].str.startswith("0").all()


def test_indian_grouping_is_present():
    text = "\n".join(raw_lines(by_flag("indian_grouping")[0]))
    assert re.search(r"\b\d{1,2},\d{2},\d{3}\b", text)


def test_wide_layout_reshapes_to_long():
    exp = by_flag("wide_layout")[0]
    df = read_with_truth(exp)
    r = exp["reshape"]
    long = df.melt(id_vars=r["id_columns"], var_name=r["variable_name"], value_name=r["value_name"])
    assert len(long) == len(df) * (len(df.columns) - 1)
    pd.to_datetime(long[r["variable_name"]], format=r["variable_format"], errors="raise")


def test_time_gaps_match_answer_key():
    exp = by_flag("irregular_time_gaps")[0]
    dates = pd.to_datetime(read_with_truth(exp)["date"])
    full = pd.date_range(dates.min(), dates.max(), freq="D")
    assert sorted(d.date().isoformat() for d in full.difference(dates)) == exp["missing_periods"]


def test_pii_values_are_well_formed():
    df = read_with_truth(next(c for c in CASES if c["name"].startswith("17_")))
    assert df["aadhaar"].str.fullmatch(r"[2-9]\d{3} \d{4} \d{4}").all()
    assert df["aadhaar"].str.replace(" ", "").map(verhoeff_valid).all()
    assert df["pan"].str.fullmatch(r"[A-Z]{3}P[A-Z]\d{4}[A-Z]").all()
    assert df["email"].str.endswith("@example.com").all()
    assert df["mobile"].str.replace(r"[\s-]", "", regex=True).str.fullmatch(r"(\+91)?[6-9]\d{9}").all()


def test_leakage_column_really_leaks():
    exp = by_flag("leakage_suspect")[0]
    df = read_with_truth(exp)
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
    # .xlsx is a zip whose entries carry the write time, and openpyxl stamps the
    # save time into docProps/core.xml, so compare everything else inside.
    if path.suffix == ".xlsx":
        with zipfile.ZipFile(path) as z:
            return {n: z.read(n) for n in z.namelist() if n != "docProps/core.xml"}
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
