"""Part 4: splitters for cells that hold several facts.

Each splitter has detect(values) -> a spec or None, and split(series, spec) -> {new column: Series}. A
splitter is used only when most non-empty cells fit its pattern, so it never guesses at a column that
merely contains one odd cell. Each was proven on real cells (a 187,531-row property file) and on
generated cases (tests/test_features.py).

    position_of   '2 out of 4', 'Ground out of 10', '3/7'      -> <col>_number, <col>_total
    counts_by     '1 Covered, 2 Open'                           -> <col>_covered, <col>_open
    options       'Garden/Park, Main Road'                      -> <col>_garden_park, <col>_main_road
    leading_count '3 BHK Flat for sale ...' (free text)         -> <col>_bhk
"""
from __future__ import annotations

import re

import pandas as pd

from .values import parse_open

FIT = 0.9                      # share of non-empty cells a pattern must fit
MAX_OPTIONS = 15
MAX_LABELS = 6
# Words for a position below or at street level: 'Ground out of 4' is floor 0.
LEVEL_WORDS = {"ground": 0, "ground floor": 0, "lower ground": -1, "upper ground": 0, "basement": -1,
               "upper basement": -1, "lower basement": -2, "stilt": 0}
_POSITION = re.compile(r"^\s*(?P<pos>[A-Za-z ]+?|-?\d+)\s*(?:out of|of|/)\s*(?P<total>\d+)\s*$", re.I)
_POSITION_ALONE = re.compile(r"^\s*(?P<pos>[A-Za-z ]+?|-?\d+)\s*$")
_COUNT_ITEM = re.compile(r"^\s*(?P<n>\d+)\s+(?P<label>[A-Za-z][A-Za-z ]*?)\s*$")
_LEADING = re.compile(r"^\s*(?P<n>\d+(?:\.\d+)?)\s+(?P<word>[A-Za-z]+)\b")


def slug(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", str(text).lower()).strip("_") or "x"


def _cells(s: pd.Series) -> list[str]:
    return [str(v).strip() for v in s.dropna().tolist() if str(v).strip() and str(v).strip().lower() != "nan"]


def _position(text: str):
    """'2' -> 2, 'Ground' -> 0, 'Lower Basement' -> -2; None if not a position."""
    t = text.strip().lower()
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    return LEVEL_WORDS.get(t)


# ---------------------------------------------------------------- '2 out of 4'

def detect_position_of(values) -> dict | None:
    cells = _cells(values)
    if len(cells) < 20:
        return None
    pairs = [m for m in (_POSITION.match(c) for c in cells) if m]
    alone = [m for m in (_POSITION_ALONE.match(c) for c in cells) if m and _position(m.group("pos")) is not None]
    # Most cells say 'x out of y'; a bare position ('7', 'Ground') still fits, it just has no total.
    if len(pairs) < 0.5 * len(cells) or len(pairs) + len(alone) < FIT * len(cells):
        return None
    readable = sum(1 for m in pairs if _position(m.group("pos")) is not None)
    if readable < FIT * len(pairs):
        return None
    return {"kind": "position_of", "levels": LEVEL_WORDS}


def split_position_of(s: pd.Series, spec: dict, name: str) -> dict:
    pos, total = [], []
    for v in s.tolist():
        t = "" if v is None or (isinstance(v, float) and v != v) else str(v)
        m = _POSITION.match(t)
        if m:
            pos.append(_position(m.group("pos"))), total.append(int(m.group("total")))
            continue
        m = _POSITION_ALONE.match(t)
        pos.append(_position(m.group("pos")) if m else None), total.append(None)
    return {f"{name}_number": pd.Series(pos, index=s.index, dtype="Float64"),
            f"{name}_total": pd.Series(total, index=s.index, dtype="Float64")}


# ---------------------------------------------------------------- '1 Covered, 2 Open'

def detect_counts_by(values) -> dict | None:
    cells = _cells(values)
    if len(cells) < 20:
        return None
    labels, fit = {}, 0
    for c in cells:
        items = [i for i in c.split(",") if i.strip()]
        ms = [_COUNT_ITEM.match(i) for i in items]
        if items and all(ms):
            fit += 1
            for m in ms:
                k = m.group("label").strip().lower()
                labels[k] = labels.get(k, 0) + 1
    if fit < FIT * len(cells) or not 1 <= len(labels) <= MAX_LABELS:
        return None
    return {"kind": "counts_by", "labels": sorted(labels, key=lambda k: -labels[k])}


def split_counts_by(s: pd.Series, spec: dict, name: str) -> dict:
    out = {k: [] for k in spec["labels"]}
    for v in s.tolist():
        t = "" if v is None or (isinstance(v, float) and v != v) else str(v).strip()
        got = {}
        ok = bool(t)
        for item in [i for i in t.split(",") if i.strip()]:
            m = _COUNT_ITEM.match(item)
            if not m:
                ok = False
                break
            k = m.group("label").strip().lower()
            got[k] = got.get(k, 0) + int(m.group("n"))
        for k in spec["labels"]:
            out[k].append(got.get(k, 0) if ok else None)    # an empty cell is unknown, not zero
    return {f"{name}_{slug(k)}": pd.Series(v, index=s.index, dtype="Float64") for k, v in out.items()}


# ---------------------------------------------------------------- 'Garden/Park, Main Road'

def detect_options(values) -> dict | None:
    cells = _cells(values)
    if len(cells) < 20:
        return None
    counts, multi = {}, 0
    for c in cells:
        items = [i.strip() for i in c.split(",") if i.strip()]
        multi += len(items) > 1
        for i in set(items):
            counts[i] = counts.get(i, 0) + 1
    # A list column: several cells hold more than one option, and the options are few and short.
    if multi < 0.05 * len(cells) or len(counts) > MAX_OPTIONS or any(len(k) > 40 for k in counts):
        return None
    if any(re.fullmatch(r"[\d.,\s]+", k) for k in counts):
        return None                                       # '1,200' is a number, not a list
    return {"kind": "options", "options": sorted(counts, key=lambda k: -counts[k])}


def split_options(s: pd.Series, spec: dict, name: str) -> dict:
    sets = [None if v is None or (isinstance(v, float) and v != v) or not str(v).strip()
            else {i.strip() for i in str(v).split(",") if i.strip()} for v in s.tolist()]
    return {f"{name}_{slug(o)}": pd.Series([None if x is None else (o in x) for x in sets], index=s.index, dtype="boolean")
            for o in spec["options"]}


# ---------------------------------------------------------------- '3 BHK Flat for sale'

def detect_leading_count(values) -> dict | None:
    """Free text that mostly starts with a count of one thing ('3 BHK ...'): the count is a feature."""
    cells = _cells(values)
    if len(cells) < 20:
        return None
    words = {}
    for c in cells:
        m = _LEADING.match(c)
        if m:
            w = m.group("word").lower()
            words[w] = words.get(w, 0) + 1
    if not words:
        return None
    word, hits = max(words.items(), key=lambda kv: kv[1])
    if hits < 0.5 * len(cells):
        return None
    return {"kind": "leading_count", "word": word, "share": round(hits / len(cells), 4)}


def split_leading_count(s: pd.Series, spec: dict, name: str) -> dict:
    out = []
    for v in s.tolist():
        t = "" if v is None or (isinstance(v, float) and v != v) else str(v)
        m = _LEADING.match(t)
        if m and m.group("word").lower() == spec["word"]:
            out.append(float(m.group("n")))
            continue
        opened = parse_open(" ".join(t.split()[:2]))      # '> 10 BHK': the bound
        out.append(float(opened[0]) if opened and t.lower().split()[2:3] == [spec["word"]] else None)
    return {f"{name}_{slug(spec['word'])}": pd.Series(out, index=s.index, dtype="Float64")}


DETECT = [detect_position_of, detect_counts_by, detect_options]          # for category-like columns
SPLIT = {"position_of": split_position_of, "counts_by": split_counts_by, "options": split_options,
         "leading_count": split_leading_count}


def detect(values, free_text: bool = False) -> dict | None:
    """The first splitter whose pattern most cells fit. Structured patterns ('2 out of 4') come first, even
    in a column called free text; a count at the start of real text ('3 BHK ...') only after them."""
    for d in DETECT:
        spec = d(values)
        if spec:
            return spec
    return detect_leading_count(values) if free_text else None


def split(s: pd.Series, spec: dict, name: str) -> dict:
    return SPLIT[spec["kind"]](s, spec, name)
