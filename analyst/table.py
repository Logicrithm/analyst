"""Part 1, Step 4: understand the whole table.

    cols = profile_columns(res); label_columns(res, cols)
    info = describe_table(res, cols)
    info.key, info.grain, info.kind, info.layout, info.frequency, info.target_candidates, info.flags

Rules from the research (docs/research/notes/dataset_structure.md):
- Keys can be computed exactly, but most combinations that happen to be unique are
  accidents. A key of several columns must look like a grid (8 stores x 12 months = 96
  rows), not a coincidence of random values.
- Nothing classifies the kind of dataset automatically; clear signals are used and the
  evidence is written down.
- No tool picks the target reliably (every AutoML system makes the user name it), so
  targets are suggestions with reasons, for the person to confirm in Step 5.
"""
from __future__ import annotations

import itertools
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

from analyst.meaning import header_words
from analyst.numfmt import indian

TIME_LABELS = {"date", "datetime"}
KEY_LABELS = {"id", "date", "datetime", "geo", "nominal", "ordinal"}
QUANTITY_LABELS = {"measure", "count", "currency", "percentage"}
NEVER_TARGET = {"id", "date", "datetime", "text", "geo", "pii_name", "pii_email", "pii_phone", "pii_aadhaar",
                "pii_pan"}

_EXPERIMENT_WORDS = {"variant", "treatment", "arm", "cohort", "experiment", "bucket", "condition"}
_EVENT_WORDS = {"event", "action", "activity"}
_TXN_WORDS = {"order", "orders", "txn", "transaction", "transactions", "invoice", "bill", "payment", "purchase",
              "receipt", "sale"}
_SURVEY_WORDS = {"response", "respondent", "household", "survey", "participant", "questionnaire"}
_LIKERT = {"very dissatisfied", "dissatisfied", "satisfied", "very satisfied", "strongly disagree", "disagree",
           "agree", "strongly agree", "never", "rarely", "sometimes", "often", "always"}
_OUTCOME_WORDS = {"target", "label", "outcome", "result", "churn", "churned", "converted", "conversion", "default",
                  "defaulted", "survived", "fraud", "approved", "approval", "diagnosis", "attrition",
                  "clicked", "purchased", "won", "class", "y", "success", "successful", "summit", "summited",
                  "passed", "pass", "winner", "admitted", "retained", "completed", "left", "quit"}
# Word starts that name an outcome in any form: fraudulent, refused, cancelled, readmitted.
_OUTCOME_STEMS = ("fraud", "churn", "default", "convert", "surviv", "approv", "attrit", "reject", "refus",
                  "cancel", "diagnos", "readmit", "purchas")
_PERIOD_HEADER = [
    (re.compile(r"^[A-Za-z]{3,9}[- ]\d{2,4}$"), "month", "MS"),
    (re.compile(r"^\d{4}[-/]\d{1,2}$"), "month", "MS"),
    (re.compile(r"^(Q[1-4][- ]?\d{2,4}|\d{4}[- ]?Q[1-4])$", re.I), "quarter", "QS"),
    (re.compile(r"^(FY)?\s?(19|20)\d{2}(-\d{2})?$", re.I), "year", "YS"),
    # bare month names ("Jan", "February"); at least three such columns are needed, as for the others
    (re.compile(r"^(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|"
                r"oct(ober)?|nov(ember)?|dec(ember)?)\.?$", re.I), "month", "MS"),
]


@dataclass
class TableInfo:
    n_rows: int
    duplicate_rows: int = 0
    key: list[str] = field(default_factory=list)
    key_evidence: str = ""
    functional_dependencies: list[dict] = field(default_factory=list)
    grain: str = ""
    kind: str = "cross_sectional"
    kind_evidence: str = ""
    layout: str = "tidy"
    reshape: dict | None = None
    time_column: str | None = None
    entity_column: str | None = None
    frequency: str | None = None
    missing_periods: list[str] = field(default_factory=list)
    target_candidates: list[dict] = field(default_factory=list)   # strong: [{"column", "score", "reasons"}]
    target_guesses: list[dict] = field(default_factory=list)      # weak, to fill the list to 3 for Step 5
    leakage_columns: list[str] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["flags"] = sorted(self.flags)
        return d


ROW_NUMBER_HEADERS = {"index", "idx", "row", "rownum", "row_no", "row_number", "sl_no", "s_no", "sno", "sr_no", "srno",
                      "serial_no", "serial_number", "unnamed_0", "level_0"}


def describe_table(res, cols) -> TableInfo:
    frame = res.frame
    info = TableInfo(n_rows=0 if frame is None else len(frame))
    if frame is None or not len(frame):
        return info
    by_name = {c.name: c for c in cols}
    # The reader flags a leftover row number (a blank header over 0, 1, 2, ...) for the file;
    # it sits in the first column and is never a key or a target.
    if "leftover_index" in res.flags and len(frame.columns) and frame.columns[0] in by_name:
        by_name[frame.columns[0]].flags.add("leftover_index")
    # A row number under a named header ('Index', 'Sr No', 'S.No'): every value a different whole number.
    for c in frame.columns:
        slug = re.sub(r"[^0-9a-z]+", "_", str(c).lower()).strip("_")
        if c in by_name and slug in ROW_NUMBER_HEADERS:
            v = frame[c].astype("string").str.strip()
            if v.notna().all() and v.str.fullmatch(r"\d+").all() and v.nunique() == len(v):
                by_name[c].flags.add("leftover_index")
    data = _with_missing(frame, cols)

    # A leftover row number (0, 1, 2, ...) makes every row unique; copies are looked for without it.
    real = [c for c in data.columns if "leftover_index" not in getattr(by_name.get(c), "flags", set())]
    dup = int(data.duplicated(subset=real or None).sum())
    if dup:
        info.duplicate_rows = dup
        info.flags.add("duplicate_rows")
    rows = data.drop_duplicates(subset=real or None)

    _layout(info, frame, by_name)
    _key(info, rows, by_name)
    _dependencies(info, rows, by_name)
    _kind(info, rows, by_name, getattr(res, "path", None))
    _time(info, rows, by_name)
    _grain(info, by_name)
    _targets(info, rows, by_name)
    _leakage(info, rows, by_name)
    return info


def _with_missing(frame: pd.DataFrame, cols) -> pd.DataFrame:
    """The table with each column's missing-value codes turned into real missing values."""
    data = frame.copy()
    for c in cols:
        if c.name in data.columns and c.missing_tokens:
            data[c.name] = data[c.name].mask(data[c.name].astype("string").str.strip().isin(c.missing_tokens))
    return data


def _sem(by_name, name):
    c = by_name.get(name)
    return c.semantic if c else None


# ---------- layout ----------

def _layout(info, frame, by_name):
    periods = []
    for name in frame.columns:
        for rx, unit, freq in _PERIOD_HEADER:
            if rx.match(str(name).strip()) and by_name.get(name) and by_name[name].storage in ("integer", "float"):
                periods.append((name, unit, freq))
                break
    if len(periods) >= 3:
        units = Counter(u for _, u, _ in periods).most_common(1)[0][0]
        freq = next(f for _, u, f in periods if u == units)
        id_columns = [c for c in frame.columns if c not in {p[0] for p in periods}]
        info.layout = "wide"
        info.flags.add("wide_layout")
        info.frequency = freq
        info.reshape = {"to": "long", "id_columns": id_columns, "variable_name": units,
                        "value_columns": [p[0] for p in periods],
                        "why": f"{len(periods)} columns are named after {units}s ({periods[0][0]}, ...)"}


# ---------- key ----------

def _key(info, rows, by_name):
    n = len(rows)
    usable = [c for c in rows.columns
              if by_name.get(c) and "leftover_index" not in by_name[c].flags and rows[c].notna().all()]
    if info.layout == "wide":
        usable = [c for c in usable if c in info.reshape["id_columns"]]
    distinct = {c: rows[c].nunique() for c in usable}
    unique = [c for c in usable if distinct[c] == n]
    # One column: an id first, then a time, then a place or category, then an email or phone.
    for labels in (["id"], ["date", "datetime"], ["geo", "nominal", "ordinal"], ["pii_email", "pii_phone"]):
        for c in unique:
            if _sem(by_name, c) in labels:
                if labels[0] == "date" and not _regular(rows[c], by_name[c]):
                    continue  # scattered dates that happen to differ are a coincidence, not a time key
                info.key = [c]
                info.key_evidence = f"{c!r} ({_sem(by_name, c)}) is filled and different in every row"
                return
    # Two columns that form a grid, like 8 stores x 12 months = 96 rows.
    parts = [c for c in usable if _sem(by_name, c) in KEY_LABELS and c not in unique and distinct[c] > 1]
    best = None
    for a, b in itertools.combinations(parts, 2):
        combos = distinct[a] * distinct[b]
        # A grid key needs at least one combination per row and at most two per row: cheap
        # to check first, and it rules out almost every pair before the costly uniqueness test.
        if n <= combos <= 2 * n and not rows.duplicated(subset=[a, b]).any():
            has_time = _sem(by_name, a) in TIME_LABELS or _sem(by_name, b) in TIME_LABELS
            has_id = "id" in (_sem(by_name, a), _sem(by_name, b))
            rank = (not has_time, not has_id, combos)
            if best is None or rank < best[0]:
                best = (rank, [a, b], combos)
    if best:
        info.key = best[1]
        a, b = best[1]
        info.key_evidence = (f"{a!r} x {b!r}: {rows[a].nunique()} x {rows[b].nunique()} = {best[2]} combinations, "
                             f"{n} rows, none repeated: a grid, not a coincidence")
        return
    # An id that is different in every row but a handful (one row entered twice in 76,519): still what a row is.
    near = [c for c in usable if _sem(by_name, c) == "id" and distinct[c] >= n - max(1, int(0.0005 * n))]
    if near:
        c = max(near, key=lambda c: distinct[c])
        info.key = [c]
        info.key_evidence = (f"{c!r} (id) is different in every row but {n - distinct[c]}: those few are probably "
                             "entered twice")
        return
    info.key_evidence = "no column, or grid of two columns, tells the rows apart: no natural key"


def _regular(series, col) -> bool:
    """Do these times form a series (one step repeating: daily, monthly, ...)? A time key
    must, just as a two-column key must form a grid."""
    times = _as_times(series, col).dropna().drop_duplicates().sort_values()
    steps = times.diff().dropna()
    if len(steps) < 2:
        return False
    return steps.value_counts().iloc[0] >= 0.6 * len(steps)


def _dependencies(info, rows, by_name):
    """Facts that belong to an entity rather than to the row: store_id -> city."""
    if len(info.key) != 2:
        return
    for part in info.key:
        if _sem(by_name, part) in TIME_LABELS:
            continue
        for c in rows.columns:
            if c in info.key or rows[c].nunique() < 2 or _sem(by_name, c) in QUANTITY_LABELS:
                continue
            # c is fixed for each entity, and is not itself different in every row
            if rows[c].nunique() < len(rows) and (rows.groupby(part)[c].nunique(dropna=False) <= 1).all():
                info.functional_dependencies.append({"from": [part], "to": c})


# ---------- kind of dataset ----------

def _kind(info, rows, by_name, info_path=None):
    names = list(rows.columns)
    words = {c: header_words(c) for c in names}

    def choose(kind, why):
        info.kind, info.kind_evidence = kind, why

    for c in names:
        if _sem(by_name, c) not in ("nominal", "boolean") or rows[c].nunique() > 5:
            continue  # group assignments have a handful of values; skip the rest cheaply
        values = {str(v).strip().lower() for v in rows[c].dropna().unique()}
        if words[c] & _EXPERIMENT_WORDS or "control" in values:
            return choose("experiment", f"{c!r} assigns rows to groups {sorted(values)}")
    times = [c for c in names if _sem(by_name, c) == "datetime"]
    repeating_ids = [c for c in names if _sem(by_name, c) == "id" and rows[c].nunique() < len(rows)]
    events = [c for c in names if words[c] & _EVENT_WORDS and _sem(by_name, c) == "nominal"]
    if times and repeating_ids and events:
        return choose("event_log", f"timestamps ({times[0]!r}), a repeating id ({repeating_ids[0]!r}) and an event "
                                   f"type ({events[0]!r})")
    if info.layout == "wide":
        return choose("panel", "each row is an entity and each period has its own column")
    if len(info.key) == 2 and any(_sem(by_name, c) in TIME_LABELS for c in info.key):
        return choose("panel", f"the key is an entity and a time ({info.key})")
    if len(info.key) == 1 and _sem(by_name, info.key[0]) in TIME_LABELS:
        return choose("time_series", f"the key is a single time column ({info.key[0]!r})")
    # A row is a business event when what identifies or dates it says so (order_id, invoice_no,
    # bill_date), or the file is named for it (payments.csv). A measure *about* transactions
    # ("Card Payments Transactions / Volume") doesn't make each row one.
    txn = [c for c in names if words[c] & _TXN_WORDS and _sem(by_name, c) in ("id", "date", "datetime")]
    file_words = header_words(Path(info_path).stem) if info_path else set()
    if txn:
        return choose("transactional", f"rows are identified or dated as business events ({txn[:3]})")
    if file_words & (_TXN_WORDS | {"payments", "sales", "invoices", "transactions", "bills", "receipts"}):
        return choose("transactional", f"the file is named for business events ({Path(info_path).name!r})")
    survey = [c for c in names if words[c] & _SURVEY_WORDS and _sem(by_name, c) == "id"]
    likert = [c for c in names if _sem(by_name, c) == "ordinal"
              and {str(v).strip().lower() for v in rows[c].dropna().unique()} & _LIKERT]
    if survey or likert:
        return choose("survey", f"respondent ids or answer scales ({(survey + likert)[:3]})")
    choose("cross_sectional", "one row per thing, observed once: no time key, groups or events")


# ---------- time ----------

def _as_times(series: pd.Series, col) -> pd.Series:
    if col.storage == "integer":  # a year column
        return pd.to_datetime(series.astype("Int64").astype("string") + "-01-01", errors="coerce")
    fmt = col.date_format
    return pd.to_datetime(series.astype("string"), format=fmt, errors="coerce", utc=bool(fmt and "%z" in fmt))


def _time(info, rows, by_name):
    if info.kind not in ("time_series", "panel") or info.layout == "wide":
        return
    time_col = next((c for c in info.key if _sem(by_name, c) in TIME_LABELS), None)
    if time_col is None:
        return
    info.time_column = time_col
    entity = next((c for c in info.key if c != time_col), None)
    info.entity_column = entity
    times = _as_times(rows[time_col], by_name[time_col])
    groups = [times] if entity is None else [times[rows[entity] == e] for e in rows[entity].unique()]
    steps = Counter()
    for g in groups:
        s = g.dropna().drop_duplicates().sort_values()
        steps.update(s.diff().dropna())
    if not steps:
        return
    step = steps.most_common(1)[0][0]
    info.frequency = _freq(step, times.dropna())
    if entity is None and info.frequency:
        present = set(times.dropna())
        full = pd.date_range(min(present), max(present), freq=info.frequency)
        missing = [t for t in full if t not in present]
        if missing:
            info.missing_periods = [t.date().isoformat() if t == t.normalize() else t.isoformat() for t in missing]
            info.flags.add("irregular_time_gaps")


def _freq(step: pd.Timedelta, times: pd.Series) -> str | None:
    days = step / pd.Timedelta(days=1)
    if step == pd.Timedelta(hours=1):
        return "h"
    if days == 1:
        return "D"
    if days == 7:
        return "W-" + times.iloc[0].strftime("%a").upper()
    if 28 <= days <= 31:
        return "MS" if (times.dt.day == 1).all() else "ME"
    if 89 <= days <= 92:
        return "QS" if (times.dt.day == 1).all() else "QE"
    if 365 <= days <= 366:
        return "YS" if ((times.dt.month == 1) & (times.dt.day == 1)).all() else "YE"
    return None


# ---------- grain ----------

def _noun(name: str) -> str:
    words = [w for w in re.split(r"[^0-9A-Za-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", name)) if w]
    words = [w.lower() for w in words if w.lower() not in {"id", "code", "no", "number", "key", "uuid", "ref"}]
    return " ".join(_ABBREVIATIONS.get(w, w) for w in words) or name


# Short forms common in headers, written out so the grain reads as plain words.
_ABBREVIATIONS = {"cust": "customer", "txn": "transaction", "trx": "transaction", "emp": "employee",
                  "acct": "account", "acc": "account", "prod": "product", "inv": "invoice", "ord": "order",
                  "dept": "department", "pt": "patient", "stu": "student", "veh": "vehicle"}


_GENERIC_NOUNS = {"sr", "s", "sno", "sl", "serial", "index", "row", "record", "tuple", "entry", "id", "no", "key"}


def _named_entity(by_name) -> str | None:
    """The thing a row describes, taken from its name column: 'Bank Name' -> 'bank',
    'Candidate' -> 'candidate'."""
    for name, col in by_name.items():
        if col.semantic in ("pii_name", "text", "nominal") and "leftover_index" not in col.flags:
            words = [w for w in re.split(r"[^0-9A-Za-z]+", str(name).lower()) if w]
            if "name" in words or col.semantic == "pii_name":
                rest = [w for w in words if w != "name"]
                return " ".join(rest) or "named entry"
    return None


def _grain(info, by_name):
    step_words = {"h": "hour", "D": "day", "MS": "month", "ME": "month", "QS": "quarter", "QE": "quarter",
                  "YS": "year", "YE": "year"}
    if info.layout == "wide":
        ids = ", ".join(info.reshape["id_columns"])
        info.grain = (f"one row per {ids} (each {info.reshape['variable_name']} in its own column); "
                      f"after reshaping, one row per {ids} per {info.reshape['variable_name']}")
    elif info.kind == "event_log":
        info.grain = "one row per event"
    elif len(info.key) == 1:
        noun = _noun(info.key[0])
        # A serial number or bare "ID" names nothing; a name column says what a row is
        # ("Sr. No." + "Bank Name" -> one row per bank; "ID" + "Candidate" -> one row per candidate).
        if noun.lower() in _GENERIC_NOUNS or noun == info.key[0] and noun.lower() in {"id", "no", "key"}:
            noun = _named_entity(by_name) or noun
        info.grain = f"one row per {noun}"
    elif len(info.key) == 2:
        a, b = info.key
        if info.time_column and info.entity_column:
            a, b = info.entity_column, info.time_column
            step = step_words.get(info.frequency or "", "") or ("week" if (info.frequency or "").startswith("W") else "")
            info.grain = f"one row per {_noun(a)} per {step or _noun(b)}"
        else:
            info.grain = f"one row per {_noun(a)} per {_noun(b)}"
    else:
        info.grain = "not clear: no column or pair of columns tells the rows apart"
    if info.duplicate_rows:
        info.grain += (f" (after removing {indian(info.duplicate_rows)} exact duplicate "
                       f"{'row' if info.duplicate_rows == 1 else 'rows'})")


# ---------- target ----------

COORDINATE = re.compile(r"^(lat|latitude|lon|lng|long|longitude)$|[_ ](lat|latitude|lon|lng|longitude)$", re.I)


def _rarely_filled(rows) -> set:
    """Filled for under 15% of rows, or a yes/no true for under 3%: what happened to a few rows."""
    out = set()
    for c in rows.columns:
        v = rows[c].astype("string").str.strip()
        has = v.notna() & ~v.str.lower().isin(["", "na", "n/a", "nan", "none", "null", "-"])
        if has.mean() < 0.15:
            out.add(c)
            continue
        vc = v[has].str.lower().value_counts(normalize=True)
        if len(vc) == 2 and vc.iloc[-1] < 0.03:
            out.add(c)
    return out


def fixed_per_thing(info, rows) -> set:
    """Columns that only describe where or what a row is: coordinates, and in a table of one row per thing per
    period (a state each day), numbers that never change within a thing (its latitude, its area). They are facts
    about the thing, never the outcome to explain or track."""
    out = {c for c in rows.columns if COORDINATE.search(str(c).strip())}
    if info.kind == "panel" and len(info.key) == 2:
        thing = next((k for k in info.key if k != info.time_column), None)
        if thing is not None and thing in rows.columns:
            per = rows.groupby(thing, dropna=True)
            for c in rows.columns:
                if c in info.key:
                    continue
                try:
                    if per[c].nunique(dropna=True).max() <= 1 and rows[c].nunique(dropna=True) > 1:
                        out.add(c)
                except TypeError:
                    continue
    return out

def _targets(info, rows, by_name):
    names = list(rows.columns)
    scored = []
    quantities = [c for c in names if _sem(by_name, c) in QUANTITY_LABELS and c not in info.key]
    fixed = fixed_per_thing(info, rows) | _rarely_filled(rows)   # death height, died: never the thing to explain
    quantities = [c for c in quantities if c not in fixed]
    for i, c in enumerate(names):
        sem = _sem(by_name, c)
        if sem in NEVER_TARGET or c in info.key or info.layout == "wide" or c in fixed:
            continue
        if by_name[c].flags & {"leftover_index"}:
            continue
        score, why = 0.0, []
        words = header_words(c)
        n_classes = rows[c].nunique()
        outcome = sorted(w for w in words if w in _OUTCOME_WORDS or w.startswith(_OUTCOME_STEMS))
        if outcome and sem in ("boolean", "nominal", "ordinal"):
            score += 3
            why.append(f"the header names an outcome ({outcome[0]!r})")
        if sem in ("boolean", "nominal", "ordinal") and 2 <= n_classes <= 10:
            score += 1
            why.append(f"{n_classes} classes: ready to predict")
        if info.kind == "experiment" and sem in ("boolean", "currency"):
            assignment = words & _EXPERIMENT_WORDS or "control" in {str(v).lower() for v in rows[c].unique()}
            if not assignment:  # the group column is the design, not a result
                score += 2
                why.append("an experiment's result metric")
        if info.kind == "survey" and sem == "ordinal" and {str(v).strip().lower() for v in rows[c].dropna().unique()} & _LIKERT:
            score += 2
            why.append("a survey's answer scale (satisfaction or agreement)")
        if info.kind in ("time_series", "panel") and quantities and c == quantities[0]:
            score += 2
            why.append("the first quantity measured over time: the usual thing to forecast")
        if i == len(names) - 1:
            score += 0.5
            why.append("last column (a common convention, weak evidence)")
        if score >= 2:
            scored.append({"column": c, "score": score, "reasons": why})
    scored.sort(key=lambda d: (-d["score"], names.index(d["column"])))
    info.target_candidates = scored[:3]
    if len(scored) >= 2:
        info.flags.add("ambiguous_target")

    # Weak guesses fill the list to three, for the person to confirm in Step 5. The last
    # column goes first: prepared datasets usually put the target there (78% of OpenML).
    strong = {d["column"] for d in scored}
    guesses = []
    for i, c in enumerate(names):
        sem = _sem(by_name, c)
        if c in strong or c in info.key or sem in NEVER_TARGET or "leftover_index" in by_name[c].flags or c in fixed:
            continue
        score, why = 0.0, []
        if i == len(names) - 1:
            score += 1
            why.append("last column: prepared datasets often put the target there")
        if sem in ("boolean", "nominal", "ordinal") and 2 <= rows[c].nunique() <= 10:
            score += 0.5
            why.append("few classes: could be predicted")
        elif sem in QUANTITY_LABELS:
            score += 0.25
            why.append("a quantity: could be predicted")
        if score:
            guesses.append({"column": c, "score": score, "reasons": why, "position": i})
    guesses.sort(key=lambda d: (-d["score"], -d["position"]))
    info.target_guesses = [{k: v for k, v in d.items() if k != "position"} for d in guesses[:max(0, 3 - len(scored))]]


# ---------- leakage ----------

def _leakage(info, rows, by_name):
    """A column that alone predicts the suggested target perfectly was probably recorded
    after the outcome (days_past_due > 90 exactly when defaulted)."""
    if not info.target_candidates:
        return
    target = info.target_candidates[0]["column"]
    y = rows[target]
    if _sem(by_name, target) not in ("boolean", "nominal") or y.nunique() != 2 or len(rows) < 20:
        return
    outcomes = {d["column"] for d in info.target_candidates}
    for c in rows.columns:
        sem = _sem(by_name, c)
        if c in outcomes or c in info.key or sem in NEVER_TARGET:
            continue
        col = by_name[c]
        if col.storage in ("integer", "float") and sem in QUANTITY_LABELS:
            x = pd.to_numeric(rows[c].astype("string").str.replace(",", ""), errors="coerce")
            classes = [x[y == v].dropna() for v in y.dropna().unique()]
            if all(len(g) for g in classes):
                lo, hi = sorted(classes, key=lambda g: g.mean())
                if lo.max() < hi.min():
                    info.leakage_columns.append(c)
        elif rows[c].nunique() <= 0.5 * len(rows) and rows[c].nunique() >= 3:
            if (rows.groupby(c)[target].nunique() <= 1).all():
                info.leakage_columns.append(c)
    if info.leakage_columns:
        info.flags.add("leakage_suspect")
