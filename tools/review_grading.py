"""Grading for Part 6 (review): each planted problem found, nothing else raised.

Scores:
    found            every planted check comes out as caution or problem
    no_false_problem no check that was not planted says 'problem'
    no_false_caution no check that was not planted says 'caution' (reported; the exam bar is on problems)
    verdict          the overall verdict follows from the planted problems
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "testdata" / "review"


def load_keys(split: str) -> list[dict]:
    keys = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((CASES / "expected").glob("*.json"))]
    return [k for k in keys if k["split"] == split]


def grade_case(card, key, r) -> None:
    name = key["name"]
    level = {c["id"]: c["level"] for c in r.checks}
    for cid in key["planted"]:
        card.check("found", f"{name} :: {cid}", True, level.get(cid) in ("caution", "problem"))
    others = {cid: lv for cid, lv in level.items() if cid not in key["planted"]}
    card.check("no_false_problem", name, [], sorted(c for c, lv in others.items() if lv == "problem"))
    card.check("no_false_caution", name, [], sorted(c for c, lv in others.items() if lv == "caution"))
    want = "don't use yet" if "guessing" in key["planted"] else "use with care" if key["planted"] else "ready to use"
    card.check("verdict", name, want, r.verdict)
