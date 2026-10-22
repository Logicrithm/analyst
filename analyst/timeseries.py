"""Numbers over time, read the way an analyst reads them: how much they grew, which months are high or low, how
the latest year compares, and how the mix changed.

    review = time_review(cleaned, target=None)      # None when the table has no time or no measure

A time is a date column, or a year and a month written in two columns (1949, 'January'), or a year alone. The
measures are the chosen outcome, else the file's measured numbers (up to MAX_MEASURES). A quantity that adds up
over time (passengers, rainfall, sales, units) is summed per year; a level (temperature, price, a rate) is averaged.
A year the data only partly covers is shown but left out of growth and comparisons.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import explore_relations as rel
from .outcome import _fmt, _pct, display

MAX_MEASURES = 3
FLOW_WORDS = {"passengers", "precipitation", "rain", "rainfall", "snow", "snowfall", "generation", "sales", "revenue",
              "units", "visits", "visitors", "trips", "orders", "volume", "count", "births", "deaths", "cases",
              "arrivals", "sold", "quantity", "qty", "amount", "spend", "spending", "cost", "costs", "production",
              "output", "consumption", "net_generation", "downloads", "users", "clicks", "bookings"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
MONTH_INDEX = {m.lower(): i + 1 for i, m in enumerate(MONTHS)} | {m[:3].lower(): i + 1 for i, m in enumerate(MONTHS)}


def _time(frame, means):
    """(a datetime Series, its name in words, 'day' | 'month' | 'year') or None."""
    cols = list(frame.columns)
    for c in cols:                                       # a real date column
        s = frame[c]
        if pd.api.types.is_datetime64_any_dtype(s):
            d = s
        elif means.get(c) in ("date", "datetime") or re.search(r"date|time|day|period", str(c)):
            if pd.api.types.is_numeric_dtype(s):
                continue
            d = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=True)
        else:
            continue
        if d.notna().mean() >= 0.9 and d.dt.year.nunique() >= 1 and d.nunique() >= 6:
            uniq = pd.Series(d.dropna().unique()).sort_values()
            step = uniq.diff().dt.days.median()
            grain = "year" if step >= 300 else "month" if step >= 27 else "day"
            return d, c, grain
    year = next((c for c in cols if re.fullmatch(r"(year|yr)s?", str(c).lower())
                 and pd.api.types.is_numeric_dtype(frame[c]) and frame[c].between(1800, 2100).all()), None)
    if year is None:
        return None
    month = next((c for c in cols if re.fullmatch(r"(month|mon|mth)s?", str(c).lower())), None)
    if month is not None:
        m = frame[month]
        mi = pd.to_numeric(m, errors="coerce")
        if mi.isna().any():
            mi = m.astype(str).str.strip().str.lower().map(MONTH_INDEX)
        if mi.notna().mean() >= 0.95:
            d = pd.to_datetime(dict(year=frame[year].astype(int), month=mi.fillna(1).astype(int), day=1), errors="coerce")
            return d, f"{year} and {month}", "month"
    d = pd.to_datetime(dict(year=frame[year].astype(int), month=1, day=1), errors="coerce")
    return d, year, "year"


def _measures(frame, means, target, skip):
    if target and target in frame.columns and not np.isnan(rel.numbers(frame[target])).all():
        return [target]
    out = []
    for c in frame.columns:
        if c in skip or means.get(c) not in ("measure", "currency", "count", "percentage"):
            continue
        if re.fullmatch(r"(year|yr|month|day|week)s?", str(c).lower()):
            continue
        out.append(c)
    return out[:MAX_MEASURES]


def _flow(col, means) -> bool:
    words = set(re.findall(r"[a-z]+", str(col).lower())) | {str(col).lower()}
    if words & FLOW_WORDS:
        return True
    return means.get(col) in ("currency", "count") and not words & {"price", "rate", "avg", "average", "mean"}


def time_review(cleaned, target=None) -> dict | None:
    from .explore import meanings
    frame = cleaned.frame.reset_index(drop=True)
    means = meanings(cleaned)
    got = _time(frame, means)
    if got is None:
        return None
    when, time_name, grain = got
    ok = when.notna()
    frame, when = frame[ok].reset_index(drop=True), when[ok].reset_index(drop=True)
    time_cols = {c for c in frame.columns if c in str(time_name)}
    measures = _measures(frame, means, target, time_cols)
    if not measures:
        return None
    years = when.dt.year
    # a mix: one small category column with one row per time and kind (long format, like Iowa's sources)
    mix_col = None
    for c in frame.columns:
        if c in time_cols or c in measures:
            continue
        k = frame[c].nunique(dropna=True)
        if 2 <= k <= 12 and when.duplicated().any() and not frame.assign(_t=when).duplicated(["_t", c]).any():
            mix_col = c
            break
    span_years = sorted(years.unique())
    per_year_rows = frame.groupby(years).size()
    # a year is partial when it has clearly fewer distinct times than a typical year
    times_per_year = when.groupby(years).nunique()
    full_years = [y for y in span_years if times_per_year[y] >= 0.9 * times_per_year.median()]
    kinds_n = frame[mix_col].nunique() if mix_col else 1
    R = {"periodic": bool(when.nunique() >= 0.5 * len(frame) / kinds_n),     # rows are periods, not events
         "time": str(time_name), "grain": grain, "first": str(when.min().date()), "last": str(when.max().date()),
         "years": [int(y) for y in span_years], "full_years": [int(y) for y in full_years], "series": []}
    F, A = [], []
    for col in measures:
        x = pd.Series(rel.numbers(frame[col]))
        flow = _flow(col, means)
        agg = "sum" if flow else "mean"
        name, unit = display(cleaned, col), (cleaned.units or {}).get(col)
        yearly = x.groupby(years).agg(agg)
        s = {"column": col, "name": name, "agg": agg, "unit": unit,
             "yearly": [{"year": int(y), "value": float(v), "full": int(y) in full_years} for y, v in yearly.items()]}
        fy = [y for y in full_years if y in yearly.index]
        if len(fy) >= 2:
            a, b = float(yearly[fy[0]]), float(yearly[fy[-1]])
            n = fy[-1] - fy[0]
            s["growth"] = {"from_year": int(fy[0]), "to_year": int(fy[-1]), "from": a, "to": b,
                           "times": b / a if a else None,
                           "per_year": (b / a) ** (1 / n) - 1 if a > 0 and b > 0 and n else None,
                           "change": b - a}
            last, prev = float(yearly[fy[-1]]), float(yearly[fy[-2]])
            s["latest"] = {"year": int(fy[-1]), "prev_year": int(fy[-2]), "value": last, "prev": prev,
                           "change": last / prev - 1 if prev else None}
        if grain in ("day", "month") and len(fy) >= 2:
            m = x.groupby([years, when.dt.month]).agg(agg)
            m = m[m.index.get_level_values(0).isin(fy)]
            prof = m.groupby(level=1).mean().reindex(range(1, 13))
            if prof.notna().sum() >= 10:
                s["months"] = [None if np.isnan(v) else float(v) for v in prof]
                hi, lo = int(prof.idxmax()), int(prof.idxmin())
                s["season"] = {"high": MONTHS[hi - 1], "low": MONTHS[lo - 1], "high_value": float(prof.max()),
                               "low_value": float(prof.min()),
                               "top": [MONTHS[i - 1] for i in prof.nlargest(3).index.sort_values()],
                               "bottom": [MONTHS[i - 1] for i in prof.nsmallest(3).index.sort_values()]}
        if mix_col:
            p = frame.assign(_y=years).groupby(["_y", mix_col])[col].sum().unstack(fill_value=0)
            p = p.loc[[y for y in fy if y in p.index]] if fy else p
            if len(p) >= 2:
                sh = p.div(p.sum(axis=1), axis=0)
                s["mix"] = {"column": mix_col, "name": display(cleaned, mix_col), "first_year": int(sh.index[0]),
                            "last_year": int(sh.index[-1]),
                            "rows": [{"kind": str(k), "first": float(sh.iloc[0][k]), "last": float(sh.iloc[-1][k]),
                                      "first_value": float(p.iloc[0][k]), "last_value": float(p.iloc[-1][k])}
                                     for k in sh.columns]}
                s["mix"]["rows"].sort(key=lambda r: -(r["last"] - r["first"]))
        R["series"].append(s)
        F += _series_words(s, grain, first=not R["series"][:-1])
    # kinds over the year: a small category column (weather type) by month
    if grain == "day" and when.duplicated().mean() < 0.05 and when.dt.to_period("M").nunique() >= 11:
        for c in frame.columns:
            if c in time_cols or c in measures or c == mix_col:
                continue
            k = frame[c].nunique(dropna=True)
            if not 2 <= k <= 8:
                continue
            lab = rel.labels(frame[c]).astype(object)
            top = lab.value_counts(normalize=True)
            share = lab.groupby(when.dt.month).apply(lambda v: float((v == top.index[0]).mean()))
            hi = share.nlargest(3).index.sort_values()
            R["kinds"] = {"column": c, "name": display(cleaned, c), "top": str(top.index[0]), "share": float(top.iloc[0]),
                          "by_month": [float(share.get(i, np.nan)) for i in range(1, 13)],
                          "high_months": [MONTHS[i - 1] for i in hi], "high_share": float(share.max()),
                          "low_month": MONTHS[int(share.idxmin()) - 1], "low_share": float(share.min()),
                          "shares": {str(kk): float(v) for kk, v in top.items()}}
            kd = R["kinds"]
            kd["high_month"] = MONTHS[int(share.idxmax()) - 1]
            F.append({"topic": "kinds", "title": f"{kd['name']}: “{kd['top']}” is most common in {', '.join(kd['high_months'][:2])} and {kd['high_months'][2]}",
                      "text": f"“{kd['top']}” is {_pct(kd['share'])} of all days: {_pct(kd['high_share'])} of days in "
                              f"{kd['high_month']}, only {_pct(kd['low_share'])} in {kd['low_month']}.",
                      "chart": {"type": "columns", "title": f"Share of days with “{kd['top']}”, by month",
                                "rows": [{"label": MONTHS[i][:3], "value": v, "shown": _pct(v)} for i, v in enumerate(kd["by_month"])
                                         if v == v]}})
            break
    if len(R["full_years"]) < len(R["years"]):
        part = [y for y in R["years"] if y not in R["full_years"]]
        R["note"] = f"{', '.join(map(str, part))} {'is' if len(part) == 1 else 'are'} only partly covered, so left out of yearly comparisons."
    R["findings"], R["actions"] = F, A
    return R


def _years_chart(s):
    what = "Total" if s["agg"] == "sum" else "Average"
    return {"type": "columns", "title": f"{what} {s['name'].lower()} by year",
            "rows": [{"label": str(y["year"]), "value": y["value"], "shown": _fmt(y["value"], s["unit"]),
                      "faint": not y["full"], "note": None if y["full"] else "part of the year"} for y in s["yearly"]]}


def _months_chart(s):
    hi = set((s.get("season") or {}).get("top", []))
    return {"type": "columns", "title": f"{s['name']} in a typical year, by month",
            "rows": [{"label": MONTHS[i][:3], "value": v, "shown": _fmt(v, s["unit"]), "strong": MONTHS[i] in hi}
                     for i, v in enumerate(s["months"]) if v is not None]}


def _mix_chart(s):
    mx = s["mix"]
    return {"type": "pairs", "title": f"Share of {s['name'].lower()}, {mx['first_year']} and {mx['last_year']}",
            "a": str(mx["first_year"]), "b": str(mx["last_year"]),
            "rows": [{"label": r["kind"], "a": r["first"], "b": r["last"], "a_shown": _pct(r["first"], 1),
                      "b_shown": _pct(r["last"], 1)} for r in mx["rows"]]}


def _series_words(s, grain, first=True):
    F, unit, name = [], s["unit"], s["name"]
    what = "total" if s["agg"] == "sum" else "average"
    g = s.get("growth")
    full = [y["value"] for y in s["yearly"] if y["full"]]
    if g and len(full) <= 5 and np.std(full) > 0.6 * abs(g["to"] - g["from"]):
        lo_y = min((y for y in s["yearly"] if y["full"]), key=lambda y: y["value"])
        hi_y = max((y for y in s["yearly"] if y["full"]), key=lambda y: y["value"])
        F.append({"topic": f"trend:{s['column']}", "title": f"{name}: no clear direction over {len(full)} years",
                  "text": f"The yearly {what} of {name.lower()} went up and down between {_fmt(lo_y['value'], unit)} "
                          f"({lo_y['year']}) and {_fmt(hi_y['value'], unit)} ({hi_y['year']}); {len(full)} years are too few "
                          "to call a trend.", "chart": _years_chart(s)})
        g = None
    if g:
        n_years = g["to_year"] - g["from_year"]
        if s["agg"] == "sum" and g["times"] and g["times"] > 0:
            verb = "grew" if g["to"] > g["from"] * 1.02 else "fell" if g["to"] < g["from"] * 0.98 else "held steady"
            pace = f", about {_pct(abs(g['per_year']), 1)} a year" if g.get("per_year") and verb != "held steady" and n_years >= 4 else ""
            times = f" ({g['times']:.1f}×)" if g["times"] >= 1.5 else f" ({'+' if g['to'] >= g['from'] else '−'}{_pct(abs(g['times'] - 1), 1)})"
        else:                                         # a level (temperature, a price): the change in its own units
            d = g["to"] - g["from"]
            spread = np.std([y["value"] for y in s["yearly"] if y["full"]])
            verb = "rose" if d > 0.5 * spread and d > 0 else "fell" if d < -0.5 * spread and d < 0 else "held about steady"
            pace, times = "", f" ({'+' if d >= 0 else '−'}{_fmt(abs(d), unit)})"
        few = f" With {len(full)} years, that is too short to call a lasting trend." if len(full) <= 5 else ""
        F.append({"topic": f"trend:{s['column']}", "title": f"{name} {verb}: {_fmt(g['from'], unit)} → {_fmt(g['to'], unit)}",
                  "text": f"The yearly {what} of {name.lower()} {verb} from {_fmt(g['from'], unit)} in {g['from_year']} to "
                          f"{_fmt(g['to'], unit)} in {g['to_year']}{times}{pace}.{few}",
                  "chart": _years_chart(s)})
    se = s.get("season")
    if se:
        flow = s["agg"] == "sum"
        hi_word, lo_word = "highest", "lowest"
        ratio = se["high_value"] / se["low_value"] if se["low_value"] else None
        apart = (f", {ratio:.1f}× apart." if flow and ratio and ratio > 1.2 and se["low_value"] > 0 else
                 f", {_fmt(se['high_value'] - se['low_value'], unit)} apart." if not flow else ".")
        F.append({"topic": f"season:{s['column']}", "title": f"{name}: {hi_word} in {', '.join(se['top'][:2])} and {se['top'][2]}",
                  "text": f"In a typical year {name.lower()} peaks in {se['high']} ({_fmt(se['high_value'], unit)}"
                          f"{' that month' if flow else ''}) and is {lo_word} in {se['low']} ({_fmt(se['low_value'], unit)})"
                          + apart,
                  "chart": _months_chart(s)})
    la = s.get("latest")
    if first and la and la.get("change") is not None and g and g["from_year"] != la["prev_year"]:
        d = la["change"]
        chg = f"{'+' if d >= 0 else '−'}{_pct(abs(d), 1)}" if s["agg"] == "sum" else \
            f"{'+' if la['value'] >= la['prev'] else '−'}{_fmt(abs(la['value'] - la['prev']), unit)}"
        F.append({"topic": f"latest:{s['column']}", "title": f"{name}, {la['year']} against {la['prev_year']}: {chg}",
                  "text": f"{name} in {la['year']} was {_fmt(la['value'], unit)} against {_fmt(la['prev'], unit)} in "
                          f"{la['prev_year']} ({chg}).",
                  "chart": _years_chart(s)})
    mx = s.get("mix")
    if mx:
        up, down = mx["rows"][0], mx["rows"][-1]
        F.append({"topic": f"mix:{s['column']}", "title": f"{up['kind']} went from {_pct(up['first'])} to {_pct(up['last'])} of {name.lower()}",
                  "text": f"Between {mx['first_year']} and {mx['last_year']}, {up['kind']} rose from {_pct(up['first'], 1)} to "
                          f"{_pct(up['last'], 1)} of the total, while {down['kind']} fell from {_pct(down['first'], 1)} to "
                          f"{_pct(down['last'], 1)}.",
                  "chart": _mix_chart(s)})
    return F
