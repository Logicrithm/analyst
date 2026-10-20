"""Part 4's output, written next to the cleaned table:

    features.parquet   the feature table, plus the target and a 'part' column (train / test)
    recipe.json        everything fitted (training rows only); features.apply_recipe replays it on new rows
    features.json      the plan in words: each column, what it became or why it was left out, and the notes
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd

SCHEMA_VERSION = 1


def summary(featured) -> dict:
    made = {}
    for c in featured.table.columns:
        made.setdefault(_source(c, featured.recipe), []).append(c)
    plan = [{**{k: v for k, v in p.items() if k != "spec"}, "features": made.get(p["column"], []),
             **({"split_kind": p["spec"]["kind"]} if p.get("spec") else {})} for p in featured.plan]
    out = {"schema_version": SCHEMA_VERSION, "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "file": {k: featured.cleaned.intake["file"][k] for k in ("name", "path", "sha256")},
           "target": featured.target_name, "rows": int(len(featured.table)), "features": int(featured.table.shape[1]),
           "fitted_on_rows": int(len(featured.train)), "held_out_rows": int(len(featured.test)), "split": featured.split,
           "plan": plan, "notes": featured.notes}
    check(out)
    return out


def _source(feature: str, recipe: dict) -> str | None:
    for c in sorted(recipe["columns"], key=lambda c: -len(c["name"])):     # the longest matching name owns it
        if feature == c["name"] or feature.startswith(c["name"] + "_"):
            return c["column"]
    return None


def check(out: dict) -> None:
    for p in out["plan"]:
        if p["use"] not in ("feature", "target", "left out") or not p.get("why"):
            raise ValueError(f"features.json: column {p.get('column')!r} needs a use and a reason")
        if p["use"] == "feature" and not p["features"]:
            raise ValueError(f"features.json: {p['column']!r} is a feature but made no columns")


def save_features(featured, folder) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    table = featured.table.copy()
    if featured.target is not None:
        table[f"target__{featured.target_name}"] = featured.target.reset_index(drop=True)
    part = pd.Series("train", index=table.index)
    part.iloc[featured.test] = "test"
    table["part"] = part
    paths = [folder / "features.parquet", folder / "recipe.json", folder / "features.json"]
    table.to_parquet(paths[0], index=False)
    paths[1].write_text(json.dumps(featured.recipe, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    paths[2].write_text(json.dumps(summary(featured), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return paths
