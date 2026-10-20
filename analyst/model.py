"""Part 5: modelling.

    modelled = model(path, answers={...})          # Parts 1, 2 and 4 first, then this
    modelled = model_featured(featured)             # from features already made
    predict(saved_folder_or_modelled, new_cleaned_frame)   # recipe, then model, on new rows

1. Cross-validate a fixed set of candidates on the training rows only (forward-chaining when the split
   was by time); the best by cross-validation is chosen.
2. Train it on all training rows and score it ONCE on the held-out rows, against the baseline, with
   bootstrap 95% intervals. A near-perfect score is flagged as a likely leak.
3. What drives it: shuffle each of the owner's columns (all its features together) on the held-out rows
   and measure how much the score drops.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import TransformedTargetRegressor
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (HistGradientBoostingClassifier, HistGradientBoostingRegressor,
                              RandomForestClassifier, RandomForestRegressor)
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (balanced_accuracy_score, log_loss, mean_absolute_error, mean_squared_error,
                             r2_score, roc_auc_score)
from sklearn.model_selection import KFold, StratifiedKFold, TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import explore_relations as rel
from .explore import meanings

SEED = 20261015
FOLDS = 5
CV_ROWS = 20_000            # cross-validation sample on big files; the chosen model trains on every training row
BOOT = 1000
IMPORTANCE_ROWS = 5_000
LEAK_R2, LEAK_AUC = 0.99, 0.999
TWIN_SHARE = 0.05           # more held-out rows than this with an identical training row: report without them
SKEW = 10


@dataclass
class Modelled:
    task: str                                   # regression | classification
    target: str
    chosen: str
    candidates: list[dict]                      # every candidate's cross-validated score, in order
    test: dict                                  # the chosen model on held-out rows: metric -> {value, ci}
    baseline_test: dict
    beats_baseline: bool
    leak: str | None
    importance: list[dict]                      # owner's column -> score drop when shuffled
    twins: dict                                 # held-out rows with an identical row in training, and the score without them
    predictions: pd.DataFrame                   # held-out rows: actual, predicted
    headline: str
    notes: list[str] = field(default_factory=list)
    estimator: object = field(default=None, repr=False)
    classes: list | None = None
    featured: object = field(default=None, repr=False)
    prior: list | None = None                   # each answer's share in training: picks are chance / share
    rule: dict | None = None                    # the best one-line rule (rule.py), scored on the same held-out rows


def model(path, answers: dict | None = None) -> Modelled:
    from .features import features
    return model_featured(features(path, answers=answers))


# ---------------------------------------------------------------- the task and the candidates

MAX_CODES = 20             # a code-like number target with at most this many repeated values is a set of groups


def task_of(y: pd.Series, meaning: str | None = None) -> str:
    """Numbers that stand for groups (Part 1 calls them categories or codes) are classes, not amounts.
    Ordered levels (a 1-5 rating) stay numbers: being off by one level is smaller than being off by three."""
    if str(y.dtype) == "boolean" or pd.api.types.is_bool_dtype(y):
        return "classification"
    if pd.api.types.is_numeric_dtype(y):
        x = pd.to_numeric(y, errors="coerce").dropna()
        if x.nunique() <= 2 or meaning in ("nominal", "boolean"):
            return "classification"
        if meaning == "id" and x.nunique() <= MAX_CODES and x.nunique() < 0.5 * len(x):   # real ids don't repeat
            return "classification"
        return "regression"
    return "classification"


# Random forests: 200 trees, half the features per split, leaves of 3. On the property file this was 2.9x faster
# than 300 trees with every feature for a 1.5-3% higher error, and the forest was not the winner there anyway.
def candidates(task: str, skewed: bool) -> list[tuple[str, object]]:
    if task == "regression":
        out = [("baseline (the average)", DummyRegressor(strategy="mean")),
               ("straight-line model (ridge)", make_pipeline(StandardScaler(), Ridge(alpha=1.0))),
               ("random forest", RandomForestRegressor(n_estimators=200, max_features=0.5, min_samples_leaf=3, n_jobs=-1,
                                                       random_state=SEED)),
               ("gradient boosting", HistGradientBoostingRegressor(random_state=SEED)),
               ("gradient boosting, slower and steadier", HistGradientBoostingRegressor(
                   learning_rate=0.05, max_iter=600, max_leaf_nodes=15, l2_regularization=1.0, random_state=SEED))]
        if skewed:                               # amounts over several orders of magnitude: also on the log scale
            out += [(f"{name}, on the log of the target", TransformedTargetRegressor(
                regressor=est, func=np.log1p, inverse_func=np.expm1)) for name, est in out[2:]]
        return out
    return [("baseline (the most common answer)", DummyClassifier(strategy="prior")),
            ("straight-line model (logistic)", make_pipeline(StandardScaler(), LogisticRegression(
                C=1.0, max_iter=2000))),
            ("random forest", RandomForestClassifier(n_estimators=200, max_features=0.5, min_samples_leaf=3,
                                                     n_jobs=-1, random_state=SEED)),
            ("gradient boosting", HistGradientBoostingClassifier(random_state=SEED)),
            ("gradient boosting, slower and steadier", HistGradientBoostingClassifier(
                learning_rate=0.05, max_iter=600, max_leaf_nodes=15, l2_regularization=1.0,
                random_state=SEED))]


# ---------------------------------------------------------------- scores

def reg_scores(y, p, amounts: bool) -> dict:
    out = {"mae": float(mean_absolute_error(y, p)), "rmse": float(math.sqrt(mean_squared_error(y, p))),
           "r2": float(r2_score(y, p))}
    if amounts:
        ok = y > 0
        out["pct"] = float(np.median(np.abs(p[ok] - y[ok]) / y[ok])) if ok.any() else None
        out["within20"] = float(np.mean(np.abs(p[ok] - y[ok]) / y[ok] <= 0.2)) if ok.any() else None
    return out


def shares(y, classes) -> np.ndarray:
    """How common each answer is among these rows."""
    y = np.asarray(y, dtype=object)
    return np.array([max(float(np.mean(y == c)), 1e-9) for c in classes])


def pick(proba, classes, prior) -> np.ndarray:
    """The answer whose chance is highest relative to how common it is in training. The chances stay real
    chances (no class weights), and a rare answer is still picked when the model sees it is likely."""
    return np.asarray(classes)[np.argmax(proba / prior, axis=1)]


def clf_scores(y, proba, classes, prior) -> dict:
    pred = pick(proba, classes, prior)
    out = {"balanced_accuracy": float(balanced_accuracy_score(y, pred))}
    try:
        out["auc"] = float(roc_auc_score(y, proba[:, 1]) if len(classes) == 2 else
                           roc_auc_score(y, proba, multi_class="ovr", labels=classes))
    except ValueError:
        out["auc"] = None
    out["log_loss"] = float(log_loss(y, np.clip(proba, 1e-12, 1), labels=classes))
    return out


def selection_score(task, scores, n_classes) -> float:
    """Higher is better. Regression: -MAE; two classes: ROC AUC; more: balanced accuracy."""
    if task == "regression":
        return -scores["mae"]
    return scores["auc"] if n_classes == 2 and scores.get("auc") is not None else scores["balanced_accuracy"]


def _proba(est, X, classes):
    p = est.predict_proba(X)
    have = list(est.classes_)
    out = np.zeros((len(X), len(classes)))
    for j, c in enumerate(classes):
        if c in have:
            out[:, j] = p[:, have.index(c)]
    return out


def _interval(values) -> list:
    v = np.asarray([x for x in values if x is not None and np.isfinite(x)], dtype=float)
    if v.size < 2:
        return [float(v.mean()) if v.size else None] * 2
    half = 2.776 * v.std(ddof=1) / math.sqrt(v.size)         # t(0.975, 4): five folds
    return [float(v.mean() - half), float(v.mean() + half)]


def _bootstrap(y, pred, fn, rng) -> list:
    n = len(y)
    vals = []
    for _ in range(BOOT):
        i = rng.integers(0, n, n)
        try:
            vals.append(fn(y[i], pred[i]))
        except ValueError:
            continue
    vals = [v for v in vals if v is not None and np.isfinite(v)]
    return [float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))] if vals else [None, None]


# ---------------------------------------------------------------- the part

def outcome(f, task) -> tuple[np.ndarray, np.ndarray]:
    """The outcome as the models see it, and which rows have one: numbers, or answers as text (1/0 read yes/no)."""
    y_raw = f.target.reset_index(drop=True)
    if task == "classification":
        y_lab = rel.labels(y_raw) if not (str(y_raw.dtype) == "boolean" or pd.api.types.is_numeric_dtype(y_raw)) \
            else y_raw.map(lambda v: None if pd.isna(v) else ("yes" if bool(v) else "no")
                           if str(y_raw.dtype) == "boolean" or set(pd.to_numeric(y_raw, errors="coerce").dropna().unique()) <= {0, 1}
                           else str(int(v)) if float(v).is_integer() else str(v))      # 1/0 outcomes read yes/no
        return y_lab.to_numpy(dtype=object), y_lab.notna().to_numpy()
    y_num = rel.numbers(y_raw)
    return y_num, ~np.isnan(y_num)


def model_featured(f) -> Modelled:
    if f.target is None:
        raise ValueError("Choose what to predict first (the outcome, in 'Your answers').")
    if f.table.shape[1] == 0:
        raise ValueError("No columns are left to learn from: every one was left out (see the Features step).")
    task = task_of(f.target, meanings(f.cleaned).get(f.target_name) if f.cleaned is not None else None)
    X_all = f.table.to_numpy(dtype=float)
    y_all, has = outcome(f, task)
    train = np.array([i for i in f.train if has[i]])
    test = np.array([i for i in f.test if has[i]])
    notes = []
    if len(test) < 20:
        raise ValueError("Too few held-out rows with an outcome to score a model honestly.")
    classes = sorted(set(y_all[train])) if task == "classification" else None
    prior = shares(y_all[train], classes) if classes else None             # how common each answer is in training
    amounts = task == "regression" and np.nanmin(y_all[train]) >= 0
    skewed = bool(amounts and np.quantile(y_all[train], 0.99) >= SKEW * max(np.median(y_all[train]), 1e-9))

    # 1. cross-validation on training rows only
    rng = np.random.default_rng(SEED)
    cv_rows = train if len(train) <= CV_ROWS else np.sort(rng.choice(train, CV_ROWS, replace=False))
    if len(cv_rows) < len(train):
        notes.append(f"Models were compared on a fixed sample of {len(cv_rows):,} of the {len(train):,} training rows; "
                     "the chosen one was then trained on all of them.")
    by_time = bool(f.split and f.split.get("method") == "by time")
    if by_time:                                   # forward-chaining: earlier rows train, later rows validate
        t = rel.as_time(f.cleaned.frame.reset_index(drop=True)[f.split["column"]]).iloc[cv_rows]
        cv_rows = cv_rows[np.argsort(t.to_numpy(), kind="stable")]
        folds = list(TimeSeriesSplit(n_splits=FOLDS).split(cv_rows))
    elif task == "classification":
        folds = list(StratifiedKFold(FOLDS, shuffle=True, random_state=SEED).split(cv_rows, y_all[cv_rows]))
    else:
        folds = list(KFold(FOLDS, shuffle=True, random_state=SEED).split(cv_rows))
    Xc, yc = X_all[cv_rows], y_all[cv_rows]
    results = []
    for name, est in candidates(task, skewed):
        start, fold_scores = time.time(), []
        for tr, va in folds:
            m = clone(est).fit(Xc[tr], yc[tr])
            if task == "regression":
                fold_scores.append(reg_scores(yc[va], m.predict(Xc[va]), amounts))
            else:
                fold_scores.append(clf_scores(yc[va], _proba(m, Xc[va], classes), classes, shares(yc[tr], classes)))
        sel = [selection_score(task, s, len(classes or [])) for s in fold_scores]
        results.append({"name": name, "estimator": est, "folds": sel, "score": float(np.mean(sel)), "ci": _interval(sel),
                        "metrics": {k: float(np.mean([s[k] for s in fold_scores if s.get(k) is not None]))
                                    for k in fold_scores[0] if any(s.get(k) is not None for s in fold_scores)},
                        "seconds": round(time.time() - start, 1)})
    base = results[0]
    best = max(results[1:], key=lambda r: r["score"])
    diff = np.asarray(best["folds"]) - np.asarray(base["folds"])
    # Clearly better: better in every fold (1 chance in 32 by luck), or the paired interval is above zero.
    low = _interval(diff)[0]
    beats = bool((diff > 0).all() or (low is not None and low > 0))

    # 2. the chosen model, trained on all training rows, scored once on the held-out rows
    est = clone(best["estimator"]).fit(X_all[train], y_all[train])
    base_est = clone(base["estimator"]).fit(X_all[train], y_all[train])
    yt = y_all[test]
    brng = np.random.default_rng(SEED)
    if task == "regression":
        pred, bpred = est.predict(X_all[test]), base_est.predict(X_all[test])
        sc, bsc = reg_scores(yt, pred, amounts), reg_scores(yt, bpred, amounts)
        cis = {"mae": _bootstrap(yt, pred, lambda a, b: mean_absolute_error(a, b), brng),
               "r2": _bootstrap(yt, pred, lambda a, b: r2_score(a, b), brng)}
        if amounts and sc.get("pct") is not None:
            cis["pct"] = _bootstrap(yt, pred, lambda a, b: float(np.median(np.abs(b[a > 0] - a[a > 0]) / a[a > 0])), brng)
        leak = "a near-perfect fit on unseen rows (R squared above 0.99) usually means a column gives the answer away" \
            if sc["r2"] > LEAK_R2 else None
        preds = pd.DataFrame({"row": test, "actual": yt, "predicted": pred})
    else:
        proba, bproba = _proba(est, X_all[test], classes), _proba(base_est, X_all[test], classes)
        sc, bsc = clf_scores(yt, proba, classes, prior), clf_scores(yt, bproba, classes, prior)
        pred = pick(proba, classes, prior)
        cis = {"balanced_accuracy": _bootstrap(yt, pred, lambda a, b: balanced_accuracy_score(a, b), brng)}
        if len(classes) == 2 and sc.get("auc") is not None:
            pos = proba[:, 1]
            cis["auc"] = _bootstrap(yt, pos, lambda a, b: roc_auc_score(a, b) if len(set(a)) == 2 else None, brng)
        leak = "a near-perfect score on unseen rows (AUC above 0.999) usually means a column gives the answer away" \
            if (sc.get("auc") or 0) > LEAK_AUC else None
        preds = pd.DataFrame({"row": test, "actual": yt, "predicted": pred})
        if len(classes) == 2:
            preds[f"chance_{classes[1]}"] = proba[:, 1]
    test_scores = {k: {"value": v, "ci": cis.get(k)} for k, v in sc.items() if v is not None}
    from .rule import simple_rule
    rule = simple_rule(f, y_all, train, test, task, amounts, classes, prior)

    # Twins: a held-out row whose features equal a training row's is not really unseen (a listing posted twice).
    seen = {X_all[i].tobytes() for i in train}
    twin = np.array([X_all[i].tobytes() in seen for i in test])
    twins = {"rows": int(twin.sum()), "share": float(twin.mean())}
    if twins["share"] > TWIN_SHARE and (~twin).sum() >= 20 and twin.sum() >= 20:
        fresh, seen_rows = test[~twin], test[twin]
        if task == "regression":
            fs = reg_scores(y_all[fresh], est.predict(X_all[fresh]), amounts)
            ts = reg_scores(y_all[seen_rows], est.predict(X_all[seen_rows]), amounts)
            remembered = ts["mae"] <= 0.5 * fs["mae"]           # far better on rows it has in effect seen
        else:
            fs = clf_scores(y_all[fresh], _proba(est, X_all[fresh], classes), classes, prior)
            ts = clf_scores(y_all[seen_rows], _proba(est, X_all[seen_rows], classes), classes, prior)
            remembered = ts["balanced_accuracy"] - fs["balanced_accuracy"] >= 0.10
        twins["remembered"] = bool(remembered)
        if remembered:                                         # many people can share values; only a score gap shows memory
            twins["without"] = {k: v for k, v in fs.items() if v is not None}
    if twins.get("without"):
        notes.append(f"{twins['share']:.0%} of the unseen rows have an identical twin among the training rows (the same "
                     "record listed twice?), which flatters the score. Without them the model scores lower: the headline "
                     "uses the twin-free rows. Removing repeated rows in Cleaning fixes this at the source.")

    # 3. what drives it: each owner column's features shuffled together, on held-out rows
    # Only a model that beats the baseline has drivers worth naming; on noise the drops are chance.
    importance = column_importance(f, est, X_all, y_all, test, task, classes, amounts, prior) if beats else []
    shown = {k: {"value": v} for k, v in twins.get("without", {}).items()} or test_scores
    headline = _headline(task, f.target_name, best["name"], shown, bsc, beats, amounts, f.cleaned.units.get(f.target_name))
    if not beats:
        notes.append("The best model was not clearly better than simply guessing the "
                     + ("average" if task == "regression" else "most common answer") + ": the columns may not hold "
                     "what drives the outcome.")
    if leak:
        notes.append("Likely leak: " + leak + ".")
    for r in results:
        r.pop("estimator")
    return Modelled(task=task, target=f.target_name, chosen=best["name"], candidates=results, test=test_scores,
                    baseline_test=bsc, beats_baseline=beats, leak=leak, importance=importance, twins=twins, predictions=preds,
                    headline=headline, notes=notes, estimator=est, classes=classes, featured=f,
                    prior=None if prior is None else prior.tolist(), rule=rule)


def column_importance(f, est, X, y, rows, task, classes, amounts, prior=None) -> list[dict]:
    rng = np.random.default_rng(SEED)
    rows = rows if len(rows) <= IMPORTANCE_ROWS else np.sort(rng.choice(rows, IMPORTANCE_ROWS, replace=False))
    Xr, yr = X[rows], y[rows]
    from .features import feature_owners
    groups = feature_owners(list(f.table.columns), f.recipe)

    def score(Xs):
        if task == "regression":
            return -mean_absolute_error(yr, est.predict(Xs))
        p = _proba(est, Xs, classes)
        return roc_auc_score(yr, p[:, 1]) if len(classes) == 2 and len(set(yr)) == 2 else \
            balanced_accuracy_score(yr, pick(p, classes, prior))

    full = score(Xr)
    out = []
    for col, idx in groups.items():
        drops = []
        for _ in range(3):
            Xs = Xr.copy()
            perm = rng.permutation(len(Xr))
            Xs[:, idx] = Xr[perm][:, idx]             # the column's features shuffled together
            drops.append(full - score(Xs))
        out.append({"column": col, "drop": float(np.mean(drops)), "spread": float(np.std(drops))})
    for o in out:                                  # a drop within the shuffle's own wobble is not a driver
        o["clear"] = o["drop"] > max(0.0, 2 * o["spread"])
    total = sum(o["drop"] for o in out if o["clear"]) or 1.0
    for o in out:
        o["share"] = o["drop"] / total if o["clear"] else 0.0
    return sorted(out, key=lambda o: -o["drop"])


def _fmt(v, unit=None):
    if v is None:
        return "–"
    a = abs(v)
    if unit == "INR" and a >= 1e7:
        return f"₹{v / 1e7:,.2f} Cr"
    if unit == "INR" and a >= 1e5:
        return f"₹{v / 1e5:,.2f} L"
    s = f"{v:,.0f}" if a >= 100 else f"{v:,.2f}"
    return ("₹" + s) if unit == "INR" else s


def _headline(task, target, chosen, test, base, beats, amounts, unit) -> str:
    if task == "regression":
        mae, bmae = test["mae"]["value"], base["mae"]
        pct = test.get("pct", {}).get("value") if amounts else None
        line = f"On rows it never saw, the {chosen} is off by {_fmt(mae, unit)} on average"
        if pct is not None:
            line += f" (a typical miss of {pct:.0%})"
        return line + f", against {_fmt(bmae, unit)} for just guessing the average."
    ba, bba = test["balanced_accuracy"]["value"], base["balanced_accuracy"]
    return (f"On rows it never saw, the {chosen} gets {ba:.0%} right (balanced across the answers), "
            f"against {bba:.0%} for just guessing the most common answer.")


# ---------------------------------------------------------------- saving and predicting

def model_record(m: Modelled) -> dict:
    """What the model step found, as saved in model.json (the report reads the same record)."""
    return json.loads(json.dumps({
        "task": m.task, "target": m.target, "chosen": m.chosen, "headline": m.headline, "beats_baseline": m.beats_baseline,
        "leak": m.leak, "test": m.test, "baseline_test": m.baseline_test, "candidates": m.candidates,
        "importance": m.importance, "twins": m.twins, "notes": m.notes, "trained_on_rows": int(len(m.featured.train)),
        "held_out_rows": int(len(m.predictions)), "split": m.featured.split, "classes": m.classes,
        "unit": m.featured.cleaned.units.get(m.target), "rule": m.rule}, default=str))


def save_model(m: Modelled, folder) -> list[Path]:
    import joblib
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = [folder / "model.joblib", folder / "model.json", folder / "predictions.csv"]
    joblib.dump({"estimator": m.estimator, "classes": m.classes, "prior": m.prior, "task": m.task, "recipe": m.featured.recipe,
                 "target": m.target}, paths[0])
    paths[1].write_text(json.dumps(model_record(m), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    m.predictions.to_csv(paths[2], index=False)
    return paths


def predict(saved, frame: pd.DataFrame):
    """New rows (cleaned like the training table) -> predictions: the Part 4 recipe, then the model."""
    import joblib
    from .features import apply_recipe
    bundle = joblib.load(Path(saved) / "model.joblib") if not isinstance(saved, Modelled) else \
        {"estimator": saved.estimator, "classes": saved.classes, "prior": saved.prior, "task": saved.task,
         "recipe": saved.featured.recipe}
    X = apply_recipe(frame, bundle["recipe"]).to_numpy(dtype=float)
    if bundle["task"] == "classification" and bundle.get("prior"):
        return pick(_proba(bundle["estimator"], X, bundle["classes"]), bundle["classes"], np.asarray(bundle["prior"]))
    return bundle["estimator"].predict(X)
