"""Grade Stage 0 against the answer keys and the public benchmarks.

    python tools/grade.py                 # our dev cases (use this while building)
    python tools/grade.py --suite pollock    # Pollock: damaged CSVs, researcher answer keys
    python tools/grade.py --suite wrangling  # real CSVs with hand-labelled dialects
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
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testdata"))

from analyst.read import read_file  # noqa: E402
from truth import STEP2_FLAGS, load_expected, path_of  # noqa: E402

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


def grade_parallel(worker, jobs) -> Card:
    card = Card()
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 1)) as pool:
        for checks in pool.map(worker, list(jobs), chunksize=8):
            for c in checks:
                card.check(*c)
    return card


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="dev",
                    choices=["dev", "holdout", "real", "pollock", "pollock-check", "wrangling", "wrangling-check"])
    ap.add_argument("--save", action="store_true", help="store these scores as the new baseline")
    ap.add_argument("--show", type=int, default=8, help="how many misses to list per field")
    args = ap.parse_args()

    start = time.time()
    suites = {
        "pollock": lambda: grade_parallel(_pollock_one, pollock_jobs("build")),
        "pollock-check": lambda: grade_parallel(_pollock_one, pollock_jobs("check")),
        "wrangling": lambda: grade_parallel(_wrangling_one, wrangling_jobs("build")),
        "wrangling-check": lambda: grade_parallel(_wrangling_one, wrangling_jobs("check")),
    }
    card = suites.get(args.suite, lambda: grade_cases(args.suite))()
    hide = args.suite.endswith("-check") or args.suite in ("holdout", "real")
    card.print(f"Step 2 scorecard — {args.suite} ({time.time() - start:.1f}s)", 0 if hide else args.show)

    scores = card.scores()
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    before = baseline.get(args.suite, {})
    dropped = {f: (before[f], s) for f, s in scores.items() if f in before and s < before[f] - 1e-9}
    if args.save:
        baseline[args.suite] = {f: round(s, 4) for f, s in scores.items()}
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
