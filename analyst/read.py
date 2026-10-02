"""Part 1, Step 2: read any tabular file correctly, without being told how.

    result = read_file("data.csv")
    result.format, result.encoding, result.dialect, result.table, result.flags
    result.frame      # the table as strings; typing columns is Step 3's job
    result.guesses    # every decision, with confidence and the runner-up

Rules from the research (docs/research/stage0-pre-analysis-research.md):
- Binary formats are identified by magic bytes, never by extension.
- Encoding: BOM first, then strict UTF-8 over the WHOLE file, then a fallback.
  Sampling only the top misses a non-ASCII byte at row 25,000.
- Delimiter and quote: score every candidate by how consistent the rows are and
  how many cells look like known types (CleverCSV's idea), not by counting chars.
- Nothing is typed here. Reading dates with thousands="." turns 25.03.2025 into
  25032025, so every cell stays a string until Step 3.
"""
from __future__ import annotations

import csv
import gzip
import html
import io
import json
import re
import zipfile
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import pandas as pd

csv.field_size_limit(2**31 - 1)

LATE_LINE = 20_480  # DuckDB's default sniff sample; later surprises get flagged
SNIFF_CHARS = 64_000
SNIFF_RECORDS = 100  # research: 10-50 records identify a dialect; more can even hurt
CELL_SAMPLE = 5_000  # records kept in full for inspecting cells
DELIMITERS = [",", ";", "\t", "|", ":", " "]


@dataclass
class Guess:
    field: str
    value: object
    confidence: float
    runner_up: object = None
    evidence: str = ""


@dataclass
class ReadResult:
    path: str
    format: str | None = None
    compression: str | None = None
    encoding: str | None = None
    dialect: dict | None = None
    table: dict = field(default_factory=dict)
    columns: list[str] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)
    guesses: list[Guess] = field(default_factory=list)
    other_tables: list[dict] = field(default_factory=list)
    error: str | None = None
    frame: pd.DataFrame | None = field(default=None, repr=False)
    # The original values where the file has real types (Excel numbers vs text cells,
    # JSON numbers, Parquet columns). None for text files, where frame is the original.
    raw: pd.DataFrame | None = field(default=None, repr=False)

    def guess(self, field_, value, confidence, runner_up=None, evidence=""):
        self.guesses.append(Guess(field_, value, round(float(confidence), 3), runner_up, evidence))
        return value

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("frame")
        d.pop("raw")
        d["flags"] = sorted(self.flags)
        return d


# ---------- cell types (used to score dialects and find headers) ----------

_TYPE_PATTERNS = [
    ("empty", r""),
    ("number", r"[+-]?(\d+([.,]\d+)*|\d*[.,]\d+)([eE][+-]?\d+)?"),
    ("money", r"[+-]?(₹|Rs\.?|\$|€|£)\s?[+-]?\d[\d.,]*|[+-]?\d[\d.,]*\s?(₹|€|£)"),
    ("percent", r"[+-]?\d[\d.,]*\s?%"),
    ("date", r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{2,4}|[A-Za-z]{3,9}[ -]\d{1,2},? \d{4}|[A-Za-z]{3}-\d{4}|\d{4}-\d{2}"),
    ("time", r"\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?\s?([AaPp][Mm])?"),
    ("datetime", r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?"),
    ("url", r"(https?|ftp)://\S+|www\.\S+"),
    ("email", r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    ("bool", r"(?i:true|false|yes|no|y|n|t|f)"),
]
_TYPE_RE = [(name, re.compile(rf"^\s*(?:{pat})\s*$")) for name, pat in _TYPE_PATTERNS]
_OTHER_SEPS = re.compile(r"[,;\t|]")


@lru_cache(maxsize=200_000)
def cell_type(cell: str) -> str:
    if len(cell) > 60:  # long cells are prose, a URL or an email; no need to try every pattern
        return "url" if _TYPE_RE[7][1].match(cell) else "text"
    for name, rx in _TYPE_RE:
        if rx.match(cell):
            return name
    return "text"


@lru_cache(maxsize=200_000)
def _known(cell: str, delimiter: str | None) -> bool:
    """A cell is 'known' if it has a recognisable type, or is clean text: no stray
    quotes and no leftover separators (those appear when the delimiter is wrong)."""
    if cell_type(cell) != "text":
        return True
    if cell.count('"') % 2 or cell.startswith("'") != cell.endswith("'"):
        return False
    others = _OTHER_SEPS.findall(cell)
    return not others or all(o == delimiter for o in others)


# ---------- entry point ----------

def read_file(path: str | Path, sheet: str | None = None) -> ReadResult:
    """Read a tabular file. For Excel, `sheet` picks the sheet; otherwise the
    visible sheet with the most filled cells is used."""
    path = Path(path)
    res = ReadResult(path=str(path))
    try:
        data = path.read_bytes()
        if data[:2] == b"\x1f\x8b":
            res.compression = "gzip"
            res.flags.add("compressed")
            data = gzip.decompress(data)
        kind = _magic(data)
        if kind == "xlsx":
            res.format = res.guess("format", "xlsx", 1.0, evidence="zip with xl/workbook.xml")
            _read_xlsx(data, res, sheet)
        elif kind == "parquet":
            res.format = res.guess("format", "parquet", 1.0, evidence="PAR1 magic bytes")
            _read_parquet(data, res)
        elif kind in ("xls", "sqlite", "zip"):
            res.format = kind
            res.error = f"{kind} files are not supported yet"
        else:
            text = _decode(data, res)
            _read_text(text, res)
    except Exception as exc:  # a reader must never crash the pipeline; it reports
        res.error = f"{type(exc).__name__}: {exc}"
    return res


def _magic(data: bytes) -> str:
    if data[:4] == b"PAR1":
        return "parquet"
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "xls"
    if data[:16] == b"SQLite format 3\x00":
        return "sqlite"
    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "xlsx" if "xl/workbook.xml" in z.namelist() else "zip"
    return "text"


# ---------- encoding ----------

def _decode(data: bytes, res: ReadResult) -> str:
    if data[:3] == b"\xef\xbb\xbf":
        res.flags.add("bom")
        res.encoding = res.guess("encoding", "utf-8-sig", 1.0, "utf-8", "UTF-8 byte-order mark")
        return data[3:].decode("utf-8", errors="replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        res.flags.add("non_utf8_encoding")
        res.encoding = res.guess("encoding", "utf-16", 1.0, None, "UTF-16 byte-order mark")
        return data.decode("utf-16")
    if len(data) >= 4 and data[1::2][:200].count(0) > 0.4 * min(200, len(data) // 2):
        enc = "utf-16-le" if data[1] == 0 else "utf-16-be"
        res.flags.add("non_utf8_encoding")
        res.encoding = res.guess("encoding", enc, 0.9, None, "every other byte is zero, no BOM")
        return data.decode(enc, errors="replace")

    first_non_ascii = next((i for i, b in enumerate(data) if b > 0x7F), None) if not data.isascii() else None
    if first_non_ascii is not None and data.count(b"\n", 0, first_non_ascii) > LATE_LINE:
        res.flags.add("late_non_ascii")
    try:
        text = data.decode("utf-8")
        conf, why = (1.0, "pure ASCII") if first_non_ascii is None else (0.99, "whole file is valid UTF-8")
        res.encoding = res.guess("encoding", "utf-8", conf, "cp1252", why)
        return text
    except UnicodeDecodeError as err:
        bad_at = err.start
    res.flags.add("non_utf8_encoding")
    high = [b for b in data if b > 0x7F]
    c1 = sum(1 for b in high if 0x80 <= b <= 0x9F)
    undefined = {0x81, 0x8D, 0x8F, 0x90, 0x9D}  # holes in cp1252
    if c1 and not any(b in undefined for b in high):
        res.encoding = res.guess("encoding", "cp1252", 0.8, "latin-1",
                                 f"not UTF-8 (byte {bad_at}); {c1} bytes in 0x80-0x9F, which cp1252 uses for “ ” – €")
        return data.decode("cp1252")
    enc = "cp1252" if not any(b in undefined for b in high) else "latin-1"
    res.encoding = res.guess("encoding", enc, 0.6, "latin-1" if enc == "cp1252" else "cp1252",
                             f"not UTF-8 (byte {bad_at}); no 0x80-0x9F bytes, so cp1252 and latin-1 read it the same")
    return data.decode(enc)


# ---------- text formats ----------

_HTML = re.compile(r"^\s*(<!doctype html|<html|<\?xml[^>]*>\s*<html)", re.I)
_PRE = re.compile(r"<pre[^>]*>(.*?)</pre>", re.I | re.S)


def _read_text(text: str, res: ReadResult):
    stripped = text.lstrip()
    if _HTML.match(stripped[:200]):
        pre = _PRE.search(text)
        if pre and "<table" not in text.lower() and len(pre.group(1).strip().splitlines()) >= 2:
            # Old sites published data as plain text inside <pre>: read what's inside.
            res.flags.add("html_wrapped")
            res.guess("html", "data inside <pre>", 0.7, "not data", "a web page whose data sits in a <pre> block")
            _read_text(html.unescape(re.sub(r"<[^>]+>", "", pre.group(1))).strip("\n"), res)
            return
        # Servers often answer with a login or bot-check page saved under the data file's name.
        res.format = res.guess("format", "html", 1.0, None, "starts like a web page")
        has_table = "<table" in text.lower()
        res.error = ("HTML page with a <table>; HTML tables are not supported yet" if has_table
                     else "this is a web page, not a data file (often a login or bot-check page)")
        return
    if stripped[:1] in "{[":
        try:
            _read_json(json.loads(text), res)
            return
        except json.JSONDecodeError:
            lines = [ln for ln in text.splitlines() if ln.strip()]
            try:
                records = [json.loads(ln) for ln in lines]
            except json.JSONDecodeError:
                records = None
            if records and all(isinstance(r, dict) for r in records):
                res.format = res.guess("format", "jsonl", 1.0, "json", "one JSON object per line")
                _finish_records(records, res, record_path=None)
                return
    res.format = res.guess("format", "delimited", 0.9 if stripped else 0.5, None, "text, not JSON")
    if not stripped:
        res.dialect = {"delimiter": None, "quotechar": '"', "escapechar": None, "decimal": ".", "thousands": None}
        res.table = {"header_row": None, "start_line": 0, "n_rows": 0, "footer_lines": 0}
        res.error = "empty file"
        return
    _sniff_dialect(text, res)
    _find_table(text, res)


def _read_json(doc, res: ReadResult):
    res.format = res.guess("format", "json", 1.0, None, "the whole file parses as JSON")
    path, records = _find_records(doc, [])
    if records is None:
        raise ValueError("no list of records found in the JSON")
    _finish_records(records, res, record_path=path)


def _find_records(doc, path):
    """The longest list of objects anywhere in the document (breadth first)."""
    best = (None, None)
    queue = deque([(doc, path)])
    while queue:
        node, p = queue.popleft()
        if isinstance(node, list) and node and all(isinstance(x, dict) for x in node):
            if best[1] is None or len(node) > len(best[1]):
                best = (p, node)
        elif isinstance(node, dict):
            for k, v in node.items():
                queue.append((v, p + [k]))
    return best


def _finish_records(records, res: ReadResult, record_path):
    frame = pd.json_normalize(records)
    nested = bool(record_path) or any(isinstance(v, (dict, list)) for r in records[:1000] for v in r.values())
    if nested:
        res.flags.add("nested_fields")
    res.table = {"header_row": None, "n_rows": len(frame), "footer_lines": 0, "record_path": record_path}
    res.columns = list(frame.columns)
    res.raw = frame
    res.frame = frame.astype("string")


def _read_parquet(data: bytes, res: ReadResult):
    frame = pd.read_parquet(io.BytesIO(data))
    res.table = {"header_row": None, "n_rows": len(frame), "footer_lines": 0}
    res.columns = list(frame.columns)
    res.raw = frame
    res.frame = frame.astype("string")  # every reader gives text; the real types are in raw


# ---------- dialect ----------

def _records(text: str, delimiter: str | None, quotechar: str, limit: int | None = None):
    """Yield (start_line, end_line, cells). Handles line breaks inside quotes."""
    kw = {"delimiter": delimiter or "\x1f", "skipinitialspace": False}
    if quotechar:
        kw.update(quotechar=quotechar, doublequote=True)
    else:
        kw.update(quoting=csv.QUOTE_NONE)
    reader = csv.reader(io.StringIO(text, newline=""), **kw)
    prev = 0
    for i, row in enumerate(reader):
        if limit is not None and i >= limit:
            return
        yield prev, reader.line_num, row
        prev = reader.line_num


def _sniff_text(text: str) -> str:
    """The first ~64 KB of lines that aren't '#' comments (some files open with
    pages of comments before any data)."""
    kept, size = [], 0
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        kept.append(line)
        size += len(line) + 1
        if size >= SNIFF_CHARS:
            break
    return "\n".join(kept)


_WRAPPED = {q: re.compile(rf"(?:^|[,;\t|]){re.escape(q)}[^{re.escape(q)}\n]*{re.escape(q)}(?=[,;\t|]|\s*$)", re.M)
            for q in ('"', "'", "`")}


def _detect_quote(sample: str) -> tuple[str, dict]:
    """The quote character is the one that wraps whole fields, starting right
    after a separator. '"' is the standard (RFC 4180), so another character must
    wrap clearly more fields to win; apostrophes in prose ('other RAF', d'Agny)
    otherwise outvote it."""
    counts = {q: len(rx.findall(sample)) for q, rx in _WRAPPED.items()}
    rival = max(("'", "`"), key=counts.get)
    if counts[rival] >= 3 and counts[rival] > 2 * counts['"']:
        return rival, counts
    return '"', counts


def _candidates(sample: str) -> list[str]:
    found = [d for d in DELIMITERS if d in sample]
    if ":" in found:
        # Colons inside URLs, clock times and '::' tokens aren't separators.
        loose = re.sub(r"://|\d:\d\d|::", "", sample).count(":")
        if loose < 0.5 * sample.count(":"):
            found.remove(":")
    return found


def _dialect_score(sample: str, delimiter: str, quotechar: str) -> float:
    rows = [cells for _, _, cells in _records(sample, delimiter, quotechar, limit=SNIFF_RECORDS)
            if any(c.strip() for c in cells)]
    if not rows:
        return 0.0
    lengths = Counter(len(r) for r in rows)
    # Pattern score: rows should agree on a width, and wider agreement counts more.
    pattern = sum(n * (width - 1) / width for width, n in lengths.items()) / len(lengths) / len(rows)
    cells = [c for r in rows for c in r]
    typed = sum(_known(c, delimiter) for c in cells) / len(cells)
    return pattern * typed


def _padded_by(sample: str, delimiter: str, quotechar: str) -> str | None:
    """If nearly every field after `delimiter` starts with a space or tab, the file
    is written as '<delimiter><whitespace>' and that whitespace is padding."""
    later = [c for _, _, cells in _records(sample, delimiter, quotechar, limit=SNIFF_RECORDS) for c in cells[1:] if c]
    for ws in (" ", "\t"):
        if len(later) >= 3 and sum(c.startswith(ws) for c in later) / len(later) >= 0.9:
            return ws
    return None


def _sniff_dialect(text: str, res: ReadResult):
    sample = _sniff_text(text)
    quotechar, quote_counts = _detect_quote(sample)
    res.guess("quotechar", quotechar, 0.9 if quote_counts[quotechar] else 0.5, None,
              f"fields wrapped: {quote_counts}")
    scores = sorted(((_dialect_score(sample, d, quotechar), d) for d in _candidates(sample)),
                    key=lambda s: (-s[0], DELIMITERS.index(s[1])))
    padding = None
    if not scores or scores[0][0] < 0.05:
        delimiter = None
        res.flags.add("single_column")
        res.guess("delimiter", None, 0.8, scores[0][1] if scores else None,
                  "no candidate splits the rows consistently: one column")
    else:
        best, delimiter = scores[0]
        rival = next(iter(scores[1:]), None)
        why = f"score {best:.3f}" + (f" vs {rival[1]!r} {rival[0]:.3f}" if rival else "; no rival")
        if delimiter in (" ", "\t"):
            # Whitespace is the classic false positive: prefer a real separator it
            # merely pads, if that separator is on most lines (not just a few).
            lines = [ln for ln in sample.splitlines() if ln.strip()]
            for score, d in scores[1:]:
                on_most = sum(d in ln for ln in lines) >= 0.5 * len(lines)
                if score > 0 and d not in (" ", "\t") and on_most and _padded_by(sample, d, quotechar) == delimiter:
                    rival = (best, delimiter)
                    why = f"fields are {d!r} followed by {delimiter!r}; the whitespace is padding"
                    delimiter = d
                    break
        conf = best / (best + rival[0]) if rival and rival[0] > 0 else 1.0
        res.guess("delimiter", delimiter, conf, rival[1] if rival else None, why)
        padding = _padded_by(sample, delimiter, quotechar)
    escapechar = "\\" if f"\\{quotechar}" in sample else quotechar
    res.dialect = {"delimiter": delimiter, "quotechar": quotechar, "escapechar": escapechar,
                   "decimal": ".", "thousands": None}
    if padding:
        res.dialect["skipinitialspace"] = True  # written as "<delimiter><space>"


# ---------- where the table is ----------

def _is_blank(cells) -> bool:
    return not any(c.strip() for c in cells)


def _width(cells) -> int:
    """Number of fields up to the last non-empty one."""
    n = len(cells)
    while n and not cells[n - 1].strip():
        n -= 1
    return n


_TOTAL = re.compile(r"^\s*(grand\s+)?(sub)?total\b|^\s*summe\b|^\s*sum\b|^\s*gesamt", re.I)


def _find_table(text: str, res: ReadResult):
    d = res.dialect
    recs = []  # (start_line, end_line, n_fields, width, blank)
    full = {}
    tail = deque(maxlen=50)
    for i, (start, end, cells) in enumerate(_records(text, d["delimiter"], d["quotechar"])):
        recs.append((start, end, len(cells), _width(cells), _is_blank(cells)))
        if i < CELL_SAMPLE or (i and recs[i - 1][4]):  # also the first row after every blank line
            full[i] = cells
        else:
            tail.append((i, cells))
    full.update(dict(tail))
    total_lines = recs[-1][1] if recs else 0
    blocks = _blocks(recs)
    n_guesses = len(res.guesses)
    res.table, other = _choose_block(recs, blocks, full, res, empty_gaps_only=True)
    if res.table["first_rec"] + 1 not in full and res.table["first_rec"] + 1 < len(recs):
        # The main table starts beyond the rows kept in memory (e.g. after a blank
        # line deep in a big file): fetch the rows around it and decide again.
        lo = max(0, res.table["first_rec"] - 50)
        for i, (_, _, cells) in enumerate(_records(text, d["delimiter"], d["quotechar"], limit=lo + CELL_SAMPLE)):
            if i >= lo:
                full[i] = cells
        del res.guesses[n_guesses:]
        res.table, other = _choose_block(recs, blocks, full, res, empty_gaps_only=True)
    t = res.table

    def line_at(i):  # a table can end right at the end of the file
        return recs[i][0] if i < len(recs) else total_lines
    first, last = t["first_rec"], t["last_rec"]
    widths = Counter(recs[i][2] for i in range(first, last + 1))
    n_fields = widths.most_common(1)[0][0]

    header_rows, data_start, sections, colnum, _ = _layout(full, first, last, t["header_row"] is not None, cautious=True)
    header = _combined_header(full, header_rows, colnum, n_fields)
    _record_layout(res, header_rows, sections, [recs[i][0] for i in header_rows], [recs[i][0] for i in sections])
    if header_rows:
        t["header_row"] = t["start_line"] = recs[header_rows[0]][0]
    else:
        t["header_row"], t["start_line"] = None, line_at(data_start)
    first = header_rows[0] if header_rows else data_start
    body = [full[i] for i in range(data_start, last + 1) if i in full]

    # A totals row at the bottom of the table belongs to the footer.
    if body and _TOTAL.match(next((c for c in body[-1] if c.strip()), "")):
        res.flags.add("totals_row")
        last -= 1
        body = body[:-1]
    # Empty lines inside the table (between groups) are skipped, not rows.
    t["n_rows"] = sum(1 for i in range(data_start, last + 1) if recs[i][2] > 0)
    t["data_start"] = line_at(data_start)
    table_end = recs[last][1] if last >= 0 else 0
    # Blank lines at the very end of a file are not a footer.
    content_end = next((r[1] for r in reversed(recs) if not r[4]), table_end)
    t["footer_lines"] = max(0, content_end - table_end)
    footer = [full.get(i) for i in range(last + 1, len(recs))]
    footer_text = [c for f in footer if f for c in f if c.strip()]
    if footer_text:
        if _TOTAL.match(footer_text[0]):
            res.flags.add("totals_row")
        if any(not _TOTAL.match(c) and cell_type(c) == "text" for c in footer_text):
            res.flags.add("footer_notes")
    if t["start_line"] > 0 and not other and any(not r[4] for r in recs[:first]):
        res.flags.add("metadata_lines")
    if other:
        res.flags.add("multiple_tables")
        res.other_tables = other
    if any(recs[i][1] - recs[i][0] > 1 for i in range(first, last + 1)):
        res.flags.add("multiline_fields")
    if len(Counter(recs[i][2] for i in range(first, last + 1))) > 1:
        res.flags.add("ragged_rows")

    _number_format(body, res)
    _header_flags(header, body, res)
    res.frame = _load_frame(text, res, _column_names(header, n_fields), line_at(data_start))
    res.columns = list(res.frame.columns)
    for key in ("first_rec", "last_rec"):
        t.pop(key)


def _combined_header(full, header_rows, colnum, n_fields, merges=None):
    """The header as one list of cells. A single header row keeps its exact text
    (' Cust Name ' stays as written); several rows are joined per column."""
    if not header_rows:
        return None
    if len([i for i in header_rows if i != colnum]) == 1 and not merges:
        return list(full[next(i for i in header_rows if i != colnum)])
    return _header_names(full, header_rows, colnum, n_fields, merges)


def _record_layout(res, header_rows, sections, header_lines, section_lines):
    t = res.table
    t["header_rows"] = header_lines
    t["section_rows"] = section_lines
    if len(header_rows) > 1:
        res.flags.add("multirow_header")
        res.guess("header_rows", header_lines, 0.7, header_lines[-1:],
                  f"{len(header_rows)} rows of headings above the first row of numbers")
    if sections:
        res.flags.add("section_rows")
        res.guess("section_rows", section_lines[:10], 0.7, None,
                  f"{len(sections)} rows with text only in the first columns (e.g. group names)")


def _column_names(header, n_fields):
    """Names the way pandas makes them ('Unnamed: 3', 'Date.1'), but always one per
    field, so a damaged header row can't drop or shift a column."""
    if header is None:
        return list(range(n_fields))
    names, seen = [], Counter()
    for i in range(n_fields):
        h = header[i] if i < len(header) else ""
        base = h if h.strip() else f"Unnamed: {i}"
        names.append(f"{base}.{seen[base]}" if seen[base] else base)
        seen[base] += 1
    return names


def _blocks(recs):
    """Runs of non-blank records, split at blank records."""
    blocks, cur = [], []
    for i, r in enumerate(recs):
        if r[4]:
            if cur:
                blocks.append(cur)
            cur = []
        else:
            cur.append(i)
    if cur:
        blocks.append(cur)
    return blocks


def _choose_block(recs, blocks, full, res, merge_gaps=True, empty_gaps_only=False):
    k = Counter(recs[i][3] for b in blocks for i in b).most_common(1)[0][0]
    # The main table is the block with the most records of the common width.
    def rows_of_width(b, w):
        return sum(1 for i in b if recs[i][3] >= max(2, w - 1))

    main = max(blocks, key=lambda b: rows_of_width(b, k))
    k = Counter(recs[i][3] for i in main).most_common(1)[0][0]

    def form_like(b):
        # "Facility: | Conover, NC" rows are a form above a table, not a table.
        return sum(1 for i in b if _form_row(full.get(i, []))) >= len(b) / 2

    def notes_like(b):
        # Numbered footnotes ("1 | Total number of ATMs ...") are not a second table.
        long_text = sum(1 for i in b if any(len(c) > 40 and cell_type(c) == "text" for c in full.get(i, [])))
        return long_text >= len(b) / 2
    # Title lines inside the block (e.g. "PREAMBLE,,,,") are much narrower than the table.
    # Wide tables may lose a field to damage; narrow ones (a 3-column table under a
    # 2-column "Contract: 96034600" block) must be their full width.
    tolerance = 1 if k > 4 else 0
    first = next(i for i in main if recs[i][3] >= max(2, k - tolerance) or k == 1)
    # A header with a stray quote or a missing separator is narrower than the
    # table but still the header: all text, directly on top, at least half as wide.
    above = first - 1
    if k >= 3 and above >= main[0] and above in full and recs[above][3] >= max(2, k // 2) \
            and all(cell_type(c) in ("text", "empty") for c in full[above]):
        first = above
    last = max(i for i in main if recs[i][3] >= max(1, k // 2))
    # Spreadsheets and exports often split one table into groups with blank rows.
    # A neighbouring block of the same width continues the table when the later of
    # the two starts with data rather than with its own header.
    continued = []
    if merge_gaps:
        numcols = _numeric_columns(full, first, min(last, first + 300))  # same window as the header step

        def fits(b, gap):
            wide = Counter(recs[i][3] for i in b).most_common(1)[0][0]
            # In text files only truly empty lines may sit inside a table: pandas
            # skips those but reads ",,," as a row, and the row counts must agree.
            gap_ok = len(gap) <= 2 and (not empty_gaps_only or all(recs[i][2] == 0 for i in gap))
            return bool(numcols) and gap_ok and abs(wide - k) <= tolerance

        def starts_with_data(i):
            row0, row1 = full.get(i, []), full.get(i + 1, [])
            label_then_data = (len(_nonempty(row0)) <= 2 and not any(_typed(c) for _, c in _nonempty(row0))
                               and _data_like(row1, numcols))
            return _data_like(row0, numcols) or label_then_data

        pos = blocks.index(main)
        for b in reversed(blocks[:pos]):  # backward: this part starts with data, so it continues b
            if not (fits(b, range(b[-1] + 1, first)) and starts_with_data(first)):
                break
            continued.append(b)
            first = b[0]
        for b in blocks[pos + 1:]:  # forward: b starts with data, so it continues this part
            if not (fits(b, range(last + 1, b[0])) and starts_with_data(b[0])):
                break
            continued.append(b)
            last = max(i for i in b if recs[i][3] >= max(1, k // 2))
        if continued:
            res.guess("table_groups", len(continued) + 1, 0.7, 1,
                      f"{len(continued)} more blocks across blank rows continue the table (same width, start with data)")
    other = [{"start_line": recs[b[0]][0], "n_records": len(b)}
             for b in blocks if b is not main and b not in continued and len(b) >= 3 and rows_of_width(b, 2) >= 3
             and not notes_like(b) and not form_like(b)]

    has_header, why, conf = _has_header(full.get(first), [full[i] for i in range(first + 1, min(last + 1, first + 200)) if i in full])
    res.guess("header", has_header, conf, not has_header, why)
    start_line = recs[first][0]
    res.guess("start_line", start_line, 0.9 if start_line == 0 else 0.7, None,
              "first record of the main table" + ("" if start_line == 0 else f"; {start_line} lines above it"))
    table = {"header_row": start_line if has_header else None, "start_line": start_line,
             "first_rec": first, "last_rec": last}
    return table, other


# ---------- header rows, section rows, data start ----------

_TYPED = {"number", "money", "percent", "date", "time", "datetime", "email", "url"}  # values, never headings
_YEAR = re.compile(r"^\s*(19|20)\d\d\s*$")


def _typed(cell: str) -> bool:
    return cell_type(cell) in _TYPED


def _nonempty(cells):
    return [(j, c) for j, c in enumerate(cells) if c.strip()]


def _numeric_columns(full, lo, hi):
    seen, typed = Counter(), Counter()
    for i in range(lo, hi + 1):
        for j, c in _nonempty(full.get(i, [])):
            seen[j] += 1
            typed[j] += _typed(c)
    return {j for j in seen if seen[j] >= 3 and typed[j] / seen[j] >= 0.6}


def _is_column_numbers(cells) -> bool:
    """A row like 1 | 2 | 3 | 4 under a header numbers the columns; it is not data."""
    vals = [c.strip() for _, c in _nonempty(cells)]
    if len(vals) < 3 or not all(v.isdigit() for v in vals):
        return False
    nums = [int(v) for v in vals]
    return nums[0] in (0, 1) and nums == list(range(nums[0], nums[0] + len(nums)))


def _data_like(cells, numcols) -> bool:
    cells_in = [c for j, c in _nonempty(cells) if j in numcols]
    return bool(cells_in) and sum(map(_typed, cells_in)) / len(cells_in) >= 0.5 and not _is_column_numbers(cells)


def _section_like(cells, left) -> bool:
    """'Public Sector Banks': text only, in the first one or two columns of the table."""
    ne = _nonempty(cells)
    return bool(ne) and all(j <= left + 1 and not _typed(c) for j, c in ne)


_FORM_CELL = re.compile(r"^\s*[A-Za-z][\w .()/&#-]{0,40}:(\s+\S.*)?$")


def _form_row(cells) -> bool:
    """'Facility: | Conover, NC' or 'K term: 2/28/2002' are form fields (a label and
    its value), which sit around tables but are never column headings."""
    return any(_FORM_CELL.match(c) and not _typed(c) for _, c in _nonempty(cells))


MAX_EXTRA_HEADER_ROWS = 4  # more than this below the first heading means detection failed


def _repeats_body(cells, full, lo, hi) -> bool:
    """Header text doesn't recur in the data below it; data values do ('NO', 'A', 'P2')."""
    seen = {}
    for i in range(lo, min(hi, lo + 200) + 1):
        for j, c in _nonempty(full.get(i, [])):
            seen.setdefault(j, set()).add(c.strip())
    ne = _nonempty(cells)
    hits = sum(1 for j, c in ne if c.strip() in seen.get(j, ()))
    return bool(ne) and (hits >= 2 or hits / len(ne) >= 0.3)


_DIVIDER = re.compile(r"^[\s\-=_*#+~.|]+$")


def _kind(cell: str) -> str:
    """What a cell holds: a value (number, date...), a code with digits (P2, 1560mil) or words."""
    if _typed(cell):
        return "value"
    return "code" if any(ch.isdigit() for ch in cell) else "words"


def _like_rows_below(cells, full, lo, hi) -> bool:
    """A heading differs in kind from the cells under it ('Mid X' over '1560mil'); a data
    row doesn't ('P2' over 'P3'). True when the row looks like the rows below it."""
    below = {}
    for i in range(lo, min(hi, lo + 50) + 1):
        for j, c in _nonempty(full.get(i, [])):
            below.setdefault(j, Counter())[_kind(c)] += 1
    compared = [(_kind(c), below[j].most_common(1)[0][0]) for j, c in _nonempty(cells) if j in below]
    if len(compared) < 2:
        return False
    return sum(a == b for a, b in compared) / len(compared) >= 0.6


_DRAWN_LINE = re.compile(r"^\s*[-=_*~]{4,}\s*$")


def _divider_row(cells) -> bool:
    """'-----,-----,=====' or 'Protein hits,--------': a drawn line, decoration not headings."""
    ne = _nonempty(cells)
    return bool(ne) and (all(_DIVIDER.match(c) for _, c in ne) or any(_DRAWN_LINE.match(c) for _, c in ne))


def _comment_row(cells) -> bool:
    """'# Generated with coords=(...)': a comment line, never a heading. A comment reads
    like prose after the '#', so a column named '#' or '#EQUIPMENT' is not one."""
    ne = _nonempty(cells)
    if not ne or not ne[0][1].lstrip().startswith("#"):
        return False
    return len(ne) <= 2 or " " in ne[0][1].strip().lstrip("#").strip()


def _layout(full, first, last, has_header, merges=None, cautious=False):
    """Header rows (possibly several), where data starts, and section rows.
    Returns (header_rows, data_start, section_rows, column_number_row, left_column).

    `cautious` (text files): multi-row headers are rare there, and wrongly taking a data
    row as a header loses it silently, while missing a units row leaves a stray text
    value that Step 3 catches. So an extra header row must put words over a number
    column, as '(%)' or 'Numeric' does."""
    merges = merges or {}
    probe = range(first, min(last, first + 300) + 1)
    used = [j for i in probe for j, _ in _nonempty(full.get(i, []))]
    left, right = (min(used), max(used)) if used else (0, 0)
    numcols = _numeric_columns(full, first + 1, min(last, first + 300))
    header, sections, colnum = ([first] if has_header else []), [], None
    start = first + 1 if has_header else first
    if numcols:
        data_start = next((i for i in range(start, last + 1) if _data_like(full.get(i, []), numcols)), start)
    else:
        data_start = start  # an all-text table: nothing tells header rows from data rows
    def over_numbers(cells):
        return any(j in numcols and _kind(c) == "words" for j, c in _nonempty(cells))

    extra = []
    for i in range(start, data_start):
        cells = full.get(i, [])
        if _is_blank(cells) or _comment_row(cells) or _form_row(cells) or _divider_row(cells):
            continue
        if _is_column_numbers(cells):
            colnum = i
            header.append(i)
        elif sections or (header and _section_like(cells, left)):
            sections.append(i)
        elif (any(_typed(c) and not _YEAR.match(c) for _, c in _nonempty(cells))
              or _repeats_body(cells, full, i + 1, last) or _like_rows_below(cells, full, i + 1, last)):
            data_start = i  # it holds values, repeats them, or looks like the rows below: it's data
            break
        elif cautious and not over_numbers(cells):
            data_start = i  # a text file needs clear evidence before a second header row
            break
        else:
            header.append(i)
            extra.append(i)
    if len(extra) > MAX_EXTRA_HEADER_ROWS:
        # That many heading rows means the data rows didn't look like data (for example,
        # every value is text). One header row is the safer reading.
        header, sections, colnum, data_start = ([first] if has_header else []), [], None, start
    header = [i for i in header if i == colnum or not (_form_row(full.get(i, [])) or _comment_row(full.get(i, []))
                                                       or _divider_row(full.get(i, [])))]

    def merged_heading(j, col):
        # A one-cell line above the table is a heading only if a merged cell spreads it
        # over some columns; one spread over (almost) the whole table is a title.
        for c1, c2, _ in merges.get(j, []):
            if c1 <= col <= c2 and c2 > c1 and (c2 - c1 + 1) < 0.8 * (right - left + 1):
                return True
        return False

    # Header rows above: text rows with several cells, or a merged heading over some
    # columns. Values, forms, comments, titles and repeated data values stop the search.
    if numcols or not has_header:
        j, skipped = (header[0] if header else data_start) - 1, 0
        while j >= 0 and j in full:
            cells = full[j]
            if _is_blank(cells):
                if skipped:
                    break
                skipped, j = 1, j - 1
                continue
            ne = _nonempty(cells)
            single = len(ne) == 1 and (ne[0][0] <= left or not merged_heading(j, ne[0][0]))
            if (single or _form_row(cells) or _comment_row(cells) or _divider_row(cells)
                    or any(_typed(c) and not _YEAR.match(c) for _, c in ne)
                    or _repeats_body(cells, full, data_start, last)
                    or _like_rows_below(cells, full, data_start, last)
                    or (cautious and header and not over_numbers(cells))):
                break
            header.insert(0, j)
            skipped, j = 0, j - 1
        # A header found above a gap may show that the row taken for the header below it
        # was really the first data row ('Designator...' / blank / 'P2, HDR1X8, 1560mil').
        if has_header and header and header[0] < first and first in header                 and _like_rows_below(full.get(first, []), full, first + 1, last):
            header.remove(first)
            data_start = min(data_start, first)
    if numcols:
        sections += [i for i in range(data_start, last + 1)
                     if i in full and not _is_blank(full[i]) and _section_like(full[i], left)
                     and not _data_like(full[i], numcols)]
    # A section row labels the rows under it, so the table starts at the first
    # one: every section row is then inside the table, listed the same way.
    if sections and sections[0] < data_start:
        data_start = sections[0]
    return header, data_start, sections, colnum, left


def _header_names(full, header_rows, colnum, n_cols, merges=None):
    """One name per column from one or more header rows: merged cells spread their
    value; a heading carries right until the next heading (unless a heading above
    it ends there); the lowest row never carries; column-number rows are left out."""
    rows = []
    for i in header_rows:
        if i == colnum:
            continue
        cells = list(full.get(i, [])) + [""] * n_cols
        cells = [" ".join(c.split()) for c in cells[:n_cols]]  # also folds line breaks inside a heading
        for c1, c2, value in (merges or {}).get(i, []):
            for c in range(c1, min(c2, n_cols - 1) + 1):
                cells[c] = " ".join(value.split())
        rows.append(cells)
    for r in range(len(rows) - 1):
        for j in range(1, n_cols):
            if not rows[r][j] and rows[r][j - 1] and not (r and rows[r - 1][j] != rows[r - 1][j - 1]):
                rows[r][j] = rows[r][j - 1]
    names = []
    for j in range(n_cols):
        parts = []
        for r in rows:
            if r[j] and (not parts or parts[-1] != r[j]):
                parts.append(r[j])
        names.append(" / ".join(parts))
    return names


def _has_header(first, body):
    if not first:
        return True, "no rows to compare; assume a header", 0.5
    if not body:
        # Nothing to compare with: a lone row of numbers or dates is data, not a header.
        ne = [c for c in first if c.strip()]
        typed = sum(map(_typed, ne))
        if ne and typed > len(ne) / 2:
            return False, f"only one row, and {typed} of its {len(ne)} cells are values", 0.6
        return True, "only one row, mostly text; assume a header", 0.5
    votes_for = votes_against = 0
    for j, head in enumerate(first):
        col = [r[j] for r in body if j < len(r) and r[j].strip()]
        if not col:
            continue
        body_type = Counter(cell_type(c) for c in col).most_common(1)[0][0]
        head_type = cell_type(head)
        if head_type in ("text", "empty") and body_type != "text":
            votes_for += 1
        elif head_type == body_type and head_type != "text":
            votes_against += 1
        elif head_type == "text" and body_type == "text" and head.strip() and head not in col:
            votes_for += 0.5
    if votes_against > votes_for:
        return False, f"first row looks like data ({votes_against} columns match the body's type)", 0.8
    total = votes_for + votes_against
    return True, f"first row differs from the body in {votes_for:g} columns", 0.95 if total and votes_for >= 1 else 0.6


# ---------- numbers and headers ----------

_EU_FULL = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+,\d+$")
_EU_DEC = re.compile(r"^[+-]?\d+,(\d{1,2}|\d{4,})$")
_US_FULL = re.compile(r"^[+-]?\d{1,3}(,\d{3})+\.\d+$")
_US_THOU = re.compile(r"^[+-]?\d{1,3}(,\d{3})+$")
_INDIAN = re.compile(r"^[+-]?\d{1,2}(,\d{2})+,\d{3}(\.\d+)?$")
_DOT_DEC = re.compile(r"^[+-]?\d*\.(\d{1,2}|\d{4,})$")
_MONEY_STRIP = re.compile(r"^\s*(₹|Rs\.?|\$|€|£)\s?|\s?(₹|€|£)\s*$")


def _number_format(body, res: ReadResult):
    width = max((len(r) for r in body[:50]), default=1) or 1
    rows = max(200, min(CELL_SAMPLE, 100_000 // width))  # at most ~100,000 cells, whatever the width
    cells = [_MONEY_STRIP.sub("", c.strip()) for r in body[:rows] for c in r]
    eu = sum(1 for c in cells if _EU_FULL.match(c) or _EU_DEC.match(c))
    eu_thousands = sum(1 for c in cells if _EU_FULL.match(c))
    indian = sum(1 for c in cells if _INDIAN.match(c))
    us_thousands = sum(1 for c in cells if _US_FULL.match(c) or _US_THOU.match(c)) + indian
    dot = sum(1 for c in cells if _DOT_DEC.match(c)) + sum(1 for c in cells if _US_FULL.match(c))
    d = res.dialect
    if eu > dot:
        d["decimal"] = res.guess("decimal", ",", eu / (eu + dot), ".", f"{eu} cells like 1.234,50 or 12,5; {dot} like 12.50")
        res.flags.add("decimal_comma")
        if eu_thousands:
            d["thousands"] = res.guess("thousands", ".", 0.9, None, f"{eu_thousands} cells group thousands with '.'")
            res.flags.add("thousands_separator")
    else:
        res.guess("decimal", ".", 1.0 if not eu else dot / (eu + dot), ",", f"{dot} cells like 12.50; {eu} like 12,5")
        if us_thousands:
            d["thousands"] = res.guess("thousands", ",", 0.9, None,
                                       f"{us_thousands} cells group digits with ','" + (f", {indian} in Indian lakh style" if indian else ""))
            res.flags.add("thousands_separator")
    if indian:
        res.flags.add("indian_grouping")


def _header_flags(header, body, res: ReadResult):
    if not header:
        return
    trailing = len(header) > 1 and not header[-1].strip() and body and all(
        len(r) == len(header) and not r[-1].strip() for r in body)
    if trailing:
        res.flags.add("trailing_delimiter")
        res.table["empty_columns"] = [f"Unnamed: {len(header) - 1}"]
        header = header[:-1]
    if any(h != h.strip() or not h.strip() for h in header):
        res.flags.add("messy_headers")
    named = [h.strip() for h in header if h.strip()]
    if len(named) != len(set(named)):
        res.flags.add("duplicate_headers")
    if not header[0].strip() or header[0].strip().lower() in ("unnamed: 0", "index"):
        col = [r[0].strip() for r in body if r]
        if col and all(c.isdigit() for c in col):
            nums = [int(c) for c in col]
            if nums == list(range(nums[0], nums[0] + len(nums))) and nums[0] in (0, 1):
                res.flags.add("leftover_index")


def _load_frame(text: str, res: ReadResult, names: list, data_line: int) -> pd.DataFrame:
    d, t = res.dialect, res.table
    kw = dict(sep=d["delimiter"] or "\x1f", skiprows=data_line, nrows=t["n_rows"], header=None, names=names,
              dtype=str, keep_default_na=False, on_bad_lines="skip", skipinitialspace=bool(d.get("skipinitialspace")),
              quotechar=d["quotechar"])
    if d["escapechar"] and d["escapechar"] != d["quotechar"]:
        kw["escapechar"] = d["escapechar"]
    try:
        frame = pd.read_csv(io.StringIO(text), **kw)
    except pd.errors.ParserError as err:
        # An unclosed quote swallows the rest of the file. Read again treating
        # quotes as ordinary characters, and say so.
        res.flags.add("ragged_rows")
        res.guess("quoting", "off", 0.5, "on", f"quoted reading failed ({err}); quotes read as plain text")
        frame = pd.read_csv(io.StringIO(text), **{**kw, "quoting": csv.QUOTE_NONE})
    return frame.drop(columns=t.get("empty_columns", []), errors="ignore")


# ---------- Excel ----------

def _read_xlsx(data: bytes, res: ReadResult, wanted: str | None = None):
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
        can_merge = True
    except Exception as exc:
        # Some real workbooks (e.g. with a damaged pivot-table cache) only open in
        # read-only mode, which skips those parts but loses merged-cell information.
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        can_merge = False
        res.guess("excel_mode", "read-only", 0.7, "full",
                  f"full mode failed ({type(exc).__name__}: {exc}); merged cells not used")
    # Hidden sheets hold lookups, logs and tool data, not the table someone meant to share.
    visible = [ws for ws in wb.worksheets if getattr(ws, "sheet_state", "visible") == "visible"] or wb.worksheets
    sheets = {ws.title: [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
              for ws in visible}
    filled = {name: sum(1 for r in rows for c in r if c.strip()) for name, rows in sheets.items()}
    if sum(1 for n in filled.values() if n) > 1:
        res.flags.add("multiple_sheets")
    ranked = sorted(filled, key=filled.get, reverse=True)
    hidden = len(wb.worksheets) - len(visible)
    if wanted is not None:
        if wanted not in wb.sheetnames:
            raise ValueError(f"no sheet named {wanted!r}; sheets are {wb.sheetnames}")
        sheet = wanted
        if sheet not in sheets:  # asked for a hidden sheet by name: read it anyway
            sheets[sheet] = [["" if v is None else str(v) for v in row] for row in wb[sheet].iter_rows(values_only=True)]
            filled[sheet] = sum(1 for r in sheets[sheet] for c in r if c.strip())
        res.guess("sheet", sheet, 1.0, None, "chosen by the caller")
    else:
        sheet = ranked[0]
        res.guess("sheet", sheet, filled[sheet] / max(1, sum(filled.values())), ranked[1] if len(ranked) > 1 else None,
                  f"{filled[sheet]} filled cells, the most of {len(sheets)} visible sheets"
                  + (f"; {hidden} hidden sheets ignored" if hidden else ""))
    rows = sheets[sheet]
    res.dialect = None
    if not filled[sheet]:
        res.table = {"header_row": None, "start_line": 0, "n_rows": 0, "footer_lines": 0, "sheet": sheet}
        res.error = "the sheet is empty"
        return
    merges = {}
    for m in (wb[sheet].merged_cells.ranges if can_merge else []):
        value = rows[m.min_row - 1][m.min_col - 1] if m.min_row - 1 < len(rows) else ""
        for r in range(m.min_row - 1, m.max_row):
            merges.setdefault(r, []).append((m.min_col - 1, m.max_col - 1, value))

    recs = [(i, i + 1, len(r), _width(r), _is_blank(r)) for i, r in enumerate(rows)]
    full = dict(enumerate(rows))
    table, other = _choose_block(recs, _blocks(recs), full, res)
    first, last = table.pop("first_rec"), table.pop("last_rec")
    header_rows, data_start, sections, colnum, left = _layout(full, first, last, table["header_row"] is not None, merges)
    right = max((j for i in (header_rows + list(range(data_start, last + 1))) for j, _ in _nonempty(rows[i])), default=0)
    n_cols = right + 1
    header = _combined_header(full, header_rows, colnum, n_cols, {i: merges[i] for i in header_rows if i in merges})
    res.table = table
    _record_layout(res, header_rows, sections, header_rows, sections)
    table["header_row"] = table["start_line"] = header_rows[0] if header_rows else None
    if not header_rows:
        table["start_line"] = data_start
    body_idx = [i for i in range(data_start, last + 1) if not _is_blank(rows[i])]  # blank group gaps aren't rows
    if body_idx and _TOTAL.match(next((c for c in rows[body_idx[-1]] if c.strip()), "")):
        res.flags.add("totals_row")
        body_idx.pop()
    last = body_idx[-1] if body_idx else data_start - 1
    body = [rows[i] for i in body_idx]
    after = [c for r in rows[last + 1:] for c in r if c.strip()]
    if after and _TOTAL.match(after[0]):
        res.flags.add("totals_row")
    if after and any(not _TOTAL.match(c) and cell_type(c) == "text" for c in after):
        res.flags.add("footer_notes")
    start = table["start_line"]
    if start > 0 and not other and any(not r[4] for r in recs[:start]):
        res.flags.add("metadata_lines")
    if other:
        res.flags.add("multiple_tables")
        res.other_tables = other
    content_end = max((i + 1 for i, r in enumerate(rows) if not _is_blank(r)), default=last + 1)
    table.update(n_rows=len(body), footer_lines=max(0, content_end - (last + 1)), sheet=sheet, data_start=data_start,
                 sheets=[n for n in ranked if filled[n]])   # filled visible sheets, fullest first

    # Keep only the table's own columns (sheets often have empty margin columns).
    names = _column_names(header[left:n_cols] if header else None, n_cols - left)
    _header_flags(header[left:n_cols] if header else None, [r[left:n_cols] for r in body], res)
    grid = [(r + [""] * n_cols)[left:n_cols] for r in body]
    res.frame = pd.DataFrame(grid, columns=names, dtype="string") if grid else pd.DataFrame(columns=names)
    raw_rows = [list(r) for r in wb[sheet].iter_rows(values_only=True)]
    raw_grid = [(raw_rows[i] + [None] * n_cols)[left:n_cols] for i in body_idx]
    res.raw = pd.DataFrame(raw_grid, columns=names, dtype=object) if raw_grid else None
    res.columns = list(res.frame.columns)
