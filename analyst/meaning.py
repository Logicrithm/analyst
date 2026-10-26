"""Part 1, Step 3b: what each column means, from a small fixed list of labels.

    cols = profile_columns(res)       # Step 3a: storage types, missing codes
    label_columns(res, cols)          # fills col.semantic, col.levels, col.semantic_evidence

Rules, from the research (docs/research/notes/column_types.md):
- A small closed list of labels, each with a clear definition. Open-ended labelling is
  where every method, including AI, falls apart.
- Values decide; a column name only supports. "product_name" and "Bank Name" are not
  people; 10-digit integers are not phone numbers; a 0-5 count is not a rating.
- Checks that can be proven are used as proof: Aadhaar numbers must pass the Verhoeff
  checksum, PAN numbers must follow the letter pattern.
- Every label records why it was chosen, and rules run in a fixed order: the first
  that holds wins.
"""
from __future__ import annotations

import html
import re
from collections import Counter

from analyst.columns import DATE_FORMATS, DATETIME_FORMATS, _as_float, _date_format, looks_like_dates
from analyst.places import place_codes, place_names
from analyst.values import NUMBER_UNIT as _NUMBER_UNIT
from analyst.values import _SCALE as _SCALE_WORD
from analyst.values import parse_number
from analyst.vocab import CATEGORY_WORDS, GIVEN_NAMES, ORDERED_SCALES, YES_NO

_PLAIN_NUM = re.compile(r"[-+]?\d+(\.\d+)?")

LABELS = ["id", "measure", "count", "currency", "percentage", "nominal", "ordinal", "boolean", "date",
          "datetime", "time", "text", "geo", "pii_name", "pii_email", "pii_phone", "pii_aadhaar", "pii_pan"]
PII = {"pii_name", "pii_email", "pii_phone", "pii_aadhaar", "pii_pan"}

# ---------- header words ----------

# An id word counts only as the last word of a header ("order_id", "invoice_no"); in the
# middle it describes something else ("LOC_CODE_AND_COMMENT" counts lines of code).
_ID_WORDS = {"id", "code", "no", "number", "key", "sku", "ref", "reference", "uuid", "guid", "serial"}
# Units say a number is a measurement, never a coded category ("tenure_months" = 12, 24, 36).
_UNIT_WORDS = {"months", "month", "days", "day", "years", "yrs", "hours", "hrs", "minutes", "mins", "seconds",
               "secs", "mm", "cm", "km", "kg", "gm", "lbs", "sqft", "ft", "inches", "litres", "liters", "ml",
               "kwh", "mw", "age", "weight", "height", "length", "width", "distance", "speed", "temperature",
               "temp", "duration", "score"}
_CATEGORY_WORDS = {"type", "category", "class", "group", "status", "segment", "kind", "mode", "gender", "sex"}
_GEO_WORDS = {"city", "state", "district", "country", "region", "pincode", "pin", "zip", "zipcode", "postcode",
              "postal", "location", "place", "town", "village", "taluk", "tehsil", "province", "county",
              "latitude", "longitude", "lat", "lon", "lng", "शहर", "राज्य", "जिला", "गाँव", "गांव", "पिनकोड"}
_MONEY_WORDS = {"amount", "amt", "price", "cost", "salary", "income", "revenue", "sales", "spend", "spending",
                "balance", "fee", "fees", "fare", "payment", "paid", "principal", "budget", "profit", "loss",
                "mrp", "value", "wage", "wages", "rent", "emi", "rs", "inr", "usd", "eur", "₹", "$", "€",
                "comp", "compensation", "bonus", "bonuses", "commission", "allowance", "incentive", "stipend"}
_PCT_WORDS = {"pct", "percent", "percentage", "%"}
_COUNT_WORDS = {"count", "qty", "quantity", "units", "unit", "items", "sessions", "visits", "footfall", "size",
                "employees", "students", "children", "members", "appeared", "pieces", "orders", "tickets",
                "headcount", "n", "votes", "cases", "case", "death", "confirmed", "cured", "recovered", "deaths", "births", "clicks", "views", "likes", "downloads",
                "calls", "trips", "arrivals", "departures"}
_RATING_WORDS = {"rating", "ratings", "stars", "grade", "level", "rank", "tier", "class"}
# Words that make text values ordered. Not "class": in prepared datasets that is usually
# the target label, with no order.
_ORDER_HEADER_WORDS = {"stage", "level", "grade", "phase", "tier", "rank", "severity", "priority"}
_PERSON_WORDS = {"name", "fullname", "firstname", "lastname", "surname", "person", "customer", "cust",
                 "employee", "passenger", "patient", "student", "applicant", "author", "contact", "owner",
                 "full", "first", "last", "candidate", "member", "nominee", "holder", "beneficiary"}
_NOT_PERSON = {"product", "item", "bank", "company", "org", "organisation", "organization", "branch", "file",
               "sheet", "brand", "station", "merchant", "supplier", "vendor", "city", "state", "district",
               "country", "region", "street", "place", "school", "hospital", "college", "department", "category",
               "type", "model", "app", "host", "domain", "project", "store", "shop", "event", "team", "field",
               "column", "table", "book", "title", "movie", "song", "album", "hotel", "restaurant", "business"}
_PHONE_WORDS = {"phone", "mobile", "tel", "telephone", "contact", "fax", "cell", "whatsapp"}
_YEAR_WORDS = {"year", "yr", "fy", "yyyy"}


def _last_word(name: str) -> str:
    """'PassengerId' -> 'id'; 'Sr. No.' -> 'no'; 'LOC_CODE_AND_COMMENT' -> 'comment'."""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    parts = [w.lower() for w in re.split(r"[^0-9A-Za-z]+", s) if w]
    return parts[-1] if parts else ""


def header_words(name: str) -> set[str]:
    """'PassengerId' -> {'passenger', 'id'}; 'Amt (Rs.)' -> {'amt', 'rs'}; keeps ₹, $, % and Hindi words."""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    words = {w.lower() for w in re.split(r"[^0-9A-Za-zऀ-ॿ₹$€%]+", s) if w}
    words |= {ch for ch in s if ch in "₹$€%"}
    if re.search(r"(number|no\.?|num)\s+of", s, re.I):
        words.add("count")  # "number of employees" counts things; it is not an id
        words -= {"number", "no", "num"}
    return words


# ---------- value tests ----------

_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
_PAN = re.compile(r"^[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]$")
_PHONE = re.compile(r"^(\+?\d{1,3}[\s.-]?)?\(?\d{2,5}\)?([\s.-]?\d{2,5}){1,3}$")
_NAME_TOKEN = re.compile(r"^[A-Z][a-zA-Z'.-]*,?$|^[A-Z]\.?$|^(mr|mrs|ms|dr|shri|smt)\.?$", re.I)
_TIME_OF_DAY = re.compile(r"^[0-2]?[0-9]:[0-5][0-9](:[0-5][0-9])?[ ]?([AaPp][.]?[Mm][.]?)?$")
_CURRENCY_VALUE = re.compile(r"^\s*(₹|rs\.?|inr|\$|€|£|usd|eur)\s*[\d,.]+|[\d,.]+\s*(₹|€|£)\s*$", re.I)

# Verhoeff checksum tables (Aadhaar)
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_valid(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def _aadhaar(v: str) -> bool:
    d = re.sub(r"[\s-]", "", v)
    return len(d) == 12 and d.isdigit() and d[0] in "23456789" and verhoeff_valid(d)


def _phone(v: str) -> bool:
    """Phone numbers the world over: 7-15 digits, written with the usual +, spaces,
    brackets, dots or dashes ('(916) 947-4305', '+33 (0)3 80 26 21 30')."""
    s = v.strip()
    if len(s) > 24:                      # '+33 (0)3 80 26 21 30' is 20: a longer text is not a phone number
        return False
    digits = re.sub(r"[^0-9]", "", s)
    return 7 <= len(digits) <= 15 and bool(re.fullmatch(r"[+(]?[0-9][0-9 ()./-]*[0-9]", s))


def _code_checksum(v: str) -> bool:
    """ISBN-10, ISBN-13 / EAN-13 or UPC-12: identifiers whose last digit is a checksum,
    so passing it is proof ('9781505562767'; also when stored as 9781505562767.0)."""
    s = v.strip()
    if s.endswith(".0"):
        s = s[:-2]
    s = s.replace("-", "")
    if len(s) == 10 and s[:9].isdigit() and (s[9].isdigit() or s[9] in "Xx"):
        total = sum((10 - i) * int(ch) for i, ch in enumerate(s[:9])) + (10 if s[9] in "Xx" else int(s[9]))
        return total % 11 == 0
    if len(s) in (12, 13) and s.isdigit():
        digits = [int(ch) for ch in s.zfill(13)]
        return (sum(d * (3 if k % 2 else 1) for k, d in enumerate(digits[:12])) + digits[12]) % 10 == 0
    return False


def _person_name(v: str) -> bool:
    if len(v) > 60:
        return False  # names are short; long text is something else
    tokens = v.replace(",", ", ").split()
    return 2 <= len(tokens) <= 6 and all(_NAME_TOKEN.match(t) for t in tokens)


def _has_given_name(v: str) -> bool:
    if len(v) > 60:
        return False
    return any(t.strip(",.").lower() in GIVEN_NAMES for t in v.split())


def _share(values, test) -> float:
    return sum(1 for v in values if test(v)) / len(values) if values else 0.0


# ---------- the labeller ----------

def label_columns(res, cols) -> None:
    """Set .semantic, .levels and .semantic_evidence on each ColumnInfo from Step 3a."""
    frame = res.frame
    for col in cols:
        if col.name not in frame.columns:
            continue
        s = frame[col.name].astype("string").str.strip()
        # Empty cells are missing whatever 3a recorded (an Excel number column with blank
        # section rows has no missing *code*, but its blank cells must not be read as values).
        skip = set(col.missing_tokens) | {""}
        values = [v for v in s.dropna().tolist() if v not in skip]
        try:
            label, why, levels = _label(col, values)
        except Exception as exc:  # one odd column must not stop the others
            label, why, levels = "text", f"could not be labelled ({type(exc).__name__}: {exc})", None
        col.semantic, col.semantic_evidence, col.levels = label, why, levels
        if label in PII:
            col.flags.add("pii_present")
        if label in ("nominal", "ordinal") and col.storage == "integer":
            col.flags.add("numeric_coded_category")
        if label == "ordinal" and col.storage == "string":
            col.flags.add("confirm_ordinal_order")


def _effective_storage(col, values):
    """Meaning follows what the values are, even when they are stored as text: '12'
    in an Excel text cell is still a quantity, and dates written three ways are
    still dates. Step 3a's storage type is left as it is."""
    if col.storage != "string" or not values:
        return col.storage
    distinct = list(dict.fromkeys(values))
    nums = [_as_float(v, ".", None) for v in distinct]
    if all(x is not None for x in nums):
        return "integer" if all(x.is_integer() and "." not in v for x, v in zip(nums, distinct)) else "float"
    covered = set()
    for fmt in (DATE_FORMATS + DATETIME_FORMATS) if looks_like_dates(distinct) else []:
        _, ok = _date_format([v for v in distinct if v not in covered], [fmt], check_shape=False)
        covered |= ok
    if len(covered) >= 0.9 * len(distinct):
        return "date"
    return "string"


def _label(col, values):
    words = header_words(col.name)
    storage = _effective_storage(col, values)
    distinct = list(dict.fromkeys(values))
    low = {v.lower() for v in distinct}
    n, nd = len(values), len(distinct)
    # Pattern shares (emails, phones, names...) are measured on up to 5,000 distinct values:
    # the same answer for any real column, without testing 138,000 payment references.
    sample = distinct[:5000]
    rows_sample = values[:20000]

    def share_either(test):
        # One-off typos (334793870x) are each a distinct value, so they weigh far more among
        # distinct values than among rows. Take the better of the two views.
        return max(_share(sample, test), _share(rows_sample, test))
    numeric = storage in ("integer", "float")

    if storage in ("date", "datetime"):
        native = any(e.startswith("the file stores this column as") for e in col.evidence)
        how = (f"({col.date_format})" if col.date_format else "(stored as dates by the file)" if native
               else "(written as text, in one or more formats)")
        return storage, f"the values are {storage}s {how}", None
    if not values:
        return ("measure" if numeric else "text"), "no values to judge; default", None

    # yes/no: a boolean type, or exactly two values from a yes/no pair
    if storage == "boolean" or (nd == 2 and any(low == pair for pair in YES_NO)):
        return "boolean", f"two values: {sorted(distinct)}", None

    if storage == "integer" and words & _YEAR_WORDS and all(1800 <= int(v) <= 2100 for v in distinct):
        return "date", "a year column (header word and values 1800-2100)", None
    if storage == "string" and words & _YEAR_WORDS:
        years = [v for v in values if re.fullmatch(r"(18|19|20)[0-9]{2}", v)]
        if len(years) >= 0.9 * n:
            others = sorted({v for v in values if v not in set(years)})[:3]
            return "date", f"a year column: {len(years) / n:.0%} of values are years (others: {others})", None
    if storage == "string" and share_either(lambda v: bool(_TIME_OF_DAY.match(v))) >= 0.9:
        return "time", "times of day (like 7:10 a.m. or 14:30)", None

    if storage == "string":
        # Web pages hide addresses from spam robots as HTML codes: info&#64;x.com is info@x.com.
        if _share(sample, lambda v: bool(_EMAIL.match(html.unescape(v)))) >= 0.9:
            return "pii_email", "values are email addresses", None
        if _share(sample, _aadhaar) >= 0.9:
            return "pii_aadhaar", "12-digit numbers that pass the Aadhaar (Verhoeff) checksum", None
        if _share(sample, lambda v: bool(_PAN.match(v))) >= 0.9:
            return "pii_pan", "values follow the PAN pattern (5 letters, 4 digits, 1 letter)", None
        phones = share_either(_phone)
        formatted = _share(sample, lambda v: bool(re.search(r"[+\s().-]", v)))
        # A 'phone' header earns some slack for typos in real data; without it the shape must be clear.
        if (phones >= 0.8 and words & _PHONE_WORDS) or (phones >= 0.9 and formatted >= 0.3):
            return "pii_phone", f"{phones:.0%} have phone-number shapes (7-15 digits with +, spaces or dashes)", None
        persons = _share(sample, _person_name)
        given = _share(sample, _has_given_name)
        person_header = bool(words & _PERSON_WORDS) and not (words & _NOT_PERSON)
        # A bare "name" header is ambiguous (hospitals, banks, products have names too): it needs
        # a person word beside it ("full name", "candidate") or common given names in the values.
        person_word = bool((words - {"name"}) & _PERSON_WORDS)
        if (persons >= 0.7 and person_header and (person_word or given >= 0.3)) or (persons >= 0.8 and given >= 0.3):
            return "pii_name", (f"{persons:.0%} look like people's names, {given:.0%} contain a common given name"
                                + ("; the header says so" if person_header else "")), None

    # geography: header words, or values that are known places
    if words & _GEO_WORDS and not numeric or words & {"pincode", "pin", "zip", "zipcode", "postcode", "postal"}:
        return "geo", f"the header names a place ({sorted(words & _GEO_WORDS)})", None
    if storage == "string":
        names, codes = place_names(), place_codes()
        places = _share(sample, lambda v: v.lower() in names and v.lower() not in CATEGORY_WORDS)
        if places >= 0.6:
            return "geo", f"{places:.0%} of the values are known places (countries, states, cities)", None
        # Short codes (TX, QLD, IN, USA) are easy to mistake, so they need several values and nearly all known.
        coded = _share(sample, lambda v: 2 <= len(v) <= 3 and v.isalpha() and v.lower() in codes)
        if nd >= 3 and coded >= 0.8:
            return "geo", f"{coded:.0%} of the values are country or state codes", None

    if words & _PCT_WORDS or (storage == "string" and _share(sample, lambda v: v.strip().endswith("%")) >= 0.3):
        return "percentage", "the header or the values say percent", None
    money_values = _share(sample, lambda v: bool(_CURRENCY_VALUE.search(v)))
    if (numeric and words & _MONEY_WORDS) or money_values >= 0.3:
        return "currency", ("the header names money" if words & _MONEY_WORDS else
                            f"{money_values:.0%} of values carry a currency sign"), None

    # ordered text scales
    if storage == "string":
        for scale in ORDERED_SCALES:
            if nd >= 3 and low <= set(scale):
                levels = [next(v for v in distinct if v.lower() == item) for item in scale if item in low]
                return "ordinal", f"every value is on the scale {scale}", levels
        # A header that names an order ('Crop_Growth_Stage', 'education level') over a few repeating
        # words: ordered, but no known scale gives the order, so Step 5 asks for it.
        said = words & _ORDER_HEADER_WORDS
        if said and 3 <= nd <= 10 and n >= 2 * nd and not any(any(ch.isdigit() for ch in v) for v in distinct):
            return "ordinal", f"the header word {sorted(said)[0]!r} says the values are ordered; the order must be asked", None

    # categories written as numbers, ratings, ids
    small = nd <= 20 and (nd <= 0.2 * n or nd <= 10)
    if storage == "integer" and small and words & _RATING_WORDS and all(0 <= int(v) <= 10 for v in distinct):
        return "ordinal", f"a rating/level header over {nd} small whole numbers", sorted(int(v) for v in distinct)
    if storage == "integer" and small and words & _CATEGORY_WORDS:
        return "nominal", f"a category header over {nd} code numbers", None
    if _share(sample, _code_checksum) >= 0.8:
        return "id", "book/product codes that pass the ISBN/EAN/UPC checksum", None
    last = _last_word(col.name)
    if last in _ID_WORDS and not words & _COUNT_WORDS and storage in ("string", "integer"):
        return "id", f"the header ends in an identifier word ({last!r})", None
    if storage == "integer" and nd == n and n >= 10:
        nums = sorted(int(v) for v in distinct)
        if nums[-1] - nums[0] == n - 1:
            return "id", "unique whole numbers counting up one by one", None
    if storage == "string" and n >= 10 and "leading_zeros" not in col.flags:
        # Numbers written with symbols ('₹19,875.46' among plain amounts) are quantities, however
        # unique: a value with a fraction or a currency is never an identifier (Part 2 exam, h1).
        read = [parse_number(v) for v in sample]
        ok = [r for r in read if r is not None]
        if ok and len(ok) >= 0.95 * len(sample):
            units = {u for _, u, _ in ok if u}
            fractions = sum(1 for _, _, whole in ok if not whole)
            scaled = sum(1 for v in sample if _SCALE_WORD.search(v.strip()))    # '85 Lac', '1.2 Cr': amounts
            if units or fractions >= 0.5 * len(ok) or scaled >= 0.5 * len(ok):
                if units & {"INR", "USD", "EUR", "GBP"} or words & _MONEY_WORDS:
                    return "currency", f"{len(ok)}/{len(sample)} values are amounts once ₹, Rs., $ or grouping is removed", None
                if units == {"%"} or words & _PCT_WORDS:
                    return "percentage", "values are numbers with a % sign", None
                return "measure", f"{len(ok)}/{len(sample)} values are numbers once symbols are removed", None
            if len(ok) >= 0.99 * len(sample) and nd > 20:
                # plain numbers with one stray mark ('0#' once in 4,692 deaths): still numbers; cleaning flags the odd one
                if words & _COUNT_WORDS and min(v for v, _, _ in ok) >= 0:
                    return "count", f"{len(ok)}/{len(sample)} values are whole counts; the rest have a stray mark", None
                return "measure", f"{len(ok)}/{len(sample)} values are plain numbers; the rest have a stray mark", None
    if storage == "string" and n >= 10 and nd >= 0.9 * n and _share(
            distinct, lambda v: bool(re.search(r"\d", v)) and len(v.split()) <= 2 and len(v) <= 24) >= 0.9:
        return "id", "unique short codes containing digits", None

    if numeric:
        if storage == "integer" and words & _COUNT_WORDS and min(int(v) for v in distinct) >= 0:
            return "count", f"whole numbers >= 0 under a counting header ({sorted(words & _COUNT_WORDS)})", None
        if storage == "integer" and n >= 30:
            ints = sorted(int(v) for v in distinct)
            if set(ints) <= {-1, 0, 1} and -1 in ints:
                return "nominal", "coded -1 / 0 / 1: a count can't be negative, so these are category codes", None
            quantity_words = _COUNT_WORDS | _UNIT_WORDS | _MONEY_WORDS | _PCT_WORDS
            if 2 < nd <= 10 and nd <= 0.2 * n and not words & quantity_words:
                return "nominal", (f"only {nd} different whole numbers across {n} rows and no counting or unit word "
                                   "in the header: most likely category codes (could be a small count: confirm)"), None
        return "measure", "numbers with no sign of a count, money, percent, code or id", None

    # text: long or wordy values; nominal: a small set of repeated labels
    avg_words = sum(len(v.split()) for v in distinct) / nd
    # A number followed by a unit ('24.9 kg', '12.0 oz.', '5 pcs') is a measurement, whatever the header.
    # Shares of rows, not of spellings: beers has 25 spellings of its can sizes, 8 of them with a
    # product name after the unit, but those 8 are 6% of the rows (Part 2 exam).
    with_unit = _share(rows_sample, lambda v: bool(_NUMBER_UNIT.fullmatch(v.strip())))
    number_or_unit = _share(rows_sample, lambda v: bool(_NUMBER_UNIT.fullmatch(v.strip()) or _PLAIN_NUM.fullmatch(v.strip())))
    if with_unit >= 0.3 and number_or_unit >= 0.9:   # '24.9 kg' and '3.0' in one column: still weights
        unit = Counter(_NUMBER_UNIT.fullmatch(v.strip()).group(1).lower().rstrip(".") for v in sample
                       if _NUMBER_UNIT.fullmatch(v.strip())).most_common(1)[0][0]
        return "measure", f"{with_unit:.0%} are numbers with a unit ({unit!r})", None
    # Short codes with digits that mostly differ row to row ('A/5 21171', 'PC 17599', 'C85') are
    # references, not prose, however many there are.
    codey = _share(sample, lambda v: any(ch.isdigit() for ch in v) and len(v.split()) <= 2 and len(v) <= 20)
    if codey >= 0.8 and nd > 50 and nd > 0.5 * n:
        return "id", f"{codey:.0%} are short codes with digits, mostly different per row: reference codes", None
    # Free text is wordy AND mostly different from row to row. Wordy labels that repeat
    # thousands of times ("Indian National Congress") are categories.
    if (avg_words >= 3 and nd > 0.1 * n) or (nd > 50 and nd > 0.5 * n) or avg_words >= 8:
        return "text", f"free text (about {avg_words:.1f} words per value, {nd} distinct in {n} rows)", None
    return "nominal", f"{nd} distinct labels repeated across {n} rows", None
