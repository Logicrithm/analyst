"""Part 5's fair bar: the best one-line rule a person would use without any model.

    rule = simple_rule(featured, y, train, test, task, amounts, classes, prior)   # y: the outcome as Part 5 sees it

"Better than guessing the average" is too low a bar: anyone would at least use the group's typical value, or
the group's rate times the size (a flat's price: the city's price per sqft times its area). The rules tried:
  the median outcome in the same group                       (each category column)
  the median rate in the same group, times the size          (each category column, each size column)
  the median rate overall, times the size                    (each size column)
For a yes/no or several-answer outcome: the answers' shares in the same group.
The rule is chosen on the training rows only (5 folds) and scored once on the held-out rows, as the model is.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import explore_relations as rel

MIN_GROUP = 5            # a group with fewer training rows uses the overall value
MAX_LEVELS = 2000
MAX_COLUMNS = 20
FOLDS = 5
SEED = 20261021


def _labels(s):
    return rel.labels(s).to_numpy(dtype=object)


def _fit_median(g, v):
    """Group -> median of v (groups with enough rows only), and the overall median."""
    ok = ~np.isnan(v)
    overall = float(np.median(v[ok])) if ok.any() else 0.0
    if g is None:
        return {}, overall
    d = pd.DataFrame({"g": g[ok], "v": v[ok]}).dropna()
    s = d.groupby("g")["v"].agg(["median", "count"])
    return s.loc[s["count"] >= MIN_GROUP, "median"].to_dict(), overall


def _apply(table, overall, g, rows):
    if g is None:
        return np.full(len(rows), overall)
    return np.array([table.get(k, overall) for k in g[rows]], dtype=float)


def _predict(y, g, size, fit, use):
    """Fit on rows `fit`, predict rows `use`. size given: rate = y / size, prediction = rate * size."""
    if size is None:
        t, o = _fit_median(None if g is None else g[fit], y[fit])
        return _apply(t, o, g, use)
    ok = (size[fit] > 0) & (y[fit] > 0)
    rate = np.where(ok, y[fit] / np.where(size[fit] > 0, size[fit], 1), np.nan)
    t, o = _fit_median(None if g is None else g[fit], rate)
    pred = _apply(t, o, g, use) * size[use]
    fallback_t, fallback_o = _fit_median(None if g is None else g[fit], y[fit])
    plain = _apply(fallback_t, fallback_o, g, use)
    return np.where(np.isnan(size[use]) | (size[use] <= 0), plain, pred)


def _score_reg(y, p, amounts):
    ok = ~np.isnan(p) & ~np.isnan(y)
    if amounts:
        pos = ok & (y > 0)
        return float(np.median(np.abs(p[pos] - y[pos]) / y[pos])) if pos.any() else np.inf
    return float(np.mean(np.abs(p[ok] - y[ok]))) if ok.any() else np.inf


def _in_step(y, size) -> bool:
    """The outcome grows roughly in step with this size (doubling it gives between 1.4 and 4 times): a rate per
    unit makes sense (diamonds: price grows a bit faster than carat, still a rate). Model year doesn't scale a car's
    mileage."""
    ok = (y > 0) & (size > 0) & ~np.isnan(y) & ~np.isnan(size)
    if ok.sum() < 30:
        return False
    lx, ly = np.log(size[ok]), np.log(y[ok])
    if np.std(lx) == 0:
        return False
    slope = float(np.cov(lx, ly)[0, 1] / np.var(lx, ddof=1))
    return 0.5 <= slope <= 2.0


def _describe(target, g, size):
    target, g, size = (None if v is None else str(v).replace("_", " ") for v in (target, g, size))
    if g and size:
        return f"the median {target} per {size} in the same {g}, times the {size}"
    if g:
        return f"the median {target} in the same {g}"
    if size:
        return f"the median {target} per {size}, times the {size}"
    return f"the median {target}"


def _columns(f):
    from .explore import meanings
    frame = f.cleaned.frame.reset_index(drop=True)
    means = meanings(f.cleaned)
    kinds = {c["column"]: c["step"]["kind"] for c in f.recipe["columns"]}
    cats = [c for c, k in kinds.items() if k in ("onehot", "level", "frequency", "yesno")
            and frame[c].nunique() <= MAX_LEVELS][:MAX_COLUMNS]
    sizes = [c for c, k in kinds.items() if k == "number" and means.get(c) == "measure"][:MAX_COLUMNS]
    either = {c["column"]: c["step"]["from"] for c in f.recipe["columns"] if c["step"]["kind"] == "either"}
    for col, (a, b) in either.items():                  # one size with whichever definition the row has
        sizes = [col] + [x for x in sizes if x not in (a, b)]
    return frame, cats, sizes, either


def simple_rule(f, y_all, train, test, task, amounts, classes=None, prior=None) -> dict | None:
    from .model import clf_scores, reg_scores
    from .features import either_values
    frame, cats, sizes, either = _columns(f)
    train, test = np.asarray(train), np.asarray(test)
    if len(train) < 2 * FOLDS or len(test) == 0:
        return None
    rng = np.random.default_rng(SEED)
    fold = rng.integers(0, FOLDS, size=len(train))
    groups = {c: _labels(frame[c]) for c in cats}
    if task == "regression":
        y = np.asarray(y_all, dtype=float)
        size_vals = {c: either_values(frame, either[c]) if c in either else rel.numbers(frame[c]) for c in sizes}
        sizes = [c for c in sizes if _in_step(y[train], size_vals[c][train])]     # a rate only for a real size
        options = [(g, s) for g in [None] + cats for s in [None] + sizes if g or s]
        if not options:
            return None
        best, best_score = None, np.inf
        for g, s in options:
            gv, sv = groups.get(g), size_vals.get(s)
            scores = []
            for k in range(FOLDS):
                fit, use = train[fold != k], train[fold == k]
                scores.append(_score_reg(y[use], _predict(y, gv, sv, fit, use), amounts))
            sc = float(np.mean(scores))
            if sc < best_score:
                best, best_score = (g, s), sc
        g, s = best
        pred = _predict(y, groups.get(g), size_vals.get(s), train, test)
        ok = ~np.isnan(y[test])
        scores = reg_scores(y[test][ok], pred[ok], amounts)
        return {"rule": _describe(f.target_name, g, s), "group": g, "size": s,
                "test": {k: v for k, v in scores.items() if v is not None}}
    # several answers (or yes/no): the answers' shares in the same group
    y = np.asarray(y_all, dtype=object)
    if not cats or classes is None:
        return None
    pri = np.asarray(prior, dtype=float)

    def proba(gv, fit, use):
        d = pd.DataFrame({"g": gv[fit], "y": y[fit]}).dropna()
        tab = pd.crosstab(d["g"], d["y"]).reindex(columns=classes, fill_value=0)
        tab = tab[tab.sum(axis=1) >= MIN_GROUP]
        shares = (tab.T / tab.sum(axis=1)).T
        out = np.tile(pri, (len(use), 1))
        for i, k in enumerate(gv[use]):
            if k in shares.index:
                out[i] = shares.loc[k].to_numpy(dtype=float)
        return np.clip(out, 1e-6, 1)

    best, best_score = None, -np.inf
    for g in cats:
        scores = []
        for k in range(FOLDS):
            fit, use = train[fold != k], train[fold == k]
            keep = np.array([v is not None for v in y[use]])
            if not keep.any():
                continue
            sc = clf_scores(y[use][keep], proba(groups[g], fit, use[keep]), classes, pri)
            scores.append(sc["balanced_accuracy"])
        if scores and np.mean(scores) > best_score:
            best, best_score = g, float(np.mean(scores))
    if best is None:
        return None
    keep = np.array([v is not None for v in y[test]])
    sc = clf_scores(y[test][keep], proba(groups[best], train, test[keep]), classes, pri)
    return {"rule": f"the most common {f.target_name} in the same {best}", "group": best, "size": None,
            "test": {k: v for k, v in sc.items() if v is not None}}
