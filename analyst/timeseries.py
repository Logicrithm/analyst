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
from .numfmt import indian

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


def _moves(x, ent) -> bool:
    """Does the column change over time within a place? (latitude doesn't: it describes the place)"""
    d = pd.DataFrame({"x": rel.numbers(x), "e": ent}).dropna()
    return bool(len(d) and (d.groupby("e")["x"].nunique() > 1).mean() >= 0.3)


def _measures(frame, means, target, skip, limit=MAX_MEASURES):
    if target and target in frame.columns and not np.isnan(rel.numbers(frame[target])).all():
        return [target]
    out = []
    for c in frame.columns:
        if c in skip or means.get(c) not in ("measure", "currency", "count", "percentage"):
            continue
        if re.fullmatch(r"(year|yr|month|day|week)s?", str(c).lower()):
            continue
        out.append(c)
    return out[:limit]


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
    entity = None if mix_col else _entity(frame, when, time_cols | set(measures))
    if entity is not None:
        more = _measures(frame, means, target, time_cols | {entity}, limit=20)
        ent = rel.labels(frame[entity])
        moving = [c for c in more if _moves(frame[c], ent)]                 # latitude: a fact about the place
        when_ = when
        runs = [c for c in moving if _running_total(pd.Series(rel.numbers(frame[c])), ent, when_)]
        rest = [c for c in moving if c not in runs and not _change_of(frame[c], runs, frame, ent, when_)]
        moving = (runs + rest)[:MAX_MEASURES + 1]       # totals so far first: cases, deaths
        return _panel_review(cleaned, frame, when, time_name, grain, entity, moving, means) if moving else None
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
    R["months"] = int(round((when.max() - when.min()).days / 30.4))
    no_unit = [x["name"].lower() for x in R["series"] if not x.get("unit")]
    if no_unit and F:                                # a figure with no unit read as a puzzle to real readers;
        # said inside the first finding, never as one of its own: a finding count decides the report type
        F[0]["text"] = (F[0].get("text") or "") + " The file doesn't give the units of " + _and_words(no_unit) + "."
    R["findings"], R["actions"] = F, A
    return R


def _and_words(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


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
        short = len(full) <= 5
        few = f" With only {len(full)} years, that is too short to call a lasting trend." if short and first else ""
        F.append({"topic": f"trend:{s['column']}", "title": f"{name} {verb}" + (f" over only {len(full)} years" if short else "")
                  + f": {_fmt(g['from'], unit)} → {_fmt(g['to'], unit)}",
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


# ---------------------------------------------------------------- panels: one row per place (or kind) per period

def _entity(frame, when, skip):
    """The column naming what each row is about when rows are one per thing per period (a state each day, a
    country each year): more than 12 kinds, each (thing, time) pair once. None otherwise."""
    if len(when) < 2 * when.nunique():                  # events at their own moments (taxi pickups), not periods
        return None
    for c in frame.columns:
        if c in skip:
            continue
        lab = rel.labels(frame[c])
        k = lab.nunique(dropna=True)
        if not 12 < k <= 5000 or lab.isna().mean() > 0.02:
            continue
        if not np.isnan(rel.numbers(frame[c])).all() and rel.numbers(frame[c]).dtype.kind == "f" \
                and len(np.unique(rel.numbers(frame[c])[~np.isnan(rel.numbers(frame[c]))])) > 0.5 * len(frame):
            continue                                    # a measured number, not a name
        pairs = pd.DataFrame({"e": lab, "t": when})
        if pairs.duplicated().mean() <= 0.02 and when.nunique() * k >= 0.5 * len(frame) and when.nunique() >= 3:
            return c
    return None


def _change_of(x, runs, frame, ent, when) -> bool:
    """New cases per day next to total cases so far: the day-to-day change of a running total already shown."""
    v = pd.Series(rel.numbers(x))
    for r in runs:
        d = pd.DataFrame({"r": rel.numbers(frame[r]), "v": v, "e": ent, "t": when}).sort_values(["e", "t"])
        d["dr"] = d.groupby("e")["r"].diff()
        ok = d[["dr", "v"]].dropna()
        if len(ok) >= 30 and ok["dr"].std() > 0 and ok["v"].std() > 0 and np.corrcoef(ok["dr"], ok["v"])[0, 1] >= 0.9:
            return True
    return False


def _running_total(x: pd.Series, ent: pd.Series, when: pd.Series) -> bool:
    """A running total (confirmed cases so far): within each place it never goes down, and it does go up."""
    d = pd.DataFrame({"x": x, "e": ent, "t": when}).dropna().sort_values(["e", "t"])
    step = d.groupby("e")["x"].diff().dropna()
    return len(step) >= 10 and (step >= 0).mean() >= 0.98 and (step > 0).mean() >= 0.2


def _things(ent: pd.Series, ename: str) -> str:
    """What the entity column holds, in plain words: 'countries', 'states', else '<name> values'."""
    from .variants import _alias_index, writing_key
    vals = list(ent.dropna().unique())
    for kinds, word in ((("country",), "countries"), (("india",), "states"), (("us_state",), "states")):
        idx = _alias_index(kinds)
        if vals and sum(writing_key(v) in idx for v in vals) >= 0.7 * len(vals):
            return word
    return f"{re.sub(r'^name of ', '', ename.lower())} values"


def _panel_review(cleaned, frame, when, time_name, grain, entity, measures, means):
    ent = rel.labels(frame[entity]).astype(object)
    ename = display(cleaned, entity)
    per = "month" if grain == "day" else grain
    period = when.dt.to_period("M") if per == "month" else when.dt.year
    R = {"periodic": True, "panel": True, "entity": entity, "entity_name": ename, "entities": int(ent.nunique()),
         "things": _things(ent, ename),
         "time": str(time_name), "grain": grain, "first": str(when.min().date()), "last": str(when.max().date()),
         "years": sorted(int(y) for y in when.dt.year.unique()), "full_years": [], "series": []}
    F = []
    for i, col in enumerate(measures):
        x = pd.Series(rel.numbers(frame[col]))
        name, unit = display(cleaned, col), (cleaned.units or {}).get(col)
        d = pd.DataFrame({"x": x, "e": ent, "t": when, "p": period}).dropna(subset=["x"])
        if d.empty:
            continue
        running = _running_total(x, ent, when)
        flow = _flow(col, means)
        s = {"column": col, "name": name, "unit": unit, "running": running, "agg": "latest" if running else
             "sum" if flow else "median"}
        last_t = d.groupby("e")["t"].max()
        if running:
            d = d.sort_values(["e", "t"])
            latest = d.groupby("e")["x"].last()
            d["new"] = d.groupby("e")["x"].diff().fillna(d["x"])
            by_p = d.groupby("p")["new"].sum()
            s["total"] = float(latest.sum())
            s["fastest"] = _fastest(d, when, grain)
        elif flow:
            latest_p = d["p"].max()
            full_p = d.groupby("p")["e"].nunique()
            latest_p = full_p[full_p >= 0.9 * full_p.max()].index.max()
            latest = d[d["p"] == latest_p].groupby("e")["x"].sum()
            by_p = d.groupby("p")["x"].sum()
            s["total"] = float(by_p.sum())
        else:
            cover = d.groupby("p")["e"].nunique()
            good = cover[cover >= 0.6 * cover.max()].index        # periods most places report
            latest_p = good.max()
            latest = d[d["p"] == latest_p].groupby("e")["x"].mean()
            by_p = d[d["p"].isin(good)].groupby("p")["x"].median()
        latest = latest.sort_values(ascending=False)
        if per == "month" and grain == "day" and len(by_p) >= 3:     # a month with only a few days is left out
            days = d.groupby("p")["t"].nunique()
            full = days[days >= 0.8 * days.median()].index
            s["partial"] = [str(p_) for p_ in by_p.index if p_ not in full]
            by_p = by_p[by_p.index.isin(full)]
        s["leaders"] = [{"entity": str(k), "value": float(v)} for k, v in latest.head(5).items()]
        s["laggards"] = [{"entity": str(k), "value": float(v)} for k, v in latest.tail(5).items()]
        s["by_period"] = [{"period": str(k), "value": float(v)} for k, v in by_p.items()]
        R["series"].append(s)
        F += _panel_words(R, s, per, latest, by_p, first=(i == 0))
    if not F:
        return None
    R["months"] = int(round((when.max() - when.min()).days / 30.4))
    R["findings"], R["actions"] = F, []
    return R


def _fastest(d, when, grain):
    """Places whose new amount grew most from one full month to the next (the last two full months)."""
    if grain != "day":
        return None
    days = d.groupby("p")["t"].nunique()
    full = [p for p in days.index if days[p] >= 0.8 * days.median()]
    if len(full) < 2:
        return None
    now_p, before_p = full[-1], full[-2]
    m = d[d["p"].isin([now_p, before_p])].groupby(["e", "p"])["new"].sum().unstack(fill_value=0)
    if now_p not in m or before_p not in m:
        return None
    total_now = m[now_p].sum()
    big = m[(m[now_p] >= 0.01 * total_now) & (m[before_p] > 0)]
    if len(big) < 3:
        return None
    times = (big[now_p] / big[before_p]).sort_values(ascending=False)
    return {"month": str(now_p), "before": str(before_p), "all": float(total_now / max(m[before_p].sum(), 1)),
            "rows": [{"entity": str(k), "times": float(v), "now": float(big.at[k, now_p]), "before": float(big.at[k, before_p])}
                     for k, v in times.head(3).items()]}


def _panel_words(R, s, per, latest, by_p, first):
    F, name, unit, en, th = [], s["name"], s["unit"], R["entity_name"].lower(), R["things"]
    base = re.sub(r"^(total|cumulative)\s+", "", name.lower())          # 'Total confirmed cases' -> 'confirmed cases'
    fmt = lambda v: _fmt(v, unit)
    label = lambda p: (pd.Period(p).strftime("%b %Y") if per == "month" else str(p))
    left = f" {' and '.join(label(p) for p in s['partial'])}{' is' if len(s['partial']) == 1 else ' are'} only partly covered, so not shown." if s.get("partial") else ""
    chart_p = {"type": "columns", "title": "", "rows": [{"label": label(r["period"]), "value": r["value"],
                                                         "shown": fmt(r["value"])} for r in s["by_period"]]}
    top = s["leaders"]
    if s["running"]:
        share = lambda v: _pct(v / s["total"]) if s["total"] else "–"
        F.append({"topic": f"total:{s['column']}", "title": f"{name}: {indian(s['total'])} by {R['last']}",
                  "text": f"{name} is a running total (in each of the {th} it only goes up), so the latest value of each "
                          f"is used, not the sum of all rows. Across the {R['entities']} {th} it reaches {indian(s['total'])} "
                          f"by {R['last']}.",
                  "chart": {**chart_p, "title": f"New {base} per {per} (worked out from the running total)"}})
        if first and s.get("fastest"):
            fa = s["fastest"]
            F.append({"topic": f"fastest:{s['column']}", "title": f"Fastest growth in {label(fa['month'])}: " +
                      ", ".join(r["entity"] for r in fa["rows"][:3]),
                      "text": f"New {base} in {label(fa['month'])} against {label(fa['before'])}: " +
                              "; ".join(f"{r['entity']} {r['times']:.1f}× ({indian(r['before'])} → {indian(r['now'])})" for r in fa["rows"])
                              + f". All {th}: {fa['all']:.1f}×. Only {th} with at least 1% of the month's new {base} are compared.",
                      "chart": {"type": "bars", "title": f"New {base}, {label(fa['month'])} against {label(fa['before'])}",
                                "rows": [{"label": r["entity"], "value": r["times"], "shown": f"{r['times']:.1f}×"} for r in fa["rows"]]}})
        if first:
            F.append({"topic": f"leaders:{s['column']}", "title": f"Most {base}: " +
                      ", ".join(f"{r['entity']} {fmt(r['value'])}" for r in top[:3]),
                      "text": "; ".join(f"{r['entity']} {fmt(r['value'])} ({share(r['value'])})" for r in top[:5])
                              + f" of the {fmt(s['total'])} total.",
                      "chart": {"type": "bars", "title": f"{name}, latest, by {en}", "sort": True,
                                "rows": [{"label": str(k), "value": float(v), "shown": fmt(v)} for k, v in latest.head(10).items()]}})
            busy = max(s["by_period"], key=lambda r: r["value"])
            F.append({"topic": f"peak:{s['column']}", "title": f"Busiest {per}: {label(busy['period'])}",
                      "text": f"The most new {base} came in {label(busy['period'])}: {indian(busy['value'])}.{left}",
                      "chart": {**chart_p, "title": f"New {base} per {per}"}})
        return F
    a, b = s["by_period"][0], s["by_period"][-1]
    how = "total" if s["agg"] == "sum" else "middle value"
    verb = "grew" if b["value"] > a["value"] * 1.02 else "fell" if b["value"] < a["value"] * 0.98 else "held steady"
    F.append({"topic": f"trend:{s['column']}", "title": f"{name} {verb}: {fmt(a['value'])} → {fmt(b['value'])}",
              "text": (f"Across the {R['entities']} {th}, the middle value of {name.lower()} went from {fmt(a['value'])} in "
                       f"{label(a['period'])} to {fmt(b['value'])} in {label(b['period'])}. The middle one is used, not the "
                       "average, so a few very large or small ones don't swing it." if s["agg"] == "median" else
                       f"The total {name.lower()} across the {R['entities']} {th} went from {fmt(a['value'])} in "
                       f"{label(a['period'])} to {fmt(b['value'])} in {label(b['period'])}.{left}"),
              "chart": {**chart_p, "title": f"{name}, {how}, by {per}"}})
    if first and len(latest) >= 6:
        low = s["laggards"][::-1]
        when_ = label(max(s["by_period"], key=lambda r: r["period"])["period"]) if s["agg"] != "sum" else ""
        F.append({"topic": f"leaders:{s['column']}", "title": f"Highest {name.lower()}: " +
                  ", ".join(f"{r['entity']} {fmt(r['value'])}" for r in top[:3]),
                  "text": f"Latest {per}{' (' + when_ + ')' if when_ else ''}: highest " +
                          "; ".join(f"{r['entity']} {fmt(r['value'])}" for r in top[:5]) + ". Lowest " +
                          "; ".join(f"{r['entity']} {fmt(r['value'])}" for r in low[:5]) + ".",
                  "chart": {"type": "bars", "title": f"{name}, latest {per}: highest and lowest {th}",
                            "rows": [{"label": r["entity"], "value": r["value"], "shown": fmt(r["value"])}
                                     for r in top[:5] + low[:5][::-1]]}})
    return F
