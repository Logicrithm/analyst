"""The answer-key format for Stage 0 test cases, and a reader that uses it.

Every test file has an answer key: testdata/expected/<file>.json for the
generated files (written by build_cases.py) and testdata/expected_real/<file>.json
for real files already on this machine (written by hand, files not copied here).
Stage 0's job is to produce the same answers *without* being told them.
`read_with_truth` reads a file using its answer key; if that fails, the answer
key itself is wrong.

Rule for `storage`: the type a correct *reader* produces, using reader settings
(encoding, delimiter, decimal mark, thousands mark, header row, missing-value
tokens). Fixing the content itself (stripping "₹", parsing numbers that Excel
stored as text, unifying mixed date formats) is cleaning, not reading, so those
columns stay storage `string`. Examples: "yes"/"no" is storage `string`,
semantic `boolean`; "12,50,000" with thousands="," is storage `integer`.

`split` says how a case is used:
  dev      - build and tune against it freely
  holdout  - never look at its results while building; run only at the end of Part 1
  real     - real data, also held out; the final exam
"""
from __future__ import annotations

import gzip
import io
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
FILES = HERE / "files"
EXPECTED = HERE / "expected"
EXPECTED_REAL = HERE / "expected_real"

FORMATS = {"delimited", "xlsx", "json", "jsonl", "parquet"}
STORAGE = {"integer", "float", "boolean", "string", "date", "datetime"}
SEMANTIC = {
    "id", "measure", "count", "currency", "percentage",
    "nominal", "ordinal", "boolean", "date", "datetime", "time", "text", "geo",
    "pii_name", "pii_email", "pii_phone", "pii_aadhaar", "pii_pan",
}
KINDS = {"cross_sectional", "transactional", "time_series", "panel", "event_log", "survey", "experiment"}
LAYOUTS = {"tidy", "wide"}
SPLITS = {"dev", "holdout", "real"}
# Things Stage 0 should notice and raise, usually to confirm with the person.
FLAGS = {
    # reading the file
    "bom", "non_utf8_encoding", "late_non_ascii", "compressed", "decimal_comma", "thousands_separator",
    "indian_grouping", "metadata_lines", "totals_row", "footer_notes", "multiple_sheets", "multiple_tables",
    "single_column", "nested_fields", "multiline_fields", "trailing_delimiter",
    "messy_headers", "duplicate_headers", "leftover_index", "ragged_rows", "multirow_header", "section_rows", "html_wrapped",
    # the columns
    "missing_sentinel", "late_type_break", "leading_zeros", "numeric_coded_category", "confirm_ordinal_order",
    "ambiguous_date_format", "mixed_formats", "numbers_as_text", "pii_present",
    # the whole table
    "irregular_time_gaps", "wide_layout", "duplicate_rows", "ambiguous_target", "leakage_suspect",
}
# The flags Step 3a (storage types and missing-value codes) is responsible for.
STEP3A_FLAGS = {"missing_sentinel", "late_type_break", "leading_zeros", "ambiguous_date_format",
                "mixed_formats", "numbers_as_text"}
# The flags Step 3b (what each column means) is responsible for.
STEP3B_FLAGS = {"numeric_coded_category", "confirm_ordinal_order", "pii_present"}
# The flags Step 4 (the whole table) is responsible for.
STEP4_FLAGS = {"irregular_time_gaps", "wide_layout", "duplicate_rows", "ambiguous_target", "leakage_suspect"}
# The flags Step 2 (reading the file) is responsible for; later steps own the rest.
STEP2_FLAGS = {
    "bom", "non_utf8_encoding", "late_non_ascii", "compressed", "decimal_comma", "thousands_separator",
    "indian_grouping", "metadata_lines", "totals_row", "footer_notes", "multiple_sheets", "multiple_tables",
    "single_column", "nested_fields", "multiline_fields", "trailing_delimiter",
    "messy_headers", "duplicate_headers", "leftover_index", "ragged_rows", "multirow_header", "section_rows", "html_wrapped",
}


def load_expected(include_real: bool = True) -> list[dict]:
    paths = sorted(EXPECTED.glob("*.json"))
    if include_real:
        paths += sorted(EXPECTED_REAL.glob("*.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def path_of(exp: dict) -> Path:
    """Generated files live in testdata/files; real ones in external/real (git-ignored),
    with `local_path` relative to the project folder."""
    return HERE.parent / exp["local_path"] if exp.get("local_path") else FILES / exp["name"]


def decoded_text(exp: dict) -> str:
    data = path_of(exp).read_bytes()
    if exp.get("compression") == "gzip":
        data = gzip.decompress(data)
    return data.decode(exp["encoding"])


def raw_lines(exp: dict) -> list[str]:
    """All physical lines of a text file, decoded with the true encoding."""
    return decoded_text(exp).splitlines()


def read_with_truth(exp: dict) -> pd.DataFrame:
    """Read a test file using its answer key. Returns only the real data rows and columns."""
    path = path_of(exp)
    table = exp["table"]
    cols = exp["columns"]
    na_values = {c["name"]: c.get("missing_tokens", []) for c in cols}
    as_text = {c["name"]: str for c in cols if c["storage"] == "string"}
    # In text files, dates stay text until parsed with their own format: with
    # thousands=".", a date like 25.03.2025 would otherwise become 25032025.
    dates_as_text = {c["name"]: str for c in cols if c["storage"] in ("date", "datetime")}
    fmt = exp["format"]

    if fmt == "delimited":
        d = exp["dialect"]
        df = pd.read_csv(
            io.StringIO(decoded_text(exp)),
            sep=d["delimiter"] or ",",
            quotechar=d["quotechar"],
            decimal=d["decimal"],
            thousands=d["thousands"],
            skiprows=table["header_row"],
            nrows=table["n_rows"],
            keep_default_na=False,
            na_values=na_values,
            dtype=as_text | dates_as_text,
        )
        return df.drop(columns=table.get("empty_columns", []))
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
        return pd.json_normalize([json.loads(line) for line in decoded_text(exp).splitlines() if line.strip()])
    if fmt == "json":
        data = json.loads(decoded_text(exp))
        for key in table["record_path"]:
            data = data[key]
        return pd.json_normalize(data)
    if fmt == "parquet":
        return pd.read_parquet(path)
    raise ValueError(f"unknown format {fmt!r}")
