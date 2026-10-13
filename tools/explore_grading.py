"""Grading for Part 3 (exploration): the explorer's findings against the planted truth.

An explorer is a function  explorer(path, answers) -> object with
    profile   {column: {"n", "missing", "mean", "median", "std", "min", "max", "q25", "q75"} for numbers,
               {"n", "missing", "distinct", "top", "top_count"} for categories}
    findings  [{"kind", "columns", "direction": "+"|"-"|None, "high": group or None, "reported": bool,
                "caveats": [{"kind": "simpson"|"one_point"|"confounded"|"small_groups", ...}], ...}]
              'reported' False means looked at and held back (with a reason); only reported ones count
              as claims.

Scores (higher is better):
    found:<kind>      planted findings reported, on the right columns, pointing the right way
    no_false_claim    'must not' relationships not reported as plain findings (noise tables: nothing)
    trap:<kind>       the trap noticed: Simpson's reversal named with its confounder, a one-point
                      correlation held back or marked, a confounded pair marked with the third column
    numbers:<stat>    profile numbers equal to the independent reference (relative 1e-9)
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPLORE = ROOT / "testdata" / "explore"
NUMBER_STATS = ("n", "missing", "mean", "median", "std", "min", "max", "q25", "q75")


def load_keys(split: str) -> list[dict]:
    keys = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((EXPLORE / "expected").glob("*.json"))]
    return [k for k in keys if k["split"] == split]


def _same_columns(f, cols) -> bool:
    if f["kind"] in ("correlation", "association", "trend", "seasonal"):
        return set(f["columns"]) == set(cols)
    return list(f["columns"]) == list(cols)            # [group, value]: order matters


def _same_value(have, want) -> bool:
    """A group named by meaning: cleaning turns 'No' into false, so 'False' and 'No' are the same group."""
    from analyst.values import parse_bool
    if str(have) == str(want):
        return True
    h, w = parse_bool(str(have)), parse_bool(str(want))
    return h is not None and h == w


def _caveat(f, kind):
    return next((c for c in f.get("caveats", []) if c.get("kind") == kind), None)


def grade_case(card, key, out) -> None:
    name = key["name"]
    findings = [] if out is None else out.findings
    reported = [f for f in findings if f.get("reported")]

    for want in key["findings"]:
        hit = [f for f in reported if f["kind"] == want["kind"] and _same_columns(f, want["columns"])]
        right = any((want.get("direction") is None or want["kind"] == "group_difference"
                     or f.get("direction") == want["direction"])
                    and (want.get("high") is None or _same_value(f.get("high"), want["high"])) for f in hit)
        card.check(f"found:{want['kind']}", f"{name} :: {want['columns']}", True, right)

    trapped = {tuple(t["columns"]) for t in key["traps"]}
    for m in key["must_not"]:
        if m["kind"] == "any":
            card.check("no_false_claim", f"{name} :: anything", [], [f["columns"] for f in reported])
            continue
        bad = [f for f in reported if f["kind"] == m["kind"] and _same_columns(f, m["columns"])
               and not f.get("caveats")
               and (m.get("high") is None or _same_value(f.get("high"), m["high"]))]
        card.check("no_false_claim", f"{name} :: {m['columns']}", [], [f["columns"] for f in bad])

    for t in key["traps"]:
        on = [f for f in findings if set(f["columns"]) == set(t["columns"])]
        if t["kind"] == "simpson":
            ok = any((c := _caveat(f, "simpson")) and c.get("by") == t["confounder"] for f in on)
        elif t["kind"] == "one_point":
            ok = bool(on) and all(not f.get("reported") or _caveat(f, "one_point") for f in on)   # looked at, then held back or marked
        else:                                          # confounded
            ok = bool(on) and all(not f.get("reported") or ((c := _caveat(f, "confounded")) and c.get("by") == t["by"])
                                  for f in on)
        card.check(f"trap:{t['kind']}", f"{name} :: {t['columns']}", True, bool(ok))

    profile = {} if out is None else out.profile
    for col, ref in key["reference"].items():
        got = profile.get(col, {})
        stats = NUMBER_STATS if ref["type"] == "number" else ("n", "missing", "distinct", "top", "top_count")
        for s in stats:
            want, have = ref[s], got.get(s)
            if isinstance(have, bool) and isinstance(want, str):    # cleaning made 'No' false: same meaning
                from analyst.values import parse_bool
                want = parse_bool(want) if parse_bool(want) is not None else want
            same = (have is not None and isinstance(want, float) and isinstance(have, (int, float))
                    and math.isclose(want, float(have), rel_tol=1e-9, abs_tol=1e-9)) or want == have
            card.check(f"numbers:{s}", f"{name} :: {col}", want, have)  if not same else card.check(
                f"numbers:{s}", f"{name} :: {col}", True, True)
