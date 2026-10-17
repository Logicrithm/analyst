"""How often does Part 3 report something in pure noise? It must be at most 5% of tables.

    python tools/explore_noise.py [--tables 200]

Makes tables of independent random columns (numbers, groups, yes/no; 40 to 2,000 rows; 3 to 14 columns),
runs Parts 1-3 on each with a goal that asks about everything, and counts the tables where any relationship
is reported. Deterministic (fixed seed). The tables are written to output/noise_check/ and deleted after.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst.explore import explore  # noqa: E402

WORK = ROOT / "output" / "noise_check"


def table(rng, i) -> pd.DataFrame:
    n = int(rng.choice([40, 120, 400, 2000]))
    cols = {"row_id": [f"R{i}-{j:05d}" for j in range(n)]}
    for k in range(int(rng.integers(1, 9))):
        kind = rng.choice(["normal", "skewed", "count"])
        x = rng.normal(50, 10, n) if kind == "normal" else rng.lognormal(3, 1, n) if kind == "skewed" else rng.poisson(4, n)
        cols[f"measure_{k}"] = np.round(x, 2)
    for k in range(int(rng.integers(0, 4))):
        levels = [f"g{k}{c}" for c in "abcdefgh"[: int(rng.integers(2, 7))]]
        cols[f"group_{k}"] = rng.choice(levels, n)
    if rng.random() < 0.5:
        cols["flag"] = rng.choice(["Yes", "No"], n, p=[0.3, 0.7])
    return pd.DataFrame(cols)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7, help="7 is the standing check; another seed gives fresh tables")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    WORK.mkdir(parents=True, exist_ok=True)
    hits, tests = [], 0
    answers = {"goal": "Which of these columns are related to each other?", "pii": "keep"}
    try:
        for i in range(args.tables):
            path = WORK / f"noise_{i:03d}.csv"
            table(rng, i).to_csv(path, index=False)
            e = explore(path, answers=answers)
            tests += e.tests
            reported = [f for f in e.findings if f["reported"]]
            if reported:
                hits.append((path.name, [(f["kind"], f["columns"], round(f["q"], 4)) for f in reported]))
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
    share = len(hits) / args.tables
    print(f"{args.tables} noise tables, {tests:,} tests: {len(hits)} reported something ({share:.1%}; allowed 5%)")
    for name, what in hits:
        print(f"  {name}: {what}")
    return 0 if share <= 0.05 else 1


if __name__ == "__main__":
    sys.exit(main())
