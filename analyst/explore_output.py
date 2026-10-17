"""Part 3's output: the exploration record (a fixed schema, checked before it is written), and the data
for a small chart of each finding.

    record = exploration_record(explored)
    folder = save_exploration(explored, folder)       # writes exploration.json next to the cleaned table
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np
from scipy import stats

from . import explore_relations as rel
from .explore import strength

SCHEMA_VERSION = 1
FINDING_KEYS = {"kind": str, "columns": list, "reported": bool, "about_goal": bool, "headline": str, "summary": str,
                "why_not": (str, type(None)), "notes": list, "direction": (str, type(None)), "n": int,
                "p": float, "q": float, "effect": dict, "strength": float, "caveats": list, "detail": dict}
DETAIL_KEYS = ("groups", "rates", "gap", "table", "most_over", "per_year", "start", "end", "first", "last",
               "high", "low", "highs", "lows", "swing", "month_means", "control", "rank", "period", "on_ranks")
MAX_POINTS = 400


def _plain(v):
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if not math.isfinite(float(v)) else float(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def finding_record(f: dict) -> dict:
    out = {"kind": f["kind"], "columns": list(f["columns"]), "reported": bool(f["reported"]),
           "about_goal": bool(f["about_goal"]), "headline": f["headline"], "summary": f["summary"], "why_not": f["why_not"],
           "notes": f["notes"], "direction": f.get("direction"), "n": int(f["n"]), "p": float(f["p"]),
           "q": float(f["q"]), "effect": f.get("effect") or {}, "strength": float(strength(f)),
           "caveats": f["caveats"], "detail": {k: f[k] for k in DETAIL_KEYS if k in f and f[k] is not None}}
    return _plain(out)


def exploration_record(explored) -> dict:
    c = explored.cleaned
    rec = {"schema_version": SCHEMA_VERSION,
           "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "file": {k: c.intake["file"][k] for k in ("name", "path", "sha256")},
           "goal": explored.goal, "split": explored.split, "roles": explored.roles,
           "false_discovery_rate": rel.ALPHA, "tests": explored.tests, "plan": explored.plan,
           "profile": explored.profile, "findings": [finding_record(f) for f in explored.findings]}
    check(rec)
    return _plain(rec)


def check(rec: dict) -> None:
    for f in rec["findings"]:
        for k, t in FINDING_KEYS.items():
            if k not in f or not isinstance(f[k], t):
                raise ValueError(f"exploration record: finding {f.get('columns')} has a bad {k!r}: {f.get(k)!r}")
    if rec["tests"] != len(rec["findings"]):
        raise ValueError("exploration record: every test must be listed, reported or not")


def save_exploration(explored, folder) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "exploration.json"
    path.write_text(json.dumps(exploration_record(explored), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def chart(f: dict, rows, roles) -> dict | None:
    """What the page needs to draw one finding."""
    k, c = f["kind"], f["columns"]
    if k == "correlation":
        x, y = rel.numbers(rows[c[0]]), rel.numbers(rows[c[1]])
        ok = np.flatnonzero(~(np.isnan(x) | np.isnan(y)))
        if f.get("on_ranks"):                # a few huge values would squash every other dot into a corner
            x, y = x.copy(), y.copy()
            x[ok] = 100 * (stats.rankdata(x[ok]) - 0.5) / len(ok)
            y[ok] = 100 * (stats.rankdata(y[ok]) - 0.5) / len(ok)
        if len(ok) > MAX_POINTS:
            ok = np.sort(np.random.default_rng(rel.SEED).choice(ok, MAX_POINTS, replace=False))
        if f.get("on_ranks"):
            return {"type": "scatter", "x": x[ok].tolist(), "y": y[ok].tolist(), "ranks": True,
                    "labels": [f"{c[0]} (rank, % of rows below)", f"{c[1]} (rank, % of rows below)"]}
        return {"type": "scatter", "x": x[ok].tolist(), "y": y[ok].tolist(), "labels": c}
    if k in ("group_difference", "experiment_effect") and f.get("rates"):
        return {"type": "bars", "unit": "%", "items": [{"label": r["group"], "value": r["rate"] * 100, "n": r["n"]} for r in f["rates"]]}
    if k in ("group_difference", "experiment_effect"):
        mid = "median" if f.get("on_ranks") else "mean"
        return {"type": "bars", "value": mid, "items": [{"label": g["group"], "value": g[mid], "n": g["n"]} for g in f["groups"]]}
    if k == "association" and f.get("rates"):
        return {"type": "bars", "unit": "%", "items": [{"label": r["group"], "value": r["rate"] * 100, "n": r["n"]} for r in f["rates"]]}
    if k == "association":
        return {"type": "table", **f["table"]}
    if k == "missing_with":
        return {"type": "bars", "unit": "%", "items": [{"label": g["group"], "value": g["rate"] * 100, "n": g["n"]} for g in f["groups"]]}
    if k == "seasonal":
        return {"type": "months", "values": f["month_means"]}
    if k == "trend":
        s = rel._series(rows, c[0], c[1])
        step = max(1, len(s) // 240)
        t = s.iloc[::step]
        return {"type": "line", "x": [str(d.date()) for d in t.index], "y": t.tolist(), "fit": [f["start"], f["end"]]}
    return None
