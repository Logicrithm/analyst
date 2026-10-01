"""Step 3b: what each column means. Each test pins a behaviour learned from our trap files
or from real SOTAB / OpenML data."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from analyst.columns import profile_columns  # noqa: E402
from analyst.meaning import LABELS, label_columns, verhoeff_valid  # noqa: E402
from analyst.read import read_file  # noqa: E402
from grade import grade_columns  # noqa: E402

MONTHS = {f"{m}-2025" for m in ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]}


def _labels(tmp_path, text: str):
    f = tmp_path / "t.csv"
    f.write_text(text, encoding="utf-8")
    res = read_file(f)
    cols = profile_columns(res)
    label_columns(res, cols)
    return {c.name: c for c in cols}


def _rows(n, *makers):
    return "".join(",".join(str(m(i)) for m in makers) + "\n" for i in range(n))


def test_dev_meaning_meets_target_and_misses_are_the_known_ones():
    card = grade_columns("dev")
    right, total = card.right["meaning"], card.total["meaning"]
    assert right / total >= 0.90
    # The only misses allowed: the wide table's month columns, whose meaning (units sold)
    # nothing in the data can tell. Written down in DONE.md.
    assert {case.split(" :: ")[1] for case, _, _ in card.misses["meaning"]} <= MONTHS


def test_every_column_gets_a_label_from_the_list_and_a_reason(tmp_path):
    cols = _labels(tmp_path, "a,b,c,d\n" + _rows(12, lambda i: i, lambda i: f"x{i % 3}", lambda i: 2.5 * i,
                                                 lambda i: f"2025-01-{i + 1:02d}"))
    for c in cols.values():
        assert c.semantic in LABELS and c.semantic_evidence


def _valid_aadhaar(seed: int) -> str:
    base = f"{2 + seed % 8}{seed * 7919 % 10**10:010d}"
    return next(base + str(d) for d in range(10) if verhoeff_valid(base + str(d)))


def test_aadhaar_needs_a_valid_checksum(tmp_path):
    good = [_valid_aadhaar(i) for i in range(1, 7)]
    bad = [g[:-1] + str((int(g[-1]) + 1) % 10) for g in good]  # last digit off by one: checksum fails
    spaced = [f"{v[:4]} {v[4:8]} {v[8:]}" for v in good + bad]
    rows = "".join(f"{spaced[i]},{spaced[i + 6]},x{i}\n" for i in range(6))
    cols = _labels(tmp_path, "doc,doc2,other\n" + rows)
    assert cols["doc"].semantic == "pii_aadhaar"
    assert cols["doc2"].semantic != "pii_aadhaar"


def test_ten_digit_numbers_are_not_phones(tmp_path):
    """File 28 trap: 10-digit integers starting 6-9 are a measure, not mobile numbers."""
    cols = _labels(tmp_path, "bytes_transferred\n" + _rows(20, lambda i: 6_000_000_000 + i * 123_457_111))
    assert cols["bytes_transferred"].semantic == "measure"


def test_phone_numbers_in_common_formats(tmp_path):
    phones = ["(916) 947-4305", "+91 98765 43210", "780-409-0448", "+33 (0)3 80 26 21 30"]
    cols = _labels(tmp_path, "c\n" + "".join(f"\"{p}\"\n" for p in phones * 3))
    assert cols["c"].semantic == "pii_phone" and "pii_present" in cols["c"].flags


def test_emails_hidden_with_html_codes(tmp_path):
    """Real case (SOTAB, JSON tables): web pages write info&#64;x.com to hide it from spam robots."""
    emails = ["info&#64;emerson.com", "office&#64;ltw.at", "baur@sep-muc.de"]
    f = tmp_path / "t.jsonl"
    f.write_text("".join('{"c": "%s", "n": %d}\n' % (e, i) for i, e in enumerate(emails)), encoding="utf-8")
    res = read_file(f)
    cols = profile_columns(res)
    label_columns(res, cols)
    assert {c.name: c for c in cols}["c"].semantic == "pii_email"


def test_isbn_checksum_makes_an_id(tmp_path):
    cols = _labels(tmp_path, "c\n9780553296983\n9781932234961\n9780307593313\n9781505562767\n")
    assert cols["c"].semantic == "id"


def test_places_by_value_and_by_code(tmp_path):
    cols = _labels(tmp_path, "a,b,g\n" + "".join(f"{a},{b},{g}\n" for a, b, g in [
        ("Houston", "TX", "Male"), ("Seattle", "WA", "Female"), ("Austin", "CA", "Male"), ("Ranchi", "NY", "Female")]))
    assert cols["a"].semantic == "geo" and cols["b"].semantic == "geo"
    assert cols["g"].semantic == "nominal"  # 'Male' is also the capital of the Maldives; a gender here


def test_names_need_more_than_a_name_header(tmp_path):
    cols = _labels(tmp_path, "full_name,product_name,Bank Name\n" + "".join(
        f"{p},{q},{b}\n" for p, q, b in [("Priya Sharma", "Cafe Latte Regular", "BANK OF BARODA"),
                                         ("Rahul Verma", "Masala Chai Large", "CANARA BANK"),
                                         ("Anita Iyer", "Flat White Large", "INDIAN BANK")]))
    assert cols["full_name"].semantic == "pii_name"
    assert cols["product_name"].semantic != "pii_name" and cols["Bank Name"].semantic != "pii_name"


def test_ordered_scales_keep_their_order(tmp_path):
    cols = _labels(tmp_path, "priority,rating,store_type_code\n" + _rows(
        30, lambda i: ["High", "Low", "Medium"][i % 3], lambda i: i % 5 + 1, lambda i: i % 3 + 1))
    assert cols["priority"].semantic == "ordinal" and cols["priority"].levels == ["Low", "Medium", "High"]
    assert "confirm_ordinal_order" in cols["priority"].flags
    assert cols["rating"].semantic == "ordinal" and cols["rating"].levels == [1, 2, 3, 4, 5]
    assert cols["store_type_code"].semantic == "nominal"
    assert "numeric_coded_category" in cols["store_type_code"].flags


def test_a_small_count_is_not_a_rating(tmp_path):
    """File 28 trap: 0-5 children is a count, not an ordinal."""
    cols = _labels(tmp_path, "children\n" + _rows(30, lambda i: i % 6))
    assert cols["children"].semantic == "count"


def test_year_numbers_are_dates_and_text_numbers_keep_their_meaning(tmp_path):
    notes = ["see the attached report please", "call the branch before noon", "customer asked for a refund",
             "address changed last month", "waiting for the signed form", "paid in two parts this time",
             "no answer on the phone today", "needs a new card sent out", "complaint about late delivery",
             "renewal due in the spring"]
    cols = _labels(tmp_path, "year,note\n" + _rows(10, lambda i: 2015 + i, lambda i: notes[i]))
    assert cols["year"].semantic == "date"
    assert cols["note"].semantic == "text"


def test_found_by_the_practical_recheck(tmp_path):
    """Each line is a mistake the recheck on real files found (RBI, hospital, flights, elections, payments)."""
    rows = [
        ("1", "MARSHALL MEDICAL CENTER", "7:10 a.m.", "1985", "120", "Indian National Congress", "Harpal Singh"),
        ("2", "CRESTWOOD MEDICAL CENTER", "4:00 p.m.", "1990", "88", "Bharatiya Janata Party", "Anita Iyer"),
        ("3", "ST VINCENTS EAST", "10:40 a.m.", "1993", "301", "Indian National Congress", "Rahul Verma"),
    ] * 20
    rows[5] = rows[5][:3] + ("feb2005",) + rows[5][4:]   # like the real file: a few non-year values (1.3%)
    rows[9] = rows[9][:3] + ("oct2005",) + rows[9][4:]
    rows += [(str(4 + i), f"GENERAL HOSPITAL {i}", "2:55 p.m.", str(1995 + i % 20), str(i), "Bahujan Samaj Party",
              f"Meera {['Das', 'Rao', 'Nair'][i % 3]}") for i in range(40)]
    text = "Sno,name,sched_dep_time,YEAR,VOTES,Party,Candidate\n" + "".join(",".join(r) + "\n" for r in rows)
    cols = _labels(tmp_path, text)
    assert cols["name"].semantic != "pii_name"              # hospital names: a bare 'name' header isn't enough
    assert cols["sched_dep_time"].semantic == "time"        # times of day
    assert cols["YEAR"].semantic == "date"                  # years, with a few 'feb2005'
    assert cols["VOTES"].semantic == "count"                # votes are counted
    assert cols["Party"].semantic == "nominal"              # wordy labels that repeat are categories
    assert cols["Candidate"].semantic == "pii_name"         # candidates are people


def test_blank_cells_in_a_number_column_are_missing_not_values(tmp_path):
    """Real case (RBI): section rows leave the number columns empty in an Excel sheet."""
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Bank Name", "ATMs"])
    for i in range(12):
        wb.active.append([f"BANK {i}", 900 + 37 * i] if i % 4 else [f"Section {i}", None])
    wb.save(tmp_path / "t.xlsx")
    res = read_file(tmp_path / "t.xlsx")
    cols = profile_columns(res)
    label_columns(res, cols)
    atms = {c.name: c for c in cols}["ATMs"]
    assert atms.semantic in ("count", "measure") and "could not be labelled" not in atms.semantic_evidence


def test_money_by_header_or_by_sign(tmp_path):
    cols = _labels(tmp_path, "unit_price,price2\n" + _rows(6, lambda i: f"{10 + i}.50", lambda i: f"₹{100 + i}"))
    assert cols["unit_price"].semantic == "currency" and cols["price2"].semantic == "currency"
