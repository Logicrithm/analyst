"""What drives the outcome, the way an analyst answers it. Training rows only, so the held-out rows stay unseen.

    d = drivers_featured(featured)            # after Part 4; d.record is what the report reads

1. Explained: how much of the outcome's ups and downs each column explains on its own, measured on rows the
   column's summary did not see (5 folds), so a column with ten thousand names can't look good by memorising.
   Then the main group and the size together, and every column together.
2. By group: the typical outcome in each group of the column that explains most (with at least MIN_ROWS rows).
   When the outcome is an amount that grows with a size column, also the typical rate (price per sqft): the
   only fair way to compare groups whose things differ in size.
3. Fair comparisons: one regression of the outcome on every usable column at once, with the main group as its
   own level, so each category is compared with its most common kind among rows of the same group and size.
   Next to it, the raw gap a simple comparison shows. A raw gap that the fair one mostly removes is flagged:
   it came from the group and size, not from the column itself. 95% ranges allow for rows of one group being
   alike (clustered by the main group).
The outcome is used on the log scale when it is a positive amount spread over orders of magnitude (effects in
%), as 1/0 for a yes/no answer (effects in percentage points), and as it is otherwise (effects in its units).
These are links in the data, not proof of cause.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import explore_relations as rel

FOLDS = 5
SEED = 20261021
BINS = 20                 # a number's own explanation: its 20 quantile bins
MIN_ROWS = 30             # a group needs this many rows to be shown
MAX_HELD = 40            # a many-kinds column held equal: its commonest kinds (with MIN_ROWS rows) each, the rest pooled
MAX_FIXED = 300           # the main group as its own level, up to this many kinds (rarer ones pooled)
MAX_KINDS = 15            # categories compared kind by kind
MIN_KIND = 0.005          # kinds rarer than this are pooled into 'other'
RATE_CORR = 0.4
# a size worth dividing by (price per sqft, per carat); age or tenure goes into the model but no "per" figure
REAL_SIZE = re.compile(r"area|size|sq|feet|ft|metre|meter|m2|acre|weight|kg|carat|volume|litre|room", re.I)
SKEW = 10
MISLEADING = 0.5          # the fair gap is less than half the raw one, or the other way round
REDUNDANT = 0.9           # a column another one gives for this share of rows repeats it: not compared on its own
IN_STEP = (0.8, 1.25)     # the outcome grows in step with size (doubling one about doubles the other): a rate is fair


@dataclass
class Drivers:
    record: dict | None
    notes: list[str] = field(default_factory=list)


def _transform(y_raw):
    """(numbers the regression uses, scale) where scale is 'log', 'yes/no' or 'units'; None if unusable."""
    x = rel.numbers(y_raw)
    if np.isnan(x).all():
        lab = rel.labels(y_raw)
        kinds = sorted(lab.dropna().unique())
        if len(kinds) != 2:
            return None, None, None
        yes = next((k for k in kinds if str(k).lower() in ("yes", "true", "1", "y")), kinds[1])
        return lab.map(lambda v: None if v is None else float(v == yes)).to_numpy(dtype=float, na_value=np.nan), "yes/no", yes
    present = x[~np.isnan(x)]
    if set(np.unique(present)) <= {0.0, 1.0}:
        return x, "yes/no", 1
    if present.min() > 0 and np.quantile(present, 0.99) >= SKEW * np.quantile(present, 0.01):
        return np.log(x), "log", None          # a positive amount over orders of magnitude: compared in %
    return x, "units", None


def _oof_r2(y, keyfn) -> float:
    """Out-of-fold R squared of 'each row gets the mean of its key among the other folds'."""
    ok = ~np.isnan(y)
    idx = np.flatnonzero(ok)
    if len(idx) < 50:
        return 0.0
    keys = keyfn(idx)
    rng = np.random.default_rng(SEED)
    fold = rng.integers(0, FOLDS, size=len(idx))
    pred = np.empty(len(idx))
    yy = y[idx]
    for k in range(FOLDS):
        tr, te = fold != k, fold == k
        means = pd.Series(yy[tr]).groupby(pd.Series(keys[tr], dtype=object)).mean()
        overall = yy[tr].mean()
        pred[te] = pd.Series(keys[te], dtype=object).map(means).fillna(overall).to_numpy(dtype=float)
    sst = ((yy - yy.mean()) ** 2).sum()
    return float(max(0.0, 1 - ((yy - pred) ** 2).sum() / sst)) if sst else 0.0


def _num_key(v):
    x = rel.numbers(v)
    ok = ~np.isnan(x)
    if ok.sum() < 50:
        return None
    edges = np.unique(np.quantile(x[ok], np.linspace(0, 1, BINS + 1)))
    b = np.where(ok, np.clip(np.searchsorted(edges, x, side="right") - 1, 0, max(len(edges) - 2, 0)), -1)
    return b.astype(object)


def _cluster_se(X, e, groups):
    """Cluster-robust standard errors (or HC1 without groups)."""
    n, k = X.shape
    bread = np.linalg.pinv(X.T @ X)
    if groups is None:
        u = X * e[:, None]
        meat = u.T @ u * n / max(n - k, 1)
    else:
        codes, inv = np.unique(groups, return_inverse=True)
        sums = np.zeros((len(codes), k))
        np.add.at(sums, inv, X * e[:, None])
        g = len(codes)
        meat = sums.T @ sums * (g / max(g - 1, 1)) * ((n - 1) / max(n - k, 1))
    cov = bread @ meat @ bread
    _cluster_se.cov = cov                                # kept for pair contrasts (Mumbai against Bhiwadi)
    return np.sqrt(np.clip(np.diag(cov), 0, None))


def _levels(lab: pd.Series, limit: int):
    counts = lab.value_counts()
    keep = [k for k, c in counts.items() if c / max(len(lab), 1) >= MIN_KIND][:limit]
    return keep, counts


def _shown(v, scale, unit):
    if scale == "log":
        return (math.exp(v) - 1) * 100
    if scale == "yes/no":
        return v * 100
    return v


def _raw_gap(y_raw_num, lab, level, ref, scale):
    a, b = y_raw_num[(lab == level).to_numpy()], y_raw_num[(lab == ref).to_numpy()]
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    if len(a) < MIN_ROWS or len(b) < MIN_ROWS:
        return None
    if scale == "log":
        return (np.median(a) / np.median(b) - 1) * 100
    if scale == "yes/no":
        return (a.mean() - b.mean()) * 100
    return float(np.median(a) - np.median(b))


def _count_like(s: pd.Series) -> np.ndarray | None:
    """A category whose kinds are numbers ('1', '2', '> 10'): a count, compared as a number. None otherwise."""
    lab = rel.labels(s).dropna().astype(str).str.strip()
    if lab.empty:
        return None
    parsed = pd.to_numeric(lab.str.replace(r"^[><]=?\s*", "", regex=True), errors="coerce")
    if parsed.notna().mean() < 0.95:
        return None
    full = rel.labels(s).astype(object).map(lambda v: None if v is None else str(v).strip())
    return pd.to_numeric(full.str.replace(r"^[><]=?\s*", "", regex=True), errors="coerce").to_numpy(dtype=float)


def _said_by(a: pd.Series, b: pd.Series) -> float:
    """Share of rows where b is what a's kind usually goes with: 1.0 means a tells b exactly."""
    d = pd.DataFrame({"a": np.asarray(a, dtype=object), "b": np.asarray(b, dtype=object)})
    d = d[d["b"].notna()]
    d["a"] = d["a"].where(d["a"].notna(), "(empty)")      # an empty 'a' says nothing about 'b': its own kind
    d = d.astype(str)
    if len(d) < 30:
        return 0.0
    return float(d.groupby(["a", "b"]).size().groupby(level=0).max().sum() / len(d))


def _redundant(frame, used, plan, count_vals, main_first) -> list[dict]:
    """Columns another column already says (adult_male from who, embark_town from embarked, class from pclass).
    The one with more kinds stays (it says more); on a tie the earlier one."""
    labs = {}
    for c in used:
        how = plan[c].get("how")
        if how in ("onehot", "level", "frequency", "yesno"):
            labs[c] = rel.labels(frame[c])
        elif how in ("number", "count"):
            x = count_vals[c] if how == "count" else rel.numbers(frame[c])
            if pd.Series(x).nunique() <= MAX_KINDS:
                labs[c] = pd.Series(x).map(lambda v: None if v != v else str(v))
    order = sorted(labs, key=lambda c: (c != main_first, -labs[c].nunique(),
                                         plan[c].get("how") in ("number", "count"), used.index(c)))
    out, gone = [], set()
    for c in order:                                    # one value in every row: it says nothing at all
        if labs[c].nunique(dropna=True) <= 1:
            out.append({"column": c, "said_by": None, "share": 1.0, "constant": True})
            gone.add(c)
    for i, a in enumerate(order):
        if a in gone:
            continue
        for b in order[i + 1:]:
            if b in gone:
                continue
            share = _said_by(labs[a], labs[b])
            # A column that is almost always one value is 'said' by anything: 'Over18' is Y in every row, so
            # every other column 'predicts' it. Only a column that tells much more than b's own most common
            # value counts as saying it.
            base = labs[b].value_counts(normalize=True, dropna=True)
            base = float(base.iloc[0]) if len(base) else 1.0
            lift = (share - base) / (1 - base) if base < 1 else 0.0
            if share >= REDUNDANT and lift >= 0.8:
                out.append({"column": b, "said_by": a, "share": round(share, 4)})
                gone.add(b)
    return out


def _kind_typical(lab: pd.Series, y: np.ndarray, pull: float = 20.0) -> np.ndarray:
    """Each row's kind's typical outcome, from the other folds only, shrunk toward the overall mean."""
    out = np.full(len(lab), np.nan)
    ok = ~np.isnan(y)
    fold = np.random.default_rng(SEED).integers(0, FOLDS, size=len(lab))
    labs = lab.to_numpy(dtype=object)
    for k in range(FOLDS):
        tr = (fold != k) & ok
        d = pd.DataFrame({"g": labs[tr], "y": y[tr]}).groupby("g")["y"].agg(["sum", "count"])
        mean = y[tr].mean()
        est = (d["sum"] + pull * mean) / (d["count"] + pull)
        te = fold == k
        out[te] = pd.Series(labs[te]).map(est).fillna(mean).to_numpy(dtype=float)
    return out


def _drop_copies(X, names, info):
    """Leave out design columns that repeat another column, or that earlier columns add up to exactly
    ('No internet service' in 7 columns = internet = No). One pass over X'X: each column's part not explained by
    the columns kept before it; nothing left means it is a copy."""
    from scipy.linalg import solve_triangular
    G = X.T @ X
    k = X.shape[1]
    keep, L = [], np.zeros((0, 0))
    for j in range(k):
        gjj = G[j, j]
        if gjj <= 0:
            continue
        if keep:
            v = solve_triangular(L, G[keep, j], lower=True)
            r = gjj - v @ v
        else:
            v, r = np.zeros(0), gjj
        if r <= 1e-9 * gjj:
            continue
        n_ = len(keep)
        L2 = np.zeros((n_ + 1, n_ + 1))
        L2[:n_, :n_] = L
        L2[n_, :n_] = v
        L2[n_, n_] = math.sqrt(r)
        L = L2
        keep.append(j)
    if len(keep) == k:
        return X, names, info
    pos = {old: new for new, old in enumerate(keep)}
    info = [{**it, "index": pos[it["index"]]} for it in info if it["index"] in pos]
    return X[:, keep], [names[j] for j in keep], info


MADE_OF = 0.98            # a number the other columns set this fully (a bill = the services chosen) is not compared
# on held-back rows: built-up numbers score 0.9875 and over (telco total, diamond x/y/z); related specs that are
# still their own thing 0.97 and under (engine size 0.94, mpg displacement 0.970): 0.98 parts the two
OVERLAP = 0.9             # set this fully by the others, its own like-for-like share can't be told apart


def _held_out_r2(A, v, folds=5):
    """How fully the other columns set this one, on rows the fit did not see. Measured on the same rows it
    flatters itself: 205 cars and 42 columns gave engine size 0.98, against 0.94 on held-back rows."""
    part = np.random.default_rng(SEED).integers(0, folds, len(v))
    e = np.empty(len(v))
    for k in range(folds):
        tr, te = part != k, part == k
        coef, *_ = np.linalg.lstsq(A[tr], v[tr], rcond=None)
        e[te] = v[te] - A[te] @ coef
    return float(1 - (e ** 2).sum() / ((v - v.mean()) ** 2).sum())


def _drop_made_of(X, names, info, prefer=None):
    """A number that the other columns almost fully decide (monthly charges = the services picked; total
    charges = months x monthly) can't be held equal while they change: comparing 'at the same bill' hides the
    services' own effect. Such numbers leave the fair comparison, the most decided one first; the record says
    which and why. Products are caught on the log scale (log total = log months + log monthly)."""
    sample = np.random.default_rng(SEED).choice(len(X), size=min(len(X), 20000), replace=False)
    Xs = X[sample]
    nums = {it["column"]: it for it in info if it["kind"] == "number"}

    def logged(j):
        v = Xs[:, j]
        if nums_by_index.get(j, {}).get("logged"):
            return v
        pos = v[v > 0]
        if v.min() < 0 or len(pos) < 0.9 * len(v):
            return None
        return np.log(np.maximum(v, pos.min()))      # a few zeros (new customers) floored, not dropped

    made, gone, overlap = [], set(), {}
    while True:
        nums_by_index = {it["index"]: it for c, it in nums.items() if c not in gone}
        live = [k for k, n in enumerate(names) if n not in gone and not any(n.startswith(g + " (") for g in gone)]
        best = None
        for j, it in nums_by_index.items():
            others = [k for k in live if k != j and not names[k].startswith(it["column"] + " (")]
            logs = [l for k in others if k in nums_by_index and (l := logged(k)) is not None]
            for v, A in ((Xs[:, j], Xs[:, others]), (logged(j), np.column_stack([Xs[:, others]] + logs) if logs else None)):
                if v is None or A is None or np.std(v) == 0:
                    continue
                r2 = _held_out_r2(A, v)
                if not made:
                    overlap[it["column"]] = max(overlap.get(it["column"], 0.0), r2)
                # the size (carat) stays while a column measured with it (x, y, z) can go instead
                if r2 >= MADE_OF and (best is None or (it["column"] != prefer, r2) > (best[0] != prefer, best[1])):
                    best = (it["column"], float(r2))
        if best is None:
            break
        made.append({"column": best[0], "share": round(best[1], 4)})
        gone.add(best[0])
    _drop_made_of.overlap = {c: round(r, 4) for c, r in overlap.items() if r >= OVERLAP}
    if not made:
        return X, names, info, []
    keep = [k for k, n in enumerate(names) if n not in gone and not any(n.startswith(g + " (") for g in gone)]
    pos = {old: new for new, old in enumerate(keep)}
    info = [{**it, "index": pos[it["index"]]} for it in info if it["index"] in pos]
    return X[:, keep], [names[k] for k in keep], info, made


def _logit(X, y, groups=None, ridge=0.1, steps=100):
    """Logistic regression by Newton steps, with a tiny ridge so a group where the answer is always the same
    can't run off to infinity. Returns (beta, robust covariance)."""
    n, k = X.shape
    beta = np.zeros(k)
    pen = np.full(k, ridge)                           # small and fixed: enough to stop a run-off, not to shrink
    pen[0] = 0.0
    for _ in range(steps):
        p = 1 / (1 + np.exp(-np.clip(X @ beta, -30, 30)))
        w = p * (1 - p)
        H = X.T @ (X * w[:, None]) + np.diag(pen)
        g = X.T @ (y - p) - pen * beta
        step = np.linalg.solve(H, g) if np.linalg.cond(H) < 1e12 else np.linalg.pinv(H) @ g
        beta += step
        if np.abs(step).max() < 1e-8:
            break
    p = 1 / (1 + np.exp(-np.clip(X @ beta, -30, 30)))
    bread = np.linalg.pinv(X.T @ (X * (p * (1 - p))[:, None]) + np.diag(pen))
    sc = X * (y - p)[:, None]
    if groups is not None:
        codes, inv = np.unique(groups, return_inverse=True)
        sums = np.zeros((len(codes), k))
        np.add.at(sums, inv, sc)
        meat = sums.T @ sums * len(codes) / max(len(codes) - 1, 1)
    else:
        meat = sc.T @ sc * n / max(n - k, 1)
    return beta, bread @ meat @ bread


def _ame(X, beta, cov, family, set_to):
    """Average change in the chance of 'yes' (0 to 1) when the columns in `family` are set as `set_to` says,
    against all set to their reference: {index: value} for the 'to' side, {index: value} for the 'from' side."""
    to, frm = set_to
    X0, X1 = X.copy(), X.copy()
    for j in family:
        X0[:, j] = 0.0
        X1[:, j] = 0.0
    for j, v in frm.items():
        X0[:, j] = v
    for j, v in to.items():
        X1[:, j] = v
    p0 = 1 / (1 + np.exp(-np.clip(X0 @ beta, -30, 30)))
    p1 = 1 / (1 + np.exp(-np.clip(X1 @ beta, -30, 30)))
    grad = (X1 * (p1 * (1 - p1))[:, None] - X0 * (p0 * (1 - p0))[:, None]).mean(axis=0)
    return float((p1 - p0).mean()), float(np.sqrt(max(grad @ cov @ grad, 0.0)))


def _oof_together(frame, used, plan, count_vals, y, best_single) -> float:
    """How much every column together explains, measured like each column alone: on rows the fit did not see,
    numbers in bands (any shape allowed), categories by kind. Never below the best single column: a model with
    every column can always fall back to that one."""
    ok = ~np.isnan(y)
    idx = np.flatnonzero(ok)
    if len(idx) < 100:
        return round(best_single, 4)
    parts = []
    for c in used:
        how = plan[c].get("how")
        if how in ("onehot", "level", "frequency", "yesno"):
            lab = rel.labels(frame[c]).fillna("(empty)")
            keep, _ = _levels(lab, MAX_FIXED)
            codes = lab.where(lab.isin(keep), "(other)").to_numpy(dtype=object)
        elif how in ("number", "count"):
            codes = _num_key(frame[c]) if how == "number" else _num_key(pd.Series(count_vals[c]))
            if codes is None:
                continue
        else:
            continue
        d = pd.get_dummies(pd.Series(codes[idx], dtype=object).astype(str), drop_first=True, dtype=float).to_numpy()
        if d.shape[1]:
            parts.append(d)
    if not parts:
        return round(best_single, 4)
    X = np.column_stack([np.ones(len(idx))] + parts)
    yy = y[idx]
    fold = np.random.default_rng(SEED).integers(0, FOLDS, size=len(idx))
    pred = np.empty(len(idx))
    lam = 1e-3 * len(idx) / FOLDS
    for k in range(FOLDS):
        tr, te = fold != k, fold == k
        A = X[tr]
        H = A.T @ A + lam * np.eye(A.shape[1])
        H[0, 0] -= lam
        coef = np.linalg.solve(H, A.T @ yy[tr]) if np.linalg.cond(H) < 1e12 else np.linalg.pinv(H) @ (A.T @ yy[tr])
        pred[te] = X[te] @ coef
    sst = ((yy - yy.mean()) ** 2).sum()
    r2 = float(max(0.0, 1 - ((yy - pred) ** 2).sum() / sst)) if sst else 0.0
    return round(max(r2, best_single), 4)


def drivers_featured(f) -> Drivers:
    from .explore import meanings
    if f.target is None:
        return Drivers(None, ["No outcome was chosen, so nothing was explained."])
    frame = f.cleaned.frame.reset_index(drop=True).iloc[np.asarray(f.train)].reset_index(drop=True)
    means = meanings(f.cleaned)
    units = f.cleaned.units or {}
    target = f.target_name
    y, scale, yes = _transform(frame[target])
    if y is None:
        return Drivers(None, [f"{target} has more than two answers, so it is described by its groups only."])
    y_raw = rel.numbers(frame[target]) if scale != "yes/no" else y
    plan = {p["column"]: p for p in f.plan}
    used = [c for c, p in plan.items() if p.get("use") == "feature"]
    split_parts = {c["column"]: [k for k in f.table.columns if k.startswith(c["name"] + "__") or k == c["name"]]
                   for c in f.recipe["columns"] if c["how"] == "split"}
    table = f.table.iloc[np.asarray(f.train)].reset_index(drop=True)
    count_vals = {}
    for c in used:
        if plan[c].get("how") in ("onehot", "level", "frequency") and means.get(c) != "geo" \
                and not re.search(r"postal|zip|pin_?code|post_?code|code$|_id$", str(c), re.I):
            v = _count_like(frame[c])                    # '1', '2', '> 10': a count; a postal code never
            if v is not None:
                count_vals[c] = v
                plan[c] = {**plan[c], "how": "count"}
    combined = None                                  # two definitions of one size (screen.py): one column, either one
    for a, b in (getattr(f.cleaned, "screen", None) or {}).get("pairs", []):
        if a in frame.columns and b in frame.columns and a in used and b in used:
            name = f"{a} or {b}"
            frame[name] = rel.numbers(frame[a])
            frame.loc[np.isnan(frame[name].to_numpy(dtype=float)), name] = rel.numbers(frame[b])[np.isnan(frame[name].to_numpy(dtype=float))]
            frame[f"{name} (which)"] = np.where(frame[a].notna(), a, b)
            means = {**means, name: "measure"}
            plan[name] = {"column": name, "use": "feature", "how": "number"}
            used = [c for c in used if c not in (a, b, name)] + [name]
            combined = {"column": name, "from": [a, b]}
            break

    geo_first = next((c for c in used if means.get(c) == "geo"), None)
    redundant = _redundant(frame, used, plan, count_vals, geo_first)
    used = [c for c in used if c not in {r["column"] for r in redundant}]

    # 1. each column alone, on rows its summary didn't see
    explained = []
    for c in used:
        how = plan[c].get("how")
        if how in ("onehot", "level", "frequency", "yesno"):
            lab = rel.labels(frame[c]).fillna("(empty)").to_numpy(dtype=object)
            r2 = _oof_r2(y, lambda idx, lab=lab: lab[idx])
        elif how in ("number", "count"):
            key = _num_key(frame[c]) if how == "number" else _num_key(pd.Series(count_vals[c]))
            if key is None:
                continue
            r2 = _oof_r2(y, lambda idx, key=key: key[idx])
        elif how == "split" and split_parts.get(c):
            parts = [p for p in split_parts[c] if not p.endswith("__missing")]
            keys = [_num_key(table[p]) for p in parts]
            keys = [k for k in keys if k is not None]
            if not keys:
                continue
            combo = np.array(["|".join(map(str, t)) for t in zip(*keys)], dtype=object)
            r2 = _oof_r2(y, lambda idx, combo=combo: combo[idx])
        else:
            continue
        explained.append({"column": c, "share": round(r2, 4), "how": how})
    explained.sort(key=lambda d: -d["share"])

    cats = [d for d in explained if d["how"] in ("onehot", "level", "frequency")
            and rel.labels(frame[d["column"]]).nunique() >= 3]
    main = cats[0]["column"] if cats else None
    places = [d for d in cats if means.get(d["column"]) == "geo"]
    if places and cats and places[0]["share"] >= 0.5 * cats[0]["share"]:
        main = places[0]["column"]                 # a place is how people group things, when it explains as much
    sizes = [d for d in explained if d["how"] == "number" and means.get(d["column"]) == "measure"]
    size = None
    if scale == "log":
        for d in sizes:
            s = rel.numbers(frame[d["column"]])
            ok = (s > 0) & ~np.isnan(y)
            if ok.sum() >= 50 and np.corrcoef(np.log(s[ok]), y[ok])[0, 1] >= RATE_CORR:
                size = d["column"]
                break

    # 2. by group
    groups = None
    if main:
        lab = rel.labels(frame[main])
        d = pd.DataFrame({"g": lab, "y": y_raw})
        per = size if size and REAL_SIZE.search(str(size)) else None   # per year of age is no fair basis
        rate_basis = per
        if per:
            s = rel.numbers(frame[size])
            if combined and size == combined["column"]:     # a rate on one definition only, the more common one
                which = frame[f"{size} (which)"]
                rate_basis = which.value_counts().index[0]
                s = np.where(which == rate_basis, s, np.nan)
            d["rate"] = np.where(s > 0, y_raw / np.where(s > 0, s, 1), np.nan)
            d["size"] = s
        g = d.dropna(subset=["g", "y"]).groupby("g")
        tab = pd.DataFrame({"rows": g.size(), "typical": g["y"].mean() if scale == "yes/no" else g["y"].median()})
        if per:
            tab["rate_rows"] = g["rate"].count()
        if per:
            tab["rate"] = g["rate"].median()
            tab["typical_size"] = g["size"].median()
        small = int(((tab["rate_rows"] if per else tab["rows"]) < MIN_ROWS).sum())
        tab = tab[(tab["rate_rows"] if per else tab["rows"]) >= MIN_ROWS].sort_values("rate" if per else "typical",
                                                                                      ascending=False)
        if len(tab) >= 2:
            key = "rate" if per else "typical"
            hi, lo = tab.iloc[0], tab.iloc[-1]
            groups = {"column": main, "size": size, "rate_basis": rate_basis, "by": key, "small_groups_left_out": small,
                      "overall_rate": float(d["rate"].median()) if per else None,
                      "overall_typical": float(d["y"].mean() if scale == "yes/no" else d["y"].median()),
                      "rows": [{"group": str(k), "rows": int(r["rows"]), "typical": float(r["typical"]),
                                **({"rate": float(r["rate"]), "typical_size": float(r["typical_size"]),
                                    "rate_rows": int(r["rate_rows"])} if per else {})}
                               for k, r in tab.iterrows()],
                      "highest": str(tab.index[0]), "lowest": str(tab.index[-1]),
                      "ratio": float(hi[key] / lo[key]) if lo[key] else None}

    # 3. fair comparisons: one regression with everything usable
    cols, names, info = [np.ones(len(frame))], ["(intercept)"], []
    ok_rows = ~np.isnan(y)
    if main:
        lab = rel.labels(frame[main]).fillna("(empty)")
        keep, _ = _levels(lab, MAX_FIXED)
        lab = lab.where(lab.isin(keep), "(other)")
        main_ref = next(k for k in lab.value_counts().index if k not in ("(empty)", "(other)")) \
            if (~lab.isin(["(empty)", "(other)"])).any() else lab.value_counts().index[0]
        for k in sorted(set(lab)):
            if k != main_ref:
                cols.append((lab == k).to_numpy(dtype=float)); names.append(f"{main}={k}")
    size_col = None
    for c in used:
        if c == main:
            continue
        how = plan[c].get("how")
        if how in ("number", "count"):
            x = rel.numbers(frame[c]) if how == "number" else count_vals[c]
            if np.isnan(x).all():
                continue
            med = np.nanmedian(x)
            logged = bool(np.nanmin(x) > 0 and (scale == "log" or np.nanquantile(x, 0.99) >= SKEW * med))
            v = np.log(np.where(np.isnan(x), med, x)) if logged else np.where(np.isnan(x), med, x)
            cols.append(v); names.append(c)
            q25, q75 = np.nanquantile(x, 0.25), np.nanquantile(x, 0.75)
            info.append({"column": c, "kind": "number", "logged": logged, "index": len(names) - 1,
                         "count": how == "count", "q25": float(q25), "q75": float(q75)})
            if c == size:
                size_col = info[-1]
            if np.isnan(x).mean() >= 0.05:
                cols.append(np.isnan(x).astype(float)); names.append(f"{c} (empty)")
            if combined and c == combined["column"]:      # which definition a row's size uses
                cols.append((frame[f"{c} (which)"] == combined["from"][1]).to_numpy(dtype=float))
                names.append(f"{c} (uses {combined['from'][1]})")
        elif how in ("onehot", "yesno"):
            lab = rel.labels(frame[c]).fillna("not given")
            keep, counts = _levels(lab, MAX_KINDS)
            lab = lab.where(lab.isin(keep), "other")
            given = lab[~lab.isin(["not given", "other"])].value_counts()
            ref = given.index[0] if len(given) else lab.value_counts().index[0]
            for k in sorted(set(lab)):
                if k == ref:
                    continue
                cols.append((lab == k).to_numpy(dtype=float)); names.append(f"{c}={k}")
                info.append({"column": c, "kind": "category", "level": k, "reference": ref, "index": len(names) - 1,
                             "rows": int((lab == k).sum())})
        elif how in ("level", "frequency"):
            # Many kinds (peak names, cities): not compared kind by kind, but held equal, so 'summer' is compared
            # with spring on the same peak. Kinds with at least MIN_KIND of the rows each, the rest pooled.
            lab = rel.labels(frame[c]).fillna("not given")
            counts = lab.value_counts()
            keep = list(counts[counts >= MIN_ROWS].index[:MAX_HELD])    # kinds with 30 rows, the commonest 40
            lab = lab.where(lab.isin(keep), "other")
            ref = lab.value_counts().index[0]
            for k in sorted(set(lab)):
                if k != ref:
                    cols.append((lab == k).to_numpy(dtype=float)); names.append(f"{c}=={k}")
            # every other kind too, through one number: its usual outcome on other rows, pulled toward the overall
            # one when it has few rows (a peak climbed 30 times says less than Everest)
            cols.append(_kind_typical(rel.labels(frame[c]).fillna("not given"), y)); names.append(f"{c}==(its usual outcome)")
        elif how == "split":
            for p in split_parts.get(c, []):
                v = table[p].to_numpy(dtype=float)
                if np.nanstd(v) > 0:
                    cols.append(np.nan_to_num(v)); names.append(p)
    X = np.column_stack(cols)[ok_rows]
    yy = y[ok_rows]
    # A column that is an exact copy of others ('tech support = No internet service' is the same rows as
    # 'internet = No', in 7 columns) can't be told apart from them: the fit would smear one effect over all
    # the copies and call each 'not clear'. Copies are dropped; the first one (the most direct) stays.
    X, names, info = _drop_copies(X, names, info)
    _drop_made_of.overlap = {}                           # this file's only
    X, names, info, made_of = _drop_made_of(X, names, info, size)
    if size_col is not None:
        size_col = next((it for it in info if it["column"] == size_col["column"] and it["kind"] == "number"), None)
    beta, *_ = np.linalg.lstsq(X, yy, rcond=None)
    e = yy - X @ beta
    r2_all = float(1 - (e ** 2).sum() / ((yy - yy.mean()) ** 2).sum())
    clusters = rel.labels(frame[main]).fillna("(empty)").to_numpy(dtype=object)[ok_rows] if main else None
    if clusters is not None and len(set(clusters)) < 20:
        clusters = None
    se = _cluster_se(X, e, None if clusters is None else clusters.astype(str))
    # every kind of a category against every other, like for like: the headline's own pair can be compared
    # (b[level] and their covariance; the reference kind is 0). Not for yes/no, whose effects are averaged.
    contrasts = {}
    if scale != "yes/no":
        cov = _cluster_se.cov
        refs = {it["column"]: it["reference"] for it in info if it["kind"] == "category"}
        if main:
            refs[main] = main_ref
        for col, ref in refs.items():
            idx = [(nm.split("=", 1)[1], j) for j, nm in enumerate(names)
                   if nm.startswith(col + "=") and "==" not in nm]
            if idx:
                js = [j for _, j in idx]
                contrasts[col] = {"levels": [str(ref)] + [str(k) for k, _ in idx],
                                  "b": [0.0] + [float(beta[j]) for j in js],
                                  "cov": [[0.0] * (len(js) + 1)] + [[0.0] + [float(cov[a, b]) for b in js] for a in js]}
    # A yes/no outcome near 0% or 100% (two-year contracts churn 3%) bends a straight line: the effects are
    # worked out with a logistic model instead, then given back as the average change in percentage points.
    ame = {}
    if scale == "yes/no" and len(yy) >= 50:
        lb, lcov = _logit(X, yy, None if clusters is None else clusters.astype(str))
        fam = {}
        for j, nm in enumerate(names):
            if "=" in nm:
                fam.setdefault(nm.split("=", 1)[0], []).append(j)
        for j, nm in enumerate(names):
            if "=" in nm and "==" not in nm:              # 'peak==Everest' is held equal, not reported
                ame[j] = _ame(X, lb, lcov, fam[nm.split("=", 1)[0]], ({j: 1.0}, {}))
        for it in info:
            if it["kind"] == "number" and it["q75"] > it["q25"] and (not it["logged"] or it["q25"] > 0):
                j = it["index"]
                lo_, hi_ = (math.log(it["q25"]), math.log(it["q75"])) if it["logged"] else (it["q25"], it["q75"])
                ame[("num", j)] = _ame(X, lb, lcov, [], ({j: hi_}, {j: lo_}))

    # the main group and the size together (the simplest honest summary)
    together = None
    if main and size_col:
        idx = [0] + [i for i, n in enumerate(names) if n.startswith(main + "=")] + [size_col["index"]]
        Xs = X[:, idx]
        b2, *_ = np.linalg.lstsq(Xs, yy, rcond=None)
        e2 = yy - Xs @ b2
        together = float(1 - (e2 ** 2).sum() / ((yy - yy.mean()) ** 2).sum())

    # the group table: a rate per unit of size only when the outcome grows in step with size; otherwise each
    # group compared with the most common one at the same size, everything else held equal too
    elasticity = float(beta[size_col["index"]]) if size_col and size_col["logged"] and scale == "log" else None
    if main and groups is not None and groups["by"] == "rate" and not (elasticity and IN_STEP[0] <= elasticity <= IN_STEP[1]):
        groups = None
    if main and groups is None or (groups is not None and groups["by"] == "typical" and len(info) > 0):
        lab = rel.labels(frame[main]).fillna("(empty)")
        ref = main_ref                                   # a real kind, never '(empty)'
        rows = []
        for i, n in enumerate(names):
            if n.startswith(main + "="):
                k = n[len(main) + 1:]
                bi, si = ame.get(i, (beta[i], se[i]))
                rows.append({"group": k, "rows": int((lab == k).sum()), "fair": round(_shown(bi, scale, None), 2),
                             "low": round(_shown(bi - 1.96 * si, scale, None), 2),
                             "high": round(_shown(bi + 1.96 * si, scale, None), 2),
                             "typical": float(np.nanmedian(y_raw[(lab == k).to_numpy()])) if scale != "yes/no"
                             else float(np.nanmean(y_raw[(lab == k).to_numpy()]))})
        rows.append({"group": str(ref), "rows": int((lab == ref).sum()), "fair": 0.0, "low": 0.0, "high": 0.0,
                     "typical": float(np.nanmedian(y_raw[(lab == ref).to_numpy()])) if scale != "yes/no"
                     else float(np.nanmean(y_raw[(lab == ref).to_numpy()])), "reference": True})
        rows = [r for r in rows if r["group"] not in ("(other)", "(empty)") and r["rows"] >= MIN_ROWS]
        rows.sort(key=lambda r: -r["fair"])
        if len(rows) >= 2:
            groups = {"column": main, "by": "fair", "reference": str(ref), "size": size, "rows": rows,
                      "highest": rows[0]["group"], "lowest": rows[-1]["group"],
                      "small_groups_left_out": int((lab.value_counts() < MIN_ROWS).sum())}
    unit = units.get(target)
    effects = []
    for it in info:
        b, s = beta[it["index"]], se[it["index"]]
        if it["kind"] == "category" and it["index"] in ame:
            b, s = ame[it["index"]]
        lo, hi = b - 1.96 * s, b + 1.96 * s
        if it["kind"] == "number" and ("num", it["index"]) in ame and it is not size_col:
            a_, s_ = ame[("num", it["index"])]
            effects.append({"column": it["column"], "kind": "number", "from": round(it["q25"], 4), "to": round(it["q75"], 4),
                            "fair": round(_shown(a_, scale, unit), 2), "low": round(_shown(a_ - 1.96 * s_, scale, unit), 2),
                            "high": round(_shown(a_ + 1.96 * s_, scale, unit), 2),
                            "clear": bool(a_ - 1.96 * s_ > 0 or a_ + 1.96 * s_ < 0)})
            continue
        if it["kind"] == "category":
            lab = rel.labels(frame[it["column"]]).fillna("not given")
            raw = _raw_gap(y_raw, lab, it["level"], it["reference"], scale)
            fair = _shown(b, scale, unit)
            misleading = bool(raw is not None and abs(raw) >= 5 and (abs(fair) < MISLEADING * abs(raw)
                              or np.sign(raw) != np.sign(fair)))
            effects.append({"column": it["column"], "kind": "category", "level": str(it["level"]),
                            "reference": str(it["reference"]), "rows": it["rows"],
                            "fair": round(fair, 2), "low": round(_shown(lo, scale, unit), 2),
                            "high": round(_shown(hi, scale, unit), 2), "raw": None if raw is None else round(float(raw), 2),
                            "clear": bool(lo > 0 or hi < 0), "misleading": misleading})
        elif it is not size_col and it["kind"] == "number" and it["q75"] > it["q25"] and \
                (not it["logged"] or it["q25"] > 0):
            step = (math.log(it["q75"]) - math.log(it["q25"])) if it["logged"] else it["q75"] - it["q25"]
            effects.append({"column": it["column"], "kind": "number", "from": round(it["q25"], 4), "to": round(it["q75"], 4),
                            "b": float(b), "se": float(s), "logged": bool(it["logged"]),
                            "fair": round(_shown(b * step, scale, unit), 2), "low": round(_shown(lo * step, scale, unit), 2),
                            "high": round(_shown(hi * step, scale, unit), 2), "clear": bool(lo > 0 or hi < 0)})
        elif it is size_col and it["logged"] and scale == "log":
            effects.append({"column": it["column"], "kind": "size", "elasticity": round(float(b), 3),
                            "double": round(2 ** float(b), 3), "low": round(2 ** float(lo), 3), "high": round(2 ** float(hi), 3),
                            "clear": bool(lo > 0 or hi < 0)})
    effects.sort(key=lambda d: (d["kind"] != "size", not d["clear"], -abs(d.get("fair", 0))))
    r2_all = _oof_together(frame, used, plan, count_vals, y, max((d["share"] for d in explained), default=0.0))
    rec = {"contrasts": contrasts, "target": target, "scale": scale, "yes": None if yes is None else str(yes), "unit": unit,
           "rows": int(ok_rows.sum()), "explained": explained, "main": main, "size": size,
           "together": None if together is None else round(together, 4), "all_together": round(r2_all, 4),
           "groups": groups, "effects": effects, "combined": combined, "redundant": redundant,
           "elasticity": None if elasticity is None else round(elasticity, 3),
           "clustered_by": main if clusters is not None else None, "made_of": made_of, "overlap": getattr(_drop_made_of, "overlap", {}),
           "method": "logistic, average change in points" if ame else "straight-line regression"}
    return Drivers(rec)


def drivers_record(d: Drivers | None) -> dict | None:
    return None if d is None else d.record
