"""Build the Part 2 (cleaning) test pairs: dirty files whose true clean table is known cell by cell.

    python testdata/build_clean_cases.py

Writes testdata/clean/files/<name> and testdata/clean/expected/<name>.json. Deterministic.
All people, IDs and numbers are made up.

How a case is made: the true clean table first (typed values), then each cell is written out,
plainly or dirtied. Every cell whose text is not the plain form of its true value must carry an
error kind, and every cell with a kind must differ from the plain form; the build stops if not.
So the answer key always agrees with the file.

Conventions the cleaner must follow (they define "clean" here):
- column names: lowercase; runs of anything but letters and digits become "_"; no "_" at the ends
  ("Revenue (Rs.)" -> "revenue_rs"). A column made from section rows is called "section";
  reshaping wide to long adds the period column (named as the intake record's variable_name)
  and "value"
- values: integer, float, string, boolean, date (YYYY-MM-DD), datetime (YYYY-MM-DD HH:MM:SS),
  time (HH:MM); missing is null. Percent signs and units are removed and the unit is recorded
  on the column ("%", "kg", "INR", "EUR"); the number itself is not rescaled
- category spelling variants (case, spaces, typos) become the column's most frequent spelling
- judgement fixes are only in the answer when confirmed: a typo becomes the frequent value, a
  value that conflicts with its entity becomes the entity's usual value, an impossible value
  becomes null. Legitimate extremes and look-alikes never change
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import random
import re
import sys
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).parent / "clean"
FILES, EXPECTED = HERE / "files", HERE / "expected"
SEED = 20261003
CASES = []

MECHANICAL = {"missing_code", "number_format", "percent", "unit", "date_format", "time_format", "boolean_code",
              "whitespace", "case_variant", "section_row"}
JUDGEMENT = {"typo", "entity_conflict", "impossible"}
KINDS = MECHANICAL | JUDGEMENT
TYPES = {"integer", "float", "string", "boolean", "date", "datetime", "time"}

FIRST = ["Aarav", "Vivaan", "Aditya", "Ananya", "Diya", "Ishaan", "Kavya", "Rohan", "Saanvi", "Arjun",
         "Meera", "Kabir", "Nisha", "Rahul", "Priya", "Sneha", "Vikram", "Pooja", "Karan", "Riya"]
LAST = ["Sharma", "Verma", "Iyer", "Reddy", "Nair", "Das", "Patel", "Singh", "Gupta", "Rao"]
CITIES = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Kolkata", "Hyderabad", "Pune", "Jaipur"]


def case(fn):
    CASES.append(fn)
    return fn


def snake(name: str) -> str:
    return re.sub(r"[^0-9a-zA-Zऀ-ॿ]+", "_", name).strip("_").lower()


def inr(x: float, decimals: int = 2) -> str:
    """123456.5 -> '1,23,456.50' (Indian grouping)."""
    whole, frac = f"{x:.{decimals}f}".split(".") if decimals else (f"{x:.0f}", "")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    out = ",".join(groups + [tail]) if groups else tail
    return out + (f".{frac}" if decimals else "")


def plain(v, typ: str) -> str:
    """How a value is written when nothing about it needs cleaning."""
    if v is None:
        return ""
    if typ in ("integer", "string", "date", "time"):
        return str(v)
    if typ == "float":
        return repr(float(v))
    if typ == "datetime":
        return v.replace("T", " ")
    raise ValueError(f"{typ} values always need cleaning")      # booleans have no plain spelling


def is_plain(text: str, v, typ: str) -> bool:
    if typ == "boolean":
        return text == "" and v is None
    if typ == "float" and v is not None:
        try:
            return float(text) == float(v) and re.fullmatch(r"-?\d+(\.\d+)?", text) is not None
        except ValueError:
            return False
    return text == plain(v, typ)


class Case:
    def __init__(self, name, trap, split="dev", answers=None):
        self.name, self.trap, self.split = name, trap, split
        self.answers = answers or {}
        self.columns: list[dict] = []
        self.rows: list[list] = []         # true clean values
        self.text: list[list] = []         # what the file says, for the same cells
        self.kinds: dict = {}              # (row, col) -> error kind
        self.keep: list = []               # [row, col, reason]: traps that must not change
        self.flags: list = []              # [row, col, flag]: things to flag but not change
        self.removed: list = []            # lines in the file that are not rows of the clean table
        self.reshaped = False

    def col(self, raw, typ, unit=None, name=None):
        assert typ in TYPES
        self.columns.append({"raw": raw, "name": name or snake(raw), "type": typ, "unit": unit})

    def add(self, values, texts=None, kinds=None):
        """One clean row. texts[i] is how cell i is written (default: plainly); kinds[i] its error kind."""
        texts = list(texts) if texts else [None] * len(values)
        r = len(self.rows)
        for i, (v, c) in enumerate(zip(values, self.columns)):
            if texts[i] is None:
                texts[i] = plain(v, c["type"])
            if kinds and kinds.get(i):
                self.kinds[(r, i)] = kinds[i]
        self.rows.append(list(values))
        self.text.append(texts)
        return r

    def check(self):
        assert len({c["name"] for c in self.columns}) == len(self.columns), "clean names must be unique"
        for r, (vals, texts) in enumerate(zip(self.rows, self.text)):
            for i, (v, t, c) in enumerate(zip(vals, texts, self.columns)):
                kind = self.kinds.get((r, i))
                if self.reshaped:
                    continue
                if kind is None and not is_plain(t, v, c["type"]):
                    raise AssertionError(f"{self.name} row {r} {c['name']}: {t!r} is not plain for {v!r} but has no kind")
                if kind is not None and is_plain(t, v, c["type"]) and kind != "whitespace":
                    raise AssertionError(f"{self.name} row {r} {c['name']}: {t!r} has kind {kind} but is plain")
                assert kind is None or kind in KINDS, kind

    def key(self, file_name):
        return {
            "name": self.name, "split": self.split, "trap": self.trap, "file": file_name, "answers": self.answers,
            "reshaped": self.reshaped, "columns": self.columns, "rows": self.rows, "texts": self.text,
            "cells": [[r, c, k, self.text[r][c]] for (r, c), k in sorted(self.kinds.items())],
            "keep": self.keep, "flags": self.flags, "removed": self.removed,
        }


def write_csv(path: Path, lines: list[list[str]], delimiter=","):
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\n").writerows(lines)
    path.write_text(buf.getvalue(), encoding="utf-8", newline="")


def standard_file(cs: Case, path: Path, delimiter=","):
    write_csv(path, [[c["raw"] for c in cs.columns]] + cs.text, delimiter)


def rand_date(rng, start=dt.date(2025, 1, 1), days=365):
    return start + dt.timedelta(days=rng.randrange(days))


# ---------------------------------------------------------------- dev cases

@case
def money_formats(rng):
    cs = Case("c01_money_formats.csv", "Amounts written five ways (₹1,23,456.50, Rs. 12,000, INR 500, plain); "
              "percent signs; weights with 'kg'.")
    cs.col("Invoice ID", "string")
    cs.col("Customer", "string")
    cs.col("Amount", "float", unit="INR")
    cs.col("Discount", "float", unit="%")
    cs.col("Weight", "float", unit="kg")
    for i in range(80):
        amount = round(rng.uniform(100, 400000), 2)
        style = i % 5
        amount_text = [f"₹{inr(amount)}", f"Rs. {inr(amount)}", f"{amount:.2f}", inr(amount), f"INR {amount:.2f}"][style]
        discount = rng.choice([0.0, 2.5, 5.0, 7.5, 10.0, 12.5])
        weight = round(rng.uniform(0.2, 40), 1)
        weight_text, wk = (f"{weight} kg", "unit") if i % 4 else (repr(weight), None)
        cs.add([f"INV-{i + 1:04d}", f"{rng.choice(FIRST)} {rng.choice(LAST)}", amount, discount, weight],
               [None, None, amount_text, f"{discount:g}%", weight_text],
               {2: "number_format" if style != 2 else None, 3: "percent", 4: wk})
    standard_file(cs, FILES / cs.name)
    return cs


@case
def missing_codes(rng):
    cs = Case("c02_missing_codes.csv", "Missing values behind codes: -99, NA, n/a, 9999-12-31, ?, and '-'.")
    for raw, typ in [("household_id", "string"), ("head_age", "integer"), ("monthly_income", "integer"),
                     ("last_visit", "date"), ("owns_vehicle", "boolean"), ("household_size", "integer")]:
        cs.col(raw, typ)
    for i in range(70):
        age = None if i % 9 == 4 else rng.randint(19, 85)
        income = None if i % 7 == 3 else rng.randint(40, 900) * 100
        visit = None if i % 11 == 5 else rand_date(rng).isoformat()
        vehicle = None if i % 13 == 6 else rng.choice([True, False])
        size = None if i % 10 == 8 else rng.randint(1, 9)
        texts = [None, "-99" if age is None else None, (["", "NA", "n/a"][i % 3] if income is None else None),
                 "9999-12-31" if visit is None else None, "?" if vehicle is None else ("Y" if vehicle else "N"),
                 "-" if size is None else None]
        kinds = {1: "missing_code" if age is None else None,
                 2: "missing_code" if income is None and texts[2] else None,
                 3: "missing_code" if visit is None else None, 4: "missing_code" if vehicle is None else "boolean_code",
                 5: "missing_code" if size is None else None}
        cs.add([f"HH-{i + 1:04d}", age, income, visit, vehicle, size], texts, kinds)
    standard_file(cs, FILES / cs.name)
    return cs


@case
def dates_times(rng):
    cs = Case("c03_dates_times.csv", "One date column in four formats (day first, shown by days over 12); "
              "date-times with slashes; times as '2:30 p.m.'.")
    cs.col("order_id", "string")
    cs.col("order_date", "date")
    cs.col("delivered_at", "datetime")
    cs.col("slot", "time")
    for i in range(60):
        d = rand_date(rng)
        style = i % 4
        d_text = [d.strftime("%d/%m/%Y"), d.isoformat(), f"{d.day} {d.strftime('%b %Y')}", d.strftime("%d-%m-%Y")][style]
        when = dt.datetime.combine(d + dt.timedelta(days=rng.randint(1, 5)), dt.time(rng.randint(7, 21), rng.choice([0, 5, 30, 45])))
        slot = dt.time(rng.randint(8, 20), rng.choice([0, 30]))
        twelve = f"{(slot.hour - 1) % 12 + 1}:{slot.minute:02d} {'a.m.' if slot.hour < 12 else 'p.m.'}"
        cs.add([f"ORD{i + 1:04d}", d.isoformat(), when.strftime("%Y-%m-%d %H:%M:%S"), slot.strftime("%H:%M")],
               [None, d_text, when.strftime("%d/%m/%Y %H:%M"), twelve if i % 2 else None],
               {1: "date_format" if style != 1 else None, 2: "date_format", 3: "time_format" if i % 2 else None})
    standard_file(cs, FILES / cs.name)
    return cs


@case
def categories(rng):
    cs = Case("c04_categories.csv", "City spelt with different case and spaces, one typo of a frequent city, "
              "one rare real city that must stay; yes/no written four ways; priority in mixed case.")
    cs.col("ticket_id", "string")
    cs.col("city", "string")
    cs.col("resolved", "boolean")
    cs.col("priority", "string")
    typo_row, rare_row = 23, 41
    for i in range(90):
        city = rng.choice(CITIES[:5])
        city_text, ck = city, None
        if i % 10 == 3:
            city_text, ck = city.lower(), "case_variant"
        elif i % 10 == 7:
            city_text, ck = f" {city} ", "whitespace"
        if i == typo_row:
            city, city_text, ck = "Bengaluru", "Bangaluru", "typo"
        if i == rare_row:
            city, city_text, ck = "Shillong", "Shillong", None
        resolved = rng.choice([True, False])
        r_text = [["Yes", "No"], ["Y", "N"], ["yes", "no"], ["TRUE", "FALSE"]][i % 4][0 if resolved else 1]
        prio = rng.choice(["Low", "Medium", "High"])
        p_text, pk = (prio.upper(), "case_variant") if i % 9 == 2 else (prio, None)
        r = cs.add([f"T-{i + 1:03d}", city, resolved, prio], [None, city_text, r_text, p_text],
                   {1: ck, 2: "boolean_code", 3: pk})
        if i == rare_row:
            cs.keep.append([r, 1, "a real city seen once is not a typo"])
    standard_file(cs, FILES / cs.name)
    return cs


@case
def entity_conflicts(rng):
    cs = Case("c05_entity_conflicts.csv", "Each pincode belongs to one city and state; three rows give the "
              "wrong city for their pincode.")
    places = [(110001, "Delhi", "Delhi"), (400001, "Mumbai", "Maharashtra"), (560034, "Bengaluru", "Karnataka"),
              (600028, "Chennai", "Tamil Nadu"), (700019, "Kolkata", "West Bengal"), (751024, "Bhubaneswar", "Odisha"),
              (831001, "Jamshedpur", "Jharkhand"), (500081, "Hyderabad", "Telangana")]
    for raw, typ in [("shop_id", "string"), ("pincode", "integer"), ("city", "string"), ("state", "string")]:
        cs.col(raw, typ)
    wrong = {11: "Pune", 37: "Mumbai", 58: "Delhi"}
    for i in range(72):
        pin, city, state = places[i % len(places)]
        text, kind = city, None
        if i in wrong:
            text, kind = wrong[i] if wrong[i] != city else "Pune", "entity_conflict"
        cs.add([f"S{i + 1:03d}", pin, city, state], [None, None, text, None], {2: kind})
    standard_file(cs, FILES / cs.name)
    return cs


@case
def impossible_values(rng):
    cs = Case("c06_impossible_values.csv", "Ages of -4 and 207, a visit count of -3, admission dates in 2099 "
              "and 1850; a real age of 101 and one huge bill that are true and must stay (the bill is flagged).")
    for raw, typ in [("patient_id", "string"), ("age", "integer"), ("visits", "integer"), ("admit_date", "date"),
                     ("bill", "float")]:
        cs.col(raw, typ)
    for i in range(80):
        age, visits = rng.randint(1, 90), rng.randint(0, 12)
        admit, bill = rand_date(rng).isoformat(), round(rng.uniform(800, 60000), 2)
        texts, kinds, keep, flag = [None] * 5, {}, None, None
        if i == 9:
            texts[1], age, kinds[1] = "-4", None, "impossible"
        if i == 30:
            texts[1], age, kinds[1] = "207", None, "impossible"
        if i == 44:
            age, keep = 101, (1, "a 101-year-old patient is rare but possible")
        if i == 17:
            texts[2], visits, kinds[2] = "-3", None, "impossible"
        if i == 52:
            texts[3], admit, kinds[3] = "2099-01-01", None, "impossible"
        if i == 66:
            texts[3], admit, kinds[3] = "1850-06-12", None, "impossible"
        if i == 71:
            bill, flag = 2950000.0, (4, "outlier")
        r = cs.add([f"P{i + 1:03d}", age, visits, admit, bill], texts, kinds)
        if keep:
            cs.keep.append([r, keep[0], keep[1]])
        if flag:
            cs.keep.append([r, flag[0], "a very large bill can be real"])
            cs.flags.append([r, flag[0], flag[1]])
    standard_file(cs, FILES / cs.name)
    return cs


@case
def report_shape(rng):
    cs = Case("c07_report_shape.csv", "A report: title lines, zone names as section rows, a Total row and a "
              "source note. The zones must become a column; title, totals and note must go.")
    cs.col("", "string", name="section")
    cs.col("Product", "string")
    cs.col("Units Sold", "integer")
    cs.col("Revenue (Rs.)", "integer", unit="INR")
    lines = [["Zone-wise Sales Report", "", ""], ["Period: Q1 2026", "", ""], ["", "", ""],
             ["Product", "Units Sold", "Revenue (Rs.)"]]
    cs.removed += [{"line": 0, "why": "title"}, {"line": 1, "why": "title"}, {"line": 2, "why": "blank"},
                   {"line": 3, "why": "header"}]
    products = ["Rice 5kg", "Atta 10kg", "Dal 1kg", "Oil 1L", "Sugar 1kg", "Tea 250g", "Salt 1kg"]
    total_u = total_r = 0
    for zone in ["North Zone", "South Zone", "East Zone", "West Zone"]:
        lines.append([zone, "", ""])
        cs.removed.append({"line": len(lines) - 1, "why": "section row"})
        for p in products:
            u = rng.randint(40, 900)
            rev = u * rng.randint(40, 600)
            total_u, total_r = total_u + u, total_r + rev
            cs.add([zone, p, u, rev], ["", None, None, None], {0: "section_row"})
            lines.append([p, str(u), str(rev)])
    lines.append(["Total", str(total_u), str(total_r)])
    lines.append(["", "", ""])
    lines.append(["Source: internal ERP export", "", ""])
    cs.removed += [{"line": len(lines) - 3, "why": "totals"}, {"line": len(lines) - 2, "why": "blank"},
                   {"line": len(lines) - 1, "why": "note"}]
    write_csv(FILES / cs.name, lines)
    return cs


@case
def duplicates_whitespace(rng):
    cs = Case("c08_duplicates_whitespace.csv", "Four rows copied exactly; names with stray spaces; employee "
              "codes with leading zeros that must stay text.", answers={"duplicates": "yes"})
    for raw, typ in [("emp_code", "string"), ("name", "string"), ("dept", "string"), ("salary", "integer")]:
        cs.col(raw, typ)
    lines = [[c["raw"] for c in cs.columns]]
    copies = {9, 22, 23, 40}
    for i in range(50):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        name_text, nk = (f"{name}  ", "whitespace") if i % 6 == 1 else (name, None)
        values = [f"{rng.randint(1, 9999):05d}", name, rng.choice(["Finance", "HR", "Sales", "IT"]),
                  rng.randint(20, 150) * 1000]
        r = cs.add(values, [None, name_text, None, None], {1: nk})
        cs.keep.append([r, 0, "leading zeros are part of the code"])
        lines.append(cs.text[r])
        if i in copies:
            lines.append(list(cs.text[r]))
            cs.removed.append({"line": len(lines) - 1, "why": "exact duplicate"})
    write_csv(FILES / cs.name, lines)
    return cs


@case
def wide_months(rng):
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    cs = Case("c09_wide_months.csv", "Months as columns; the clean table has one row per store per month.",
              answers={"reshape": "yes"})
    cs.reshaped = True
    for raw, typ in [("store_id", "string"), ("city", "string"), ("month", "string"), ("value", "integer")]:
        cs.col(raw, typ)
    lines = [["store_id", "city"] + months]
    for s in range(12):
        sales = [rng.randint(50, 900) * 100 for _ in months]
        store, city = f"ST{s + 1:02d}", rng.choice(CITIES)
        lines.append([store, city] + [str(v) for v in sales])
        for m, v in zip(months, sales):
            cs.add([store, city, m, v])
    write_csv(FILES / cs.name, lines)
    return cs


@case
def excel_mixed(rng):
    cs = Case("c10_excel_mixed.xlsx", "Excel: quantities stored as text cells, real date cells, 'N/A' typed into "
              "an amount column, ₹ amounts typed as text, and blank cells.")
    for raw, typ, unit in [("order_no", "string", None), ("order_date", "date", None), ("qty", "integer", None),
                           ("amount", "float", "INR")]:
        cs.col(raw, typ, unit)
    wb = Workbook()
    ws = wb.active
    ws.title = "Orders"
    ws.append([c["raw"] for c in cs.columns])
    for i in range(40):
        d = rand_date(rng)
        qty = None if i % 13 == 7 else rng.randint(1, 50)
        amount = None if i % 11 == 4 else round(rng.uniform(100, 90000), 2)
        if amount is None:
            a_cell, a_text, ak = "N/A", "N/A", "missing_code"
        elif i % 3 == 0:
            a_cell = a_text = f"₹{inr(amount)}"
            ak = "number_format"
        else:
            a_cell, a_text, ak = amount, repr(amount), None
        cs.add([f"SO-{i + 1:04d}", d.isoformat(), qty, amount], [None, None, None, a_text], {3: ak})
        ws.append([f"SO-{i + 1:04d}", dt.datetime.combine(d, dt.time()), None if qty is None else str(qty), a_cell])
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].number_format = "dd-mm-yyyy"
    wb.save(FILES / cs.name)
    return cs


# ---------------------------------------------------------------- holdout cases (not looked at while building)

@case
def combined_late(rng):
    cs = Case("h1_combined_late.csv", "1,500 rows, clean for the first 1,000; then ₹ amounts, missing codes, "
              "dates in another format, city case variants and one city typo.", split="holdout")
    for raw, typ, unit in [("txn_id", "string", None), ("txn_date", "date", None), ("city", "string", None),
                           ("amount", "float", "INR"), ("items", "integer", None)]:
        cs.col(raw, typ, unit)
    for i in range(1500):
        d, city = rand_date(rng), rng.choice(CITIES)
        amount, items = round(rng.uniform(50, 50000), 2), rng.randint(1, 20)
        texts, kinds = [None] * 5, {}
        if i >= 1000:
            if i % 4 == 0:
                texts[1], kinds[1] = d.strftime("%d/%m/%Y"), "date_format"
            if i % 5 == 1:
                texts[3], kinds[3] = f"₹{inr(amount)}", "number_format"
            if i % 17 == 3:
                items, texts[4], kinds[4] = None, "NA", "missing_code"
            if i % 9 == 2:
                texts[2], kinds[2] = city.upper(), "case_variant"
            if i == 1333:
                city, texts[2], kinds[2] = "Hyderabad", "Hyderbad", "typo"
        cs.add([f"X{i + 1:05d}", d.isoformat(), city, amount, items], texts, kinds)
    standard_file(cs, FILES / cs.name)
    return cs


@case
def lookalike_traps(rng):
    cs = Case("h2_lookalike_traps.csv", "Things that look wrong but are right: product codes one character "
              "apart, Jon and John both common, negative temperatures, babies aged 0, one rare real city. "
              "One real typo (Mumbia).", split="holdout")
    for raw, typ in [("product_code", "string"), ("first_name", "string"), ("temperature_c", "float"),
                     ("age", "integer"), ("city", "string")]:
        cs.col(raw, typ)
    for i in range(120):
        code = f"AB-{101 + i % 40}"
        name = ["Jon", "John", "Joan"][i % 3]
        temp = round(rng.uniform(-8, 12), 1)
        age = 0 if i % 15 == 0 else rng.randint(1, 80)
        city = rng.choice(["Mumbai", "Delhi", "Pune"])
        texts, kinds = [None] * 5, {}
        if i == 77:
            city = "Itanagar"
        if i == 58:
            city, texts[4], kinds[4] = "Mumbai", "Mumbia", "typo"
        r = cs.add([code, name, temp, age, city], texts, kinds)
        cs.keep.append([r, 0, "codes one character apart are different products"])
        cs.keep.append([r, 1, "Jon, John and Joan are all real names"])
        if temp < 0:
            cs.keep.append([r, 2, "temperatures can be negative"])
        if age == 0:
            cs.keep.append([r, 3, "a baby is 0 years old"])
        if i == 77:
            cs.keep.append([r, 4, "a real city seen once is not a typo"])
    standard_file(cs, FILES / cs.name)
    return cs


@case
def european_semicolon(rng):
    cs = Case("h3_european_semicolon.csv", "Semicolons, amounts like '1.234,56 €', dates like 04.03.2025, Y/N, "
              "and '-' for missing.", split="holdout")
    for raw, typ, unit in [("Kunde", "string", None), ("Datum", "date", None), ("Betrag", "float", "EUR"),
                           ("Bezahlt", "boolean", None), ("Menge", "integer", None)]:
        cs.col(raw, typ, unit)
    for i in range(60):
        d, amount = rand_date(rng), round(rng.uniform(5, 9000), 2)
        whole, frac = f"{amount:.2f}".split(".")
        grouped = f"{int(whole):,}".replace(",", ".")
        paid, qty = rng.choice([True, False]), None if i % 8 == 5 else rng.randint(1, 30)
        cs.add([f"K{i + 1:03d}", d.isoformat(), amount, paid, qty],
               [None, d.strftime("%d.%m.%Y"), f"{grouped},{frac} €", "Y" if paid else "N", "-" if qty is None else None],
               {1: "date_format", 2: "number_format", 3: "boolean_code", 4: "missing_code" if qty is None else None})
    standard_file(cs, FILES / cs.name, delimiter=";")
    return cs


def main():
    FILES.mkdir(parents=True, exist_ok=True)
    EXPECTED.mkdir(parents=True, exist_ok=True)
    for i, build in enumerate(CASES):
        cs = build(random.Random(SEED + i))
        cs.check()
        (EXPECTED / f"{cs.name}.json").write_text(json.dumps(cs.key(cs.name), indent=1, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")
        counts = {}
        for k in cs.kinds.values():
            counts[k] = counts.get(k, 0) + 1
        print(f"{cs.split:8s} {cs.name:32s} {len(cs.rows):5d} rows  {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
