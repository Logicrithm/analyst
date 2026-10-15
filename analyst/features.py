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
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import explore_relations as rel
from . import feature_split as fsplit
from .explore import _clean_name, make_split, meanings
from .explore_profile import profile_table
from .meaning import header_words

MAX_ONEHOT = 15            # more levels than this: how common the level is, instead of one column each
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


def features(path, answers: dict | None = None) -> Featured:
    from .clean import clean
    return features_cleaned(clean(path, answers=answers))


# ---------------------------------------------------------------- 1. the plan

def plan_columns(frame, means, profile, target, leakage, keep_personal) -> list[dict]:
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
        if p["type"] == "number" and not p.get("note"):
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
        how = "onehot" if distinct <= MAX_ONEHOT else "frequency"
        plan.append({**entry, "use": "feature", "how": how,
                     "why": f"a category with {distinct} kinds: " + ("one yes/no column per kind" if how == "onehot"
                                                                       else "how common each kind is (too many kinds for one column each)")})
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


def fit_column(item: dict, s: pd.Series, name: str) -> dict:
    how = item["how"]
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


def apply_column(s: pd.Series, step: dict, name: str) -> dict:
    k = step["kind"]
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
    columns = []
    for item in plan:
        if item["use"] != "feature":
            continue
        name = fsplit.slug(item["column"])
        columns.append({"column": item["column"], "name": name, "how": item["how"],
                        "step": fit_column(item, fit_rows[item["column"]], name)})
    return {"version": 1, "fitted_on": {"rows": int(len(train)), "split": split}, "columns": columns}


def apply_recipe(frame: pd.DataFrame, recipe: dict) -> pd.DataFrame:
    """The same features from any rows of the cleaned table: nothing is learned here."""
    frame = frame.reset_index(drop=True)
    cols = {}
    for item in recipe["columns"]:
        cols.update(apply_column(frame[item["column"]], item["step"], item["name"]))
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
    seen, unique = set(), []
    for f in found:
        if f["held_out"] not in seen:
            seen.add(f["held_out"]), unique.append(f)
    return unique


def single_leaks(frame, plan, target, train) -> list[tuple[str, str]]:
    """Columns that alone predict the target (nearly) perfectly on the training rows: almost always recorded
    after the outcome (a refund flag when predicting churn). Real drivers are never that clean."""
    rows = frame.iloc[np.asarray(train)].reset_index(drop=True)
    y = rows[target]
    found = []
    y_lab = rel.labels(y)
    few = y_lab.nunique() <= 20
    y_num = rel.numbers(y)
    for item in plan:
        if item["use"] != "feature":
            continue
        col = item["column"]
        if few:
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

def features_cleaned(cleaned) -> Featured:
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
    plan = plan_columns(frame, means, profile, target, leakage, pii.get("handling") == "keep")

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
        for col, why in single_leaks(frame, plan, target, train):
            for item in plan:
                if item["column"] == col:
                    item.update(use="left out", why=f"likely leak: {why}")
            notes.append(f"Held out {col}: {why}.")
    recipe = fit_recipe(frame, plan, train, split)
    columns = recipe["columns"]
    table = apply_recipe(frame, recipe)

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
    return Featured(table=table, target=None if not target else frame[target], target_name=target, train=np.asarray(train),
                    test=np.asarray(test), recipe=recipe, plan=plan, split=split, notes=notes, cleaned=cleaned)
