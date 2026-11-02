"""Part 4: features.

    featured = features(path, answers={...})        # Parts 1-3 first, then this
    featured = features_cleaned(cleaned)             # from a cleaning already made
    table = apply_recipe(cleaned.frame, featured.recipe)   # the same features on any rows, later

1. The plan: what each column becomes, and why, from its type and meaning alone (plan_columns).
2. Fit on the training rows only (Part 3's split): medians, level lists, frequencies, the latest date.
3. Apply the fitted recipe to every row. The recipe is plain JSON and replays exactly.
A column that, times or divided by one other column, reproduces the target is held out as a likely leak.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import explore_relations as rel
from . import feature_split as fsplit
from .explore import _clean_name, make_split, meanings
from .explore_profile import profile_table
from .meaning import header_words

MAX_ONEHOT = 15            # more levels than this: the level's typical outcome (or, with no outcome, how common it is)
LEVEL_SMOOTH = 20          # a level with few training rows is pulled toward the overall typical outcome
LEVEL_FOLDS = 5            # training rows get their level's value from the other folds, never from themselves
RARE = 0.01                # levels (and options) rarer than this in training fold into "Other" / are dropped
MISSING_FLAG = 0.05        # a column this empty in training gets an "is missing" yes/no column
SKEW = 10                  # 99th percentile at least this many times the median: also a log
ROW_NUMBER_NAMES = {"index", "idx", "row", "rownum", "row_no", "row_number", "sl_no", "s_no", "sno", "sr_no", "srno",
                    "serial_no", "serial_number", "unnamed_0", "level_0"}
LEAK_R = 0.98
SPLIT_WORDS = {"position_of": "a position out of a total ('2 out of 4')", "counts_by": "counts by kind ('1 Covered, 2 Open')",
               "options": "a list of options ('Garden/Park, Main Road')"}              # log-scale correlation that marks 'x times/divided by y reproduces the target'
NEVER = {"id": "an identifier: it names rows, it doesn't describe them",
         "pii_name": "personal information", "pii_email": "personal information", "pii_phone": "personal information",
         "pii_aadhaar": "personal information", "pii_pan": "personal information"}


@dataclass
class Featured:
    table: pd.DataFrame                              # one row per cleaned row, numbers only (yes/no as 0/1)
    target: pd.Series | None                         # the outcome, untouched
    target_name: str | None
    train: np.ndarray                                # row positions the recipe was fitted on
    test: np.ndarray                                 # row positions kept unseen (empty when there is no target)
    recipe: dict                                     # everything fitted, as JSON; apply_recipe replays it
    plan: list[dict]                                 # each column: feature / target / left out, and why
    split: dict | None = None
    notes: list[str] = field(default_factory=list)
    cleaned: object = field(default=None, repr=False)
    replay: pd.DataFrame | None = field(default=None, repr=False)   # the recipe on every row, no out-of-fold values:
                                                                     # what a check comparing rows must look at


def features(path, answers: dict | None = None) -> Featured:
    from .clean import clean
    return features_cleaned(clean(path, answers=answers))


# ---------------------------------------------------------------- 1. the plan

def plan_columns(frame, means, profile, target, leakage, keep_personal, keep_after=False) -> list[dict]:
    plan = []
    for col in frame.columns:
        m, p = means.get(col), profile.get(col, {})
        entry = {"column": col, "meaning": m}
        if col == target:
            plan.append({**entry, "use": "target", "why": "the outcome to predict"}); continue
        if col in leakage:
            plan.append({**entry, "use": "left out", "why": "recorded after the outcome (you confirmed it gives the answer away)"}); continue
        if not p.get("n"):
            plan.append({**entry, "use": "left out", "why": "no values"}); continue
        if p.get("n", 0) < 0.15 * len(frame) and not keep_after:
            # death height, cause of death: filled only for the few rows where something happened, usually
            # after the outcome; as a driver it mostly says 'something happened'
            plan.append({**entry, "use": "left out", "why": f"filled in for only {p['n'] / len(frame):.0%} of rows: it "
                                                            "describes the few rows where something happened"}); continue
        if (p.get("type") == "yes/no" or m == "boolean") and col != target and not keep_after:
            vc = frame[col].dropna().astype(str).value_counts(normalize=True)
            if len(vc) == 2 and vc.iloc[-1] < 0.03:
                # died, injured: true for a few rows, and what happened during the outcome rather than before it
                plan.append({**entry, "use": "left out", "why": f"true for only {vc.iloc[-1]:.1%} of rows: it marks the few "
                                                                "rows where something happened, often during the outcome"}); continue
        if fsplit.slug(col) in ROW_NUMBER_NAMES:
            plan.append({**entry, "use": "left out", "why": "a row number: it says where a row sits in the file, nothing about it"}); continue
        if m in NEVER and not (m.startswith("pii_") and keep_personal):
            plan.append({**entry, "use": "left out", "why": NEVER[m]}); continue
        if m == "text":
            spec = fsplit.detect(frame[col], free_text=True)
            if spec and spec["kind"] == "leading_count":
                plan.append({**entry, "use": "feature", "how": "split", "spec": spec,
                             "why": f"free text, but {spec['share']:.0%} of it starts with a count of {spec['word']!r}"})
            elif spec:
                plan.append({**entry, "use": "feature", "how": "split", "spec": spec, "why": f"each cell holds {SPLIT_WORDS[spec['kind']]}: split into numbers"})
            else:
                plan.append({**entry, "use": "left out", "why": "free text: it doesn't become numbers by a rule"})
            continue
        if p["type"] == "date":
            plan.append({**entry, "use": "feature", "how": "date", "why": "a date: year, month, day of the week, the season, and how long before the latest date"}); continue
        if p["type"] == "yes/no" or m == "boolean":
            plan.append({**entry, "use": "feature", "how": "yesno", "why": "yes/no: 1 or 0"}); continue
        code = bool(re.search(r"postal|zip|pin_?code|post_?code", str(col), re.I))      # a postal code: a place, not an amount
        if p["type"] == "number" and not p.get("note") and not code:
            plan.append({**entry, "use": "feature", "how": "number", "why": "a number, used as it is"}); continue
        spec = fsplit.detect(frame[col])
        if spec:
            plan.append({**entry, "use": "feature", "how": "split", "spec": spec,
                         "why": f"each cell holds {SPLIT_WORDS[spec['kind']]}: split into numbers"}); continue
        distinct = p.get("distinct", 0)
        if distinct <= 1:
            plan.append({**entry, "use": "left out", "why": "the same value in every row"}); continue
        if distinct >= 0.9 * p["n"]:
            plan.append({**entry, "use": "left out", "why": "almost every row is different: it names rows rather than grouping them"}); continue
        how = "onehot" if distinct <= MAX_ONEHOT else "level" if target else "frequency"
        why = {"onehot": "one yes/no column per kind",
               "level": "each kind's typical outcome, learned from training rows only (too many kinds for one column "
                        "each; how common a kind is says nothing about it)",
               "frequency": "how common each kind is (too many kinds for one column each)"}[how]
        plan.append({**entry, "use": "feature", "how": how, "why": f"a category with {distinct} kinds: {why}"})
    return plan


# ---------------------------------------------------------------- 2. fit (training rows only)

def _num(s: pd.Series) -> np.ndarray:
    return rel.numbers(s)


def _fit_number(x: np.ndarray) -> dict:
    present = x[~np.isnan(x)]
    med = float(np.median(present)) if present.size else 0.0
    step = {"kind": "number", "median": med, "missing_flag": bool(np.isnan(x).mean() >= MISSING_FLAG)}
    if present.size and present.min() >= 0 and med > 0 and np.quantile(present, 0.99) >= SKEW * med:
        step["log"] = True
    return step


def _labels(s: pd.Series) -> pd.Series:
    """Group names as text; a whole number stays whole ('2', not '2.0')."""
    def name(v):
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return v
    return rel.labels(s.map(lambda v: name(v) if v is not None and not (isinstance(v, float) and v != v) else v))


def level_outcome(y: pd.Series) -> np.ndarray | None:
    """The outcome as numbers a level's typical value is the mean of: the log for positive amounts spread over
    orders of magnitude, 1/0 for a yes/no answer. None when it is neither (several answers)."""
    x = rel.numbers(y)
    if np.isnan(x).all() or set(np.unique(x[~np.isnan(x)])) <= {0.0, 1.0} and str(y.dtype) not in ("Int64", "Float64"):
        lab = rel.labels(y)
        kinds = sorted(lab.dropna().unique())
        if len(kinds) != 2:
            return None
        return lab.map({kinds[0]: 0.0, kinds[1]: 1.0}).to_numpy(dtype=float, na_value=np.nan)
    present = x[~np.isnan(x)]
    if present.size and present.min() >= 0 and np.quantile(present, 0.99) >= SKEW * max(np.quantile(present, 0.01), 1e-9):
        return np.log1p(x)
    return x


def fit_level(lab: pd.Series, yv: np.ndarray) -> dict:
    ok = lab.notna().to_numpy() & ~np.isnan(yv)
    overall = float(np.mean(yv[ok])) if ok.any() else 0.0
    g = pd.DataFrame({"k": lab[ok].astype(str).to_numpy(), "y": yv[ok]}).groupby("k")["y"].agg(["sum", "count"])
    vals = (g["sum"] + LEVEL_SMOOTH * overall) / (g["count"] + LEVEL_SMOOTH)
    return {"kind": "level", "values": {str(k): round(float(v), 8) for k, v in vals.items()}, "overall": overall,
            "missing_flag": bool(lab.isna().mean() >= MISSING_FLAG)}


def fit_column(item: dict, s: pd.Series, name: str, y: pd.Series | None = None) -> dict:
    how = item["how"]
    if how == "either":                           # s: the two columns as a frame
        x = either_values(s, item["from"])
        return {**_fit_number(x), "kind": "either", "from": item["from"], "missing_flag": False}
    if how == "level":
        yv = level_outcome(y) if y is not None else None
        if yv is None:
            how = "frequency"                     # no outcome a level can have a typical value of
        else:
            return fit_level(_labels(s), yv)
    if how == "number":
        return _fit_number(_num(s))
    if how == "yesno":
        x = _num(s)
        present = x[~np.isnan(x)]
        return {"kind": "yesno", "fill": float(np.round(present.mean())) if present.size else 0.0,
                "missing_flag": bool(np.isnan(x).mean() >= MISSING_FLAG)}
    if how == "date":
        t = rel.as_time(s)
        latest = t.max()
        return {"kind": "date", "reference": None if pd.isna(latest) else latest.isoformat(),
                "fill_year": None if t.dropna().empty else int(t.dt.year.median()),
                "missing_flag": bool(t.isna().mean() >= MISSING_FLAG)}
    if how in ("onehot", "frequency"):
        lab = _labels(s)
        counts = lab.value_counts()
        n = int(lab.notna().sum()) or 1
        missing = bool(lab.isna().mean() >= MISSING_FLAG)
        if how == "onehot":
            keep = [str(k) for k, c in counts.items() if c / n >= RARE]
            return {"kind": "onehot", "levels": sorted(keep), "other": len(keep) < len(counts), "missing_flag": missing}
        return {"kind": "frequency", "freq": {str(k): round(c / n, 8) for k, c in counts.items()}, "missing_flag": missing}
    if how == "split":
        parts = fsplit.split(s, item["spec"], name)
        fitted = {}
        for k, v in parts.items():
            if str(v.dtype) == "boolean":
                share = float(v.astype("Float64").mean()) if v.notna().any() else 0.0
                if share >= RARE:                                    # an option almost nobody has is dropped
                    fitted[k] = {"kind": "yesno", "fill": 0.0, "missing_flag": False}
            else:
                fitted[k] = {**_fit_number(v.to_numpy(dtype=float, na_value=np.nan)), "missing_flag": False}
        empty = s.isna() | s.astype(str).str.strip().eq("")
        return {"kind": "split", "spec": item["spec"], "parts": fitted, "missing_flag": bool(empty.mean() >= MISSING_FLAG)}
    raise ValueError(how)


# ---------------------------------------------------------------- 3. apply (any rows)

def _apply_number(x: np.ndarray, step: dict, name: str) -> dict:
    out = {}
    miss = np.isnan(x)
    filled = np.where(miss, step["median"], x)
    out[name] = filled
    if step.get("log"):
        out[f"{name}__log"] = np.log1p(np.clip(filled, 0, None))
    if step.get("missing_flag"):
        out[f"{name}__missing"] = miss.astype(float)
    return out


def either_values(two: pd.DataFrame, cols) -> np.ndarray:
    a, b = _num(two[cols[0]]), _num(two[cols[1]])
    return np.where(np.isnan(a), b, a)


def apply_column(s: pd.Series, step: dict, name: str) -> dict:
    k = step["kind"]
    if k == "either":
        x = either_values(s, step["from"])
        out = _apply_number(x, {**step, "kind": "number"}, name)
        out[f"{name}__uses_{fsplit.slug(step['from'][1])}"] = (np.isnan(_num(s[step["from"][0]])) &
                                                               ~np.isnan(_num(s[step["from"][1]]))).astype(float)
        return out
    if k == "number":
        return _apply_number(_num(s), step, name)
    if k == "yesno":
        x = _num(s)
        miss = np.isnan(x)
        out = {name: np.where(miss, step["fill"], (x > 0).astype(float))}
        if step.get("missing_flag"):
            out[f"{name}__missing"] = miss.astype(float)
        return out
    if k == "date":
        t = rel.as_time(s)
        ref = pd.Timestamp(step["reference"]) if step["reference"] else None
        miss = t.isna().to_numpy()
        out = {f"{name}__year": t.dt.year.fillna(step["fill_year"] or 0).to_numpy(dtype=float),
               f"{name}__month": t.dt.month.fillna(0).to_numpy(dtype=float),
               f"{name}__weekday": t.dt.dayofweek.fillna(-1).to_numpy(dtype=float)}
        if ref is not None:
            out[f"{name}__days_before_latest"] = (ref - t).dt.days.fillna(-1).to_numpy(dtype=float)
        # The season as a point on a circle: 31 December sits next to 1 January (month 12 vs 1 does not).
        angle = 2 * np.pi * (t.dt.dayofyear.fillna(1).to_numpy(dtype=float) - 1) / 365.25
        out[f"{name}__season_sin"], out[f"{name}__season_cos"] = np.sin(angle), np.cos(angle)
        if step.get("missing_flag"):
            out[f"{name}__missing"] = miss.astype(float)
        return out
    if k == "onehot":
        lab = _labels(s)
        out = {f"{name}__{fsplit.slug(v)}": (lab == v).fillna(False).to_numpy(dtype=float) for v in step["levels"]}
        if step["other"]:
            out[f"{name}__other"] = (lab.notna() & ~lab.isin(step["levels"])).to_numpy(dtype=float)
        if step.get("missing_flag"):
            out[f"{name}__missing"] = lab.isna().to_numpy(dtype=float)
        return out
    if k == "level":
        lab = _labels(s)
        out = {f"{name}__level": lab.map(lambda v: step["values"].get(str(v), step["overall"]) if v is not None and v == v
                                          else step["overall"]).to_numpy(dtype=float)}
        if step.get("missing_flag"):
            out[f"{name}__missing"] = lab.isna().to_numpy(dtype=float)
        return out
    if k == "frequency":
        lab = _labels(s)
        out = {f"{name}__freq": lab.map(step["freq"]).fillna(0.0).to_numpy(dtype=float)}
        if step.get("missing_flag"):
            out[f"{name}__missing"] = lab.isna().to_numpy(dtype=float)
        return out
    if k == "split":
        parts = fsplit.split(s, step["spec"], name)
        out = {}
        for part, sub in step["parts"].items():
            v = parts[part]
            x = v.astype("Float64").to_numpy(dtype=float, na_value=np.nan)
            out.update(_apply_number(x, sub, part) if sub["kind"] == "number" else apply_column(pd.Series(x, index=s.index), sub, part))
        if step.get("missing_flag"):                       # one flag for the cell, not one per part
            out[f"{name}__missing"] = (s.isna() | s.astype(str).str.strip().eq("")).to_numpy(dtype=float)
        return out
    raise ValueError(k)


def fit_recipe(frame: pd.DataFrame, plan: list[dict], train, split=None) -> dict:
    """Fit every feature column on the training rows only. Nothing outside `train` is read."""
    fit_rows = frame.reset_index(drop=True).iloc[np.asarray(train)].reset_index(drop=True)
    target = next((p["column"] for p in plan if p["use"] == "target"), None)
    y = fit_rows[target] if target is not None else None
    columns = []
    for item in plan:
        if item["use"] != "feature":
            continue
        name = fsplit.slug(item["column"])
        source = fit_rows[item["from"]] if item["how"] == "either" else fit_rows[item["column"]]
        step = fit_column(item, source, name, y)
        columns.append({"column": item["column"], "name": name, "how": step["kind"] if step["kind"] in ("level", "frequency")
                        and item["how"] in ("level", "frequency") else item["how"], "step": step})
    return {"version": 1, "fitted_on": {"rows": int(len(train)), "split": split}, "columns": columns}


def apply_recipe(frame: pd.DataFrame, recipe: dict) -> pd.DataFrame:
    """The same features from any rows of the cleaned table: nothing is learned here."""
    frame = frame.reset_index(drop=True)
    cols = {}
    for item in recipe["columns"]:
        source = frame[item["step"]["from"]] if item["step"]["kind"] == "either" else frame[item["column"]]
        cols.update(apply_column(source, item["step"], item["name"]))
    return pd.DataFrame(cols, index=frame.index)


# ---------------------------------------------------------------- the leak check

def derived_leaks(table: pd.DataFrame, y: pd.Series, units: dict, target: str, columns: dict) -> list[dict]:
    """Features that, times or divided by one other feature, reproduce the target (price per sqft x area =
    price). Measured on the log scale on training rows; the one sharing the target's unit is held out."""
    yv = rel.numbers(y)
    with np.errstate(divide="ignore", invalid="ignore"):
        ly = np.where(yv > 0, np.log(yv), np.nan)       # only rows with a positive outcome
    if np.isfinite(ly).sum() < 30:
        return []
    base = {c: col for c, col in columns.items() if "__" not in c}
    logs = {}
    for c in base:
        if c not in table.columns:
            continue
        x = table[c].to_numpy(dtype=float)
        present = x[np.isfinite(x)]
        if present.size >= 30 and (present > 0).mean() > 0.95:     # judged on the values that are there
            with np.errstate(divide="ignore", invalid="ignore"):
                logs[c] = np.where(x > 0, np.log(x), np.nan)
    found, names = [], list(logs)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            for how, first, second, combo in (("times", a, b, logs[a] + logs[b]), ("divided by", a, b, logs[a] - logs[b]),
                                              ("divided by", b, a, logs[b] - logs[a])):
                ok = np.isfinite(combo) & np.isfinite(ly)
                if ok.sum() < 30:
                    continue
                with np.errstate(invalid="ignore", divide="ignore"):
                    r = float(np.corrcoef(combo[ok], ly[ok])[0, 1])
                if r >= LEAK_R:
                    ua, ub, ut = units.get(base[a]), units.get(base[b]), units.get(target)
                    out = a if (ua == ut and ub != ut) else b if (ub == ut and ua != ut) else a
                    found.append({"held_out": out, "with": b if out == a else a, "how": how, "r": round(r, 4),
                                  "why": f"{base[first]} {how} {base[second]} gives {target} almost exactly "
                                         f"(r = {r:.3f} on the log scale), so {base[out]} carries the answer"})
                    break
    # A total that contains the outcome (total = fare + tip + tolls): the column minus the other amounts is the
    # target. Checked by a straight-line fit of each column on the target and the other numbers.
    raw = {c: table[c].to_numpy(dtype=float) for c in base if c in table.columns}
    ok_y = np.isfinite(yv)
    for c, x in raw.items():
        others = [k for k in raw if k != c]
        cols = [yv] + [raw[k] for k in others]
        M = np.column_stack(cols + [np.ones(len(yv))])
        ok = ok_y & np.isfinite(x) & np.isfinite(M).all(axis=1)
        if ok.sum() < 30 or np.std(x[ok]) == 0 or abs(np.corrcoef(x[ok], yv[ok])[0, 1]) < 0.3:
            continue
        coef, *_ = np.linalg.lstsq(M[ok], x[ok], rcond=None)
        fit = M[ok] @ coef
        r2 = 1 - np.sum((x[ok] - fit) ** 2) / np.sum((x[ok] - x[ok].mean()) ** 2)
        if r2 >= 0.99 and 0.8 <= coef[0] <= 1.25:
            found.append({"held_out": c, "with": None, "how": "contains", "r": round(float(r2), 4),
                          "why": f"{base[c]} is {target} plus other amounts in the row (a straight-line fit gives it "
                                 f"{r2:.1%} exactly), so it carries the answer"})
    seen, unique = set(), []
    for f in found:
        if f["held_out"] not in seen:
            seen.add(f["held_out"]), unique.append(f)
    return unique


def single_leaks(frame, plan, target, train, keep_after=False) -> list[tuple[str, str]]:
    """Columns that alone predict the target (nearly) perfectly on the training rows: almost always recorded
    after the outcome (a refund flag when predicting churn). Real drivers are never that clean."""
    rows = frame.iloc[np.asarray(train)].reset_index(drop=True)
    y = rows[target]
    found = []
    y_lab = rel.labels(y)
    few = y_lab.nunique() <= 20
    y_num = rel.numbers(y)
    for item in plan:
        if item["use"] != "feature" or item.get("how") == "either":
            continue
        col = item["column"]
        if few:
            # Empty exactly when the outcome is one answer: the highest point a climber reached is blank for
            # every climber who turned back. Filled in after the outcome, so it gives the answer away.
            empty = rel.labels(rows[col]).isna() & y_lab.notna()
            if 0.05 <= empty.mean() <= 0.95 and not keep_after:
                e_share = y_lab[empty].value_counts(normalize=True)
                f_share = y_lab[~empty & y_lab.notna()].value_counts(normalize=True)
                if len(e_share) and e_share.iloc[0] >= 0.99 and f_share.get(e_share.index[0], 0) <= e_share.iloc[0] - 0.2:
                    found.append((col, f"it is empty in {empty.mean():.0%} of rows, and in those rows {target} is "
                                       f"{e_share.index[0]} {e_share.iloc[0]:.0%} of the time: it is filled in only once "
                                       "the outcome is known"))
                    continue
            x = rel.labels(rows[col])
            ok = x.notna() & y_lab.notna()
            if ok.sum() < 30 or x[ok].nunique() < 2 or x[ok].nunique() > 0.5 * ok.sum():
                continue
            if y_lab[ok].value_counts(normalize=True).iloc[0] >= 0.95:
                continue                                    # a nearly constant outcome proves nothing
            hits = pd.crosstab(x[ok], y_lab[ok]).max(axis=1).sum()
            share = hits / ok.sum()
            if share >= 0.995:
                found.append((col, f"alone it gives {target} for {share:.1%} of training rows, so it was probably recorded after the outcome"))
        elif item["how"] == "number":
            x = rel.numbers(rows[col])
            ok = ~(np.isnan(x) | np.isnan(y_num))
            if ok.sum() >= 30 and np.std(x[ok]) > 0 and abs(np.corrcoef(x[ok], y_num[ok])[0, 1]) >= 0.999:
                found.append((col, f"alone it matches {target} almost exactly (correlation above 0.999)"))
    return found


# ---------------------------------------------------------------- the whole part

def out_of_fold(table: pd.DataFrame, frame: pd.DataFrame, recipe: dict, train, target) -> None:
    """A level's typical outcome, for a training row, comes from the other folds of training rows: a row that
    saw its own outcome would teach the model that the level column is better than it is. Held-out and new rows
    use the recipe's values, fitted on all training rows."""
    train = np.asarray(train)
    levels = [c for c in recipe["columns"] if c["step"]["kind"] == "level"]
    if not levels or len(train) < 2 * LEVEL_FOLDS:
        return
    y = level_outcome(frame[target].iloc[train].reset_index(drop=True))
    if y is None:
        return
    rng = np.random.default_rng(rel.SEED)
    fold = rng.integers(0, LEVEL_FOLDS, size=len(train))
    for c in levels:
        lab = _labels(frame[c["column"]].iloc[train].reset_index(drop=True))
        col = f"{c['name']}__level"
        vals = table[col].to_numpy(dtype=float).copy()
        for k in range(LEVEL_FOLDS):
            inside, other = fold == k, fold != k
            step = fit_level(lab[other].reset_index(drop=True), y[other])
            vals[train[inside]] = apply_column(lab[inside].reset_index(drop=True), step, c["name"])[col]
        table[col] = vals


def feature_owners(names, recipe, skip=()) -> dict:
    """Owner column -> positions of its features among `names`. A feature belongs to the recipe column with the
    longest matching name ('carpet_area_or_super_area' is not carpet_area's)."""
    cols = sorted(recipe["columns"], key=lambda c: -len(c["name"]))
    out = {}
    for j, n in enumerate(names):
        c = next((c for c in cols if n == c["name"] or n.startswith(c["name"] + "_")), None)
        if c is not None and c["column"] not in skip:
            out.setdefault(c["column"], []).append(j)
    order = [c["column"] for c in recipe["columns"]]
    return {k: out[k] for k in order if k in out}


def features_cleaned(cleaned) -> Featured:
    from .screen import screen
    cleaned = screen(cleaned)            # the same rows the exploration uses (screen.py)
    record = cleaned.intake
    frame = cleaned.frame.reset_index(drop=True)
    means = meanings(cleaned)
    profile = profile_table(frame, cleaned.units, means)
    person, ds = record["person"], record["dataset"]
    target = _clean_name(cleaned, person.get("target"))
    if target not in frame.columns:
        target = None
    leak_answer = (person.get("followups") or {}).get("leakage", "yes")
    leakage = {_clean_name(cleaned, c) for c in ds.get("leakage_columns", [])} if leak_answer == "yes" else set()
    pii = person.get("pii") or {}
    keep_after = (person.get("followups") or {}).get("after") == "no"     # the person said they were known before
    plan = plan_columns(frame, means, profile, target, leakage, pii.get("handling") == "keep", keep_after)
    for a, b in (getattr(cleaned, "screen", None) or {}).get("pairs", []):   # two definitions of one thing
        used = {p["column"] for p in plan if p["use"] == "feature" and p.get("how") == "number"}
        if a in used and b in used:
            plan.append({"column": f"{a} or {b}", "meaning": "measure", "use": "feature", "how": "either", "from": [a, b],
                         "why": f"{a} and {b} are never filled in the same row (two definitions of one size): one "
                                f"column with whichever the row has, and a yes/no for which it is"})

    notes, split = [], None
    if target:
        time_col = _clean_name(cleaned, ds.get("time_column"))
        time_col = time_col if time_col in frame.columns and profile.get(time_col, {}).get("type") == "date" else None
        if time_col is None:                              # rows with a date: split by time, so the future never teaches the past
            time_col = next((c for c in frame.columns if profile.get(c, {}).get("type") == "date"
                             and not (header_words(c) & {"birth", "dob", "born"})), None)
        train, split = make_split(frame, time_col)
        test = np.setdiff1d(np.arange(len(frame)), train)
    else:
        train, test = np.arange(len(frame)), np.array([], dtype=int)
        notes.append("No outcome was chosen, so the recipe was fitted on every row. Choose what to predict in "
                     "'Your answers' to keep test rows unseen.")
    if target:                                            # one column that alone gives the answer away
        for col, why in single_leaks(frame, plan, target, train, keep_after):
            for item in plan:
                if item["column"] == col:
                    item.update(use="left out", why=f"likely leak: {why}")
            notes.append(f"Held out {col}: {why}.")
    if target:                                            # columns the person says are known only after the outcome
        named = [_clean_name(cleaned, w.strip()) for w in re.split(r"[,;\n]", str((person.get("followups") or {})
                                                                                  .get("after_cols") or "")) if w.strip()]
        for item in plan:
            if item["column"] in named and item["column"] != target and item["use"] != "left out":
                item.update(use="left out", why="likely leak: you said it is known only after the outcome")
                notes.append(f"Held out {item['column']}: you said it is known only after the outcome.")
    recipe = fit_recipe(frame, plan, train, split)
    columns = recipe["columns"]
    table = apply_recipe(frame, recipe)
    replay = table.copy()
    if target:
        out_of_fold(table, frame, recipe, train, target)

    if target:                                            # the leak check, on training rows only
        bases = {c["name"]: c["column"] for c in columns if c["how"] == "number"}
        leaks = []
        if len(bases) >= 2:
            raw = pd.DataFrame({n: rel.numbers(frame[col]) for n, col in bases.items()}, index=frame.index)
            raw = raw.iloc[np.asarray(train)].reset_index(drop=True)
            leaks = derived_leaks(raw, frame[target].iloc[np.asarray(train)].reset_index(drop=True), cleaned.units, target, bases)
        for lk in leaks:
            col = bases[lk["held_out"]]
            recipe["columns"] = [c for c in recipe["columns"] if c["column"] != col]
            for item in plan:
                if item["column"] == col:
                    item.update(use="left out", why=f"likely leak: {lk['why']}")
            notes.append(f"Held out {col}: {lk['why']}.")
        if leaks:
            table = apply_recipe(frame, recipe)
            replay = table.copy()
            out_of_fold(table, frame, recipe, train, target)
        # Other amounts of money in the same row (a bonus next to a salary, profit next to sales) move with the
        # outcome; they don't explain it. Checked after the leaks, so a rate that multiplies to the outcome keeps
        # that sharper reason.
        if means.get(target) == "currency":
            same = [it for it in plan if it["use"] == "feature" and it.get("meaning") == "currency" and it["column"] != target]
            for it in same:
                it.update(use="left out", why="another amount of money in the same row: it moves together with "
                                              f"{target}, it doesn't explain it")
                notes.append(f"Held out {it['column']}: another amount in the same row as {target}.")
            if same:
                gone = {it["column"] for it in same}
                recipe["columns"] = [c for c in recipe["columns"] if c["column"] not in gone]
                table = apply_recipe(frame, recipe)
                replay = table.copy()
                out_of_fold(table, frame, recipe, train, target)
    return Featured(table=table, target=None if not target else frame[target], target_name=target, train=np.asarray(train),
                    test=np.asarray(test), recipe=recipe, plan=plan, split=split, notes=notes, cleaned=cleaned,
                    replay=replay)
