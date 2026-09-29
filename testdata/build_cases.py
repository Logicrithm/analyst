"""Build the Stage 0 test cases: small data files, each hiding one known trap,
with the correct answer for every file written down before any detector exists.

    python testdata/build_cases.py

Writes testdata/files/<name>, testdata/expected/<name>.json and testdata/CASES.md.
Output is deterministic (fixed seed), so re-running gives identical files.
All people, IDs and numbers are randomly generated; none are real.
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import io
import json
import random
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).parent))
from truth import EXPECTED, FILES  # noqa: E402

SEED = 20260925
CASES = []

FIRST = ["Aarav", "Vivaan", "Aditya", "Ananya", "Diya", "Ishaan", "Kavya", "Rohan", "Saanvi", "Arjun",
         "Meera", "Kabir", "Nisha", "Rahul", "Priya", "Sneha", "Vikram", "Pooja", "Karan", "Riya"]
LAST = ["Sharma", "Verma", "Iyer", "Reddy", "Nair", "Das", "Patel", "Singh", "Gupta", "Mukherjee",
        "Rao", "Khan", "Joshi", "Menon", "Kulkarni"]
CITIES = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Kolkata", "Hyderabad", "Pune", "Ahmedabad",
          "Jaipur", "Lucknow", "Bhubaneswar", "Jamshedpur"]


def case(fn):
    CASES.append(fn)
    return fn


# ---------- small helpers ----------

def dialect(delimiter=",", quotechar='"', decimal=".", thousands=None):
    return {"delimiter": delimiter, "quotechar": quotechar, "decimal": decimal, "thousands": thousands}


def table(n_rows, header_row=0, footer_lines=0, sheet=None, record_path=None):
    return {"header_row": header_row, "n_rows": n_rows, "footer_lines": footer_lines,
            "sheet": sheet, "record_path": record_path}


def col(name, storage, semantic, **extra):
    return {"name": name, "storage": storage, "semantic": semantic, **extra}


def delimited_text(rows, delimiter=",", newline="\n"):
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator=newline).writerows(rows)
    return buf.getvalue()


def write_bytes(name, data: bytes):
    (FILES / name).write_bytes(data)


def inr_group(amount: int) -> str:
    """12,50,000 style (Indian lakh/crore grouping)."""
    whole = str(amount)
    if len(whole) <= 3:
        return whole
    head, tail = whole[:-3], whole[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def eu_number(x: float, decimals=2) -> str:
    """1.234,50 style (European)."""
    return f"{x:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def rand_date(rng, start: dt.date, days: int) -> dt.date:
    return start + dt.timedelta(days=rng.randint(0, days))


# Verhoeff checksum, used by Aadhaar numbers.
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_digit(digits: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


# ---------- the cases ----------

@case
def clean_customers(rng):
    name = "01_clean_customers.csv"
    rows = [["customer_id", "city", "signup_date", "age", "monthly_spend", "is_premium", "churned"]]
    for i in range(1, 61):
        rows.append([f"C{i:04d}", rng.choice(CITIES), rand_date(rng, dt.date(2024, 1, 1), 500).isoformat(),
                     rng.randint(18, 70), f"{rng.uniform(200, 9000):.2f}", rng.choice(["true", "false"]),
                     rng.choice([0, 1])])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "None. Control case: clean and tidy. Stage 0 must get every answer right here.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(60),
        "columns": [
            col("customer_id", "string", "id"),
            col("city", "string", "geo"),
            col("signup_date", "date", "date", date_format="%Y-%m-%d"),
            col("age", "integer", "measure"),
            col("monthly_spend", "float", "currency"),
            col("is_premium", "boolean", "boolean"),
            col("churned", "integer", "boolean", note="0/1 flag"),
        ],
        "grain": "one row per customer", "key": ["customer_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": ["churned"], "flags": [],
    }


@case
def semicolon_decimal_comma(rng):
    name = "02_semicolon_decimal_comma.csv"
    countries = ["Germany", "France", "Italy", "Spain", "Netherlands", "Belgium", "Austria"]
    rows = [["order_id", "country", "order_date", "quantity", "unit_price", "discount_pct"]]
    for i in range(50):
        day = 25 if i == 0 else rng.randint(1, 28)  # at least one day > 12, so the format is decidable
        d = dt.date(2025, rng.randint(1, 12), day)
        rows.append([50001 + i, rng.choice(countries), d.strftime("%d.%m.%Y"), rng.randint(1, 40),
                     eu_number(rng.uniform(5, 4000)), eu_number(rng.choice([0, 2.5, 5, 7.5, 12.5]), 1)])
    write_bytes(name, delimited_text(rows, delimiter=";").encode("utf-8"))
    return {
        "name": name, "trap": "European format: ';' separates fields, ',' is the decimal mark, '.' groups thousands. Applying thousands='.' to every column turns the date 25.03.2025 into the number 25032025.",
        "format": "delimited", "encoding": "utf-8",
        "dialect": dialect(delimiter=";", decimal=",", thousands="."), "table": table(50),
        "columns": [
            col("order_id", "integer", "id"),
            col("country", "string", "geo"),
            col("order_date", "date", "date", date_format="%d.%m.%Y"),
            col("quantity", "integer", "count"),
            col("unit_price", "float", "currency", unit="EUR"),
            col("discount_pct", "float", "percentage"),
        ],
        "grain": "one row per order", "key": ["order_id"], "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["decimal_comma", "thousands_separator"],
    }


@case
def indian_amounts(rng):
    name = "03_indian_amounts.csv"
    rows = [["application_id", "applicant_city", "annual_income (₹)", "loan_amount (₹)", "cibil_score", "loan_status"]]
    for i in range(1, 56):
        income = rng.randint(300, 4500) * 1000
        loan = rng.randint(10, 500) * 5000
        rows.append([f"APP-2025-{i:04d}", rng.choice(CITIES), inr_group(income), inr_group(loan),
                     rng.randint(300, 900), rng.choice(["Approved", "Rejected"])])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Amounts use Indian grouping (12,50,000) inside quoted fields; the ₹ sign is only in the headers.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(thousands=","), "table": table(55),
        "columns": [
            col("application_id", "string", "id"),
            col("applicant_city", "string", "geo"),
            col("annual_income (₹)", "integer", "currency", unit="INR"),
            col("loan_amount (₹)", "integer", "currency", unit="INR"),
            col("cibil_score", "integer", "measure", note="credit score, range 300-900"),
            col("loan_status", "string", "nominal"),
        ],
        "grain": "one row per loan application", "key": ["application_id"], "kind": "cross_sectional",
        "layout": "tidy", "target_candidates": ["loan_status"], "flags": ["indian_grouping", "thousands_separator"],
    }


@case
def cp1252_encoding(rng):
    name = "04_cp1252_encoding.csv"
    products = [
        ("Café Latte", "Coffee", "Our “house” blend – smooth finish"),
        ("Crème Brûlée", "Dessert", "Chef’s special, torched to order"),
        ("Jalapeño Toastie", "Snack", "Spicy – not for the faint-hearted"),
        ("Müsli Bowl", "Snack", "Oats, nuts & honey"),
        ("Café Mocha", "Coffee", "Espresso with “real” cocoa"),
        ("Tiramisù", "Dessert", "Classic Italian – coffee soaked"),
        ("Piña Colada Shake", "Drink", "Coconut & pineapple"),
        ("Crêpe Suzette", "Dessert", "Orange butter sauce… served warm"),
        ("Masala Chai", "Tea", "Ginger, cardamom – brewed strong"),
        ("Açaí Smoothie", "Drink", "Berry blend, no sugar added"),
        ("Gâteau Slice", "Dessert", "Chocolate layer cake"),
        ("Flat White", "Coffee", "Barista’s favourite"),
    ]
    rows = [["product_code", "product_name", "category", "description", "price"]]
    n = 0
    for pname, cat, desc in products:
        for size, mult in (("Regular", 1.0), ("Large", 1.4)):
            n += 1
            rows.append([f"P-{100 + n}", f"{pname} ({size})", cat, desc, f"{rng.uniform(90, 320) * mult:.2f}"])
    write_bytes(name, delimited_text(rows).encode("cp1252"))
    return {
        "name": name, "trap": "Saved in Windows-1252, not UTF-8. Reading it as UTF-8 fails or garbles é, “ ” and –.",
        "format": "delimited", "encoding": "cp1252", "dialect": dialect(), "table": table(n),
        "columns": [
            col("product_code", "string", "id"),
            col("product_name", "string", "text", note="short unique label"),
            col("category", "string", "nominal"),
            col("description", "string", "text"),
            col("price", "float", "currency"),
        ],
        "grain": "one row per product and size", "key": ["product_code"], "kind": "cross_sectional",
        "layout": "tidy", "target_candidates": [], "flags": ["non_utf8_encoding"],
    }


@case
def utf8_bom(rng):
    name = "05_utf8_bom.csv"
    depts = ["Finance", "HR", "Engineering", "Sales", "Operations"]
    rows = [["emp_id", "department", "joining_date", "salary", "experience_years"]]
    for i in range(45):
        rows.append([f"E{1001 + i}", rng.choice(depts), rand_date(rng, dt.date(2015, 1, 1), 3800).isoformat(),
                     rng.randint(25, 250) * 1000, f"{rng.uniform(0.5, 20):.1f}"])
    write_bytes(name, delimited_text(rows).encode("utf-8-sig"))
    return {
        "name": name, "trap": "Starts with a UTF-8 byte-order mark. If it isn't stripped, the first column is named '\\ufeffemp_id'.",
        "format": "delimited", "encoding": "utf-8-sig", "dialect": dialect(), "table": table(45),
        "columns": [
            col("emp_id", "string", "id"),
            col("department", "string", "nominal"),
            col("joining_date", "date", "date", date_format="%Y-%m-%d"),
            col("salary", "integer", "currency", unit="INR per year"),
            col("experience_years", "float", "measure"),
        ],
        "grain": "one row per employee", "key": ["emp_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["bom"],
    }


@case
def utf16_tab_export(rng):
    name = "06_utf16_tab_export.txt"
    districts = {"Odisha": ["Khordha", "Cuttack", "Puri"], "Jharkhand": ["Ranchi", "East Singhbhum", "Dhanbad"],
                 "Kerala": ["Ernakulam", "Thrissur", "Kozhikode"]}
    rows = [["state", "district", "year", "rainfall_mm"]]
    for state, ds in districts.items():
        for d in ds:
            for year in range(2019, 2025):
                rows.append([state, d, year, f"{rng.uniform(900, 3200):.1f}"])
    write_bytes(name, delimited_text(rows, delimiter="\t", newline="\r\n").encode("utf-16"))
    return {
        "name": name, "trap": "Excel 'Unicode Text' export: UTF-16 with a BOM, tab-separated, .txt extension.",
        "format": "delimited", "encoding": "utf-16", "dialect": dialect(delimiter="\t"), "table": table(len(rows) - 1),
        "columns": [
            col("state", "string", "geo"),
            col("district", "string", "geo"),
            col("year", "integer", "date", date_format="%Y", note="year only"),
            col("rainfall_mm", "float", "measure", unit="mm"),
        ],
        "grain": "one row per district per year", "key": ["district", "year"],
        "functional_dependencies": [{"from": ["district"], "to": "state"}],
        "kind": "panel", "frequency": "YS", "layout": "tidy",
        "target_candidates": [], "flags": ["non_utf8_encoding"],
    }


@case
def report_with_title_rows(rng):
    name = "07_report_with_title_rows.csv"
    regions = ["Odisha", "Jharkhand", "West Bengal", "Bihar"]
    products = ["Fan", "Cooler", "Heater", "Iron", "Kettle"]
    data = []
    for r in regions:
        for p in products:
            units = rng.randint(20, 900)
            data.append([r, p, units, round(units * rng.uniform(800, 4000), 2)])
    total_units = sum(r[2] for r in data)
    total_rev = round(sum(r[3] for r in data), 2)
    lines = ["Monthly Sales Report - East Zone", "Generated on: 01/09/2026", "Source: ERP export (provisional)", ""]
    body = delimited_text([["region", "product", "units_sold", "revenue"]] + [[a, b, c, f"{d:.2f}"] for a, b, c, d in data])
    footer = ["Total,," + f"{total_units},{total_rev:.2f}", "", "Note: Figures are provisional and subject to audit."]
    write_bytes(name, ("\n".join(lines) + "\n" + body + "\n".join(footer) + "\n").encode("utf-8"))
    return {
        "name": name, "trap": "Title lines above the header, then a Total row and a note below the data.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(),
        "table": table(len(data), header_row=4, footer_lines=3),
        "columns": [
            col("region", "string", "geo"),
            col("product", "string", "nominal"),
            col("units_sold", "integer", "count"),
            col("revenue", "float", "currency"),
        ],
        "grain": "one row per region per product", "key": ["region", "product"], "kind": "cross_sectional",
        "layout": "tidy", "target_candidates": [], "flags": ["metadata_lines", "totals_row", "footer_notes"],
    }


@case
def workbook_multi_sheet(rng):
    name = "08_workbook_multi_sheet.xlsx"
    wb = Workbook()
    readme = wb.active
    readme.title = "ReadMe"
    readme["A1"] = "Invoice register FY 2025-26"
    readme["A2"] = "Prepared by the accounts team"
    readme["A4"] = "Invoices are on the 'Data' sheet; customer names are on 'Lookup'."

    customers = {f"CUST-{i:02d}": f"{rng.choice(FIRST)} {rng.choice(LAST)} Traders" for i in range(1, 9)}
    ws = wb.create_sheet("Data")
    ws["A1"] = "Invoice Register"
    ws.merge_cells("A1:E1")
    ws["A2"] = "Company: Example Traders Pvt Ltd"
    ws.append([])  # row 3 stays blank
    ws.append(["invoice_no", "invoice_date", "customer_code", "amount", "gst_rate_pct"])  # row 4
    for i in range(40):
        ws.append([f"INV/25-26/{i + 1:04d}", rand_date(rng, dt.date(2025, 4, 1), 360),
                   rng.choice(sorted(customers)), round(rng.uniform(1500, 250000), 2), rng.choice([5, 12, 18, 28])])
    for row in ws.iter_rows(min_row=5, min_col=2, max_col=2):
        row[0].number_format = "DD-MM-YYYY"

    lookup = wb.create_sheet("Lookup")
    lookup.append(["customer_code", "customer_name"])
    for code, cname in sorted(customers.items()):
        lookup.append([code, cname])
    wb.save(FILES / name)
    return {
        "name": name, "trap": "Three sheets; the data is on the second one, with its header on row 4 under a merged title.",
        "format": "xlsx", "encoding": None, "dialect": None, "table": table(40, header_row=3, sheet="Data"),
        "columns": [
            col("invoice_no", "string", "id"),
            col("invoice_date", "date", "date", note="stored as real Excel dates"),
            col("customer_code", "string", "id", note="foreign key to the Lookup sheet"),
            col("amount", "float", "currency", unit="INR"),
            col("gst_rate_pct", "integer", "percentage"),
        ],
        "other_tables": [
            {"sheet": "Lookup", "role": "lookup", "key": ["customer_code"], "joins_on": "customer_code"},
            {"sheet": "ReadMe", "role": "notes"},
        ],
        "grain": "one row per invoice", "key": ["invoice_no"], "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["multiple_sheets", "metadata_lines"],
    }


@case
def missing_sentinels(rng):
    name = "09_missing_sentinels.csv"
    districts = ["Khordha", "Ranchi", "Purulia", "Gaya", "Koraput", "Dumka"]
    rows = [["household_id", "district", "head_age", "household_size", "monthly_income", "last_visit_date", "owns_vehicle"]]
    for i in range(70):
        age = "-99" if i % 9 == 4 else rng.randint(19, 85)
        income = ["", "NA"][i % 2] if i % 7 == 3 else rng.randint(40, 900) * 100
        visit = "9999-12-31" if i % 11 == 5 else rand_date(rng, dt.date(2025, 1, 1), 300).isoformat()
        vehicle = "?" if i % 13 == 6 else rng.choice(["Y", "N"])
        rows.append([f"HH-{i + 1:04d}", rng.choice(districts), age, rng.randint(1, 9), income, visit, vehicle])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Missing values hide behind codes: -99 for age, '9999-12-31' for date, '?' for yes/no, plus blanks and 'NA'.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(70),
        "columns": [
            col("household_id", "string", "id"),
            col("district", "string", "geo"),
            col("head_age", "integer", "measure", missing_tokens=["-99"]),
            col("household_size", "integer", "count"),
            col("monthly_income", "integer", "currency", missing_tokens=["", "NA"]),
            col("last_visit_date", "date", "date", date_format="%Y-%m-%d", missing_tokens=["9999-12-31"]),
            col("owns_vehicle", "string", "boolean", missing_tokens=["?"], note="Y/N"),
        ],
        "grain": "one row per household", "key": ["household_id"], "kind": "survey", "layout": "tidy",
        "target_candidates": [], "flags": ["missing_sentinel"],
    }


@case
def numeric_codes(rng):
    name = "10_numeric_codes.csv"
    pincodes = [110001, 400001, 560034, 600028, 700019, 751024, 831001, 834001, 500081, 411014]
    rows = [["branch_code", "pincode", "store_type_code", "rating", "num_employees", "floor_area_sqft"]]
    for n in sorted(rng.sample(range(1, 999), 45)):
        rows.append([f"{n:04d}", rng.choice(pincodes), rng.choice([1, 2, 3]), rng.randint(1, 5),
                     rng.randint(3, 60), rng.randint(300, 12000)])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Numbers that aren't quantities: branch codes with leading zeros, pincodes, type codes 1/2/3, and a 1-5 rating.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(45),
        "columns": [
            col("branch_code", "string", "id", note="leading zeros must be kept"),
            col("pincode", "integer", "geo", note="a location code; never average it"),
            col("store_type_code", "integer", "nominal", note="1=Kiosk, 2=Standard, 3=Flagship"),
            col("rating", "integer", "ordinal", levels=[1, 2, 3, 4, 5]),
            col("num_employees", "integer", "count"),
            col("floor_area_sqft", "integer", "measure", unit="sq ft"),
        ],
        "grain": "one row per store branch", "key": ["branch_code"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["leading_zeros", "numeric_coded_category"],
    }


@case
def ordinal_text(rng):
    name = "11_ordinal_text.csv"
    satisfaction = ["Very Dissatisfied", "Dissatisfied", "Neutral", "Satisfied", "Very Satisfied"]
    education = ["10th", "12th", "Graduate", "Postgraduate", "PhD"]
    priority = ["Low", "Medium", "High"]
    comments = ["Canteen food could be better", "Good team, long hours", "Need more training, especially on tools",
                "Happy with my manager", "Commute is tiring", "Salary revision is overdue", "Flexible timings help a lot",
                "Too many meetings, not enough focus time", "Appraisal process is unclear", "Nothing to add"]
    rows = [["response_id", "department", "satisfaction", "education", "issue_priority", "comment"]]
    for i in range(50):
        rows.append([f"R{i + 1:03d}", rng.choice(["Finance", "HR", "Engineering", "Sales"]), rng.choice(satisfaction),
                     rng.choice(education), rng.choice(priority), rng.choice(comments)])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Text columns that have a natural order (Low < Medium < High). Sorting them A-Z gives the wrong order.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(50),
        "columns": [
            col("response_id", "string", "id"),
            col("department", "string", "nominal"),
            col("satisfaction", "string", "ordinal", levels=satisfaction),
            col("education", "string", "ordinal", levels=education),
            col("issue_priority", "string", "ordinal", levels=priority),
            col("comment", "string", "text"),
        ],
        "grain": "one row per survey response", "key": ["response_id"], "kind": "survey", "layout": "tidy",
        "target_candidates": ["satisfaction"], "flags": ["confirm_ordinal_order"],
    }


@case
def ambiguous_dates(rng):
    name = "12_ambiguous_dates.csv"
    merchants = ["BigBasket", "Swiggy", "IRCTC", "Reliance Digital", "Local Kirana", "Apollo Pharmacy"]
    rows = [["txn_id", "txn_date", "merchant", "amount", "payment_mode"]]
    for i in range(60):
        d = dt.date(2025, rng.randint(1, 12), rng.randint(1, 12))  # day never above 12
        rows.append([f"T{i + 1:05d}", d.strftime("%d-%m-%Y"), rng.choice(merchants), f"{rng.uniform(20, 15000):.2f}",
                     rng.choice(["UPI", "Card", "Cash", "NetBanking"])])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Every date has day <= 12, so 03-04-2025 could be 3 April or 4 March. The data can't decide; the person must.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(60),
        "columns": [
            col("txn_id", "string", "id"),
            col("txn_date", "date", "date", date_format="%d-%m-%Y", note="true order is known only from the source"),
            col("merchant", "string", "nominal"),
            col("amount", "float", "currency", unit="INR"),
            col("payment_mode", "string", "nominal"),
        ],
        "grain": "one row per transaction", "key": ["txn_id"], "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["ambiguous_date_format"],
    }


@case
def wide_monthly_sales(rng):
    name = "13_wide_monthly_sales.csv"
    months = [dt.date(2025, m, 1).strftime("%b-%Y") for m in range(1, 13)]
    regions = ["North", "South", "East", "West", "Central", "North-East"]
    rows = [["region"] + months]
    for r in regions:
        rows.append([r] + [rng.randint(500, 5000) for _ in months])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Wide layout: one column per month. Most analysis needs it reshaped to one row per region per month.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(len(regions)),
        "columns": [col("region", "string", "geo")] + [col(m, "integer", "count", note="units sold") for m in months],
        "reshape": {"to": "long", "id_columns": ["region"], "variable_name": "month", "value_name": "units_sold",
                    "variable_format": "%b-%Y"},
        "grain": "one row per region (months spread across columns); after reshaping, one row per region per month",
        "key": ["region"], "kind": "panel", "frequency": "MS", "layout": "wide",
        "target_candidates": [], "flags": ["wide_layout"],
    }


@case
def panel_store_month(rng):
    name = "14_panel_store_month.csv"
    stores = {f"S{i:02d}": rng.choice(CITIES) for i in range(1, 9)}
    rows = [["store_id", "city", "month", "sales", "footfall", "promo_active"]]
    for m in range(1, 13):
        for sid, city in stores.items():
            rows.append([sid, city, f"2025-{m:02d}", f"{rng.uniform(2, 40) * 1e5:.2f}", rng.randint(800, 20000),
                         rng.choice([0, 1])])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "None in the file itself. Tests structure: the key is two columns (store + month), and city belongs to the store.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(len(rows) - 1),
        "columns": [
            col("store_id", "string", "id"),
            col("city", "string", "geo"),
            col("month", "date", "date", date_format="%Y-%m"),
            col("sales", "float", "currency", unit="INR"),
            col("footfall", "integer", "count"),
            col("promo_active", "integer", "boolean", note="0/1 flag"),
        ],
        "grain": "one row per store per month", "key": ["store_id", "month"],
        "functional_dependencies": [{"from": ["store_id"], "to": "city"}],
        "kind": "panel", "frequency": "MS", "layout": "tidy",
        "target_candidates": ["sales"], "flags": [],
    }


@case
def daily_timeseries_gaps(rng):
    name = "15_daily_timeseries_gaps.csv"
    start = dt.date(2025, 1, 1)
    all_days = [start + dt.timedelta(days=i) for i in range(90)]
    missing = sorted(rng.sample(all_days[1:-1], 5))
    rows = [["date", "aqi", "pm25"]]
    for d in all_days:
        if d not in missing:
            rows.append([d.isoformat(), rng.randint(40, 420), f"{rng.uniform(10, 250):.1f}"])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "A daily series with 5 days silently missing. Nothing marks the gaps; they show only when you check the calendar.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(len(rows) - 1),
        "columns": [
            col("date", "date", "date", date_format="%Y-%m-%d"),
            col("aqi", "integer", "measure", note="air quality index"),
            col("pm25", "float", "measure", unit="µg/m³"),
        ],
        "grain": "one row per day", "key": ["date"], "kind": "time_series", "frequency": "D",
        "missing_periods": [d.isoformat() for d in missing], "layout": "tidy",
        "target_candidates": ["aqi"], "flags": ["irregular_time_gaps"],
    }


@case
def event_log(rng):
    name = "16_event_log.jsonl"
    ts = dt.datetime(2025, 6, 1, 9, 0, 0)
    lines = []
    for i in range(60):
        ts += dt.timedelta(seconds=rng.randint(5, 900))
        etype = rng.choices(["view", "add_to_cart", "purchase"], weights=[6, 3, 1])[0]
        rec = {"event_id": f"e{i + 1:04d}", "user_id": f"u{rng.randint(1, 12):02d}",
               "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "event_type": etype,
               "page": f"/product/{rng.randint(100, 140)}",
               "device": {"os": rng.choice(["Android", "iOS", "Windows"]), "browser": rng.choice(["Chrome", "Safari", "Edge"])}}
        if etype == "purchase":
            rec["value"] = round(rng.uniform(199, 9999), 2)
        lines.append(json.dumps(rec, ensure_ascii=False))
    write_bytes(name, ("\n".join(lines) + "\n").encode("utf-8"))
    return {
        "name": name, "trap": "One JSON object per line, with a nested 'device' object and a 'value' key that only purchases have.",
        "format": "jsonl", "encoding": "utf-8", "dialect": None, "table": table(60),
        "columns": [
            col("event_id", "string", "id"),
            col("user_id", "string", "id", note="many events per user"),
            col("ts", "datetime", "datetime", date_format="%Y-%m-%dT%H:%M:%SZ"),
            col("event_type", "string", "nominal"),
            col("page", "string", "nominal"),
            col("device.os", "string", "nominal"),
            col("device.browser", "string", "nominal"),
            col("value", "float", "currency", note="missing when the key is absent (non-purchase events)"),
        ],
        "grain": "one row per event", "key": ["event_id"], "kind": "event_log", "layout": "tidy",
        "target_candidates": [], "flags": ["nested_fields"],
    }


@case
def pii_customers(rng):
    name = "17_pii_customers.csv"
    rows = [["cust_id", "full_name", "email", "mobile", "aadhaar", "pan", "city"]]
    used = set()
    for i in range(40):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        m = f"{rng.choice('6789')}{rng.randint(0, 999999999):09d}"
        mobile = [f"+91 {m[:5]} {m[5:]}", m, f"+91-{m}"][i % 3]
        base = f"{rng.randint(2, 9)}{rng.randint(0, 10 ** 10 - 1):010d}"
        aad = base + verhoeff_digit(base)
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        pan = "".join(rng.choice(letters) for _ in range(3)) + "P" + last[0] + f"{rng.randint(0, 9999):04d}" + rng.choice(letters)
        email = f"{first.lower()}.{last.lower()}{i}@example.com"
        assert email not in used
        used.add(email)
        rows.append([f"CU{i + 1:04d}", f"{first} {last}", email, mobile, f"{aad[:4]} {aad[4:8]} {aad[8:]}", pan, rng.choice(CITIES)])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Personal data: names, emails, mobiles in 3 formats, Aadhaar with spaces, and PAN. All values are made up.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(40),
        "columns": [
            col("cust_id", "string", "id"),
            col("full_name", "string", "pii_name"),
            col("email", "string", "pii_email"),
            col("mobile", "string", "pii_phone", note="3 formats: '+91 98765 43210', '9876543210', '+91-9876543210'"),
            col("aadhaar", "string", "pii_aadhaar", note="12 digits in groups of 4; checksum-valid but random"),
            col("pan", "string", "pii_pan"),
            col("city", "string", "geo"),
        ],
        "grain": "one row per customer", "key": ["cust_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["pii_present"], "synthetic": True,
    }


@case
def ab_experiment(rng):
    name = "18_ab_experiment.csv"
    rows = [["user_id", "variant", "signup_date", "sessions", "converted", "revenue"]]
    for i in range(80):
        variant = rng.choice(["control", "treatment"])
        converted = 1 if rng.random() < (0.12 if variant == "control" else 0.18) else 0
        revenue = f"{rng.uniform(299, 4999):.2f}" if converted else "0.00"
        rows.append([f"U{i + 1:04d}", variant, rand_date(rng, dt.date(2025, 8, 1), 20).isoformat(),
                     rng.randint(1, 30), converted, revenue])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "An A/B test with two plausible outcomes (converted, revenue). Which one matters is the person's call.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(80),
        "columns": [
            col("user_id", "string", "id"),
            col("variant", "string", "nominal", note="treatment assignment"),
            col("signup_date", "date", "date", date_format="%Y-%m-%d"),
            col("sessions", "integer", "count"),
            col("converted", "integer", "boolean", note="0/1 flag"),
            col("revenue", "float", "currency", unit="INR"),
        ],
        "grain": "one row per user", "key": ["user_id"], "kind": "experiment", "layout": "tidy",
        "target_candidates": ["converted", "revenue"], "flags": ["ambiguous_target"],
    }


@case
def typed_loans_parquet(rng):
    name = "19_typed_loans.parquet"
    recs = []
    for i in range(60):
        defaulted = rng.random() < 0.2
        recs.append({
            "loan_id": f"L{i + 1:05d}",
            "disbursed_on": pd.Timestamp(rand_date(rng, dt.date(2023, 1, 1), 600)),
            "principal": rng.randint(20, 1000) * 1000,
            "interest_rate_pct": round(rng.uniform(8.5, 24), 2),
            "tenure_months": rng.choice([12, 24, 36, 48, 60]),
            "branch": rng.choice(["Ranchi", "Jamshedpur", "Bhubaneswar", "Kolkata"]),
            "days_past_due": rng.randint(91, 400) if defaulted else rng.randint(0, 30),
            "defaulted": defaulted,
        })
    pd.DataFrame(recs).to_parquet(FILES / name, index=False)
    return {
        "name": name, "trap": "Types are stored in the file, so nothing to sniff. The trap is leakage: days_past_due is only known after default happens.",
        "format": "parquet", "encoding": None, "dialect": None, "table": table(60),
        "columns": [
            col("loan_id", "string", "id"),
            col("disbursed_on", "date", "date"),
            col("principal", "integer", "currency", unit="INR"),
            col("interest_rate_pct", "float", "percentage"),
            col("tenure_months", "integer", "measure"),
            col("branch", "string", "geo"),
            col("days_past_due", "integer", "measure", note="leaks the target: >90 means defaulted"),
            col("defaulted", "boolean", "boolean"),
        ],
        "leakage_columns": ["days_past_due"],
        "grain": "one row per loan", "key": ["loan_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": ["defaulted"], "flags": ["leakage_suspect"],
    }


@case
def single_column(rng):
    name = "20_single_column_emails.csv"
    rows = [["email"]]
    for i in range(35):
        first, last = rng.choice(FIRST).lower(), rng.choice(LAST).lower()
        tag = "+news" if i % 6 == 0 else ""
        rows.append([f"{first}{tag}.{last}{i}@example.com"])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Only one column, so there is no delimiter to find. Sniffers often fail or guess a wrong one.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(delimiter=None), "table": table(35),
        "columns": [col("email", "string", "pii_email")],
        "grain": "one row per subscriber", "key": ["email"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["single_column", "pii_present"],
    }


@case
def api_response_json(rng):
    name = "21_api_response.json"
    stations = ["BBSR-01", "JSR-02", "RNC-03", "CTC-04"]
    start = dt.datetime(2025, 5, 10, 0, 0, 0)
    data = []
    for h in range(12):
        for s in stations:
            data.append({"station_id": s, "reading_time": (start + dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S"),
                         "temp_c": round(rng.uniform(26, 44), 1), "humidity_pct": rng.randint(20, 95)})
    doc = {"meta": {"source": "Example weather API", "generated_at": "2025-05-10T12:05:00",
                    "units": {"temp_c": "°C", "humidity_pct": "%"}}, "data": data}
    write_bytes(name, json.dumps(doc, indent=2, ensure_ascii=False).encode("utf-8"))
    return {
        "name": name, "trap": "The table sits inside the JSON under 'data'; units live separately under 'meta.units'.",
        "format": "json", "encoding": "utf-8", "dialect": None, "table": table(len(data), header_row=None, record_path=["data"]),
        "columns": [
            col("station_id", "string", "id"),
            col("reading_time", "datetime", "datetime", date_format="%Y-%m-%dT%H:%M:%S"),
            col("temp_c", "float", "measure", unit="°C"),
            col("humidity_pct", "integer", "percentage"),
        ],
        "grain": "one row per station per hour", "key": ["station_id", "reading_time"],
        "kind": "panel", "frequency": "h", "layout": "tidy",
        "target_candidates": [], "flags": ["nested_fields"],
    }


@case
def messy_headers(rng):
    name = "22_messy_headers.csv"
    header = ["", " Cust Name ", "Amt (Rs.)", "Date", "Date", "शहर"]
    rows = [header]
    for i in range(40):
        ordered = rand_date(rng, dt.date(2025, 1, 1), 300)
        rows.append([i, f"{rng.choice(FIRST)} {rng.choice(LAST)}", f"{rng.uniform(150, 20000):.2f}",
                     ordered.isoformat(), (ordered + dt.timedelta(days=rng.randint(1, 9))).isoformat(), rng.choice(CITIES)])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Messy headers: a blank header over a leftover row index, spaces around a name, two columns both called 'Date', and a Hindi header.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(40),
        "columns": [
            col("Unnamed: 0", "integer", "id", raw_header="", note="leftover row index from an earlier export; drop it"),
            col(" Cust Name ", "string", "pii_name", raw_header=" Cust Name "),
            col("Amt (Rs.)", "float", "currency", raw_header="Amt (Rs.)", unit="INR"),
            col("Date", "date", "date", raw_header="Date", date_format="%Y-%m-%d", note="order date"),
            col("Date.1", "date", "date", raw_header="Date", date_format="%Y-%m-%d",
                note="a second, different date under the same header (delivery date); only the person can say which is which"),
            col("शहर", "string", "geo", raw_header="शहर", note="Hindi for 'city'"),
        ],
        "grain": "one row per order", "key": [],
        "key_note": "no natural key; the leftover index is unique but meaningless",
        "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["messy_headers", "duplicate_headers", "leftover_index", "pii_present"],
    }


@case
def quoted_newlines(rng):
    name = "23_quoted_newlines.csv"
    streets = ["12, MG Road", "Flat 4B, Lake View Apts", "Plot 77, Sector 5", "House 9, Gandhi Nagar"]
    landmarks = ["Near Metro Station", "Opp. City Hospital", "Behind Post Office", ""]
    remarks = ['Said "call after 6"', "Prefers WhatsApp", 'Wrote "urgent" on the form', "None"]
    rows = [["cust_id", "address", "pincode", "remark"]]
    for i in range(30):
        lm = rng.choice(landmarks)
        address = "\n".join(p for p in (rng.choice(streets), lm, rng.choice(CITIES)) if p)
        rows.append([f"K{i + 1:03d}", address, rng.choice([110001, 400001, 560034, 751024]), rng.choice(remarks)])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Addresses contain line breaks and commas inside quotes, and remarks contain escaped quotes. Counting lines gives the wrong row count.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(30),
        "columns": [
            col("cust_id", "string", "id"),
            col("address", "string", "text", note="multi-line; personal data in a real file"),
            col("pincode", "integer", "geo"),
            col("remark", "string", "text"),
        ],
        "grain": "one row per customer", "key": ["cust_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["multiline_fields"],
    }


@case
def pipe_trailing_delimiter(rng):
    name = "24_pipe_trailing_delimiter.txt"
    districts = ["Khordha", "Cuttack", "Ranchi", "Dhanbad", "Gaya", "Patna"]
    lines = ["school_code|district|students_appeared|pass_pct|"]
    for i in range(36):
        lines.append(f"SC{2101 + i}|{rng.choice(districts)}|{rng.randint(40, 400)}|{rng.uniform(55, 99.5):.1f}|")
    write_bytes(name, ("\n".join(lines) + "\n").encode("utf-8"))
    return {
        "name": name, "trap": "Pipe-separated, and every line ends with an extra '|', which creates a fake empty last column.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(delimiter="|"),
        "table": {**table(36), "empty_columns": ["Unnamed: 4"]},
        "columns": [
            col("school_code", "string", "id"),
            col("district", "string", "geo"),
            col("students_appeared", "integer", "count"),
            col("pass_pct", "float", "percentage"),
        ],
        "grain": "one row per school", "key": ["school_code"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["trailing_delimiter"],
    }


@case
def gzip_csv(rng):
    name = "25_compressed.csv.gz"
    rows = [["week_start", "sku", "units", "revenue"]]
    start = dt.date(2025, 1, 6)
    for w in range(10):
        for sku in ("SKU-A", "SKU-B", "SKU-C", "SKU-D"):
            units = rng.randint(0, 300)
            rows.append([(start + dt.timedelta(weeks=w)).isoformat(), sku, units, f"{units * rng.uniform(90, 110):.2f}"])
    write_bytes(name, gzip.compress(delimited_text(rows).encode("utf-8"), mtime=0))
    return {
        "name": name, "trap": "A gzip-compressed CSV. It must be unzipped before anything can be detected.",
        "format": "delimited", "compression": "gzip", "encoding": "utf-8", "dialect": dialect(), "table": table(40),
        "columns": [
            col("week_start", "date", "date", date_format="%Y-%m-%d"),
            col("sku", "string", "id"),
            col("units", "integer", "count"),
            col("revenue", "float", "currency"),
        ],
        "grain": "one row per product per week", "key": ["week_start", "sku"],
        "kind": "panel", "frequency": "W-MON", "layout": "tidy",
        "target_candidates": ["units"], "flags": ["compressed"],
    }


@case
def combined_european_bank(rng):
    name = "26_combined_bank_export.csv"
    descs = ["Überweisung Miete", "Café Müller", "Gehalt", "Lastschrift Strom", "Kartenzahlung Bäckerei",
             "Rückerstattung", "Geldautomat", "Versicherung Prämie"]
    rows = []
    for i in range(45):
        amount = rng.choice([-1, -1, -1, 1]) * rng.uniform(3, 3500)
        d = dt.date(2025, rng.randint(1, 12), 13 + rng.randint(0, 15) if i == 0 else rng.randint(1, 28))
        rows.append([d.strftime("%d.%m.%Y"), rng.choice(descs), eu_number(amount), "EUR"])
    total = sum(float(r[2].replace(".", "").replace(",", ".")) for r in rows)
    head = ["Kontoauszug – Girokonto", "Zeitraum: 01.01.2025 – 31.12.2025", ""]
    body = delimited_text([["buchungsdatum", "verwendungszweck", "betrag", "waehrung"]] + rows, delimiter=";")
    foot = [f"Summe;;{eu_number(total)};EUR", "Alle Beträge in € (Euro)."]
    text = "\n".join(head) + "\n" + body + "\n".join(foot) + "\n"
    write_bytes(name, text.encode("cp1252"))
    return {
        "name": name, "trap": "Several traps at once, as in a real bank export: Windows-1252, title lines, ';' separator, decimal comma, thousands dot, a Summe (total) row and a note.",
        "format": "delimited", "encoding": "cp1252", "dialect": dialect(delimiter=";", decimal=",", thousands="."),
        "table": table(45, header_row=3, footer_lines=2),
        "columns": [
            col("buchungsdatum", "date", "date", date_format="%d.%m.%Y", note="German: booking date"),
            col("verwendungszweck", "string", "text", note="German: payment description"),
            col("betrag", "float", "currency", unit="EUR", note="German: amount; negative = money out"),
            col("waehrung", "string", "nominal", note="German: currency; one value only"),
        ],
        "grain": "one row per bank transaction", "key": [],
        "key_note": "no transaction id; date + description + amount is not guaranteed unique",
        "kind": "transactional", "layout": "tidy", "target_candidates": [],
        "flags": ["non_utf8_encoding", "metadata_lines", "decimal_comma", "thousands_separator", "totals_row", "footer_notes"],
        "split": "holdout",
    }


LATE_ROWS = 30_000
LATE_AFTER = 20_480  # DuckDB's default sniffing sample; the surprises come after it


@case
def late_surprises(rng):
    name = "27_late_surprises.csv"
    merchants = ["Big Bazaar", "DMart", "Reliance Fresh", "More Supermarket", "Spencers"]
    rows = [["txn_id", "city", "merchant", "amount"]]
    pending_rows = sorted(rng.sample(range(LATE_AFTER + 2000, LATE_ROWS), 6))
    accent_rows = sorted(rng.sample(range(LATE_AFTER + 4000, LATE_ROWS), 4))
    for i in range(LATE_ROWS):
        merchant = "Café Coffee Day" if i in accent_rows else rng.choice(merchants)
        amount = "pending" if i in pending_rows else f"{rng.uniform(10, 9000):.2f}"
        rows.append([f"X{i + 1:06d}", rng.choice(CITIES), merchant, amount])
    write_bytes(name, delimited_text(rows).encode("cp1252"))
    return {
        "name": name, "trap": f"{LATE_ROWS:,} rows. Everything looks clean in the first {LATE_AFTER:,} rows; after that, 'pending' appears in the number column and 'é' appears in Windows-1252. Tools that only read the top get both wrong.",
        "format": "delimited", "encoding": "cp1252", "dialect": dialect(), "table": table(LATE_ROWS),
        "columns": [
            col("txn_id", "string", "id"),
            col("city", "string", "geo"),
            col("merchant", "string", "nominal"),
            col("amount", "float", "currency", missing_tokens=["pending"], note="'pending' appears only deep in the file"),
        ],
        "late_rows": {"first_non_ascii_row": accent_rows[0] + 1, "first_type_break_row": pending_rows[0] + 1},
        "grain": "one row per transaction", "key": ["txn_id"], "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["non_utf8_encoding", "late_non_ascii", "late_type_break", "missing_sentinel"],
    }


@case
def lookalikes(rng):
    name = "28_lookalikes.csv"
    rows = [["account_id", "region_code", "balance", "children", "bytes_transferred"]]
    minus99_row = 17
    for i in range(60):
        balance = -99.0 if i == minus99_row else rng.uniform(-5000, 50000)
        rows.append([f"AC{i + 1:04d}", rng.choice(["NA", "NA", "EU", "APAC", "LATAM", "MEA"]), f"{balance:.2f}",
                     rng.randint(0, 5), rng.randint(6_000_000_000, 9_999_999_999)])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Look-alikes that are NOT problems: 'NA' means North America, one real -99.00 balance, a 0-5 count that isn't a rating, and 10-digit numbers that aren't phone numbers.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(60),
        "columns": [
            col("account_id", "string", "id"),
            col("region_code", "string", "geo", note="'NA' = North America, not missing"),
            col("balance", "float", "currency", note="negative values are real; -99.00 appears once and is real"),
            col("children", "integer", "count", note="0-5 but a count, not a rating"),
            col("bytes_transferred", "integer", "measure", note="10 digits starting 6-9, like an Indian mobile, but it's a measure"),
        ],
        "grain": "one row per account", "key": ["account_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": [],
        "must_not_flag": ["missing_sentinel", "pii_present", "confirm_ordinal_order"],
        "split": "holdout",
    }


@case
def mixed_formats(rng):
    name = "29_mixed_formats.csv"
    rows = [["record_id", "entry_date", "price", "discount"]]
    for i in range(45):
        d = dt.date(2025, rng.randint(1, 12), rng.randint(13, 28) if i < 3 else rng.randint(1, 28))
        date_str = [d.isoformat(), d.strftime("%d/%m/%Y"), f"{d.day} {d.strftime('%b %Y')}"][i % 3]
        p = rng.randint(80, 4000)
        price = [f"₹{inr_group(p)}", f"Rs. {p}", str(p), f"{inr_group(p)}.50"][i % 4]
        pct = rng.choice([5, 10, 12, 15, 20])
        discount = f"{pct}%" if i % 2 else f"{pct / 100:.2f}"
        rows.append([f"M{i + 1:03d}", date_str, price, discount])
    write_bytes(name, delimited_text(rows).encode("utf-8"))
    return {
        "name": name, "trap": "Each column mixes formats: dates as 2025-03-14 / 14/03/2025 / 14 Mar 2025; prices as ₹1,200 / Rs. 1200 / 1200; discounts as 12% and 0.12.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(thousands=","), "table": table(45),
        "columns": [
            col("record_id", "string", "id"),
            col("entry_date", "string", "date", note="3 formats; slashes are day-first"),
            col("price", "string", "currency", unit="INR", note="symbols and grouping vary per row"),
            col("discount", "string", "percentage", note="'12%' and '0.12' mean the same thing"),
        ],
        "grain": "one row per record", "key": ["record_id"], "kind": "cross_sectional", "layout": "tidy",
        "target_candidates": [], "flags": ["mixed_formats", "thousands_separator"],
    }


@case
def excel_text_numbers(rng):
    name = "30_excel_text_numbers.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["item", "qty", "unit_price", "bill_date"])
    items = ["Rice 5kg", "Atta 10kg", "Toor Dal 1kg", "Sugar 1kg", "Tea 500g", "Oil 1L", "Salt 1kg"]
    for i in range(25):
        d = rand_date(rng, dt.date(2025, 6, 1), 90)
        ws.append([rng.choice(items), str(rng.randint(1, 20)), f"{rng.uniform(20, 900):.2f}", d.strftime("%d/%m/%Y")])
    ws.append(["Total", "=SUM(B2:B26)", None, None])
    wb.save(FILES / name)
    return {
        "name": name, "trap": "Numbers and dates are stored as text cells (Excel's green-triangle warning), and the Total row is a formula with no saved value.",
        "format": "xlsx", "encoding": None, "dialect": None, "table": {**table(25, sheet="Sheet1"), "footer_lines": 1},
        "columns": [
            col("item", "string", "nominal"),
            col("qty", "string", "count", note="stored as text"),
            col("unit_price", "string", "currency", note="stored as text"),
            col("bill_date", "string", "date", date_format="%d/%m/%Y", note="stored as text, day-first"),
        ],
        "grain": "one row per bill line", "key": [], "key_note": "no id; lines can repeat",
        "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["numbers_as_text", "totals_row"],
    }


@case
def two_tables(rng):
    name = "31_two_tables.csv"
    orders = []
    for i in range(30):
        orders.append([f"OD{7001 + i}", rand_date(rng, dt.date(2025, 7, 1), 60).isoformat(), f"{rng.uniform(99, 7999):.2f}"])
    summary = [["metric", "value"], ["total_orders", len(orders)], ["total_revenue", f"{sum(float(o[2]) for o in orders):.2f}"]]
    text = delimited_text(summary) + "\n" + delimited_text([["order_id", "order_date", "amount"]] + orders)
    write_bytes(name, text.encode("utf-8"))
    return {
        "name": name, "trap": "Two different tables in one file: a 2-row summary on top, a blank line, then the real order table with its own header.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(30, header_row=4),
        "columns": [
            col("order_id", "string", "id"),
            col("order_date", "date", "date", date_format="%Y-%m-%d"),
            col("amount", "float", "currency"),
        ],
        "other_tables": [{"header_row": 0, "n_rows": 2, "role": "summary of the main table"}],
        "grain": "one row per order", "key": ["order_id"], "kind": "transactional", "layout": "tidy",
        "target_candidates": [], "flags": ["multiple_tables"], "split": "holdout",
    }


@case
def duplicate_rows(rng):
    name = "32_duplicate_rows.csv"
    rows = []
    for i in range(60):
        rows.append([f"ORD-{i + 1:04d}", rng.choice(CITIES), rng.randint(1, 12), f"{rng.uniform(50, 5000):.2f}"])
    for src, pos in zip(rng.sample(range(60), 4), sorted(rng.sample(range(1, 64), 4))):
        rows.insert(pos, list(rows[src]))
    write_bytes(name, delimited_text([["order_id", "city", "items", "amount"]] + rows).encode("utf-8"))
    return {
        "name": name, "trap": "4 rows are exact copies of other rows (a double export). order_id is the key only once they're removed.",
        "format": "delimited", "encoding": "utf-8", "dialect": dialect(), "table": table(64),
        "columns": [
            col("order_id", "string", "id"),
            col("city", "string", "geo"),
            col("items", "integer", "count"),
            col("amount", "float", "currency"),
        ],
        "duplicate_rows": 4,
        "grain": "one row per order (after removing exact duplicates)", "key": ["order_id"],
        "kind": "transactional", "layout": "tidy", "target_candidates": [], "flags": ["duplicate_rows"],
    }


# ---------- build ----------

def write_cases_md(expected):
    out = ["# Stage 0 test cases", "",
           "Generated by `build_cases.py`. Each file hides a known trap; the correct answers are in `expected/`.",
           "Real files are listed in `expected_real/` and read from where they already are on this machine.", "",
           "**dev** cases are for building and tuning. **holdout** cases are not looked at while building;",
           "they are run once, at the end of Part 1, to check we didn't just fit the dev cases.", "",
           "| File | Use | Trap | Flags Stage 0 should raise |", "|---|---|---|---|"]
    for e in expected:
        out.append(f"| `{e['name']}` | {e['split']} | {e['trap']} | {', '.join(e['flags']) or '—'} |")
    (FILES.parent / "CASES.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    FILES.mkdir(exist_ok=True)
    EXPECTED.mkdir(exist_ok=True)
    expected = []
    for i, build in enumerate(CASES):
        exp = build(random.Random(SEED + i))
        exp.setdefault("split", "dev")
        (EXPECTED / f"{exp['name']}.json").write_text(json.dumps(exp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        expected.append(exp)
    write_cases_md(expected)
    print(f"built {len(expected)} cases in {FILES}")


if __name__ == "__main__":
    main()
