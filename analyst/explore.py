"""Part 3: exploration.

    explored = explore(path, answers={...})      # Parts 1 and 2 first (no judgement fix applied), then this

Step 2: the profile of every column. Steps 3-6 add relationships, checks, the goal's plan and findings;
tools/grade.py --suite explore measures it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .explore_profile import profile_table


@dataclass
class Explored:
    profile: dict = field(default_factory=dict)          # column -> summary numbers
    findings: list[dict] = field(default_factory=list)   # every relationship looked at, reported or held back
    plan: list[dict] = field(default_factory=list)       # what was run and why, decided before results
    split: dict | None = None                             # predictive goals: which rows were explored
    cleaned: object = field(default=None, repr=False)    # Part 2's result the exploration started from


def explore(path, answers: dict | None = None) -> Explored:
    from .clean import clean
    cleaned = clean(path, answers=answers)
    return Explored(profile=profile_table(cleaned.frame, cleaned.units, meanings(cleaned)), cleaned=cleaned)


def meanings(cleaned) -> dict:
    """Part 1's meaning of each clean column (a reshaped 'value' column takes its period columns')."""
    by_name = {c["name"]: c["meaning"] for c in cleaned.intake["columns"]}
    out = {}
    for col, src in cleaned.names.items():
        src = src[0] if isinstance(src, list) else src
        out[col] = by_name.get(src)
    return out
