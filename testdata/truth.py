"""The answer-key format for Stage 0 test cases, and a reader that uses it.

Every file in testdata/files/ has a matching testdata/expected/<file>.json
written by hand-checked code in build_cases.py. Stage 0's job is to produce the
same answers *without* being told them. `read_with_truth` reads a file using the
answer key; if that fails, the answer key itself is wrong.

Rule for `storage`: the type a column has after it is read with the correct
settings (delimiter, decimal mark, thousands mark, missing-value tokens), and
before any meaning is applied. So "yes"/"no" is storage `string`, semantic
`boolean`; "12,50,000" read with thousands="," is storage `integer`.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
FILES = HERE / "files"
EXPECTED = HERE / "expected"

FORMATS = {"delimited", "xlsx", "json", "jsonl", "parquet"}
STORAGE = {"integer", "float", "boolean", "string", "date", "datetime"}
SEMANTIC = {
    "id", "measure", "count", "currency", "percentage",
    "nominal", "ordinal", "boolean", "date", "datetime", "text", "geo",
    "pii_name", "pii_email", "pii_phone", "pii_aadhaar", "pii_pan",
}
KINDS = {"cross_sectional", "transactional", "time_series", "panel", "event_log", "survey", "experiment"}
LAYOUTS = {"tidy", "wide"}
# Things Stage 0 should notice and raise, usually to confirm with the person.
FLAGS = {
    "bom", "non_utf8_encoding", "decimal_comma", "thousands_separator", "indian_grouping",
    "metadata_lines", "totals_row", "footer_notes", "multiple_sheets", "single_column",
    "nested_fields", "missing_sentinel", "leading_zeros", "numeric_coded_category",
    "confirm_ordinal_order", "ambiguous_date_format", "irregular_time_gaps", "wide_layout",
    "pii_present", "ambiguous_target", "leakage_suspect",
}


def load_expected() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(EXPECTED.glob("*.json"))]


def read_with_truth(exp: dict) -> pd.DataFrame:
    """Read a test file using its answer key. Returns only the real data rows."""
    path = FILES / exp["name"]
    table = exp["table"]
    cols = exp["columns"]
    na_values = {c["name"]: c.get("missing_tokens", []) for c in cols}
    as_text = {c["name"]: str for c in cols if c["storage"] == "string"}
    # In text files, dates stay text until parsed with their own format: with
    # thousands=".", a date like 25.03.2025 would otherwise become 25032025.
    dates_as_text = {c["name"]: str for c in cols if c["storage"] in ("date", "datetime")}
    fmt = exp["format"]

    if fmt == "delimited":
        text = path.read_bytes().decode(exp["encoding"])
        lines = text.splitlines()
        start = table["header_row"]
        body = "\n".join(lines[start : start + 1 + table["n_rows"]])
        d = exp["dialect"]
        return pd.read_csv(
            io.StringIO(body),
            sep=d["delimiter"] or ",",
            quotechar=d["quotechar"],
            decimal=d["decimal"],
            thousands=d["thousands"],
            keep_default_na=False,
            na_values=na_values,
            dtype=as_text | dates_as_text,
        )
    if fmt == "xlsx":
        return pd.read_excel(
            path,
            sheet_name=table["sheet"],
            header=table["header_row"],
            nrows=table["n_rows"],
            keep_default_na=False,
            na_values=na_values,
            dtype=as_text,
        )
    if fmt == "jsonl":
        text = path.read_text(encoding=exp["encoding"])
        return pd.json_normalize([json.loads(line) for line in text.splitlines() if line.strip()])
    if fmt == "json":
        data = json.loads(path.read_text(encoding=exp["encoding"]))
        for key in table["record_path"]:
            data = data[key]
        return pd.json_normalize(data)
    if fmt == "parquet":
        return pd.read_parquet(path)
    raise ValueError(f"unknown format {fmt!r}")


def raw_lines(exp: dict) -> list[str]:
    """All lines of a text file, decoded with the true encoding."""
    return (FILES / exp["name"]).read_bytes().decode(exp["encoding"]).splitlines()
