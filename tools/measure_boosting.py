"""Does 'boosting that finds its own rounds' (FLAML's idea, our own version) earn a place in Part 5?

    python tools/measure_boosting.py [dev] [property]

Each file: Parts 1, 2 and 4 once, then Part 5 twice on the same features: with today's candidates, and with the
two new ones added. Held-out error and model-step time for both. The bar is in DONE.md, written before this ran.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from sklearn.compose import TransformedTargetRegressor  # noqa: E402
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor  # noqa: E402
import numpy as np  # noqa: E402

from analyst import model as M  # noqa: E402
from analyst.features import features  # noqa: E402
from compare_flaml import jobs  # noqa: E402

TODAY = M.candidates


def own_rounds(task, leaves):
    kw = dict(learning_rate=0.03, max_iter=2000, early_stopping=True, validation_fraction=0.15, n_iter_no_change=30,
              max_leaf_nodes=leaves, min_samples_leaf=10, random_state=M.SEED)
    return HistGradientBoostingRegressor(**kw) if task == "regression" else HistGradientBoostingClassifier(**kw)


def with_new(task, skewed):
    out = TODAY(task, skewed)
    new = [(f"gradient boosting, finds its own rounds{'' if n == 31 else ', smaller trees'}", own_rounds(task, n))
           for n in (31, 15)]
    if task == "regression" and skewed:
        new += [(f"{name}, on the log of the target", TransformedTargetRegressor(
            regressor=est, func=np.log1p, inverse_func=np.expm1)) for name, est in list(new)]
    return out + new


def run(f, cands):
    M.candidates = cands
    try:
        t = time.time()
        m = M.model_featured(f)
        return m, time.time() - t
    finally:
        M.candidates = TODAY


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    which = set(sys.argv[1:]) or {"dev", "property"}
    out = {}
    for name, path, answers in jobs(which):
        f = features(path, answers=answers)
        a, ta = run(f, TODAY)
        b, tb = run(f, with_new)
        key = "mae" if a.task == "regression" else "auc"
        va, vb = a.test[key]["value"], b.test[key]["value"]
        change = (va - vb) / va if key == "mae" else vb - va           # positive = the new list does better
        out[name] = {"metric": key, "today": va, "with_new": vb, "better_by": change, "chosen_today": a.chosen,
                     "chosen_with_new": b.chosen, "seconds_today": round(ta, 1), "seconds_with_new": round(tb, 1)}
        print(f"{name:16s} {key} {va:.5g} -> {vb:.5g} ({'better' if change > 0 else 'worse' if change < 0 else 'same'} "
              f"by {abs(change):.1%}{'' if key == 'mae' else ' points'}); chosen {a.chosen!r} -> {b.chosen!r}; "
              f"time {ta:.0f} s -> {tb:.0f} s", flush=True)
    (ROOT / "results" / "measure_boosting.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
