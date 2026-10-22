"""Part 2, Step 3: values to types.

For each column, the type it should end as comes from the intake record (Part 1) and its values:
numbers stay numbers; text that Part 1 says is money, a measure, a count or a percent becomes a
number (any grouping, ₹/Rs./$/€, %, units like kg); dates and times are read with the confirmed
day/month order; yes/no in any spelling becomes true/false; missing-value codes become empty.
A column converts only if at least 95% of its values read cleanly. The cells that don't are
emptied, logged and flagged, never silently. Below 95% the column stays text.

Logged cell by cell: every change that isn't a plain reading ('₹1,200' -> 1200, '?' -> empty,
'Y' -> true, ' Delhi ' -> 'Delhi'). Plain readings ('1200' -> 1200, '2025-03-04' -> a date) are
summarised per column. The original text of any cell is always in the untouched file (see `origin`).
"""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd

from .columns import _placeholder
from .values import (CURRENCIES, REGIONAL_UNITS, UNITS, convert_unit, date_formats, date_order, parse_bool, parse_date,
                     parse_number, parse_open, parse_time)

NUMERIC_MEANINGS = {"currency", "measure", "count", "percentage"}
CATEGORY_MEANINGS = {"nominal", "ordinal", "geo", "boolean"}
CONVERT_SHARE = 0.95
_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_DOUBLED_QUOTE = re.compile(r"(?<=\w)''(?=\w)")      # O''Haver -> O'Haver


def _blank(v) -> bool:
    if v is None or v is pd.NA:
        return True
    if isinstance(v, float) and v != v:
        return True
    return isinstance(v, str) and v.strip() == ""


def _text(v) -> str:
    return "" if _blank(v) else str(v).strip()


def header_unit(name: str) -> str | None:
    """'Revenue (Rs.)' -> INR, 'Amount ₹' -> INR, 'Weight (kg)' -> kg. Currency words anywhere in the
    header, other units only in brackets: a bare 'in' or 'm' in a header is a word, not a unit."""
    text = str(name).lower()
    for word in re.findall(r"[a-z₹$€£]+\.?", text):
        hit = CURRENCIES.get(word) or CURRENCIES.get(word.rstrip("."))
        if hit:
            return hit
    m = re.search(r"[(\[]\s*([^)\]]+?)\s*[)\]]", text)
    if m and (m.group(1).rstrip(".") in UNITS or m.group(1) == "%"):
        return m.group(1).rstrip(".")
    return None


def _target(storage, meaning, flags, present, said, name, rows) -> str:
    """present: the distinct non-missing values; rows: every non-missing value, one per row."""
    if storage in ("integer", "float"):
        return "number"
    if storage in ("date", "datetime"):
        return "date"
    if storage == "boolean":
        return "boolean"
    if said.get(f"text_numbers:{name}") == "no" or said.get(f"formats:{name}") == "no":
        return "string"
    if present and meaning not in ("id", "text") and all(parse_bool(v) is not None for v in present) \
            and not present <= {"0", "1"}:
        return "boolean"                                  # Y/N, yes/no, TRUE/false, even mixed together
    if meaning in ("date", "datetime"):
        return "date"
    if meaning == "time":
        return "time"
    if meaning in NUMERIC_MEANINGS or "numbers_as_text" in flags:
        return "number"
    # Stored as text only because of a few odd values ('12x' among scores): read as numbers, as Part 1
    # would have stored it without them. Never for ids, free text, personal data or leading zeros.
    if present and meaning not in ("id", "text") and not str(meaning).startswith("pii_") \
            and "leading_zeros" not in flags and not _names_an_id(name):
        number = {v for v in present if (got := parse_number(v)) is not None and got[1] is None}
        if sum(1 for v in rows if v in number) / len(rows) >= CONVERT_SHARE:     # share of rows, not of spellings
            if not _coded(present - number, number):
                return "number"
    return "string"


ID_WORDS = {"invoice", "inv", "order", "bill", "receipt", "voucher", "sku", "code", "id", "ref", "reference",
            "txn", "transaction", "ticket", "docket", "challan", "awb", "pnr", "serial"}


def _names_an_id(name) -> bool:
    """A column named like an identifier (InvoiceNo, Order ID, Bill no, StockCode) is never read as numbers:
    its numbers name things, they don't measure them."""
    words = set(re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)).lower()))
    return bool(words & ID_WORDS)


def _coded(others, numbers) -> bool:
    """The values that aren't numbers are numbers with a letter in front or behind (C536379 among 536365,
    A563185, 85123A): a code whose letter means something (a cancellation, an adjustment). Kept as text,
    or every one of them would be emptied."""
    if not others:
        return False
    shaped = [v for v in others if re.fullmatch(r"[A-Za-z]{1,3}-?\d{3,}|\d{3,}[A-Za-z]{1,3}", v.strip())]
    return len(shaped) >= max(1, 0.5 * len(others))


def _read_one(target, t, r, decimal, formats):
    """One value as (value, unit, note). For numbers, note says whether it was written as a whole number."""
    if r is not None and not isinstance(r, str) and not _blank(r):     # a typed cell (Excel, JSON, Parquet)
        if target == "number" and isinstance(r, (int, float)) and not isinstance(r, bool):
            return r, None, float(r).is_integer()
        if target == "date" and isinstance(r, (dt.datetime, pd.Timestamp)):
            r = pd.Timestamp(r).to_pydatetime()
            return (r.date() if (r.hour, r.minute, r.second) == (0, 0, 0) else r), None, "typed"
        if target == "date" and isinstance(r, dt.date):
            return r, None, "typed"
        if target == "boolean" and isinstance(r, bool):
            return r, None, "typed"
    if target == "number":
        got = parse_number(t, decimal)
        if got:
            return got
        opened = parse_open(t, decimal)                 # '> 10': kept as its bound, flagged
        return (opened[0], opened[1], ("open", opened[3], opened[2])) if opened else (None, None, None)
    if target == "date":
        return parse_date(t, formats), None, "date"
    if target == "time":
        return parse_time(t), None, "time"
    if target == "boolean":
        return parse_bool(t), None, "yes/no"
    return t, None, "text"


def _plain(text: str, value, kind: str) -> bool:
    """True when the text is just the value written plainly, so the reading needs no log line."""
    if kind in ("integer", "float"):
        return bool(_PLAIN_NUMBER.fullmatch(text)) and float(text) == float(value)
    if kind == "date":
        return text == value.isoformat()
    if kind == "datetime":
        return text in (value.strftime("%Y-%m-%d %H:%M:%S"), value.isoformat())
    return False


def _series(values, kind: str) -> pd.Series:
    if kind == "integer":
        return pd.Series(values, dtype="Int64")
    if kind == "float":
        return pd.Series([None if v is None else float(v) for v in values], dtype="Float64")
    if kind == "boolean":
        return pd.Series(values, dtype="boolean")
    return pd.Series(values, dtype=object)


def convert_types(out, record: dict) -> None:
    """out: the Cleaned table after Step 2 (text cells in out.frame, typed cells in out.raw)."""
    said = record["person"]["followups"]
    by_name = {c["name"]: c for c in record["columns"]}
    decimal = (record["file"]["dialect"] or {}).get("decimal") or "."

    def log(row, col, before, after, rule, evidence=""):
        out.changes.append({"row": row, "origin": out.origin[row], "column": col, "before": before,
                            "after": after, "rule": rule, "evidence": evidence})

    summary = {}
    for col in list(out.frame.columns):
        first_log = len(out.changes)
        src = out.names.get(col)
        sources = src if isinstance(src, list) else [] if src is None else [src]
        infos = [by_name[s] for s in sources if s in by_name]
        info = infos[0] if infos else {"name": col, "storage": "string", "meaning": None, "missing_tokens": [],
                                       "date_format": None, "flags": []}
        name = info["name"]
        kinds = {i["storage"] for i in infos} or {"string"}
        storage = kinds.pop() if len(kinds) == 1 else ("float" if kinds <= {"integer", "float"} else "string")
        from .ask import missing_codes_id
        said_no = said.get(f"missing:{name}") == "no" or \
            said.get(missing_codes_id([t for t in info["missing_tokens"] if t != ""])) == "no"
        tokens = set() if said_no else set(info["missing_tokens"])
        original = list(out.frame[col])
        text = [_text(v) for v in original]
        raw = list(out.raw[col]) if out.raw is not None and col in out.raw.columns else [None] * len(text)
        missing = [(t == "" and _blank(r)) or t in tokens for t, r in zip(text, raw)]
        present = {t for t, m in zip(text, missing) if not m}
        # A few words with no digits among numbers ('Call for Price' among '85 Lac') are placeholders:
        # judged without them, and if the column is numbers they mean "no value".
        # Only in a column Part 1 judged to hold amounts: elsewhere a word can be a real value.
        words = set() if said_no or info["meaning"] not in NUMERIC_MEANINGS else {
            v for v in present if _placeholder(v) and parse_number(v) is None and parse_open(v) is None
            and parse_bool(v) is None                    # 'Yes'/'No' among 1/0 are answers, not placeholders
            and set(re.findall(r"[a-z]+", v.lower())) & NO_VALUE_WORDS}   # 'Call for Price', 'Price on request'

        in_rows = sum(1 for t, m in zip(text, missing) if not m and t in words)
        kept = sum(1 for m in missing if not m) or 1
        # Only a few, and a small minority of rows: two thirds 'abc' is a text column, not numbers.
        words = words if len(words) <= MAX_PLACEHOLDERS and in_rows <= MAX_PLACEHOLDER_SHARE * kept else set()
        target = _target(storage, info["meaning"], info["flags"], present - words, said, name,
                         [t for t, m in zip(text, missing) if not m and t not in words])
        if words and target == "number":
            tokens |= words
            missing = [m or t in words for t, m in zip(text, missing)]
            present -= words

        order, formats = None, None
        if target == "date":
            order = said.get(f"date_order:{name}") or date_order(present)
            # Part 1's own format goes first only if it reads day and month the way the person said.
            own = info.get("date_format")
            formats = ([own] if own and own in date_formats(order or "day first") else []) + date_formats(order or "day first")
        cache, results = {}, []
        for t, r, m in zip(text, raw, missing):
            if m:
                results.append((None, None, "missing"))
                continue
            k = (t, type(r).__name__, r if not isinstance(r, str) and not _blank(r) else None)
            if k not in cache:
                cache[k] = _read_one(target, t, r, decimal, formats)
            results.append(cache[k])
        read = [v is not None for v, _, why in results if why != "missing"]
        share = sum(read) / len(read) if read else 1.0
        if target != "string" and share < CONVERT_SHARE:
            out.steps.append({"step": "types", "done": False, "column": col,
                              "why": f"only {share:.0%} of values read as {target}; kept as text"})
            target = "string"
            results = [(None, None, "missing") if m else (t, None, "text") for t, m in zip(text, missing)]

        unit, converted = None, {}
        if target == "number":
            units = [u for v, u, _ in results if v is not None and u]
            unit = max(set(units), key=units.count) if units else header_unit(name)
            for i, (v, u, note) in enumerate(results):    # another unit with a fixed size: converted, logged
                if v is not None and u and unit and u != unit and (c := convert_unit(v, u, unit)) is not None:
                    c = round(c, 6)
                    converted[i] = u
                    results[i] = (int(c) if float(c).is_integer() else c, unit, float(c).is_integer())
            kind = "integer" if all(w is True or (isinstance(w, tuple) and w[2]) for v, _, w in results
                                    if v is not None) else "float"
        elif target == "date":
            kind = "datetime" if storage == "datetime" or any(isinstance(v, dt.datetime) for v, _, _ in results) \
                else "date"
        else:
            kind = target

        values, plain_cache = [], {}
        for i, ((v, u, note), t) in enumerate(zip(results, text)):
            if note == "missing":
                if t != "":
                    log(i, col, t, None, "missing-value code", f"{t!r} means missing in this column")
                values.append(None)
                continue
            regional = target == "number" and v is not None and u in REGIONAL_UNITS and u != unit
            if target == "number" and v is not None and u and unit and u != unit:
                v = None                                   # a unit that can't be converted is never guessed
            if regional:
                log(i, col, t, None, "unreadable", f"a {u}'s size differs from state to state, so it isn't converted to {unit}")
                out.flags.append({"row": i, "column": col, "flag": "unreadable",
                                  "evidence": f"{t!r}: a {u}'s size differs by state, so it isn't turned into {unit}"})
                values.append(None)
                continue
            if v is None and target != "string":
                log(i, col, t, None, "unreadable", f"could not read {t!r} as {kind}")
                out.flags.append({"row": i, "column": col, "flag": "unreadable", "evidence": f"{t!r} is not a {kind}"})
                values.append(None)
                continue
            if kind == "float":
                v = float(v)
            elif kind == "datetime" and not isinstance(v, dt.datetime):
                v = dt.datetime(v.year, v.month, v.day)
            values.append(v)
            if i in converted:
                log(i, col, t, v, "unit converted", f"{t!r} is {v:g} {unit}")
                continue
            if isinstance(note, tuple) and note[0] == "open":
                log(i, col, t, v, "open-ended value", f"{t!r} has no exact value; kept as its bound {v:g}")
                out.flags.append({"row": i, "column": col, "flag": "open_ended",
                                  "evidence": f"{t!r} has no exact value: kept as {v:g}, a bound, not the real number"})
                continue
            if target != "string":
                pk = (t, kind)
                if pk not in plain_cache:
                    plain_cache[pk] = _plain(t, v, kind)
                if not plain_cache[pk]:
                    log(i, col, t, v, f"{kind} written as text", "" if note in (True, False, None) else str(note))
        if target == "string":
            values = _tidy_text(values, original, info["meaning"], said.get(f"formats:{name}") != "no", col, log)
        out.frame[col] = _series(values, kind)
        if unit:
            out.units[col] = unit
        summary[col] = {"type": kind, "unit": unit, "read": round(share, 4), "date_order": order}
        mapping = _as_mapping(out.changes[first_log:], f"{kind} written as text")
        if mapping is not None:          # Yes -> true on 630,000 rows: said once, not 630,000 times
            out.changes[first_log:] = [x for x in out.changes[first_log:] if x["rule"] != f"{kind} written as text"]
            summary[col]["mapping"] = mapping
    out.steps.append({"step": "types", "done": True, "columns": summary,
                      "why": "every column read as its type; plain readings are not logged cell by cell"})
    out.raw = None


MAX_MAPPING = 20
MAX_PLACEHOLDERS = 3
# Words of a phrase that stands in for a missing amount ('Call for Price', 'On request', 'Not disclosed').
NO_VALUE_WORDS = {"call", "contact", "request", "price", "negotiable", "disclosed", "available", "applicable",
                  "unknown", "pending", "tbd", "tba", "confirm", "enquire", "ask"}
MAX_PLACEHOLDER_SHARE = 0.2


def _as_mapping(entries, rule):
    """If a column's readings are a small one-to-one mapping ('Yes' -> true, 'No' -> false), the mapping
    itself, as [[text, value], ...]: it gives back every original value, so the cells need no lines.
    None when two spellings meet in one value ('Y' and 'yes' -> true) or there are many spellings."""
    pairs = {}
    for x in entries:
        if x["rule"] == rule:
            if pairs.setdefault(x["before"], x["after"]) != x["after"]:
                return None
    if not pairs or len(pairs) > MAX_MAPPING or len({repr(v) for v in pairs.values()}) != len(pairs):
        return None
    return [[t, v] for t, v in sorted(pairs.items())]


# Names one country goes by. Only these well-known variants are merged automatically (logged as changes); a
# different spelling of a town is left to the typo check, which asks first.
COUNTRY_NAMES = [
    {"us", "usa", "unitedstates", "unitedstatesofamerica", "america", "unitedstate", "unitesstates", "usofa",
     "unitedstatesamerica", "unitedsates", "unitedstatesofamerican", "theunitedstates", "unitedstaes", "unistedstates"},
    {"uk", "unitedkingdom", "greatbritain", "britain", "gb", "unitedkingdomofgreatbritainandnorthernireland",
     "theunitedkingdom", "unitedkindom"},
    {"uae", "unitedarabemirates", "theuae"},
    {"nz", "newzealand", "aotearoa", "aotearoanewzealand", "newzealandaotearoa"},
    {"netherlands", "thenetherlands", "holland", "nederland"},
    {"southkorea", "korea", "republicofkorea", "korearepublicof", "skorea"},
    {"czechia", "czechrepublic"},
    {"russia", "russianfederation"},
]
_COUNTRY_KEY = {k: i for i, g in enumerate(COUNTRY_NAMES) for k in g}


def _country_key(v):
    k = re.sub(r"[^a-z]", "", v.casefold())
    return _COUNTRY_KEY.get(k)


def _tidy_text(values, original, meaning, unify, col, log):
    """Text: spaces at the ends go; in category columns, spellings that differ only in case or spacing
    become the column's most frequent spelling."""
    tidy = list(values)
    for i, (v, o) in enumerate(zip(tidy, original)):
        if v is not None and isinstance(o, str) and o != v:
            log(i, col, o, v, "spaces", "spaces at the start or end")
    for i, v in enumerate(tidy):
        if v is not None and "''" in v:
            fixed = _DOUBLED_QUOTE.sub("'", v)
            if fixed != v:                 # O''Haver: an apostrophe escaped twice on its way out of a database
                log(i, col, v, fixed, "doubled apostrophe", "two apostrophes inside a word are one escaped twice")
                tidy[i] = fixed
    if unify and meaning in CATEGORY_MEANINGS:
        groups = {}
        for v in tidy:
            if v is not None:
                groups.setdefault(" ".join(v.split()).casefold(), []).append(v)
        best = {}
        for k, vs in groups.items():
            if len(set(vs)) > 1:
                best[k] = max(dict.fromkeys(vs), key=vs.count)     # most frequent; ties: first seen
        for i, v in enumerate(tidy):
            k = None if v is None else " ".join(v.split()).casefold()
            if k in best and v != best[k]:
                log(i, col, v, best[k], "same value, different case or spacing",
                    f"{best[k]!r} is how this column usually writes it")
                tidy[i] = best[k]
    if unify and (meaning == "geo" or "country" in str(col).lower()):
        seen = {}
        for v in tidy:
            g = None if v is None else _country_key(v)
            if g is not None:
                seen.setdefault(g, []).append(v)
        best = {g: max(dict.fromkeys(vs), key=vs.count) for g, vs in seen.items() if len(set(vs)) > 1}
        for i, v in enumerate(tidy):
            g = None if v is None else _country_key(v)
            if g in best and v != best[g]:
                log(i, col, v, best[g], "same country, another name",
                    f"{v!r} and {best[g]!r} name the same country; {best[g]!r} is how this column usually writes it")
                tidy[i] = best[g]
    return tidy
