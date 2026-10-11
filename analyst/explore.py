"""Part 3: exploration.

    explored = explore(path, answers={...})

Step 1 state: the interface and the floor (finds nothing, summarises nothing). Steps 2-6 fill it in;
tools/grade.py --suite explore measures it.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Explored:
    profile: dict = field(default_factory=dict)          # column -> summary numbers
    findings: list[dict] = field(default_factory=list)   # every relationship looked at, reported or held back
    plan: list[dict] = field(default_factory=list)       # what was run and why, decided before results
    split: dict | None = None                             # predictive goals: which rows were explored


def explore(path, answers: dict | None = None) -> Explored:
    return Explored()
