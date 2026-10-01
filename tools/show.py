"""Print what the analyst understands about a file, in plain words.

    python tools/show.py data.csv [--sheet NAME] [--columns 30]

Runs every Part 1 step so far (read, types, meaning, whole table) and prints the
result the way a person would check it. Nothing leaves this computer.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst.columns import profile_columns  # noqa: E402
from analyst.meaning import label_columns  # noqa: E402
from analyst.read import read_file  # noqa: E402
from analyst.table import describe_table  # noqa: E402


def show(path: str, sheet: str | None = None, max_columns: int = 30) -> None:
    t0 = time.time()
    res = read_file(path, sheet=sheet)
    t1 = time.time()
    print(f"\n=== {Path(path).name}")
    if res.error:
        print(f"  could not read: {res.error}")
        return
    cols = profile_columns(res)
    label_columns(res, cols)
    info = describe_table(res, cols)
    t2 = time.time()
    d = res.dialect or {}
    print(f"  file      {res.format}" + (f", sheet {res.table.get('sheet')!r}" if res.table.get("sheet") else "")
          + (f", {res.encoding}" if res.encoding else "")
          + (f", separator {d.get('delimiter')!r}" if d else "")
          + (f", decimal {d.get('decimal')!r}" if d.get("decimal") not in (None, ".") else "")
          + (f", thousands {d.get('thousands')!r}" if d.get("thousands") else ""))
    hr = res.table.get("header_rows")
    print(f"  table     {info.n_rows:,} rows x {len(res.columns)} columns; header rows {hr}; "
          f"data from row {res.table.get('data_start')}; footer {res.table.get('footer_lines')} lines")
    print(f"  took      read {t1 - t0:.1f}s, understand {t2 - t1:.1f}s")
    print(f"  key       {info.key or 'none'}  ({info.key_evidence})")
    print(f"  grain     {info.grain}")
    print(f"  kind      {info.kind}  ({info.kind_evidence})")
    if info.frequency:
        print(f"  time      every {info.frequency}" + (f"; {len(info.missing_periods)} missing periods" if info.missing_periods else ""))
    if info.functional_dependencies:
        print(f"  facts     " + "; ".join(f"{fd['from'][0]} -> {fd['to']}" for fd in info.functional_dependencies))
    tg = [f"{d['column']} (strong: {d['reasons'][0]})" for d in info.target_candidates] + \
         [f"{d['column']} (weak: {d['reasons'][0]})" for d in info.target_guesses]
    print(f"  target?   {'; '.join(tg) or 'no suggestion'}")
    if info.leakage_columns:
        print(f"  leakage?  {info.leakage_columns}")
    flags = sorted(res.flags | set().union(*(c.flags for c in cols)) | info.flags) if cols else sorted(res.flags)
    print(f"  warnings  {', '.join(flags) or 'none'}")
    print("  columns:")
    for c in cols[:max_columns]:
        miss = f" missing={c.missing_tokens}" if c.missing_tokens else ""
        lv = f" levels={c.levels}" if c.levels else ""
        print(f"    {str(c.name)[:34]:34s} {c.storage:9s} {str(c.semantic):12s} {c.n_missing:>7,} missing{miss}{lv}")
        print(f"      why: {c.semantic_evidence}")
    if len(cols) > max_columns:
        print(f"    ... and {len(cols) - max_columns} more columns")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--sheet")
    ap.add_argument("--columns", type=int, default=30)
    args = ap.parse_args()
    for f in args.files:
        show(f, args.sheet, args.columns)


if __name__ == "__main__":
    main()
