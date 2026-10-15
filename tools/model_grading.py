"""Grading for Part 5 (modelling): the chosen model against the best score any model could reach.

Scores:
    near_best        held-out R squared (regression) or ROC AUC (classes) at least 90% of the best possible
    baseline_call    'clearly better than the baseline' said exactly when the case has a signal
    test_untouched   scrambling the held-out rows' outcomes changes neither the comparison nor the choice
    no_false_leak    no leak flag on these honest cases
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "testdata" / "models"


def load_keys(split: str) -> list[dict]:
    keys = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((CASES / "expected").glob("*.json"))]
    return [k for k in keys if k["split"] == split]


def grade_case(card, key, m) -> None:
    from analyst.model import model_featured
    name = key["name"]
    metric = "r2" if key["task"] == "regression" else "auc"
    got = m.test.get(metric, {}).get("value")
    if key["beats_baseline"]:
        card.check("near_best", f"{name} :: {metric} {got:.4f} vs best {key['best']}", True,
                   got is not None and got >= 0.9 * key["best"])
    card.check("baseline_call", name, key["beats_baseline"], m.beats_baseline)
    card.check("no_false_leak", name, None, m.leak)
    f = m.featured
    target = f.target.copy()
    vals = target.to_numpy(dtype=object).copy()
    rng = np.random.default_rng(0)
    vals[f.test] = rng.permutation(vals[f.test])[::-1]            # every held-out outcome moved
    f2 = type(f)(**{**f.__dict__, "target": pd.Series(vals, index=target.index, dtype=target.dtype)})
    again = model_featured(f2)
    same = [round(c["score"], 9) for c in again.candidates] == [round(c["score"], 9) for c in m.candidates]
    card.check("test_untouched", name, True, same and again.chosen == m.chosen)
