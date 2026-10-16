"""Grade Stage 0 against the answer keys and the public benchmarks.

    python tools/grade.py                 # our dev cases (use this while building)
    python tools/grade.py --suite pollock    # Pollock: damaged CSVs, researcher answer keys
    python tools/grade.py --suite wrangling  # real CSVs with hand-labelled dialects
    python tools/grade.py --suite deco       # real Excel files with labelled tables and header rows
    python tools/grade.py --suite holdout    # only at the end of Part 1
    python tools/grade.py --suite real       # only at the end of Part 1
    python tools/grade.py --save             # after an improvement: raise the bar

The two benchmarks are split in half by file hash. The plain suite is the half we
build against and shows every miss. The "-check" half (pollock-check,
wrangling-check) prints scores only, so we can't tune to it by looking.

Each field gets a score. The run fails if any score falls below the saved
baseline in results/baseline.json, so a fix for one file can't quietly break another.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testdata"))

from analyst.columns import profile_columns  # noqa: E402
from analyst.meaning import label_columns  # noqa: E402
from analyst.table import describe_table  # noqa: E402
from analyst.read import read_file  # noqa: E402
from clean_grading import grade_case, grade_raha, load_keys, raha_jobs  # noqa: E402
from clean_grading import CLEAN as CLEAN_CASES  # noqa: E402
import explore_grading  # noqa: E402
import feature_grading  # noqa: E402
import model_grading  # noqa: E402
import review_grading  # noqa: E402
from truth import STEP2_FLAGS, STEP3A_FLAGS, STEP3B_FLAGS, STEP4_FLAGS, load_expected, path_of  # noqa: E402

BASELINE = ROOT / "results" / "baseline.json"
POLLOCK = ROOT / "external" / "pollock" / "polluted_files"
WRANGLING = ROOT / "external" / "csv_wrangling"
# Pollock labels a file with two stacked tables as one table; we pick the main
# table instead, so those answers aren't comparable.
POLLOCK_SKIP = {"file_multitable_less.csv", "file_multitable_more.csv", "file_multitable_same.csv"}

_ENC = {"ascii": "utf-8", "utf-16-le": "utf-16", "utf-16-be": "utf-16", "iso-8859-1": "latin-1"}


def norm_enc(e):
    return _ENC.get((e or "").lower(), (e or "").lower())


class Card:
    def __init__(self):
        self.right = defaultdict(int)
        self.total = defaultdict(int)
        self.misses = defaultdict(list)

    def check(self, field, case, expected, got):
        self.total[field] += 1
        if expected == got:
            self.right[field] += 1
        else:
            self.misses[field].append((case, expected, got))

    def scores(self):
        return {f: self.right[f] / self.total[f] for f in self.total}

    def print(self, title, show=8):
        print(f"\n{title}")
        for f in self.total:
            r, t = self.right[f], self.total[f]
            print(f"  {f:16s} {r:5d}/{t:<5d} {100 * r / t:6.1f}%")
        for f, misses in self.misses.items():
            if misses:
                print(f"\n  wrong {f}:")
                for case, exp, got in misses[:show]:
                    print(f"    {case}: expected {exp!r}, got {got!r}")
                if len(misses) > show:
                    print(f"    ... and {len(misses) - show} more")


def grade_cases(split: str) -> Card:
    card = Card()
    for exp in load_expected():
        if exp["split"] != split or not path_of(exp).exists():
            continue
        name = exp["name"]
        res = read_file(path_of(exp))
        card.check("no_error", name, None, res.error)
        fmt = exp["format"]
        card.check("format", name, fmt, res.format)
        card.check("compression", name, exp.get("compression"), res.compression)
        if exp["encoding"]:
            card.check("encoding", name, norm_enc(exp["encoding"]), norm_enc(res.encoding))
        if fmt == "delimited":
            d, got = exp["dialect"], res.dialect or {}
            for k in ("delimiter", "quotechar", "decimal", "thousands"):
                card.check(k, name, d[k], got.get(k))
        t, gt = exp["table"], res.table
        if fmt in ("delimited", "xlsx"):
            card.check("header_row", name, t["header_row"], gt.get("header_row"))
            card.check("footer_lines", name, t["footer_lines"], gt.get("footer_lines"))
        if fmt == "xlsx":
            card.check("sheet", name, t["sheet"], gt.get("sheet"))
        if fmt in ("json", "jsonl"):
            card.check("record_path", name, t["record_path"], gt.get("record_path"))
        card.check("n_rows", name, t["n_rows"], gt.get("n_rows"))
        card.check("columns", name, [c["name"] for c in exp["columns"]], res.columns)
        want = set(exp["flags"]) & STEP2_FLAGS
        got_flags = res.flags & STEP2_FLAGS
        card.check("flags", name, sorted(want), sorted(got_flags))
        bad = got_flags & set(exp.get("must_not_flag", []))
        card.check("no_false_alarm", name, [], sorted(bad))
    return card


def grade_columns(split: str) -> Card:
    """Step 3a: per column, the storage type, the missing-value codes and the date format."""
    card = Card()
    for exp in load_expected():
        if exp["split"] != split or not path_of(exp).exists():
            continue
        name = exp["name"]
        res = read_file(path_of(exp))
        profiled = profile_columns(res)
        label_columns(res, profiled)
        cols = {c.name: c for c in profiled}
        got_flags = set().union(*(c.flags for c in cols.values())) if cols else set()
        for spec in exp["columns"]:
            case = f"{name} :: {spec['name']}"
            col = cols.get(spec["name"])
            if col is None:
                card.check("column_found", case, True, False)
                continue
            card.check("storage", case, spec["storage"], col.storage)
            card.check("missing_tokens", case, sorted(spec.get("missing_tokens", [])), col.missing_tokens)
            if spec["storage"] in ("date", "datetime") and spec.get("date_format"):
                card.check("date_format", case, spec["date_format"], col.date_format)
            card.check("meaning", case, spec["semantic"], col.semantic)
            if spec.get("levels"):
                card.check("ordinal_levels", case, [str(x) for x in spec["levels"]], [str(x) for x in (col.levels or [])])
        card.check("flags", name, sorted(set(exp["flags"]) & STEP3A_FLAGS), sorted(got_flags & STEP3A_FLAGS))
        card.check("meaning_flags", name, sorted(set(exp["flags"]) & STEP3B_FLAGS), sorted(got_flags & STEP3B_FLAGS))
        card.check("no_false_alarm", name, [], sorted(got_flags & set(exp.get("must_not_flag", []))))
    return card


OPENML = ROOT / "external" / "openml"
OPENML_MAX_ROWS, OPENML_MAX_COLS = 20_000, 100  # image sets have 3,000 pixel columns; don't let them dominate


def _openml_one(folder: Path) -> list:
    """Step 3a on real data: write the dataset as text the way its original ARFF file
    was (missing = '?'), read it back, and compare with OpenML's published column kinds."""
    import tempfile

    import pandas as pd

    feats = {f["name"]: f for f in json.loads((folder / "features.json").read_text())}
    df = pd.read_parquet(next(folder.glob("*.pq"))).iloc[:OPENML_MAX_ROWS, :OPENML_MAX_COLS]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{folder.name}.csv"
        df.to_csv(path, index=False, na_rep="?")
        res = read_file(path)
        cols = {c.name: c for c in profile_columns(res)} if not res.error else {}
    checks = [("no_error", folder.name, None, res.error)]
    for name in df.columns:
        f = feats.get(name)
        col = cols.get(str(name))
        case = f"{folder.parent.name}/{folder.name} :: {name}"
        if f is None or col is None or df[name].isna().all():
            continue
        kind = f["data_type"]
        values = df[name].dropna().astype(str)
        if kind == "numeric":
            checks.append(("numeric_is_number", case, True, col.storage in ("integer", "float")))
        elif kind == "nominal":
            coded = pd.to_numeric(values, errors="coerce").notna().all()
            if not coded:  # numeric codes (0/1, 1/2/3) are a question of meaning, left to Step 3b
                checks.append(("category_is_text", case, True, col.storage in ("string", "boolean")))
        elif kind == "date":
            checks.append(("date_is_date", case, True, col.storage in ("date", "datetime")))
        n_missing = int(df[name].isna().sum())
        checks.append(("missing_found", case, ["?"] if n_missing else [], col.missing_tokens))
        checks.append(("missing_count", case, n_missing, col.n_missing))
    return checks


def _openml_meaning_one(folder: Path) -> list:
    """Step 3b on real data: numbers that OpenML declares categories (1/2/3 codes) must be
    labelled categories; numeric columns with many values must be labelled quantities."""
    import tempfile

    import pandas as pd

    feats = {f["name"]: f for f in json.loads((folder / "features.json").read_text())}
    df = pd.read_parquet(next(folder.glob("*.pq"))).iloc[:OPENML_MAX_ROWS, :OPENML_MAX_COLS]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{folder.name}.csv"
        df.to_csv(path, index=False, na_rep="?")
        res = read_file(path)
        cols = profile_columns(res) if not res.error else []
        label_columns(res, cols)
    cols = {c.name: c for c in cols}
    checks = []
    for name in df.columns:
        f, col = feats.get(name), cols.get(str(name))
        if f is None or col is None or df[name].isna().all():
            continue
        values = df[name].dropna().astype(str)
        case = f"{folder.parent.name}/{folder.name} :: {name}"
        coded = pd.to_numeric(values, errors="coerce").notna().all()
        if f["data_type"] == "nominal" and coded and f["is_target"] != "true":
            checks.append(("coded_category", case, True, col.semantic in ("nominal", "ordinal", "boolean")))
        elif f["data_type"] == "numeric" and values.nunique() > 20:
            checks.append(("quantity", case, True, col.semantic in ("measure", "count", "currency", "percentage")))
    return checks


SOTAB = ROOT / "external" / "sotab"
# SOTAB schema.org labels that mean exactly one of ours. Everything else is left out.
SOTAB_MAP = {
    "Person/name": "pii_name", "telephone": "pii_phone", "email": "pii_email", "Date": "date",
    "DateTime": "datetime", "price": "currency", "MonetaryAmount": "currency", "Country": "geo",
    "addressLocality": "geo", "addressRegion": "geo", "postalCode": "geo", "Boolean": "boolean",
    "IdentifierAT": "id", "category": "nominal", "GenderType": "nominal", "ItemAvailability": "nominal",
    "EventStatusType": "nominal", "Language": "nominal",
    **{f"{kind}/description": "text" for kind in ("Product", "Recipe", "Event", "Hotel", "JobPosting", "Movie",
                                                  "Book")},
}


def _sotab_one(job) -> list:
    table_path, wanted = job  # wanted: {column_index: sotab_label}
    res = read_file(table_path)
    if res.error:
        return [("no_error", table_path.name, None, res.error)]
    cols = profile_columns(res)
    label_columns(res, cols)
    cols = {c.name: c for c in cols}
    checks = [("no_error", table_path.name, None, None)]
    for idx, label in wanted.items():
        col = cols.get(str(idx))
        got = col.semantic if col else None
        case = f"{table_path.name} :: {idx} ({label})"
        checks.append((f"sotab:{SOTAB_MAP[label]}", case, SOTAB_MAP[label], got))
        checks.append(("sotab_all", case, SOTAB_MAP[label], got))
    return checks


def sotab_jobs(half: str):
    """The validation set is the build half; the test set is the unseen check half."""
    import csv

    folder = SOTAB / ("CTA_validation_schemaorg" if half == "build" else "CTA_test_schemaorg")
    labels = folder / ("sotab_v2_cta_validation_set.csv" if half == "build" else "sotab_v2_cta_test_set.csv")
    tables_dir = next(p for p in folder.iterdir() if p.is_dir())
    wanted = {}
    with open(labels, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["label"] in SOTAB_MAP:
                wanted.setdefault(row["table_name"], {})[int(row["column_index"])] = row["label"]
    for table, cols in sorted(wanted.items()):
        path = tables_dir / table
        if path.exists():
            yield path, cols


def openml_jobs(half: str):
    for folder in sorted(OPENML.glob("*/*")):
        if (folder / "features.json").exists() and any(folder.glob("*.pq")) and _half(folder.name) == half:
            yield folder


def _understand(path):
    res = read_file(path)
    cols = profile_columns(res) if not res.error else []
    label_columns(res, cols)
    return res, cols, describe_table(res, cols)


def grade_table(split: str) -> Card:
    """Step 4: key, kind, layout, time step, entity facts, targets, leakage, flags."""
    card = Card()
    for exp in load_expected():
        if exp["split"] != split or not path_of(exp).exists():
            continue
        name = exp["name"]
        _, _, info = _understand(path_of(exp))
        card.check("duplicates", name, exp.get("duplicate_rows", 0), info.duplicate_rows)
        card.check("key", name, sorted(exp["key"]), sorted(info.key))
        card.check("kind", name, exp["kind"], info.kind)
        card.check("layout", name, exp["layout"], info.layout)
        if exp.get("frequency"):
            card.check("frequency", name, exp["frequency"], info.frequency)
        if "missing_periods" in exp:
            card.check("missing_periods", name, exp["missing_periods"], info.missing_periods)
        for fd in exp.get("functional_dependencies", []):
            card.check("entity_facts", f"{name} :: {fd['from']} -> {fd['to']}", True, fd in info.functional_dependencies)
        if exp.get("reshape"):
            card.check("reshape_ids", name, exp["reshape"]["id_columns"], (info.reshape or {}).get("id_columns"))
        suggested = [d["column"] for d in info.target_candidates + info.target_guesses]
        strong = [d["column"] for d in info.target_candidates]
        if exp["target_candidates"]:
            card.check("target_top3", name, True, all(t in suggested[:3] for t in exp["target_candidates"]))
            card.check("target_top1", name, exp["target_candidates"][0], suggested[0] if suggested else None)
        else:
            card.check("no_strong_target_expected", name, [], strong)
        card.check("leakage", name, sorted(exp.get("leakage_columns", [])), sorted(info.leakage_columns))
        card.check("table_flags", name, sorted(set(exp["flags"]) & STEP4_FLAGS), sorted(info.flags & STEP4_FLAGS))
    return card


def _openml_target_one(folder: Path) -> list:
    """Step 4 on real data: is OpenML's published target among our suggestions?"""
    import tempfile

    import pandas as pd

    desc = json.loads((folder / "description.json").read_text())
    target = (desc.get("default_target_attribute") or "").split(",")[0]
    df = pd.read_parquet(next(folder.glob("*.pq"))).iloc[:OPENML_MAX_ROWS]
    if target not in df.columns:
        return []
    keep = [c for c in df.columns if c != target][:OPENML_MAX_COLS - 1]
    order = list(df.columns)
    df = df[[c for c in order if c in keep or c == target]]  # keep the file's own column order
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{folder.name}.csv"
        df.to_csv(path, index=False, na_rep="?")
        _, _, info = _understand(path)
    strong = [d["column"] for d in info.target_candidates]
    suggested = strong + [d["column"] for d in info.target_guesses]
    case = f"{folder.parent.name}/{folder.name} :: {target}"
    return [("target_top1", case, target, suggested[0] if suggested else None),
            ("target_top3", case, True, target in suggested[:3]),
            ("target_strong_top1", case, target, strong[0] if strong else None),
            ("target_is_last_column", case, True, df.columns[-1] == target)]


DABENCH_QUESTIONS = ROOT / "external" / "dabench" / "examples" / "DA-Agent" / "data" / "da-dev-questions.jsonl"


def grade_goals(half: str) -> Card:
    """Step 5: the goal -> question-type mapping on DABench's analysis questions (written by
    others). Their categories are mapped by us: machine learning -> predictive, correlation ->
    diagnostic, summaries / distributions / outliers -> descriptive; other questions skipped."""
    from analyst.ask import classify_goal

    card = Card()
    for line in DABENCH_QUESTIONS.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        if _half(str(q["id"])) != half:
            continue
        concepts = set(q.get("concepts", []))
        if "Machine Learning" in concepts:
            want = "predictive"
        elif "Correlation Analysis" in concepts:
            want = "diagnostic"
        elif concepts & {"Summary Statistics", "Distribution Analysis", "Outlier Detection"}:
            want = "descriptive"
        else:
            continue
        got, _, _ = classify_goal(q["question"])
        card.check("goal_type", f"{q['id']}: {q['question'][:90]}", want, got)
        card.check(f"goal_type:{want}", str(q["id"]), want, got)
    return card


def grade_clean(split: str) -> Card:
    from analyst.clean import clean
    card = Card()
    for key in load_keys(split):
        try:
            # The keys hold personal values as written: this measures value cleaning, so the person
            # keeps personal columns (masking has its own tests).
            out = clean(CLEAN_CASES / "files" / key["file"], answers={"pii": "keep", **key["answers"]},
                        confirm_all=True)
        except Exception as exc:  # a crash counts against every cell of the case
            print(f"  {key['name']}: {type(exc).__name__}: {exc}")
            out = None
        grade_case(card, key, out)
    return card


def grade_explore(split: str) -> Card:
    from analyst.explore import explore
    card = Card()
    for key in explore_grading.load_keys(split):
        try:
            out = explore(explore_grading.EXPLORE / "files" / key["file"], answers=key["answers"])
        except Exception as exc:  # a crash counts against every check of the case
            print(f"  {key['name']}: {type(exc).__name__}: {exc}")
            out = None
        explore_grading.grade_case(card, key, out)
    return card


def grade_features(split: str) -> Card:
    from analyst.features import features
    card = Card()
    for key in feature_grading.load_keys(split):
        try:
            out = features(feature_grading.CASES / "files" / key["file"], answers=key["answers"])
        except Exception as exc:  # a crash fails the case's first check
            print(f"  {key['name']}: {type(exc).__name__}: {exc}")
            card.check("found:column", f"{key['name']} :: (crashed)", True, False)
            continue
        feature_grading.grade_case(card, key, out)
    return card


def grade_models(split: str) -> Card:
    from analyst.model import model
    card = Card()
    for key in model_grading.load_keys(split):
        try:
            out = model(model_grading.CASES / "files" / key["file"], answers=key["answers"])
        except Exception as exc:  # a crash fails the case
            print(f"  {key['name']}: {type(exc).__name__}: {exc}")
            card.check("near_best", f"{key['name']} :: (crashed)", True, False)
            continue
        model_grading.grade_case(card, key, out)
    return card


def grade_review(split: str) -> Card:
    from analyst.review import review
    card = Card()
    for key in review_grading.load_keys(split):
        try:
            out = review(review_grading.CASES / "files" / key["file"], answers=key["answers"])
        except Exception as exc:  # a crash fails the case
            print(f"  {key['name']}: {type(exc).__name__}: {exc}")
            card.check("found", f"{key['name']} :: (crashed)", True, False)
            continue
        print(f"  {key['name']}: {out.verdict} | " + ", ".join(f"{c['id']}={c['level']}" for c in out.checks
                                                         if c["level"] != "pass"), flush=True)
        review_grading.grade_case(card, key, out)
    return card


def grade_raha_suite(half: str) -> Card:
    from analyst.clean import clean, clean_name
    card = Card()
    for d in raha_jobs(half, _half):
        try:
            out = clean(ROOT / "external" / "raha" / "datasets" / d / "dirty.csv", answers={"duplicates": "no", "pii": "keep"})
        except Exception as exc:
            print(f"  {d}: {type(exc).__name__}: {exc}")
            out = None
        grade_raha(card, d, out, clean_name)
    return card


def _half(name: str) -> str:
    return "build" if hashlib.md5(name.encode()).hexdigest()[0] in "01234567" else "check"


def _pollock_one(p: Path) -> list:
    key = json.loads((POLLOCK / "parameters" / f"{p.name}_parameters.json").read_text())
    res = read_file(p)
    d = res.dialect or {}
    delim = d.get("delimiter")
    if delim == "," and d.get("skipinitialspace"):
        delim = ", "
    return [
        ("no_error", p.name, None, res.error),
        ("encoding", p.name, norm_enc(key["encoding"]), norm_enc(res.encoding)),
        ("delimiter", p.name, key["delimiter"], delim),
        ("quotechar", p.name, key["quotechar"], d.get("quotechar")),
        ("escapechar", p.name, key["escapechar"] or None, d.get("escapechar")),
        ("preamble_lines", p.name, key["preamble_lines"], res.table.get("start_line")),
        ("has_header", p.name, key["header_lines"] > 0, res.table.get("header_row") is not None),
        ("footer_lines", p.name, key["footnote_lines"], res.table.get("footer_lines")),
        ("n_columns", p.name, key["n_columns"], len(res.columns)),
        ("header_lines", p.name, key["header_lines"], len(res.table.get("header_rows") or [])),
    ]


def pollock_jobs(half: str):
    for p in sorted((POLLOCK / "csv").glob("*.csv")):
        if p.name in POLLOCK_SKIP or _half(p.name) != half:
            continue
        key = json.loads((POLLOCK / "parameters" / f"{p.name}_parameters.json").read_text())
        if key["n_columns"]:  # empty or header-only files have nothing to compare
            yield p


def _wrangling_one(job) -> list:
    p, want = job
    res = read_file(p)
    d = res.dialect or {}
    got_q = d.get("quotechar") or ""
    # The labellers wrote quotechar "" when no field is quoted; any quote choice reads such a file the same.
    has_quotes = bool(want["quotechar"]) and want["quotechar"] in p.read_bytes().decode("latin-1")
    checks = [("no_error", p.stem, None, res.error),
              ("delimiter", p.stem, want["delimiter"], d.get("delimiter") or "")]
    if has_quotes:
        checks.append(("quotechar", p.stem, want["quotechar"], got_q))
    checks.append(("full_dialect", p.stem, (want["delimiter"], want["quotechar"] if has_quotes else ""),
                   (d.get("delimiter") or "", got_q if has_quotes else "")))
    return checks


def wrangling_jobs(half: str):
    for source in ("github", "ukdata"):
        labels = {}
        for line in (WRANGLING / f"results/test/detection/out_human_{source}.json").read_text().splitlines():
            rec = json.loads(line)
            if rec["status"] == "OK":
                labels[Path(rec["filename"]).stem] = rec["dialect"]
        for p in sorted((WRANGLING / "data" / source).glob("*.csv")):
            if _half(p.stem) == half:
                yield p, labels[p.stem]


DECO = ROOT / "external" / "deco" / "files" / "completed"
_RANGE = re.compile(r"\$?([A-Z]+)\$?(\d+)(?::\$?([A-Z]+)\$?(\d+))?")


def _deco_rows(rng: str) -> tuple[int, int]:
    """'$F$167:$AJ$197' -> (166, 196), 0-based rows."""
    m = _RANGE.match(rng)
    r1 = int(m.group(2))
    return r1 - 1, int(m.group(4) or r1) - 1


def _deco_labels(p: Path) -> dict:
    """{sheet: [ {rows: (r1, r2), header: set, groups: set} per labelled table ]}"""
    from openpyxl import load_workbook

    wb = load_workbook(p, read_only=True)
    ann = list(wb["Range_Annotations_Data"].iter_rows(values_only=True))[1:]
    wb.close()
    tables = {}
    for sheet, _, label, name, rng, parent, *_ in ann:
        if label == "Table" and rng:
            tables[name] = {"sheet": sheet, "rows": _deco_rows(rng), "header": set(), "groups": set()}
    for sheet, _, label, name, rng, parent, *_ in ann:
        if parent in tables and rng and label in ("Header", "GroupHead"):
            r1, r2 = _deco_rows(rng)
            tables[parent]["header" if label == "Header" else "groups"].update(range(r1, r2 + 1))
    by_sheet = {}
    for t in tables.values():
        by_sheet.setdefault(t["sheet"], []).append(t)
    return by_sheet


def _deco_iou(a, b):
    inter = max(0, min(a[1], b[1]) - max(a[0], b[0]) + 1)
    return inter / (max(a[1], b[1]) - min(a[0], b[0]) + 1)


def _deco_one(p: Path) -> list:
    """Two separate questions. (1) Sheet choice: left alone, does the reader pick a
    sheet the annotators labelled? Annotators labelled only some sheets, so a miss
    here is often a gap in the labels, not a reader error. (2) Layout: pointed at
    each labelled sheet, does it find a labelled table and exactly its header rows?"""
    try:
        labels = _deco_labels(p)
    except Exception:
        return []  # no readable labels: not part of the benchmark
    auto = read_file(p)
    checks = [("sheet_choice", p.name, True, auto.table.get("sheet") in labels)]
    for sheet, sheet_tables in labels.items():
        case = f"{p.name} :: {sheet}"
        try:
            res = read_file(p, sheet=sheet)
        except Exception as exc:
            checks.append(("no_error", case, None, f"{type(exc).__name__}: {exc}"))
            continue
        checks.append(("no_error", case, None, res.error))
        if res.error:
            continue
        t = res.table
        if "header_rows" in t:
            header = set(t["header_rows"] or [])
            data_start = t["data_start"]
        else:  # older readers report a single header row
            header = {t["header_row"]} if t.get("header_row") is not None else set()
            data_start = t["header_row"] + 1 if header else t.get("start_line", 0)
        start = min(header) if header else data_start
        end = data_start + t.get("n_rows", 0) - 1
        best = max(sheet_tables, key=lambda lt: _deco_iou((start, end), lt["rows"]))
        checks += [
            ("table_found", case, True, _deco_iou((start, end), best["rows"]) >= 0.5),
            ("header_rows", case, sorted(best["header"]), sorted(header)),
            ("header_start", case, min(best["header"], default=None), min(header, default=None)),
            ("header_height", case, len(best["header"]), len(header)),
            ("multiple_tables", case, len(sheet_tables) > 1, "multiple_tables" in res.flags),
        ]
    return checks


def deco_jobs(half: str):
    for p in sorted(DECO.glob("*.xls*")):
        if _half(p.name) == half:
            yield p


def grade_parallel(worker, jobs) -> Card:
    card = Card()
    # ANALYST_WORKERS lowers the count: big Excel files use a lot of memory each.
    workers = int(os.environ.get("ANALYST_WORKERS", max(1, (os.cpu_count() or 2) - 1)))
    # A fresh pool per batch: big workbooks leave memory behind, and one pool that
    # slowly fills 15 GB of RAM dies halfway through a benchmark. (Not
    # max_tasks_per_child: on Python 3.11 / Windows it can hang the pool forever.)
    jobs = list(jobs)
    for lo in range(0, len(jobs), 200):
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for checks in pool.map(worker, jobs[lo:lo + 200], chunksize=8):
                for c in checks:
                    card.check(*c)
    return card


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="dev",
                    choices=["dev", "holdout", "real", "pollock", "pollock-check", "wrangling", "wrangling-check",
                             "deco", "deco-check", "columns", "columns-holdout", "columns-real",
                             "openml", "openml-check", "meaning-openml", "meaning-openml-check",
                             "sotab", "sotab-check", "table", "table-holdout", "table-real",
                             "target-openml", "target-openml-check", "goals", "goals-check",
                             "clean", "clean-holdout", "raha", "raha-check", "explore", "explore-holdout",
                             "features", "features-holdout", "models", "models-holdout", "review", "review-holdout"])
    ap.add_argument("--save", action="store_true", help="store these scores as the new baseline")
    ap.add_argument("--show", type=int, default=8, help="how many misses to list per field")
    args = ap.parse_args()

    start = time.time()
    suites = {
        "pollock": lambda: grade_parallel(_pollock_one, pollock_jobs("build")),
        "pollock-check": lambda: grade_parallel(_pollock_one, pollock_jobs("check")),
        "wrangling": lambda: grade_parallel(_wrangling_one, wrangling_jobs("build")),
        "wrangling-check": lambda: grade_parallel(_wrangling_one, wrangling_jobs("check")),
        "deco": lambda: grade_parallel(_deco_one, deco_jobs("build")),
        "deco-check": lambda: grade_parallel(_deco_one, deco_jobs("check")),
        "columns": lambda: grade_columns("dev"),
        "columns-holdout": lambda: grade_columns("holdout"),
        "columns-real": lambda: grade_columns("real"),
        "openml": lambda: grade_parallel(_openml_one, openml_jobs("build")),
        "openml-check": lambda: grade_parallel(_openml_one, openml_jobs("check")),
        "meaning-openml": lambda: grade_parallel(_openml_meaning_one, openml_jobs("build")),
        "meaning-openml-check": lambda: grade_parallel(_openml_meaning_one, openml_jobs("check")),
        "sotab": lambda: grade_parallel(_sotab_one, sotab_jobs("build")),
        "sotab-check": lambda: grade_parallel(_sotab_one, sotab_jobs("check")),
        "table": lambda: grade_table("dev"),
        "table-holdout": lambda: grade_table("holdout"),
        "table-real": lambda: grade_table("real"),
        "target-openml": lambda: grade_parallel(_openml_target_one, openml_jobs("build")),
        "target-openml-check": lambda: grade_parallel(_openml_target_one, openml_jobs("check")),
        "goals": lambda: grade_goals("build"),
        "goals-check": lambda: grade_goals("check"),
        "clean": lambda: grade_clean("dev"),
        "clean-holdout": lambda: grade_clean("holdout"),
        "raha": lambda: grade_raha_suite("build"),
        "raha-check": lambda: grade_raha_suite("check"),
        "explore": lambda: grade_explore("dev"),
        "explore-holdout": lambda: grade_explore("holdout"),
        "features": lambda: grade_features("dev"),
        "features-holdout": lambda: grade_features("holdout"),
        "models": lambda: grade_models("dev"),
        "models-holdout": lambda: grade_models("holdout"),
        "review": lambda: grade_review("dev"),
        "review-holdout": lambda: grade_review("holdout"),
    }
    card = suites.get(args.suite, lambda: grade_cases(args.suite))()
    hide = args.suite.endswith(("-check", "-holdout", "-real")) or args.suite in ("holdout", "real")
    step = ("Part 6" if args.suite.startswith("review") else
            "Part 5" if args.suite.startswith("models") else
            "Part 4" if args.suite.startswith("features") else
            "Part 3" if args.suite.startswith("explore") else
            "Part 2" if args.suite.startswith(("clean", "raha")) else
            "Step 5" if args.suite.startswith("goals") else
            "Step 4" if args.suite.startswith(("table", "target")) else
            "Step 3b" if args.suite.startswith(("meaning", "sotab")) else
            "Step 3" if args.suite.startswith(("columns", "openml")) else "Step 2")
    card.print(f"{step} scorecard — {args.suite} ({time.time() - start:.1f}s)", 0 if hide else args.show)

    scores = card.scores()
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    before = baseline.get(args.suite, {})
    dropped = {f: (before[f], s) for f, s in scores.items() if f in before and s < before[f] - 1e-9}
    if args.save:
        baseline[args.suite] = dict(scores)  # full precision: a rounded-up bar makes equal scores look worse
        BASELINE.parent.mkdir(exist_ok=True)
        BASELINE.write_text(json.dumps(baseline, indent=2) + "\n")
        print(f"\nsaved baseline for {args.suite}")
    if dropped and not args.save:
        print("\nWORSE THAN BASELINE:")
        for f, (was, now) in dropped.items():
            print(f"  {f}: {100 * was:.1f}% -> {100 * now:.1f}%")
        sys.exit(1)


if __name__ == "__main__":
    main()
