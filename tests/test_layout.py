"""Step 2b: real spreadsheet layouts. Built from the owner's RBI files and DECO."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.read import read_file  # noqa: E402

RBI = sorted((ROOT / "external" / "manual").glob("ATM*.XLSX"))


def _report(tmp_path, hidden_sheet=False) -> Path:
    """A small RBI-style sheet: title, 3 header rows (one heading typed once over
    several columns, a column-number row), section rows, a total row and notes."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    rows = [
        [None, "Monthly card statistics"],
        [None, "Sr. No.", "Bank Name", "Infrastructure", None, None, "Payments"],
        [None, None, None, "ATMs", None, "PoS", "Volume"],
        [None, None, None, "On-site", "Off-site", None, None],
        [None, 1, 2, 3, 4, 5, 6],
        [None, "Public Sector Banks"],
        [None, 1, "BANK A", 910, 250, 6389, 1200],
        [None, 2, "BANK B", 523, 244, 2046, 880],
        [None, "Private Sector Banks"],
        [None, 3, "BANK C", 251, 24, 125, 99],
        [None, 4, "BANK D", 784, 296, 9590, 1500],
        [None, "Total", None, 2468, 814, 18150, 3679],
        [],
        ["Note", "The data is provisional and may be revised in the next release of this report."],
        ["1", "Total number of ATMs and CRMs includes on-site and off-site machines of all banks."],
    ]
    for r in rows:
        ws.append(r)
    if hidden_sheet:
        junk = wb.create_sheet("tool_log")
        for i in range(200):
            junk.append([f"event {i}", i, i * 2, "x"])
        junk.sheet_state = "hidden"
    path = tmp_path / "report.xlsx"
    wb.save(path)
    return path


def test_multirow_header_becomes_one_name_per_column(tmp_path):
    res = read_file(_report(tmp_path))
    assert res.table["header_rows"] == [1, 2, 3, 4]
    assert res.columns == [
        "Sr. No.", "Bank Name",
        "Infrastructure / ATMs / On-site", "Infrastructure / ATMs / Off-site",  # headings carried right
        "Infrastructure / PoS", "Payments / Volume",                            # but not past the next one
    ]
    assert "multirow_header" in res.flags


def test_section_rows_total_and_notes(tmp_path):
    res = read_file(_report(tmp_path))
    t = res.table
    assert t["section_rows"] == [5, 8]
    assert t["data_start"] == 5 and t["n_rows"] == 6  # 4 banks + 2 section rows; Total is not data
    assert {"section_rows", "totals_row", "footer_notes"} <= res.flags
    assert "multiple_tables" not in res.flags  # the numbered notes are not a table
    assert list(res.frame.iloc[1][:3]) == ["1", "BANK A", "910"]


def test_hidden_sheet_is_ignored_unless_asked_for(tmp_path):
    path = _report(tmp_path, hidden_sheet=True)
    assert read_file(path).table["sheet"] == "Report"  # the hidden sheet has more cells, but is hidden
    assert read_file(path, sheet="tool_log").table["sheet"] == "tool_log"


def test_unknown_sheet_is_an_error_not_a_crash(tmp_path):
    res = read_file(_report(tmp_path), sheet="Nope")
    assert "no sheet named 'Nope'" in res.error


def test_single_row_header_keeps_exact_text(tmp_path):
    wb = Workbook()
    wb.active.append([" Cust Name ", "Amount"])
    for i in range(5):
        wb.active.append([f"C{i}", i * 10.5])
    wb.save(tmp_path / "simple.xlsx")
    res = read_file(tmp_path / "simple.xlsx")
    assert res.columns == [" Cust Name ", "Amount"]
    assert res.table["header_rows"] == [0] and "multirow_header" not in res.flags


def _sheet(tmp_path, rows) -> Path:
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    path = tmp_path / "groups.xlsx"
    wb.save(path)
    return path


def test_groups_split_by_blank_rows_are_one_table(tmp_path):
    rows = [["Buyer", "Seller", "Volume", "Price"]]
    for g in range(3):
        rows += [[f"B{g}{i}", f"S{g}{i}", 100 * i + g, 2.5 + i] for i in range(1, 4)] + [[]]
    res = read_file(_sheet(tmp_path, rows[:-1]))
    assert res.table["header_rows"] == [0]
    assert res.table["n_rows"] == 9  # 3 groups x 3 rows; the blank gaps are not rows
    assert "multiple_tables" not in res.flags
    assert list(res.frame["Buyer"])[-1] == "B23"


def test_a_second_table_with_its_own_header_stays_separate(tmp_path):
    rows = [["Buyer", "Seller", "Volume", "Price"]]
    rows += [[f"B{i}", f"S{i}", 100 * i, 2.5 + i] for i in range(1, 6)]
    rows += [[], ["Region", "Zone", "Load", "Rate"]]
    rows += [[f"R{i}", f"Z{i}", 10 * i, 1.5 + i] for i in range(1, 4)]
    res = read_file(_sheet(tmp_path, rows))
    assert res.table["n_rows"] == 5
    assert "multiple_tables" in res.flags


def test_csv_units_row_is_a_second_header_row(tmp_path):
    f = tmp_path / "units.csv"
    f.write_text("Time,Defoamer Flow,Pump Speed\n,(%),(%)\n" +
                 "".join(f"10:{i:02d},{20 + i}.5,{60 + i}.1\n" for i in range(8)), encoding="utf-8")
    res = read_file(f)
    assert res.table["header_rows"] == [0, 1]
    assert res.columns == ["Time", "Defoamer Flow / (%)", "Pump Speed / (%)"]
    assert res.table["n_rows"] == 8


def test_csv_first_data_row_of_codes_is_not_a_header_row(tmp_path):
    """Real case: 'Designator,Footprint,Mid X' then 'P2,HDR1X8,1560mil' — data, not headings."""
    f = tmp_path / "codes.csv"
    f.write_text("Designator,Footprint,Mid X,Rotation\n" +
                 "".join(f"P{i},HDR1X{i},{1500 + i}mil,{90 * (i % 4)}.00\n" for i in range(1, 9)), encoding="utf-8")
    res = read_file(f)
    assert res.table["header_rows"] == [0]
    assert res.table["n_rows"] == 8 and "multirow_header" not in res.flags


def test_workbook_that_only_opens_read_only_still_reads(tmp_path, monkeypatch):
    """Real case (DECO): a damaged pivot-table cache makes openpyxl's full mode fail."""
    import openpyxl

    real = openpyxl.load_workbook

    def full_mode_breaks(*args, **kwargs):
        if not kwargs.get("read_only"):
            raise TypeError("expected <class 'float'>")
        return real(*args, **kwargs)

    monkeypatch.setattr(openpyxl, "load_workbook", full_mode_breaks)
    res = read_file(_report(tmp_path))
    assert res.error is None
    assert res.table["header_rows"] == [1, 2, 3, 4]
    assert any(g.field == "excel_mode" and g.value == "read-only" for g in res.guesses)


@pytest.mark.skipif(not RBI, reason="owner's RBI files not in external/manual")
@pytest.mark.parametrize("path", RBI, ids=[p.name[:12] for p in RBI])
def test_owner_rbi_files(path):
    res = read_file(path)
    t = res.table
    assert t["header_rows"] == [2, 3, 4, 5, 6, 7]
    assert t["section_rows"] == [8, 9, 22, 44, 59, 65]
    assert t["data_start"] == 8 and t["n_rows"] == 69  # 63 banks + 6 section rows
    assert res.columns[:3] == ["Sr. No.", "Bank Name",
                               "Infrastructure / Number - Outstanding (as on month end) / ATMs & CRMs / On-site"]
    assert "multiple_tables" not in res.flags and "totals_row" in res.flags
