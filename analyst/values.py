"""Reading one written value as what it means: numbers (any grouping, currency, percent, unit),
dates, times and yes/no. Used by cleaning (Part 2, Step 3); the unit list is shared with Part 1.

Every function returns None when the text can't be read with confidence, rather than guessing.
"""
from __future__ import annotations

import datetime as dt
import re

from .columns import DATE_FORMATS, DATETIME_FORMATS

CURRENCIES = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "rupees": "INR", "rupee": "INR",
              "$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "euro": "EUR", "£": "GBP", "gbp": "GBP"}
# Units written after a number. Only these count: an unknown word after a number is not a unit.
UNITS = {"kg", "g", "gm", "gms", "mg", "lb", "lbs", "oz", "t", "km", "m", "cm", "mm", "mi", "ft", "in", "l", "ltr",
         "ml", "sqft", "sq ft", "sq m", "sqm", "acre", "acres", "ha", "hrs", "hr", "h", "min", "mins", "sec", "s",
         "days", "yrs", "years", "pcs", "nos", "units", "kwh", "w", "kw", "mw", "°c", "c", "mbps", "gb", "mb",
         "sqyrd", "sq yd", "sqyd", "hectare", "cent", "ground", "marla", "kanal", "bigha", "biswa", "biswa2",
         "aankadam", "guntha"}
# Spelled-out units are the same unit ('12.0 ounce' and '12.0 oz.' in one column are both oz).
UNIT_SYNONYMS = {"ounce": "oz", "ounces": "oz", "fl oz": "oz", "kilogram": "kg", "kilograms": "kg", "kgs": "kg",
                 "gram": "g", "grams": "g", "litre": "l", "litres": "l", "liter": "l", "liters": "l", "ltrs": "l",
                 "millilitre": "ml", "milliliter": "ml", "pound": "lb", "pounds": "lb", "inch": "in", "inches": "in",
                 "metre": "m", "metres": "m", "meter": "m", "meters": "m", "kilometre": "km", "kilometer": "km",
                 "centimetre": "cm", "centimeter": "cm", "hour": "hr", "hours": "hr", "minute": "min",
                 "minutes": "min", "second": "sec", "seconds": "sec", "piece": "pcs", "pieces": "pcs",
                 "sq ft": "sqft", "sq. ft.": "sqft", "sq.ft.": "sqft", "sq.ft": "sqft", "square feet": "sqft",
                 "sq m": "sqm", "sq. m.": "sqm", "square metres": "sqm", "square meters": "sqm",
                 "sq yd": "sqyrd", "sqyd": "sqyrd", "sq. yd.": "sqyrd", "square yards": "sqyrd", "acres": "acre",
                 "hectares": "ha", "hectare": "ha", "cents": "cent", "grounds": "ground", "kanals": "kanal",
                 "marlas": "marla", "bighas": "bigha"}
# A unit -> (what it measures, how many of the base unit it is). Only units with one fixed size: a marla,
# kanal or bigha differs from state to state, so a value in one is never converted.
UNIT_FACTORS = {"sqft": ("area", 1.0), "sqyrd": ("area", 9.0), "sqm": ("area", 10.763910417), "acre": ("area", 43560.0),
                "ha": ("area", 107639.10417), "cent": ("area", 435.6), "ground": ("area", 2400.0), "guntha": ("area", 1089.0),
                "kg": ("mass", 1000.0), "g": ("mass", 1.0), "gm": ("mass", 1.0), "gms": ("mass", 1.0), "mg": ("mass", 0.001),
                "lb": ("mass", 453.59237), "lbs": ("mass", 453.59237), "oz": ("mass", 28.349523125),
                "km": ("length", 1000.0), "m": ("length", 1.0), "cm": ("length", 0.01), "mm": ("length", 0.001),
                "mi": ("length", 1609.344), "ft": ("length", 0.3048), "in": ("length", 0.0254),
                "l": ("volume", 1000.0), "ltr": ("volume", 1000.0), "ml": ("volume", 1.0)}
REGIONAL_UNITS = {"marla", "kanal", "bigha", "biswa", "biswa2", "aankadam"}
# Words that scale a number: '42 Lac' is 42,00,000; '1.2 Cr' is 1,20,00,000.
SCALES = {"lac": 10**5, "lacs": 10**5, "lakh": 10**5, "lakhs": 10**5, "cr": 10**7, "crore": 10**7, "crores": 10**7,
          "thousand": 10**3, "k": 10**3, "mn": 10**6, "million": 10**6, "bn": 10**9, "billion": 10**9}
_SCALE = re.compile(r"\s*(" + "|".join(sorted(SCALES, key=len, reverse=True)) + r")\.?$", re.I)
# '> 10', '10+', 'more than 10': an open-ended value, read as its bound.
_OPEN = re.compile(r"^(>=?|≥|<=?|≤|more than|over|above|at least|less than|under|below|up ?to)\s*(.+?)$|^(.+?)\s*\+$", re.I)


def convert_unit(value, unit: str, to: str):
    """value in unit -> value in to, or None when the two measure different things or a size isn't fixed."""
    a, b = UNIT_FACTORS.get(unit), UNIT_FACTORS.get(to)
    if a is None or b is None or a[0] != b[0]:
        return None
    return value * a[1] / b[1]


def parse_open(text: str, decimal: str | None = None):
    """'> 10' -> (10, None, True, '>'); '10+' -> (10, None, True, '+'). None when not an open-ended number."""
    if len(str(text)) > MAX_NUMBER_TEXT:
        return None
    m = _OPEN.match(str(text).strip())
    if not m:
        return None
    sign, body = (m.group(1), m.group(2)) if m.group(1) else ("+", m.group(3))
    got = parse_number(body, decimal)
    return None if got is None else (*got, sign.lower())
_UNIT_WORDS = "|".join(sorted((re.escape(u) for u in UNITS | set(UNIT_SYNONYMS)), key=len, reverse=True))
NUMBER_UNIT = re.compile(rf"[-+]?[\d.,]*\d\s*({_UNIT_WORDS})\.?", re.I)

_PREFIX = re.compile(r"^(₹|rs\.?|inr|\$|usd|€|eur|£|gbp)\s*", re.I)
_SUFFIX = re.compile(rf"\s*(₹|€|\$|£|%|inr|eur|usd|gbp|rupees|{_UNIT_WORDS})\.?$", re.I)
_DIGITS = re.compile(r"\d[\d.,]*")
_RECEIPT_DASH = re.compile(r"\s*/-$")
_WESTERN = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+")
_INDIAN = re.compile(r"[1-9]\d?(?:,\d{2})*,\d{3}")
_EUROPEAN = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+")  # a group never starts with 0


MAX_NUMBER_TEXT = 40                                     # '₹ 1,23,45,678.50 crore' is 23 characters


def parse_number(text: str, decimal: str | None = None):
    """'₹1,23,456.50' -> (123456.5, 'INR', False); '12.5%' -> (12.5, '%', False); '1.234,56 €' ->
    (1234.56, 'EUR', False); '1200' -> (1200, None, True). The last item says the text was a whole
    number. decimal is the file's decimal mark when known. None when it isn't plainly a number."""
    s = str(text).strip()
    if not s or len(s) > MAX_NUMBER_TEXT or not any(ch.isdigit() for ch in s):
        return None                                      # a sentence is not a number: skip the patterns
    negative = False
    if s.startswith("(") and s.endswith(")"):          # accounting: (1,200) is -1200
        negative, s = True, s[1:-1].strip()
    unit = None
    m = _PREFIX.match(s)
    if m:
        unit, s = CURRENCIES[m.group(1).lower()], s[m.end():]
    s = _RECEIPT_DASH.sub("", s)                          # '12,000/-' (Indian receipts)
    scale = 1
    m = _SCALE.search(s)
    if m and m.start() > 0:                              # '42 Lac', '1.2 Cr', '₹ 3.5 lakh'
        scale, s = SCALES[m.group(1).lower()], s[:m.start()]
        m2 = _SUFFIX.search(s)                           # '42 Lac INR' never happens; '₹42 Lac' did above
        if m2 and m2.start() > 0 and CURRENCIES.get(m2.group(1).lower()):
            unit, s = CURRENCIES[m2.group(1).lower()], s[:m2.start()]
    m = _SUFFIX.search(s) if scale == 1 else None
    if m and m.start() > 0:
        word = m.group(1).lower()
        found = CURRENCIES.get(word) or ("%" if word == "%" else UNIT_SYNONYMS.get(word, word))
        if unit and found != unit:
            return None                                   # '₹12 kg': two units, not a plain number
        unit, s = found, s[:m.start()]
    s = s.strip()
    if s and s[0] in "+-":                               # ('' in '+-' is True: check s first)
        negative ^= s[0] == "-"
        s = s[1:].strip()
    if not _DIGITS.fullmatch(s):
        return None
    dec = _decimal_mark(s, decimal)
    if dec is None:
        return None
    group = "," if dec == "." else "."
    whole, _, frac = s.partition(dec) if dec in s else (s, "", "")
    if dec in frac or (group in whole and not (_WESTERN.fullmatch(whole) or _INDIAN.fullmatch(whole)
                                                 or (group == "." and _EUROPEAN.fullmatch(whole)))):
        return None
    if group in frac:
        return None
    digits = whole.replace(group, "")
    if not digits.isdigit() or (frac and not frac.isdigit()):
        return None
    is_whole = not frac
    value = int(digits) if is_whole else float(f"{digits}.{frac}")
    if scale != 1:                                       # exact: 1.42 Cr is 14,200,000, not 14,199,999.99
        from decimal import Decimal
        exact = Decimal(f"{digits}.{frac}" if frac else digits) * scale
        is_whole = exact == exact.to_integral_value()
        value = int(exact) if is_whole else float(exact)
    return (-value if negative else value), unit, is_whole


def _decimal_mark(s: str, decimal: str | None) -> str | None:
    """Which mark is the decimal point in '1,234.5', '1.234,5', '1,23,456', '12,5'. None if unclear."""
    has_c, has_d = "," in s, "." in s
    if has_c and has_d:
        return "," if s.rfind(",") > s.rfind(".") else "."
    if has_c:
        if decimal == ",":
            return ","
        if _WESTERN.fullmatch(s) or _INDIAN.fullmatch(s):
            return "."                                   # the commas group thousands
        return None                                      # '12,5' in a dot-decimal file: unclear
    if has_d:
        if decimal == "," and _EUROPEAN.fullmatch(s):
            return ","                                   # '1.234' in a comma-decimal file is 1234
        return "." if s.count(".") == 1 else ("," if _EUROPEAN.fullmatch(s) else None)
    return "."


# ---------------------------------------------------------------- dates and times

_MONTH_FIRST = {"%m-%d-%Y", "%m/%d/%Y", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M:%S %p"}
_DAY_FIRST = {"%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M",
              "%d.%m.%Y %H:%M"}
_NUMERIC_DM = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}")


def date_order(values) -> str | None:
    """'day first' if some value can only be day-first (13/04/2025), 'month first' if some can only be
    month-first (04/13/2025), None if the values don't say (or say both)."""
    day = month = False
    for v in values:
        m = _NUMERIC_DM.match(str(v).strip())
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            day |= a > 12 >= b
            month |= b > 12 >= a
    return "day first" if day and not month else "month first" if month and not day else None


def date_formats(order: str | None) -> list[str]:
    """Every known date and date-time format, without the ones that read day and month the other way."""
    drop = _MONTH_FIRST if order != "month first" else _DAY_FIRST
    return [f for f in DATETIME_FORMATS + DATE_FORMATS if f not in drop]


def parse_date(text: str, formats: list[str]):
    """The first format that reads the whole text. A date-time at midnight is still a date-time
    when its format has a time; a date format gives a date."""
    s = str(text).strip()
    for f in formats:
        try:
            value = dt.datetime.strptime(s, f)
        except ValueError:
            continue
        if value.tzinfo is not None:
            value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
        return value if ("%H" in f or "%I" in f) else value.date()
    return None


_TIME = re.compile(r"(\d{1,2})[:.](\d{2})(?::(\d{2}))?\s*(?:([ap])\.?\s*m\.?)?", re.I)


def parse_time(text: str):
    """'2:30 p.m.' -> 14:30; '14:30' -> 14:30; '12:05 a.m.' -> 00:05. None if not a time of day."""
    m = _TIME.fullmatch(str(text).strip())
    if not m:
        return None
    h, mi, sec, ap = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4)
    if ap:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ap.lower() == "p" else 0)
    if h > 23 or mi > 59 or sec > 59:
        return None
    return dt.time(h, mi, sec)


# ---------------------------------------------------------------- yes / no

YES = {"yes", "y", "true", "t", "1", "haan", "ha"}
NO = {"no", "n", "false", "f", "0", "nahi", "nahin"}


def parse_bool(text: str):
    s = str(text).strip().lower()
    return True if s in YES else False if s in NO else None
