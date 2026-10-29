"""Which review answers this file: the one function the Studio and the report both ask.

    pick = choose(cleaned, featured=None, drivers=None)     # {"kind": "sales" | "time" | "outcome" | "none", ...}

  sales    a sales ledger (a date, an amount, and orders, products or customers), when no other column was chosen
  time     rows that are periods (a month, a day, a year per row, or per kind): growth, season, mix
  outcome  a chosen column on rows that are things or events (customers, bookings, employees): who differs
  none     nothing chosen and no time: the file is described (the Findings page lists the links)
"""
from __future__ import annotations

import traceback


def _target(cleaned):
    from .explore import _clean_name
    t = _clean_name(cleaned, (cleaned.intake or {}).get("person", {}).get("target"))
    return t if t in cleaned.frame.columns else None


def _unique_topics(pick: dict) -> dict:
    """Two findings with the same topic (two 'depends on' splits, two links) made the page select the wrong
    one: each topic is made unique."""
    body = pick.get(pick.get("kind")) if isinstance(pick, dict) else None
    if isinstance(body, dict):
        for key in ("findings", "actions"):
            seen = {}
            for f in body.get(key) or []:
                t = f.get("topic", "")
                if t in seen:
                    seen[t] += 1
                    f["topic"] = f"{t}#{seen[t]}"
                else:
                    seen[t] = 1
    return pick


def choose(cleaned, featured=None, drivers=None, explored=None, sales=None) -> dict:
    from .explain import explain
    goal = ((cleaned.intake or {}).get("person") or {}).get("goal")
    return explain(_unique_topics(_choose(cleaned, featured, drivers, explored, sales)), goal)


def _choose(cleaned, featured=None, drivers=None, explored=None, sales=None) -> dict:
    from .outcome import outcome_review
    from .sales import sales_review
    from .screen import screen
    from .timeseries import time_review
    target = _target(cleaned)
    out = {"kind": "none", "target": target}
    if sales is None:                                  # None: not made yet; False: made, and it isn't sales data
        try:
            sales = sales_review(cleaned)
        except Exception:
            traceback.print_exc()
            sales = None
    if sales and (target is None or target in {sales["roles"].get(k) for k in ("amount", "quantity", "price")}):
        return {**out, "kind": "sales", "sales": sales}
    screened = screen(cleaned)
    try:
        tr = time_review(screened, target)
    except Exception:
        traceback.print_exc()
        tr = None
    if tr and tr.get("periodic") and tr["findings"]:
        return {**out, "kind": "time", "time": tr}
    if target is not None and featured is not None and featured.target is not None:
        rec = drivers.record if drivers is not None and hasattr(drivers, "record") else drivers
        oc = outcome_review(featured, rec)
        if oc:
            return {**out, "kind": "outcome", "outcome": oc}
    if True:                                           # nothing chosen, or a column that can't be explained
        from .describe import describe_review
        try:
            dr = describe_review(screened, explored)
        except Exception:
            traceback.print_exc()
            dr = None
        if dr:
            return {**out, "kind": "describe", "describe": dr}
    return out
