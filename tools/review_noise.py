"""False alarms of Part 6: the review on many clean tables with a real signal and nothing planted.

    python tools/review_noise.py [N] [K/PARTS]      (default 200; e.g. 0/3 = the first of 3 workers)
    python tools/review_noise.py --count FILES...   adds up the workers' lines

The tables are always made in the same order from one seed; a worker reviews every PARTS-th of them, so
splitting the run gives the same tables and the same results, just sooner.

Each table: 400-1500 rows, 2-5 number columns and 0-2 category columns, a number or yes/no outcome driven
by some of them with even noise, a random split. The bar (DONE.md): 'problem' on at most 5% of tables.
Cautions are counted too, by check, so a check that cries wolf shows up. One line per table, so a stall shows.
Findings (Part 3) are not run: they only feed a note, never a caution or a problem.
"""
from __future__ import annotations

import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst.clean import clean  # noqa: E402
from analyst.features import features_cleaned  # noqa: E402
from analyst.model import model_featured  # noqa: E402
from analyst.review import review_modelled  # noqa: E402


def table(rng):
    n = int(rng.integers(400, 1500))
    df, signal = {}, np.zeros(n)
    for i in range(int(rng.integers(2, 6))):
        x = rng.normal(size=n)
        df[f"num{i}"] = x.round(4)
        signal += rng.choice([0, rng.uniform(0.5, 2)]) * x
    for i in range(int(rng.integers(0, 3))):
        levels = [f"g{j}" for j in range(int(rng.integers(2, 6)))]
        g = rng.choice(levels, n)
        df[f"cat{i}"] = g
        signal += pd.Series(g).map({l: rng.normal(0, 1) for l in levels}).to_numpy()
    signal += 1.5 * df["num0"]                                 # always some signal
    if rng.random() < 0.5:
        y = signal + rng.normal(0, signal.std() * rng.uniform(0.5, 1.5), n)
        out = pd.DataFrame(df).assign(outcome=y.round(4))
    else:
        p = 1 / (1 + np.exp(-(signal - signal.mean()) / signal.std() * 1.2 + rng.normal(0, 0.3)))
        out = pd.DataFrame(df).assign(outcome=np.where(rng.random(n) < p, "yes", "no"))
    return out


def count(files):
    lines = [l for f in files for l in Path(f).read_text(encoding="utf-8").splitlines() if l.strip().startswith("t")]
    tables = len(lines)
    prob = sum("problem []" not in l for l in lines)
    caut = sum("caution []" not in l for l in lines)
    which = Counter(w for l in lines for w in l.split("caution ")[1].strip("[]").replace("'", "").split(", ") if w)
    print(f"{tables} clean tables")
    print(f"  a problem raised on {prob} ({prob / tables:.1%}); bar: at most 5%")
    print(f"  a caution raised on {caut} ({caut / tables:.1%})  {dict(which)}")


def main():
    if sys.argv[1:2] == ["--count"]:
        return count(sys.argv[2:])
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    k, parts = (int(x) for x in sys.argv[2].split("/")) if len(sys.argv) > 2 else (0, 1)
    rng = np.random.default_rng(20261016)
    problems, cautions, tables = Counter(), Counter(), 0
    any_problem = any_caution = 0
    start = time.time()
    answers = {"goal": "Predict outcome", "target": "outcome", "analysis_type": "predictive", "pii": "keep"}
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(n):
            path = Path(tmp) / f"t{i:03d}.csv"
            t = table(rng)                               # every table is made, so each worker sees the same ones
            if i % parts != k:
                continue
            t.to_csv(path, index=False)
            r = review_modelled(model_featured(features_cleaned(clean(path, answers=answers))))   # no findings: notes only
            tables += 1
            p = [c["id"] for c in r.checks if c["level"] == "problem"]
            c = [c["id"] for c in r.checks if c["level"] == "caution"]
            problems.update(p)
            cautions.update(c)
            any_problem += bool(p)
            any_caution += bool(c)
            print(f"  t{i:03d} ({time.time() - start:.0f} s): problem {p} caution {c}", flush=True)
    print(f"\n{tables} clean tables in {time.time() - start:.0f} s")
    print(f"  a problem raised on {any_problem} ({any_problem / tables:.1%}); bar: at most 5%  {dict(problems)}")
    print(f"  a caution raised on {any_caution} ({any_caution / tables:.1%})  {dict(cautions)}")


if __name__ == "__main__":
    main()
