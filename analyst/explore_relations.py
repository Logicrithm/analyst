"""Part 3, Steps 3 and 4: relationships between columns, and the checks before any is reported.

Each pair of usable columns gets the measure that fits its types:
    number  x number     correlation      Pearson r, Fisher 95% interval
    group   x number     group_difference two groups: Welch t, gap in means with its interval, Cohen's d;
                                          more groups: one-way ANOVA, eta squared, gap highest - lowest
    group   x group      association      chi-square, Cramer's V with a 95% interval (resampled table)
    variant x outcome    experiment_effect a randomised experiment: the gap against the control, its interval
    time    x number     trend, seasonal  Theil-Sen slope with Kendall's test; yearly cycle by month
    missing x group      missing_with     whether a column's gaps go with a group (chi-square)
Every test's p-value goes into one Benjamini-Hochberg correction (5%). A result is reported only when
it survives that, is big enough to matter, and passes the checks: a rank-based measure agrees, it
survives without the most extreme 1% of rows, it does not reverse inside the groups of another column
(Simpson), and it does not vanish when a third column is held fixed (confounding). Held-back results
stay in the list with the reason.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

ALPHA = 0.05                      # false discovery rate across every test
MIN_EFFECT = {"r": 0.1, "rho": 0.1, "d": 0.2, "h": 0.2, "eta2": 0.01, "eta2_rank": 0.01, "V": 0.1}   # Cohen's "small"
TAIL_SHARE = 0.5                  # the most extreme 1% carrying more than this share of the spread: heavy-tailed
TAIL_DISTINCT = 20
MAX_GROUPS = 30                   # a category with more kinds than this is too fine to compare
SMALL_GROUP = 30
SEED = 20261013
SKIP_MEANINGS = {"id", "text", "pii_name", "pii_email", "pii_phone", "pii_aadhaar", "pii_pan"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


# ---------------------------------------------------------------- what each column can be used as

def column_roles(frame: pd.DataFrame, profile: dict, meanings: dict) -> dict:
    """column -> 'num' | 'cat' | 'bool' | 'time', for the columns that can take part; others are left out."""
    roles = {}
    for col in frame.columns:
        p, m = profile.get(col, {}), meanings.get(col)
        if not p.get("n") or m in SKIP_MEANINGS:
            continue
        if p["type"] == "date":
            roles[col] = "time"
        elif p["type"] == "yes/no" or m == "boolean":
            if p["distinct"] == 2:
                roles[col] = "bool"
        elif p["type"] == "number" and not p.get("note") and m != "ordinal":
            if p["distinct"] >= 3:
                roles[col] = "num"
        elif 2 <= p["distinct"] <= MAX_GROUPS and p["distinct"] <= max(2, p["n"] // 5):
            roles[col] = "cat"
    return roles


def numbers(s: pd.Series) -> np.ndarray:
    if str(s.dtype) == "boolean" or pd.api.types.is_bool_dtype(s):
        return s.astype("Float64").to_numpy(dtype=float, na_value=np.nan)
    return pd.to_numeric(s, errors="coerce").astype(float).to_numpy()


def labels(s: pd.Series) -> pd.Series:
    """Group labels as text; missing stays missing. Yes/no columns read 'True'/'False'."""
    return s.map(lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA else str(v))


def as_time(s: pd.Series) -> pd.Series:
    return pd.to_datetime(pd.Series(list(s), index=s.index), errors="coerce")


# ---------------------------------------------------------------- the measures

def heavy_tailed(v: np.ndarray) -> bool:
    """A few values swamp the rest: the most extreme 1% (furthest from the median) carry more than half of the
    spread. Then averages and Pearson's r describe those few rows, not the column; ranks and medians are used."""
    v = v[~np.isnan(v)]
    if v.size < 100 or len(np.unique(v)) < TAIL_DISTINCT:
        return False
    d = (v - v.mean()) ** 2
    total = d.sum()
    if total <= 0:
        return False
    k = math.ceil(0.01 * v.size)
    far = np.argsort(np.abs(v - np.median(v)))[-k:]
    return bool(d[far].sum() > TAIL_SHARE * total)


def correlation(x: np.ndarray, y: np.ndarray, ranks: bool | None = None) -> dict | None:
    """Pearson's r; Spearman's rho (ranks) when either column is heavy-tailed (or ranks=True)."""
    ok = ~(np.isnan(x) | np.isnan(y))
    x, y = x[ok], y[ok]
    if len(x) < 8 or np.std(x) == 0 or np.std(y) == 0:
        return None
    r, p = stats.pearsonr(x, y)
    rho, p_rank = stats.spearmanr(x, y)
    if ranks is None:
        ranks = heavy_tailed(x) or heavy_tailed(y)
    if ranks:                       # Fisher interval for rho: standard error sqrt(1.06 / (n - 3)) (Fieller et al.)
        z, se = np.arctanh(np.clip(rho, -0.999999, 0.999999)), math.sqrt(1.06 / (len(x) - 3))
        return {"n": int(len(x)), "p": float(p_rank), "effect": {"name": "rho", "value": float(rho),
                "ci": [float(np.tanh(z - 1.96 * se)), float(np.tanh(z + 1.96 * se))]}, "on_ranks": True,
                "direction": "+" if rho > 0 else "-", "rank": {"name": "Pearson r", "value": float(r), "p": float(p)}}
    z, se = np.arctanh(np.clip(r, -0.999999, 0.999999)), 1 / math.sqrt(len(x) - 3)
    return {"n": int(len(x)), "p": float(p), "effect": {"name": "r", "value": float(r),
            "ci": [float(np.tanh(z - 1.96 * se)), float(np.tanh(z + 1.96 * se))]},
            "direction": "+" if r > 0 else "-", "rank": {"name": "Spearman rho", "value": float(rho), "p": float(p_rank)}}


def group_difference(g: pd.Series, y: np.ndarray, yes_no: bool = False, ranks: bool | None = None) -> dict | None:
    """g: group labels; y: numbers, or a yes/no outcome as 0/1 (yes_no: the size is Cohen's h, for shares).
    A heavy-tailed y (or ranks=True) is compared on ranks, by medians: see _group_ranks."""
    ok = g.notna().to_numpy() & ~np.isnan(y)
    g, y = g[ok].to_numpy(), y[ok]
    if ranks is None:
        ranks = not yes_no and heavy_tailed(y)
    if ranks:
        return _group_ranks(g, y)
    names = sorted(set(g), key=str)
    groups = {k: y[g == k] for k in names}
    groups = {k: v for k, v in groups.items() if len(v) >= 2}
    if len(groups) < 2 or np.std(y) == 0:
        return None
    summary = [{"group": k, "n": int(len(v)), "mean": float(np.mean(v)), "median": float(np.median(v))} for k, v in groups.items()]
    big = [s for s in summary if s["n"] >= SMALL_GROUP]
    order = sorted(big if len(big) >= 2 else summary, key=lambda s: -s["mean"])   # a 3-row group sets no record
    hi, lo = order[0], order[-1]
    a, b = groups[hi["group"]], groups[lo["group"]]
    va, vb = np.var(a, ddof=1) / len(a), np.var(b, ddof=1) / len(b)
    gap, se = hi["mean"] - lo["mean"], math.sqrt(va + vb)
    dof = (va + vb) ** 2 / ((va ** 2 / (len(a) - 1) if len(a) > 1 else 0) + (vb ** 2 / (len(b) - 1) if len(b) > 1 else 0) or 1)
    t = stats.t.ppf(0.975, max(dof, 1))
    out = {"n": int(len(y)), "groups": summary, "high": hi["group"], "low": lo["group"],
           "gap": {"value": float(gap), "ci": [float(gap - t * se), float(gap + t * se)]}}
    if len(groups) == 2:
        p = float(stats.ttest_ind(a, b, equal_var=False).pvalue) if se > 0 else 0.0
        pooled = math.sqrt(((len(a) - 1) * np.var(a, ddof=1) + (len(b) - 1) * np.var(b, ddof=1)) / (len(a) + len(b) - 2))
        d = gap / pooled if pooled > 0 else float("inf")
        se_d = math.sqrt((len(a) + len(b)) / (len(a) * len(b)) + d * d / (2 * (len(a) + len(b)))) if math.isfinite(d) else 0
        out["effect"] = {"name": "d", "value": float(d), "ci": [float(d - 1.96 * se_d), float(d + 1.96 * se_d)]}
        if yes_no:
            h = 2 * math.asin(math.sqrt(hi["mean"])) - 2 * math.asin(math.sqrt(lo["mean"]))
            se_h = math.sqrt(1 / len(a) + 1 / len(b))
            out["effect"] = {"name": "h", "value": float(h), "ci": [float(h - 1.96 * se_h), float(h + 1.96 * se_h)]}
        rank_p = float(stats.mannwhitneyu(a, b).pvalue)
    else:
        p = float(stats.f_oneway(*groups.values()).pvalue)
        grand = np.mean(y)
        between = sum(len(v) * (np.mean(v) - grand) ** 2 for v in groups.values())
        total = float(np.sum((y - grand) ** 2))
        eta2 = between / total if total else 0.0
        n, k = len(y), len(groups)
        if n <= 20000:
            ci = _boot_eta2(groups)
        else:                            # big tables: the standard error of R squared (Olkin and Finn)
            se = math.sqrt(4 * eta2 * (1 - eta2) ** 2 * (n - k) ** 2 / ((n * n - 1) * (n + 3)))
            ci = [max(0.0, eta2 - 1.96 * se), min(1.0, eta2 + 1.96 * se)]
        out["effect"] = {"name": "eta2", "value": float(eta2), "ci": [float(ci[0]), float(ci[1])]}
        rank_p = float(stats.kruskal(*groups.values()).pvalue)
    out["p"] = p if math.isfinite(p) else 1.0
    out["rank"] = {"name": "Mann-Whitney" if len(groups) == 2 else "Kruskal-Wallis", "p": rank_p}
    return out


def _boot_eta2(groups: dict, draws: int = 400) -> list:
    """Resample each group (all draws at once): eta squared = between-group / total sum of squares."""
    rng = np.random.default_rng(SEED)
    sums, squares, sizes = [], [], []
    for v in groups.values():
        x = v[rng.integers(0, len(v), size=(draws, len(v)))]
        sums.append(x.sum(axis=1)), squares.append((x * x).sum(axis=1)), sizes.append(len(v))
    S, Q, m = np.array(sums), np.array(squares), np.array(sizes, dtype=float)[:, None]
    N = m.sum()
    correction = S.sum(axis=0) ** 2 / N
    between, total = (S * S / m).sum(axis=0) - correction, Q.sum(axis=0) - correction
    vals = np.where(total > 0, between / np.where(total > 0, total, 1), 0.0)
    return [float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))]


def _cramers_v_many(t: np.ndarray) -> np.ndarray:
    """Cramer's V of many tables at once, shape (draws, rows, columns); an empty row or column is skipped."""
    t = t.astype(float)
    n, rs, cs = t.sum(axis=(1, 2)), t.sum(axis=2), t.sum(axis=1)
    e = rs[:, :, None] * cs[:, None, :] / np.where(n == 0, 1, n)[:, None, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        chi2 = np.where(e > 0, (t - e) ** 2 / np.where(e > 0, e, 1), 0.0).sum(axis=(1, 2))
    k = np.minimum((rs > 0).sum(axis=1), (cs > 0).sum(axis=1)) - 1
    return np.where((k > 0) & (n > 0), np.sqrt(chi2 / (np.where(n == 0, 1, n) * np.maximum(k, 1))), 0.0)


def _cramers_v(table: np.ndarray) -> float:
    return float(_cramers_v_many(np.asarray(table)[None])[0])


def association(a: pd.Series, b: pd.Series) -> dict | None:
    ok = a.notna() & b.notna()
    table = pd.crosstab(a[ok], b[ok])
    table = table.loc[table.sum(axis=1) > 0, table.sum(axis=0) > 0]
    if min(table.shape) < 2:
        return None
    arr = table.to_numpy()
    chi2, p, _, expected = stats.chi2_contingency(arr, correction=False)
    v = _cramers_v(arr)
    rng = np.random.default_rng(SEED)
    n, probs = int(arr.sum()), (arr / arr.sum()).ravel()
    boot = _cramers_v_many(rng.multinomial(n, probs, size=300).reshape(300, *arr.shape))
    lift = arr / np.where(expected == 0, 1, expected)
    # the pair worth saying: a big gap between its share and the overall share, on enough rows (not the most
    # extreme rare cell, which gave '107.5 times as often as chance')
    rows_ = arr.sum(axis=1, keepdims=True)
    within = arr / np.where(rows_ == 0, 1, rows_)
    overall = arr.sum(axis=0, keepdims=True) / max(arr.sum(), 1)
    score = (within - overall) * np.sqrt(arr) - (arr < 10) * 1e9
    i, j = np.unravel_index(np.argmax(score), arr.shape)
    return {"n": n, "p": float(p), "effect": {"name": "V", "value": v,
            "ci": [float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))]},
            "table": {"rows": [str(x) for x in table.index], "columns": [str(x) for x in table.columns],
                      "counts": arr.astype(int).tolist()},
            "most_over": {"row": str(table.index[i]), "column": str(table.columns[j]), "lift": float(lift[i, j]),
                          "share": float(within[i, j]), "overall": float(overall[0, j]), "rows": int(rows_[i, 0])}}


def rates(group: pd.Series, outcome: pd.Series) -> list[dict]:
    """For a yes/no outcome: how many of each group are yes."""
    ok = group.notna() & outcome.notna()
    yes = numbers(outcome[ok]) > 0
    out = []
    for k in sorted(set(group[ok]), key=str):
        m = (group[ok] == k).to_numpy()
        out.append({"group": k, "n": int(m.sum()), "yes": int(yes[m].sum()), "rate": float(yes[m].mean())})
    return out


def missing_with(col: pd.Series, group: pd.Series) -> dict | None:
    gaps = col.isna()
    if gaps.sum() < 10 or (~gaps).sum() < 10:
        return None
    res = association(gaps.map({True: "missing", False: "filled"}), group)
    if res is None:
        return None
    by = []
    for k in sorted(set(group.dropna()), key=str):
        m = group == k
        by.append({"group": k, "n": int(m.sum()), "missing": int((gaps & m).sum()), "rate": float(gaps[m].mean())})
    res["groups"] = by
    res["high"] = max(by, key=lambda x: x["rate"])["group"]
    return res


# ---------------------------------------------------------------- time

THEIL_MAX = 3000                                        # points the trend slope is worked out from


def _series(frame, time_col, value_col):
    """One value per point in time (the mean when several rows share it), in time order."""
    t = as_time(frame[time_col])
    y = pd.Series(numbers(frame[value_col]), index=frame.index)
    ok = t.notna() & y.notna()
    s = y[ok].groupby(t[ok]).mean().sort_index()
    return s


def seasonal(frame, time_col, value_col) -> dict | None:
    s = _series(frame, time_col, value_col)
    if len(s) < 24 or (s.index.max() - s.index.min()).days < 2 * 365 - 31:
        return None
    days = np.asarray((s.index - s.index.min()).days, dtype=float)
    slope, icpt = np.polyfit(days, s.to_numpy(), 1)
    resid = s.to_numpy() - (slope * days + icpt)
    month = s.index.month.to_numpy()
    groups = [resid[month == m] for m in range(1, 13) if (month == m).sum() >= 2]
    if len(groups) < 12:
        return None
    p = float(stats.kruskal(*groups).pvalue)
    means = {m: float(resid[month == m].mean()) for m in range(1, 13)}
    total = float(np.sum((resid - resid.mean()) ** 2))
    eta2 = sum((month == m).sum() * (means[m] - resid.mean()) ** 2 for m in means) / total if total else 0.0
    peak, low = max(means, key=means.get), min(means, key=means.get)
    near = 0.1 * (means[peak] - means[low])             # months this close to the top are tied with it
    tops = [MONTHS[m - 1] for m in range(1, 13) if means[m] >= means[peak] - near]
    bottoms = [MONTHS[m - 1] for m in range(1, 13) if means[m] <= means[low] + near]
    return {"n": int(len(s)), "p": p, "effect": {"name": "eta2", "value": float(eta2), "ci": None},
            "period": "year", "high": MONTHS[peak - 1], "low": MONTHS[low - 1], "highs": tops, "lows": bottoms,
            "swing": float(means[peak] - means[low]), "month_means": [means[m] for m in range(1, 13)]}


def trend(frame, time_col, value_col, remove_season: bool) -> dict | None:
    s = _series(frame, time_col, value_col)
    if len(s) < 8:
        return None
    y = s.to_numpy()
    if remove_season:                                   # a yearly cycle is not a trend
        month = s.index.month.to_numpy()
        y = y - np.array([y[month == m].mean() for m in month]) + y.mean()
    days = np.asarray((s.index - s.index.min()).days, dtype=float)
    # Theil-Sen compares every pair of points: n² memory. Past a few thousand points (a file with a time on every
    # line), every k-th point in time order gives the same slope without needing gigabytes.
    step = max(1, int(np.ceil(len(y) / THEIL_MAX)))
    slope, icpt, lo, hi = stats.theilslopes(y[::step], days[::step])
    tau, p = stats.kendalltau(days, y)
    resid_sd = float(np.std(y - (slope * days + icpt), ddof=1)) or 1.0
    span = float(days.max() - days.min())
    return {"n": int(len(s)), "p": float(p), "direction": "+" if slope > 0 else "-",
            "effect": {"name": "change", "value": float(slope * span / resid_sd), "ci": None},
            "per_year": {"value": float(slope * 365.25), "ci": [float(lo * 365.25), float(hi * 365.25)]},
            "start": float(icpt), "end": float(icpt + slope * span), "span_days": span,
            "rank": {"name": "Kendall tau", "value": float(tau), "p": float(p)},
            "first": str(s.index.min().date()), "last": str(s.index.max().date())}


# ---------------------------------------------------------------- the false discovery rate

def benjamini_hochberg(ps: list[float]) -> list[float]:
    """q-values: the smallest false discovery rate at which each test would be called a discovery."""
    m = len(ps)
    if not m:
        return []
    order = np.argsort(ps)
    q = np.empty(m)
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, ps[i] * m / rank)
        q[i] = prev
    return [float(x) for x in q]


def _group_ranks(g, y) -> dict | None:
    """Groups against a heavy-tailed number: Mann-Whitney / Kruskal-Wallis on ranks, eta squared on ranks for the
    size, groups ordered by median, the gap between medians with a bootstrap interval."""
    names = sorted(set(g), key=str)
    groups = {k: y[g == k] for k in names}
    groups = {k: v for k, v in groups.items() if len(v) >= 2}
    if len(groups) < 2 or np.std(y) == 0:
        return None
    rk = stats.rankdata(y)
    rgroups = {k: rk[g == k] for k in groups}
    summary = [{"group": k, "n": int(len(v)), "mean": float(np.mean(v)), "median": float(np.median(v))} for k, v in groups.items()]
    big = [s for s in summary if s["n"] >= SMALL_GROUP]
    order = sorted(big if len(big) >= 2 else summary, key=lambda s: -s["median"])
    hi, lo = order[0], order[-1]
    a, b = groups[hi["group"]], groups[lo["group"]]
    rng = np.random.default_rng(SEED)
    boots = [np.median(rng.choice(a, len(a))) - np.median(rng.choice(b, len(b))) for _ in range(500)]
    gap = hi["median"] - lo["median"]
    grand = rk.mean()
    between = sum(len(v) * (v.mean() - grand) ** 2 for v in rgroups.values())
    eta2 = float(between / np.sum((rk - grand) ** 2))
    n, k = len(rk), len(rgroups)
    if n <= 20000:
        ci = _boot_eta2(rgroups)
    else:
        se = math.sqrt(4 * eta2 * (1 - eta2) ** 2 * (n - k) ** 2 / ((n * n - 1) * (n + 3)))
        ci = [max(0.0, eta2 - 1.96 * se), min(1.0, eta2 + 1.96 * se)]
    if len(groups) == 2:
        p = float(stats.mannwhitneyu(a, b).pvalue)
        mean_p = float(stats.ttest_ind(a, b, equal_var=False).pvalue)
    else:
        p = float(stats.kruskal(*groups.values()).pvalue)
        mean_p = float(stats.f_oneway(*groups.values()).pvalue)
    return {"n": int(len(y)), "groups": summary, "high": hi["group"], "low": lo["group"], "on_ranks": True,
            "gap": {"value": float(gap), "ci": [float(np.quantile(boots, 0.025)), float(np.quantile(boots, 0.975))]},
            "effect": {"name": "eta2_rank", "value": eta2, "ci": [float(ci[0]), float(ci[1])]},
            "p": p if math.isfinite(p) else 1.0, "rank": {"name": "averages (t-test / ANOVA)", "p": mean_p}}


def big_enough(f: dict) -> bool:
    e = f.get("effect") or {}
    name, v = e.get("name"), e.get("value")
    if v is None:
        return True
    if name == "change":                                 # a trend: the change over the whole span, in noise sds
        return abs(v) >= 0.5
    return abs(v) >= MIN_EFFECT.get(name, 0)


# ---------------------------------------------------------------- the checks (Step 4)

def check_extremes(frame, f, roles, lab=None) -> dict | None:
    """Drop the most extreme 1% of rows (at least one) and test again; a finding made by a few rows goes."""
    cols = f["columns"]
    if f["kind"] == "correlation":
        x, y = numbers(frame[cols[0]]), numbers(frame[cols[1]])
        ok = ~(np.isnan(x) | np.isnan(y))
        x, y = x[ok], y[ok]
        zx, zy = np.abs((x - np.median(x)) / (np.std(x) or 1)), np.abs((y - np.median(y)) / (np.std(y) or 1))
        k = max(1, math.ceil(0.01 * len(x)))
        keep = np.argsort(np.maximum(zx, zy))[:-k]
        r, p = (stats.spearmanr if f.get("on_ranks") else stats.pearsonr)(x[keep], y[keep])
        r, p = float(r), float(p)
        if p >= ALPHA or (r > 0) != (f["effect"]["value"] > 0) or abs(r) < MIN_EFFECT["rho" if f.get("on_ranks") else "r"]:
            return {"kind": "one_point", "rows": k, "r_without": float(r), "p_without": float(p)}
    elif f["kind"] in ("group_difference",):
        g, y = (lab or (lambda c: labels(frame[c])))(cols[0]), numbers(frame[cols[1]])
        ok = ~np.isnan(y)
        z = np.abs(y - np.nanmedian(y))
        k = max(1, math.ceil(0.01 * ok.sum()))
        far = set(np.argsort(np.where(ok, z, -1))[-k:])
        keep = np.array([i not in far for i in range(len(y))])
        res = group_difference(g[keep].reset_index(drop=True), y[keep], ranks=bool(f.get("on_ranks")))
        # On ranks with several groups the question is whether the link survives; which group is on top can move
        # between close neighbours (6 or 10 bathrooms) once the dearest rows are gone, and that is not the link going.
        several = f.get("on_ranks") and len(f.get("groups") or []) > 2
        moved = False if several else (res is not None and res["high"] != f["high"])
        if res is None or res["p"] >= ALPHA or moved or (several and not big_enough(res)):
            return {"kind": "one_point", "rows": k, "p_without": None if res is None else res["p"]}
    return None


def check_simpson(frame, f, roles, lab=None) -> dict | None:
    """A two-group comparison that reverses once another grouping column is held fixed."""
    lab = lab or (lambda c: labels(frame[c]))
    g_col, y_col = f["columns"][0], f["columns"][1]
    g = lab(g_col)
    kinds = sorted(set(g.dropna()), key=str)
    if len(kinds) != 2:
        return None
    y = numbers(frame[y_col])
    if f.get("on_ranks"):                  # a heavy-tailed number: compare ranks, as the finding did
        ok = ~np.isnan(y)
        y = y.copy()
        y[ok] = stats.rankdata(y[ok])
    first, second = kinds
    overall = np.nanmean(y[(g == first).to_numpy()]) - np.nanmean(y[(g == second).to_numpy()])
    for z_col, role in roles.items():
        if z_col in (g_col, y_col) or role not in ("cat", "bool"):
            continue
        z = lab(z_col)
        levels = sorted(set(z.dropna()), key=str)
        if not 2 <= len(levels) <= 10:
            continue
        num = den = 0.0
        inside = []
        for lv in levels:
            m = (z == lv).to_numpy()
            a, b = y[m & (g == first).to_numpy()], y[m & (g == second).to_numpy()]
            a, b = a[~np.isnan(a)], b[~np.isnan(b)]
            if len(a) < 5 or len(b) < 5:
                continue
            w = len(a) * len(b) / (len(a) + len(b))
            diff = float(a.mean() - b.mean())
            inside.append({"level": lv, "gap": diff, "n": int(len(a) + len(b))})
            num, den = num + w * diff, den + w
        if len(inside) < 2 or den == 0:
            continue
        held = num / den
        if np.sign(held) != np.sign(overall) and abs(held) > 0.02 * (np.nanstd(y) or 1):
            return {"kind": "simpson", "by": z_col, "overall_gap": float(overall), "held_gap": float(held),
                    "first": first, "second": second, "inside": inside}
    return None


def check_confounded(frame, f, roles, cache) -> dict | None:
    """Two numbers that go together only through a third: with it held fixed, the link is gone."""
    x_col, y_col = f["columns"]
    x, y = numbers(frame[x_col]), numbers(frame[y_col])
    for z_col, role in roles.items():
        if z_col in (x_col, y_col) or role != "num":
            continue
        z = numbers(frame[z_col])
        ok = ~(np.isnan(x) | np.isnan(y) | np.isnan(z))
        if ok.sum() < 10:
            continue
        a, b, c = x[ok], y[ok], z[ok]
        if f.get("on_ranks"):                  # Spearman partial: the same idea on ranks
            a, b, c = stats.rankdata(a), stats.rankdata(b), stats.rankdata(c)
        rxz, ryz, rxy = (np.corrcoef(a, c)[0, 1], np.corrcoef(b, c)[0, 1], np.corrcoef(a, b)[0, 1])
        if abs(rxz) < 0.3 or abs(ryz) < 0.3:
            continue
        partial = (rxy - rxz * ryz) / math.sqrt(max(1e-12, (1 - rxz ** 2) * (1 - ryz ** 2)))
        n = int(ok.sum())
        t = partial * math.sqrt(max(n - 3, 1) / max(1e-12, 1 - partial ** 2))
        p = float(2 * stats.t.sf(abs(t), max(n - 3, 1)))
        if p >= ALPHA or abs(partial) < MIN_EFFECT["r"]:
            return {"kind": "confounded", "by": z_col, "r": float(rxy), "r_held": float(partial), "p_held": p}
    return None


def check_small(f) -> dict | None:
    small = [g["group"] for g in f.get("groups", []) if g["n"] < SMALL_GROUP]
    return {"kind": "small_groups", "groups": small} if small else None
