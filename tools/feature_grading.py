"""Grading for Part 4 (features): the feature table and recipe against each case's answer key.

Scores (higher is better):
    found:column      every expected feature column is there
    values            expected values on given rows
    absent            columns that must not exist (a rare level that should have folded into 'other')
    never             no feature made from an id, free text, personal info, a confirmed leak or the target
    leak              a column that times/divided by another reproduces the target is held out, with a note
    fill              a gap's fill equals the median of the training rows (computed here with numpy)
    train_only        scrambling every held-out row and refitting leaves the recipe identical
    replay            the saved recipe (through JSON) rebuilds exactly the same table
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "testdata" / "features"


def load_keys(split: str) -> list[dict]:
    keys = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((CASES / "expected").glob("*.json"))]
    return [k for k in keys if k["split"] == split]


def grade_case(card, key, f) -> None:
    from analyst.features import apply_recipe, fit_recipe
    from analyst.feature_split import slug
    name = key["name"]
    cols = set(f.table.columns)
    for c in key["expect"].get("columns", []):
        card.check("found:column", f"{name} :: {c}", True, c in cols)
    for row, want in key["expect"].get("rows", {}).items():
        for c, v in want.items():
            got = f.table[c].iloc[int(row)] if c in cols else None
            card.check("values", f"{name} :: row {row} {c}", float(v), None if got is None else float(got))
    for c in key["expect"].get("absent", []):
        card.check("absent", f"{name} :: {c}", False, c in cols)
    used = {c["column"] for c in f.recipe["columns"]}
    for c in key["never"]:
        card.check("never", f"{name} :: {c}", False, slug(c) in used or c in used)
    for c in key.get("leaks", []):
        held = slug(c) not in used and c not in used and any(slug(c) in n or c in n for n in f.notes)
        card.check("leak", f"{name} :: {c}", True, held)
    frame = f.cleaned.frame.reset_index(drop=True)
    for c, how in key["expect"].get("fill", {}).items():
        x = pd.to_numeric(frame[c], errors="coerce").to_numpy(dtype=float)[f.train]
        want = float(np.nanmedian(x))
        step = next(s["step"] for s in f.recipe["columns"] if s["column"] == c)
        card.check("fill", f"{name} :: {c}", want, step["median"])
    if len(f.test):
        scrambled = frame.copy()
        rng = np.random.default_rng(0)
        for c in scrambled.columns:                         # every held-out cell replaced by another row's
            vals = scrambled[c].to_numpy(dtype=object).copy()
            vals[f.test] = rng.permutation(vals)[: len(f.test)]
            scrambled[c] = pd.Series(vals, dtype=scrambled[c].dtype)
        again = fit_recipe(scrambled, f.plan, f.train, f.split)
        card.check("train_only", name, True, json.dumps(again["columns"], sort_keys=True, default=str)
                   == json.dumps(f.recipe["columns"], sort_keys=True, default=str))
    replayed = apply_recipe(frame, json.loads(json.dumps(f.recipe, default=str)))
    card.check("replay", name, True, replayed.equals(f.table))
