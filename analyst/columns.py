"""Part 1, Step 3a: the storage type of every column, and its missing-value codes.

    from analyst.read import read_file
    from analyst.columns import profile_columns
    cols = profile_columns(read_file("data.csv"))
    cols[0].name, cols[0].storage, cols[0].missing_tokens, cols[0].evidence

Rules from the research (docs/research/notes/column_types.md):
- Find missing-value codes first, then type what is left. That, not a better parser,
  is why the probabilistic method (ptype) beat heuristic tools: 93% vs 61-90%.
- Look at the whole column. A value that breaks the type at row 23,488 is invisible
  to tools that sample the top.
- Never inherit a library's loose cut-off (AutoGluon accepts a date column when 20% of
  values parse). A column gets a type only if every non-missing value fits it; otherwise
  it stays text and the evidence says what didn't fit.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

import pandas as pd

LATE_ROW = 20_480  # matches the reader: problems after this row are "late"

# Always a missing value, whatever the column holds.
STRONG_NULLS = {"", "null", "nan", "#n/a", "n/a", "#null!", "nil", "<na>"}
# Missing only in a column whose other values are numbers or dates: "NA" is also
# North America and "None" a real answer ("Allergies: None") in a text column.
# Punctuation-only codes ("?", "-") are missing in any column.
WEAK_NULLS = {"na", "none", "?", "-", "--", "---", ".", "n.a.", "n/a."}

DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d",
                "%Y%m%d", "%Y-%m", "%b-%Y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d %B %Y", "%B %d, %Y",
                "%b %d, %Y", "%b. %d, %Y"]
DATETIME_FORMATS = ["%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%d %H:%M:%S",
                    "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M%z", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M",
                    "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
                    "%m/%d/%Y %I:%M:%S %p", "%d-%m-%Y %H:%M", "%d.%m.%Y %H:%M"]
# Month-first formats that read the same text as a day-first one when every day is <= 12.
_SWAPPED = {"%m-%d-%Y": "%d-%m-%Y", "%m/%d/%Y": "%d/%m/%Y", "%m/%d/%Y %H:%M": "%d/%m/%Y %H:%M"}
_SENTINEL_NUMBER = re.compile(r"^-?9{2,}(\.0+)?$|^-1(\.0+)?$")
_INT = re.compile(r"^[+-]?\d+$")
_MONEY_OR_PERCENT = re.compile(r"^\s*(₹|Rs\.?|\$|€|£)\s*|\s*(%|₹|€|£)\s*$")


@dataclass
class ColumnInfo:
    name: str
    storage: str                      # integer, float, boolean, string, date, datetime
    missing_tokens: list[str] = field(default_factory=list)
    n_values: int = 0                 # rows in the column
    n_missing: int = 0                # rows that are missing (empty, None, or a missing code)
    n_distinct: int = 0               # distinct non-missing values
    date_format: str | None = None
    flags: set[str] = field(default_factory=set)
    evidence: list[str] = field(default_factory=list)
    # Filled by Step 3b (analyst.meaning.label_columns)
    semantic: str | None = None
    semantic_evidence: str | None = None
    levels: list | None = None

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["flags"] = sorted(self.flags)
        return d


def profile_columns(res) -> list[ColumnInfo]:
    """Profile every column of a ReadResult. Uses the original typed values where the
    file has them (Excel, JSON, Parquet), and the text otherwise."""
    if res.frame is None:
        return []
    raw = res.raw if res.raw is not None else None
    d = res.dialect or {}
    out = []
    for name in res.frame.columns:
        typed = raw[name] if raw is not None and name in raw.columns else None
        try:
            out.append(_profile(str(name), res.frame[name], typed, d.get("decimal") or ".", d.get("thousands"),
                                res.format))
        except Exception as exc:  # one odd column must not stop the others; say what happened
            out.append(ColumnInfo(name=str(name), storage="string", n_values=len(res.frame),
                                  evidence=[f"could not be profiled ({type(exc).__name__}: {exc}); kept as text"]))
    _file_missing_codes(res, out)
    return out


FILE_MISSING = ("NA", "N/A", "#N/A", "NULL", "null", "None")


def _file_missing_codes(res, infos) -> None:
    """A word the whole file writes for 'no answer' (R and SQL exports write NA or NULL in every column): when it
    turns up in MIN_COLUMNS or more columns, it is a missing code in each of them, text columns too."""
    by_name = {i.name: i for i in infos}
    for tok in FILE_MISSING:
        hits = {}
        for name in res.frame.columns:
            n = int((res.frame[name].astype("string").str.strip() == tok).sum())
            if n:
                hits[str(name)] = n
        if len(hits) < 3:
            continue
        for name, n in hits.items():
            info = by_name.get(name)
            if info is None or tok in info.missing_tokens:
                continue
            if tok.lower() == "none":
                v = res.frame[name].astype("string").str.strip()
                if v.str.fullmatch(r"\d{1,2}").fillna(False).sum() >= 0.3 * (v.notna() & (v != tok)).sum():
                    info.evidence.append("'None' kept as an answer: next to small counts it means zero")
                    continue                              # children: None, 1, 2 — 'None' is zero here
            info.missing_tokens = sorted(set(info.missing_tokens) | {tok})
            info.n_missing += n
            info.n_distinct = max(0, info.n_distinct - 1)
            info.flags.add("missing_sentinel")
            info.evidence.append(f"'{tok}' is how this file writes 'no answer' ({len(hits)} columns use it)")


# ---------- one column ----------

def _profile(name, text: pd.Series, typed: pd.Series | None, decimal: str, thousands: str | None,
             source: str | None = None) -> ColumnInfo:
    info = ColumnInfo(name=name, storage="string", n_values=len(text))
    if typed is not None and _from_typed(info, typed, source):
        return info
    # Excel has real number and date cells, so a column of text cells is text even when
    # it holds digits (a correct reader returns strings). JSON has no date type, so its
    # strings may still be dates; its numbers would be JSON numbers, not strings.
    text_only = source == "xlsx" and typed is not None
    values = text.astype("string")
    absent = values.isna()  # truly absent (JSON key missing, Excel empty cell)
    stripped = values.fillna("").str.strip()
    vc = stripped[~absent].value_counts()
    counts = Counter(dict(zip(vc.index.tolist(), vc.tolist())))  # counted by pandas, not value by value

    # "?", "-" say nothing in any column; "NA" is North America in a text column,
    # so it only counts as missing in a column of numbers or dates (below).
    # A punctuation code is missing when it stands out from the column's other values
    # ("?" among Y/N); in a column of symbols ("+" and "-" class labels) it's a value.
    # "?" is the classic unknown and always missing.
    def symbol(v):
        return not any(ch.isalnum() for ch in v)
    words = any(not symbol(v) for v in counts if v.lower() not in STRONG_NULLS)
    tokens = {v for v in counts if v.lower() in STRONG_NULLS or v == "?"
              or (v in WEAK_NULLS and symbol(v) and words)}
    # 'None' next to small counts (children: None, 1, 2, 3) is an answer: zero, not a missing value.
    small = [v for v in counts if v.strip().isdigit() and int(v.strip()) <= 20]
    if small and any(v.lower() == "none" for v in tokens) and \
            sum(counts[v] for v in small) >= 0.3 * sum(counts[v] for v in counts if v not in tokens):
        kept = {v for v in tokens if v.lower() == "none"}
        tokens -= kept
        info.evidence.append(f"{sorted(kept)} kept as an answer: next to small counts it means zero")
    rest = [v for v in counts if v not in tokens]
    kind, parsed, fmt = _best_type(rest, counts, decimal, thousands)
    if text_only:
        kind, parsed, fmt = "string", set(rest), None
    parse_share = sum(counts[v] for v in parsed) / max(1, sum(counts[v] for v in rest))

    # In a column of numbers or dates, a few repeated placeholder words ("NA", "?",
    # "pending") are missing codes, not values. Anything with digits is a real value
    # in another format, which makes the column mixed, not missing.
    if kind != "string":
        failed = [v for v in rest if v not in parsed]
        placeholders = [v for v in failed if _placeholder(v)]
        n_rows = max(1, sum(counts[v] for v in rest))
        if placeholders and len(placeholders) <= 3 and sum(counts[v] for v in placeholders) < 0.5 * n_rows \
                and len(placeholders) == len(failed):
            tokens |= set(placeholders)
            first = min(int(stripped[stripped == v].index[0]) for v in placeholders)
            info.evidence.append(f"placeholder values {sorted(placeholders)} in a {kind} column; first at row {first + 1}")
            if first >= LATE_ROW:
                info.flags.add("late_type_break")
            rest = [v for v in rest if v not in placeholders]
            parse_share = 1.0
        elif failed:
            shown = sorted(failed, key=lambda v: -counts[v])[:5]
            info.evidence.append(f"{parse_share:.0%} of values read as {kind}, but {len(failed)} distinct values "
                                 f"don't, e.g. {shown}: kept as text")
            kind = "string"

    # Sentinels: a repeated number like -99 or 9999 outside the range of the others,
    # or a far-off date like 9999-12-31.
    if kind in ("integer", "float"):
        tokens |= _number_sentinels(rest, counts, decimal, thousands, info)
    if kind in ("date", "datetime") and fmt:
        tokens |= _date_sentinels(rest, counts, fmt, info)
    rest = [v for v in rest if v not in tokens]

    if kind in ("date", "datetime") and fmt and _day_month_ambiguous(rest, fmt):
        info.flags.add("ambiguous_date_format")
        info.evidence.append(f"every value also reads as {_month_first(fmt)}: day and month can't be told apart "
                             "(day-first chosen; the person should confirm)")
    if kind == "string":
        _explain_string(info, rest, counts, decimal, thousands)
    info.storage = kind
    info.date_format = fmt if kind in ("date", "datetime") else None
    info.missing_tokens = sorted(tokens)
    info.n_missing = int(absent.sum()) + sum(counts[v] for v in tokens)
    info.n_distinct = len(rest)
    if tokens - {""}:
        info.flags.add("missing_sentinel")
    if kind != "string":
        info.evidence.append(f"all {sum(counts[v] for v in rest)} non-missing values are {kind}"
                             + (f" ({fmt})" if info.date_format else ""))
    return info


def _month_first(fmt: str) -> str | None:
    return {day: month for month, day in _SWAPPED.items()}.get(fmt)


def _day_month_ambiguous(values, fmt) -> bool:
    swapped = _month_first(fmt)
    if not swapped:
        return False
    _, ok = _date_format(values, [swapped])
    return len(ok) == len(values)


def _placeholder(v: str) -> bool:
    low = v.strip().lower()
    return low in WEAK_NULLS or (not any(ch.isdigit() for ch in low) and len(low) <= 20
                                 and bool(re.fullmatch(r"[a-z .?_/-]+", low)))


# ---------- choosing a type ----------

def _best_type(values, counts, decimal, thousands):
    """The type every value fits, tried from strictest to loosest. Returns
    (kind, the values that fit it, date format)."""
    if not values:
        return "string", set(), None
    total = sum(counts[v] for v in values)

    def share(ok):
        return sum(counts[v] for v in ok) / total

    lows = {v: v.lower() for v in values}
    booleans = {v for v in values if lows[v] in ("true", "false")}
    if len(booleans) == len(values):
        return "boolean", booleans, None

    ints, floats = _numbers(values, decimal, thousands)
    fmt, dates = _date_format(values, DATE_FORMATS)
    tfmt, times = _date_format(values, DATETIME_FORMATS)

    candidates = [("integer", ints, None), ("float", floats, None), ("date", dates, fmt), ("datetime", times, tfmt)]
    kind, ok, f = max(candidates, key=lambda c: (share(c[1]), -["integer", "float", "date", "datetime"].index(c[0])))
    # Mostly-typed columns go on to the placeholder check; the rest are text.
    if share(ok) >= 0.5:
        return kind, ok, f
    return "string", set(values), None


def _plain_number(v: str, decimal: str, thousands: str | None) -> str:
    """'12,50,000' -> '1250000'; '2.347,22' -> '2347.22'. A thousands mark is removed only
    when the digits really are grouped (1,234,567 or Indian 12,34,567): otherwise
    '25.02.2025' would become the number 25022025."""
    s = v.strip()
    if thousands and thousands in s:
        t, d = re.escape(thousands), re.escape(decimal)
        grouped = rf"[+-]?(\d{{1,3}}({t}\d{{3}})+|\d{{1,2}}({t}\d{{2}})*{t}\d{{3}})({d}\d+)?"
        if not re.fullmatch(grouped, s):
            return s
        s = s.replace(thousands, "")
    if decimal != ".":
        s = s.replace(decimal, ".")
    return s


def _as_float(v, decimal, thousands):
    s = _plain_number(v, decimal, thousands)
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", s):
        return None
    return float(s)


def _leading_zero(v: str) -> bool:
    s = v.strip().lstrip("+-")
    return len(s) > 1 and s.startswith("0") and s.isdigit()


def _to_dates(values, fmt):
    """Parse text as dates; unparseable values become NaT. Timezone formats are read as
    UTC, because one column often mixes offsets (+00:00 and +01:00)."""
    return pd.to_datetime(pd.Series(values, dtype="string"), format=fmt, errors="coerce", utc="%z" in fmt)


_DATE_SHAPE = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|(?<![0-9])\d{4}-\d{2}(?![0-9])|^\d{8}$|\d{1,2}:\d{2}"
                         r"|(?i:(?<![a-z])(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?![a-z]))")
_FLOAT = r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?"


def _numbers(values, decimal, thousands):
    """(values that are integers, values that are numbers). The common case (plain
    '.' decimals, no thousands marks) is checked for the whole column at once."""
    if decimal == "." and not thousands:
        s = pd.Series(values, dtype="string").str.strip()
        lead = s.str.fullmatch(r"[+-]?0\d+").fillna(False)
        int_ok = (s.str.fullmatch(r"[+-]?\d+").fillna(False) & ~lead).tolist()
        float_ok = (s.str.fullmatch(_FLOAT).fillna(False) & ~lead).tolist()
        return ({v for v, ok in zip(values, int_ok) if ok}, {v for v, ok in zip(values, float_ok) if ok})
    ints = {v for v in values if _INT.match(_plain_number(v, decimal, thousands)) and not _leading_zero(v)}
    floats = {v for v in values if _as_float(v, decimal, thousands) is not None and not _leading_zero(v)}
    return ints, floats


def looks_like_dates(values) -> bool:
    """Cheap first check: do at least half of the (first 200) values have a date's shape?
    Dates are short, so long text is skipped without running the pattern."""
    head = values[:200]
    hits = sum(1 for v in head if len(v) <= 40 and _DATE_SHAPE.search(v))
    return bool(head) and hits >= 0.5 * len(head)


def _date_format(values, formats, check_shape=True):
    """The first format that reads every value (checked on up to 2,000 distinct values,
    then confirmed on all)."""
    if not values or (check_shape and not looks_like_dates(values)):
        return None, set()  # these don't look like dates at all (e.g. 4.92): skip trying every format
    sample = values[:2000]
    best, best_ok = None, set()
    for fmt in formats:
        parsed = _to_dates(sample, fmt)
        ok = {v for v, p in zip(sample, parsed) if not pd.isna(p)}
        if len(ok) > len(best_ok):
            best, best_ok = fmt, ok
        if len(ok) == len(sample):
            break
    if best is None:
        return None, set()
    if len(values) > len(sample):
        parsed = _to_dates(values, best)
        best_ok = {v for v, p in zip(values, parsed) if not pd.isna(p)}
    return best, best_ok


# ---------- missing-value sentinels ----------

def _number_sentinels(values, counts, decimal, thousands, info):
    if not any(counts[v] >= 2 and _SENTINEL_NUMBER.match(v.strip()) for v in values):
        return set()  # no -99, 9999 or -1 in the column: nothing to check
    nums = {v: _as_float(v, decimal, thousands) for v in values}
    found = set()
    for v, x in nums.items():
        if x is None or not _SENTINEL_NUMBER.match(v.strip()) or counts[v] < 2:
            continue
        others = [y for w, y in nums.items() if w != v and y is not None]
        if len(set(others)) < 3:
            continue  # with only one or two other values (-1/1 codes) there's no spread to stand out from
        lo, hi = min(others), max(others)
        # A missing code sits far from the real values (-99 under ages 19-85), not next to
        # them (-1 beside 0 and 1 is a real code): further away than the values spread.
        gap = (lo - x) if x < lo else (x - hi) if x > hi else 0
        outside = gap > max(hi - lo, 1)
        if outside:
            found.add(v)
            info.evidence.append(f"{v!r} appears {counts[v]} times and lies outside the other values "
                                 f"({lo:g} to {hi:g}): a missing-value code")
    return found


def _date_sentinels(values, counts, fmt, info):
    parsed = _to_dates(values, fmt)
    years = {v: p.year for v, p in zip(values, parsed) if not pd.isna(p)}
    if len(years) < 3:
        return set()
    typical = sorted(years.values())[len(years) // 2]
    found = set()
    for v, y in years.items():
        if counts[v] >= 2 and (y >= 2200 or y <= 1901) and abs(y - typical) > 50:
            found.add(v)
            info.evidence.append(f"{v!r} appears {counts[v]} times, far from the other dates (around {typical}): "
                                 "a missing-value code")
    return found


# ---------- text columns: say why ----------

def _explain_string(info, values, counts, decimal, thousands):
    if not values:
        info.evidence.append("no non-missing values")
        return
    total = sum(counts[v] for v in values)
    digits_only = [v for v in values if v.strip().isdigit()]
    if digits_only and len(digits_only) == len(values) and any(_leading_zero(v) for v in values):
        info.flags.add("leading_zeros")
        info.evidence.append("digits with leading zeros (e.g. " + repr(next(v for v in values if _leading_zero(v)))
                             + "): kept as text so the zeros survive")
        return
    # Numbers written in more than one way (₹1,200 / Rs. 850 / 1200; 12% / 0.12).
    cleaned = {v: _MONEY_OR_PERCENT.sub("", v).replace(",", "") for v in values}
    as_number = sum(counts[v] for v, c in cleaned.items() if _as_float(c, ".", None) is not None)
    plain = sum(counts[v] for v in values if _as_float(v, decimal, thousands) is not None)
    if as_number / total >= 0.95 and plain / total < 0.95:
        info.flags.add("mixed_formats")
        info.evidence.append(f"{as_number}/{total} values are numbers once symbols like ₹, Rs., % are removed; "
                             f"only {plain} are plain numbers")
        return
    # Dates written in more than one format.
    covered, fmts = set(), []
    for fmt in (DATE_FORMATS + DATETIME_FORMATS) if looks_like_dates(values) else []:
        _, ok = _date_format([v for v in values if v not in covered], [fmt], check_shape=False)
        if ok:
            covered |= ok
            fmts.append(fmt)
    if len(fmts) >= 2 and sum(counts[v] for v in covered) / total >= 0.95:
        info.flags.add("mixed_formats")
        info.evidence.append(f"dates in {len(fmts)} formats: {fmts}")
        return
    sample = sorted(values, key=lambda v: -counts[v])[:3]
    info.evidence.append(f"text: {len(values)} distinct values, e.g. {sample}")


# ---------- typed sources (Excel, JSON, Parquet) ----------

def _from_typed(info: ColumnInfo, col: pd.Series, source: str | None) -> bool:
    """Use the file's own types. Returns False if the column holds text, which then
    goes through the same checks as a text file."""
    s = col
    if pd.api.types.is_bool_dtype(s):
        info.storage = "boolean"
    elif pd.api.types.is_integer_dtype(s):
        info.storage = "integer"
    elif pd.api.types.is_float_dtype(s):
        info.storage = "float"
    elif pd.api.types.is_datetime64_any_dtype(s):
        v = s.dropna()
        info.storage = "date" if (v == v.dt.normalize()).all() else "datetime"
    else:
        values = [x for x in s if x is not None and not (isinstance(x, float) and pd.isna(x))]
        kinds = {type(x).__name__ for x in values}
        if not values or kinds <= {"str"}:
            if source == "xlsx" and values and all(_as_float(str(x), ".", None) is not None for x in values):
                # Excel cells formatted as text that hold numbers (the green-triangle warning).
                info.flags.add("numbers_as_text")
                info.evidence.append("every cell is a text cell holding a number")
            return False  # text: profile it like a text file
        if kinds <= {"datetime", "Timestamp"}:
            info.storage = "date" if all(x.hour == x.minute == x.second == 0 for x in values) else "datetime"
        elif kinds <= {"int", "bool"} and "int" in kinds:
            info.storage = "integer"
        elif kinds <= {"int", "float"}:
            info.storage = "integer" if all(float(x).is_integer() for x in values) and "float" not in kinds else "float"
        elif kinds <= {"bool"}:
            info.storage = "boolean"
        else:
            return False  # mixed Python types: treat as text
    missing = int(s.isna().sum())
    info.n_missing = missing
    info.n_distinct = int(s.dropna().nunique())
    info.evidence.append(f"the file stores this column as {info.storage}")
    return True
