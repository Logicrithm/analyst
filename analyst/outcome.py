"""The answer for a chosen outcome, in the words a client reads: how often (or how much), for whom, and what to do.

    review = outcome_review(featured, drivers_record)     # None when there is no outcome to explain

A churn file is read the way an analyst reads it: 26.5% of customers left; month-to-month customers left at 43%
against 3% on two-year contracts; customers in their first six months left at 53%. Every finding is a rate (or a
typical value) per group, with the number of rows behind it, straight from the rows: nothing modelled, nothing
that can't be checked with a pivot table. The fair comparisons (drivers.py) then say whether a gap holds when
the rest is held equal, in one plain sentence.

Columns are taken in the order drivers.py found them to matter (out-of-fold), leaks and copies left out. A group
with fewer than MIN_GROUP rows is not shown on its own.
"""
from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd

from . import explore_relations as rel

MIN_GROUP = 30
MAX_LEVELS = 10            # kinds shown per column; the rest are 'other'
MAX_KINDS = 50             # a column with more kinds (a society, a job title) shows only extremes: not a finding
TOP_COLUMNS = 5            # columns turned into findings
BAD_WORDS = {"churn", "attrition", "cancel", "canceled", "cancelled", "cancellation", "left", "leave", "default",
             "fraud", "fail", "failed", "failure", "dropout", "lapse", "complaint", "readmitted", "death", "died",
             "exited", "exit", "lost"}
GOOD_WORDS = {"survived", "converted", "conversion", "purchased", "bought", "approved", "won", "success",
              "subscribed", "retained", "clicked", "passed", "hired", "accepted"}


def display(cleaned, col) -> str:
    """The column as its header was written, in plain words: 'MonthlyCharges' -> 'Monthly charges'."""
    src = (getattr(cleaned, "names", None) or {}).get(col)
    src = src[0] if isinstance(src, list) else src
    name = str(src or col)
    name = re.sub(r"\s*\((in|per|as)\b[^)]*\)", "", name)        # 'Amount(in rupees)' -> 'Amount': the unit is shown
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    name = re.sub(r"[_\s]+", " ", name).strip()
    if " or " in str(col) and not src:
        return " or ".join(display(cleaned, p) for p in str(col).split(" or "))
    return name[:1].upper() + name[1:].lower() if name.isupper() or name.islower() or " " in name else name


def _word(v) -> str:
    s = str(v)
    return {"True": "yes", "False": "no", "1": "yes", "0": "no", "1.0": "yes", "0.0": "no"}.get(s, s)


def _nice(v: float) -> float:
    if v == 0 or not np.isfinite(v):
        return v
    mag = 10 ** math.floor(math.log10(abs(v)))
    for step in (1, 2, 2.5, 5, 10):
        if abs(v) <= step * mag:
            return math.copysign(round(abs(v) / (step * mag / 10)) * (step * mag / 10), v)
    return v


def _fmt(v, unit=None) -> str:
    if v is None or not np.isfinite(v):
        return "–"
    a = abs(v)
    if unit == "INR":
        s = f"₹{a / 1e7:,.2f} Cr" if a >= 1e7 else f"₹{a / 1e5:,.2f} L" if a >= 1e5 else f"₹{a:,.0f}"
        return ("−" if v < 0 else "") + s
    cur = {"USD": "$", "GBP": "£", "EUR": "€"}.get(unit or "", "")
    if a >= 1e6:
        s = f"{a / 1e6:,.2f}M"
    elif a >= 1e4:
        s = f"{a / 1e3:,.0f}k"
    elif a >= 100 or float(a).is_integer():
        s = f"{a:,.0f}"
    else:
        s = f"{a:,.2f}".rstrip("0").rstrip(".")
    return ("−" if v < 0 else "") + cur + s


def _bins(x: np.ndarray):
    """Four or five groups with round edges, about equal in size: 'under 6', '6–12', ..."""
    ok = x[~np.isnan(x)]
    if len(np.unique(ok)) <= 6:                       # a few values: each its own group
        vals = sorted(np.unique(ok))
        return [(v, v, _fmt(v)) for v in vals]
    qs = np.quantile(ok, [0.2, 0.4, 0.6, 0.8])
    edges = sorted({_nice(float(q)) for q in qs})
    edges = [e for e in edges if ok.min() < e <= ok.max()]
    if not edges:
        return None
    out, lo = [], -np.inf
    for e in edges:
        out.append((lo, e, f"under {_fmt(e)}" if lo == -np.inf else f"{_fmt(lo)} to {_fmt(e)}"))
        lo = e
    out.append((lo, np.inf, f"{_fmt(lo)} and over"))
    return out


def outcome_review(f, D: dict | None) -> dict | None:
    if f is None or f.target is None:
        return None
    cleaned = f.cleaned
    frame = cleaned.frame.reset_index(drop=True)
    target = f.target_name
    if target not in frame.columns:
        return None
    unit = (cleaned.units or {}).get(target)
    lab = rel.labels(frame[target])
    num = rel.numbers(frame[target])
    kinds = sorted(lab.dropna().unique()) if np.isnan(num).all() else sorted(set(np.unique(num[~np.isnan(num)])))
    yesno = len(kinds) == 2
    tname = display(cleaned, target)
    R = {"target": target, "target_name": tname, "unit": unit, "rows": int(len(frame))}
    if yesno:
        yes = next((k for k in kinds if str(k).lower() in ("yes", "true", "1", "1.0", "y")), kinds[1])
        y = (lab.astype(str) == str(yes)).astype(float) if np.isnan(num).all() else (num == float(yes)).astype(float)
        y = pd.Series(np.where((lab.isna() if np.isnan(num).all() else np.isnan(num)), np.nan, y))
        words = set(re.findall(r"[a-z]+", target.lower()))
        tone = "bad" if words & BAD_WORDS else "good" if words & GOOD_WORDS else "neutral"
        R.update(kind="rate", yes=_word(yes), tone=tone, overall=float(y.mean()), count=int(y.sum()),
                 known=int(y.notna().sum()), _kinds=[str(k) for k in kinds])
    else:
        y = pd.Series(num)
        if y.notna().sum() < MIN_GROUP:
            return None
        # a score on a few steps (ratings of 2.75, 3, 3.25) is compared by its average: medians would all tie
        steps = y.nunique() <= 20
        R.update(kind="value", overall=float(y.mean() if steps else y.median()), mean=float(y.mean()),
                 known=int(y.notna().sum()), q25=float(y.quantile(0.25)), q75=float(y.quantile(0.75)),
                 stat="average" if steps else "typical", zero_share=float((y == 0).mean()))
    stat = (lambda s: float(s.mean())) if yesno or R.get("stat") == "average" else (lambda s: float(s.median()))
    if not yesno:                                       # how the values spread: rows per band, for the first chart
        yv = y.to_numpy(dtype=float)
        bands = _bins(yv) or []
        R["_spread"] = [{"label": label, "value": int(((yv == lo) if lo == hi else (yv >= lo) & (yv < hi)).sum()),
                         "shown": f"{int(((yv == lo) if lo == hi else (yv >= lo) & (yv < hi)).sum()):,} rows"}
                        for lo, hi, label in bands]
    cur = (getattr(cleaned, "screen", None) or {}).get("currency")
    if cur:
        R["currency"] = cur

    # the columns, in the order they matter
    left_out = {p["column"]: p.get("why", "") for p in f.plan if p.get("use") == "left out"}
    leaks = [{"column": c, "name": display(cleaned, c), "why": w,
              "plain": f"{display(cleaned, c)} is worked out from {display(cleaned, target).lower()} (or filled in after it), "
                       "so using it would give the answer away"}
             for c, w in left_out.items() if "leak" in str(w).lower()]
    R["leaks"] = leaks
    order = [e["column"] for e in (D or {}).get("explained", []) if e["share"] >= 0.005]
    shares = {e["column"]: e["share"] for e in (D or {}).get("explained", [])}
    redundant = {r["column"] for r in (D or {}).get("redundant", [])}
    groups = []
    for col in order:
        if len(groups) >= TOP_COLUMNS:
            break
        parts = col.split(" or ")
        if col in frame.columns:
            x = frame[col]
        elif len(parts) == 2 and all(p in frame.columns for p in parts):
            a, b = rel.numbers(frame[parts[0]]), rel.numbers(frame[parts[1]])
            x = pd.Series(np.where(np.isnan(a), b, a))
        else:
            continue
        if col in redundant:
            continue
        G = (D or {}).get("groups") or {}
        if col == (D or {}).get("main") and G.get("by") == "rate" and G.get("rows"):
            # the main group, priced per unit of size (per sqft): the fair way to compare places
            basis = G.get("rate_basis") or G.get("size") or ""
            per = (cleaned.units or {}).get(basis) or display(cleaned, basis)
            nice = lambda v: str(v).title() if str(v).islower() else str(v)
            rows = [{"group": nice(r["group"]), "value": float(r["rate"]), "rows": int(r.get("rate_rows") or r["rows"]),
                     "typical": float(r["typical"])} for r in G["rows"] if r.get("rate") is not None]
            rows.sort(key=lambda r: -r["value"])
            if len(rows) >= 2:
                groups.append({"column": col, "name": display(cleaned, col), "kind": "per", "per": per,
                               "share": shares.get(col, 0.0), "rows": rows, "high": rows[0], "low": rows[-1], "fair": None})
            continue
        xn = rel.numbers(x)
        numeric = not np.isnan(xn).all() and np.mean(~np.isnan(xn)) >= 0.5 and len(np.unique(xn[~np.isnan(xn)])) > 2
        rows = []
        if numeric:
            bins = _bins(xn)
            if not bins:
                continue
            for lo, hi, label in bins:
                m = (xn == lo) if lo == hi else (xn >= lo) & (xn < hi) if np.isfinite(lo) else (xn < hi)
                m = m & ~np.isnan(xn)
                part = y[m].dropna()
                if len(part) >= MIN_GROUP:
                    rows.append({"group": label, "value": stat(part), "rows": int(len(part))})
            kind = "number"
        else:
            labs = rel.labels(x).map(lambda v: None if v is None or str(v) in ("nan", "None", "<NA>", "NaT") else _word(v))
            top = labs.value_counts()
            keep = list(top.index[:MAX_LEVELS])
            many = len(top)
            for level in keep:
                part = y[(labs == level).to_numpy()].dropna()
                if len(part) >= MIN_GROUP:
                    rows.append({"group": str(level), "value": stat(part), "rows": int(len(part))})
            kind = "category"
            rows.sort(key=lambda r: -r["value"])
        if len(rows) < 2:
            continue
        hi_, lo_ = max(rows, key=lambda r: r["value"]), min(rows, key=lambda r: r["value"])
        g = {"column": col, "name": display(cleaned, col), "kind": kind, "share": shares.get(col, 0.0), "rows": rows,
             "high": hi_, "low": lo_, "kinds": many if kind == "category" else None}
        if not yesno and kind == "category" and R["zero_share"] < 0.5:
            # a group where the outcome is always exactly 0 while it rarely is elsewhere: probably not recorded there
            labs_ = rel.labels(x).map(lambda v: None if v is None else _word(v))
            for r in rows:
                part = y[(labs_ == r["group"]).to_numpy()].dropna()
                if len(part) >= MIN_GROUP and (part == 0).mean() >= 0.99:
                    g["not_recorded"] = r["group"]
                    break
        g["fair"] = _fair(D, col, display(cleaned, D["main"]) if D and D.get("main") else None)
        groups.append(g)
    R["groups"] = groups
    R["findings"], R["actions"] = _words(R)
    return R


def _fair(D, col, main_name=None) -> tuple[str, str] | None:
    """Does the gap hold when the rest is held equal (drivers.py)? ('holds' | 'mixed' | 'unclear', a sentence)."""
    if not D:
        return None
    main = (main_name or str(D.get("main") or "").replace("_", " ")).lower()
    effs = [e for e in D.get("effects", []) if e["column"] == col]
    if col == D.get("main"):
        return None
    cats = [e for e in effs if e["kind"] == "category" and e.get("raw") is not None]
    if cats:
        mis = [e for e in cats if e.get("misleading")]
        if mis and len(mis) * 2 >= len(cats):
            return "mixed", f"most of this gap comes from {main}: compared at the same {main}, it mostly goes away"
        if any(e["clear"] for e in cats):
            return "holds", f"it holds when rows with the same {main} are compared"
        return "unclear", "compared like for like, the difference is not clear"
    nums = [e for e in effs if e["kind"] in ("number", "size")]
    if nums:
        return ("holds", "it holds when compared like for like") if nums[0]["clear"] else \
            ("unclear", "it moves together with other columns, so its own part is not clear")
    return None


def _chart(R, g, show):
    what = f"{R['target_name']} rate" if R["kind"] == "rate" else \
        f"{'Average' if R.get('stat') == 'average' else 'Typical'} {R['target_name'].lower()}"
    return {"type": "bars", "title": f"{what} by {g['name'].lower()}", "ref": R["overall"], "ref_label": "overall",
            "ref_shown": show(R["overall"]), "sort": g["kind"] == "category",
            "rows": [{"label": str(r["group"]), "value": r["value"], "shown": show(r["value"]), "n": r["rows"]} for r in g["rows"]]}


def _pct(v, d=None):
    if d is None:
        d = 0 if v >= 0.1 or v == 0 else 1
    return f"{v * 100:.{d}f}%"


def _words(R):
    F, A = [], []
    t, unit = R["target_name"], R["unit"]
    kinds = R.get("_kinds", [])
    yes = R.get("yes")
    if R["kind"] == "rate":
        no = next((str(k) for k in kinds if str(k) != str(yes)), "no")
        F.append({"topic": "overall", "title": f"{t} rate: {_pct(R['overall'], 1)}",
                  "text": f"{R['count']:,} of {R['known']:,} rows have {t.lower()} = {R['yes']}. The findings below show "
                          "which groups are far above or below this.",
                  "chart": {"type": "bars", "title": f"Rows by {t.lower()}",
                            "rows": [{"label": R["yes"], "value": R["count"], "shown": f"{R['count']:,} ({_pct(R['overall'], 1)})"},
                                     {"label": _word(no), "value": R["known"] - R["count"],
                                      "shown": f"{R['known'] - R['count']:,} ({_pct(1 - R['overall'], 1)})"}]}})
    else:
        word = "Average" if R.get("stat") == "average" else "Typical"
        mid = "The average is" if R.get("stat") == "average" else "The middle value is"
        F.append({"topic": "overall", "title": f"{word} {t.lower()}: {_fmt(R['overall'], unit)}",
                  "text": f"{mid} {_fmt(R['overall'], unit)}; half of the {R['known']:,} rows lie between "
                          f"{_fmt(R['q25'], unit)} and {_fmt(R['q75'], unit)}."})
    if R["kind"] == "value" and R.get("_spread"):
        F[0]["chart"] = {"type": "columns", "title": f"How many rows, by {t.lower()}", "rows": R.pop("_spread")}
    cur = R.get("currency")
    if cur:
        F[0]["text"] += (f" Only rows in {cur['kept']} ({_pct(cur['share'])}) are used: the file mixes {cur['kinds']} "
                         f"currencies, and amounts in different currencies can't be compared.")
    show = (lambda v: _pct(v)) if R["kind"] == "rate" else (lambda v: _fmt(v, unit))
    what = "rate" if R["kind"] == "rate" else "average" if R.get("stat") == "average" else "typical value"
    weak = []
    for g in R["groups"]:
        hi, lo = g["high"], g["low"]
        verdict = g["fair"][0] if g.get("fair") else "holds"
        if verdict != "holds":
            weak.append(g)
            continue
        if g["kind"] == "per":
            per = g["per"].lower()
            pshow = lambda v: f"{_fmt(v, unit)} per {per}"
            F.append({"topic": g["column"], "title": f"{g['name']}: {pshow(hi['value'])} in {hi['group']}, "
                      f"{pshow(lo['value'])} in {lo['group']}",
                      "text": f"Compared per {per}, because bigger ones cost more: {t.lower()} is {pshow(hi['value'])} in "
                              f"{hi['group']} ({hi['rows']:,} rows) against {pshow(lo['value'])} in {lo['group']} "
                              f"({lo['rows']:,} rows), about {hi['value'] / lo['value']:.1f}× apart. The typical {t.lower()} "
                              f"alone ({show(hi['typical'])} in {hi['group']}, {show(lo['typical'])} in {lo['group']}) mixes in size.",
                      "chart": {"type": "bars", "title": f"{t} per {per}, by {g['name'].lower()}", "sort": True,
                                "rows": [{"label": r["group"], "value": r["value"], "shown": _fmt(r["value"], unit), "n": r["rows"]}
                                         for r in g["rows"]]}})
            continue
        text = (f"The {t.lower()} {what} is {show(hi['value'])} for {hi['group']} ({hi['rows']:,} rows) against "
                f"{show(lo['value'])} for {lo['group']} ({lo['rows']:,} rows).")
        if (g.get("kinds") or 0) > MAX_LEVELS:
            text += f" These are the {MAX_LEVELS} most common of {g['kinds']:,} kinds."
        if g.get("not_recorded"):
            text += (f" Every {g['not_recorded']} row has {t.lower()} = 0: it is probably not recorded for "
                     f"{g['not_recorded']}, rather than truly zero, so this gap says little.")
        elif g.get("fair"):
            text += f" {g['fair'][1][:1].upper() + g['fair'][1][1:]}."
        F.append({"topic": g["column"], "title": f"{g['name']}: {show(hi['value'])} for {hi['group']}, "
                  f"{show(lo['value'])} for {lo['group']}", "text": text, "chart": _chart(R, g, show)})
    if weak:
        names = [g["name"].lower() for g in weak]
        parts = "; ".join(f"{g['name'].lower()}: {show(g['high']['value'])} for {g['high']['group']} vs "
                          f"{show(g['low']['value'])} for {g['low']['group']}" for g in weak)
        mixed = [g for g in weak if g["fair"][0] == "mixed"]
        why = (f"Most of these gaps come from {str(mixed[0]['fair'][1]).split(':')[0].replace('most of this gap comes from ', '')}"
               if mixed else "These columns move together, so the data can't tell which of them matters")
        F.append({"topic": "also", "title": "Also linked, but not on their own: " + ", ".join(names),
                  "text": f"{parts}. {why}; compared like for like, their own part is small or unclear.",
                  "chart": _chart(R, weak[0], show), "columns": [g["column"] for g in weak]})
    if R["kind"] == "rate" and R.get("tone") in ("bad", "good") and R["groups"]:
        overall = R["overall"]
        best = None
        for g in R["groups"]:
            if g.get("fair") and g["fair"][0] != "holds":
                continue
            pick = g["high"] if R["tone"] == "bad" else g["low"]
            gap = abs(pick["value"] - overall)
            if pick["rows"] >= 0.05 * R["known"] and (best is None or gap * pick["rows"] > best[0]):
                best = (gap * pick["rows"], g, pick)
        if best:
            _, g, pick = best
            word = "highest" if R["tone"] == "bad" else "lowest"
            A.append({"title": f"Start with {g['name'].lower()} = {pick['group']}.",
                      "text": f"{show(pick['value'])} {t.lower()} there against {_pct(overall)} overall, across "
                              f"{pick['rows']:,} rows: the {word} rate among the big groups. Look at what these rows "
                              "have in common before acting; the data shows a link, not the cause."})
    if R.get("leaks"):
        A.append({"title": "Check the columns left out as answers.",
                  "text": "Left out because they give the answer away: " + ", ".join(x["name"] for x in R["leaks"]) +
                          ". If one of them is filled in only after the outcome is known, it can't be used to act early."})
    return F, A
