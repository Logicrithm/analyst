"""Our Part 5 against FLAML (a standard automatic model search), on the same rows, the same features, the same
measure. The rules are in DONE.md ('Comparison with a standard tool: FLAML'), written before the first run.

    python tools/compare_flaml.py [dev] [titanic] [property]      (default: all three)

For each file: Parts 1, 2 and 4 once; then our model step (timed); then FLAML, given about the same time, choosing
by 5-fold cross-validation on the training rows only. Both are scored once on the same held-out rows. A paired
bootstrap of the difference says whether a gap is real. Results: results/compare_flaml.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst import explore_relations as rel  # noqa: E402
from analyst.features import features  # noqa: E402
from analyst.model import SEED, _proba, model_featured, outcome, pick, shares  # noqa: E402

BOOT = 1000
MIN_SECONDS = 60
GAP_ERROR, GAP_AUC = 0.05, 0.01
OUT = ROOT / "results" / "compare_flaml.json"


def jobs(which):
    out = []
    if "dev" in which:
        for p in sorted((ROOT / "testdata" / "models" / "expected").glob("m0*.json")):
            k = json.loads(p.read_text(encoding="utf-8"))
            out.append((k["name"], ROOT / "testdata" / "models" / "files" / k["file"], k["answers"]))
    if "titanic" in which:
        out.append(("titanic", ROOT / "external" / "real" / "titanic_train.csv",
                    {"goal": "Predict Survived", "target": "Survived", "analysis_type": "predictive", "pii": "keep"}))
    if "property" in which:
        out.append(("property", ROOT / "output" / "uploads" / "house_prices.csv",
                    {"goal": "What drives the price of a flat?", "target": "Amount(in rupees)",
                     "analysis_type": "predictive", "pii": "keep"}))
    return out


def _auc(y_pos, score):
    k, n = int(y_pos.sum()), len(y_pos)
    if k in (0, n):
        return None
    r = stats.rankdata(score)
    return float((r[y_pos].sum() - k * (k + 1) / 2) / (k * (n - k)))


def scores(task, y, pred, proba, classes, prior):
    if task == "regression":
        miss = np.abs(pred - y)
        out = {"mae": float(miss.mean()), "r2": float(1 - np.sum((pred - y) ** 2) / np.sum((y - y.mean()) ** 2))}
        if (y > 0).all():
            out["pct"] = float(np.median(miss / y))
        return out
    picks = pick(proba, classes, prior)
    recalls = [np.mean(picks[y == c] == c) for c in classes if (y == c).any()]
    out = {"balanced_accuracy": float(np.mean(recalls))}
    if len(classes) == 2:
        out["auc"] = _auc(y == classes[1], proba[:, 1])
    return out


def paired(task, y, ours, theirs, classes, rng):
    """Bootstrap of ours minus theirs on the same resampled rows: MAE (regression) or AUC (two classes)."""
    n, diffs = len(y), []
    for _ in range(BOOT):
        i = rng.integers(0, n, n)
        if task == "regression":
            diffs.append(np.abs(ours[i] - y[i]).mean() - np.abs(theirs[i] - y[i]).mean())
        else:
            a, b = _auc(y[i] == classes[1], ours[i][:, 1]), _auc(y[i] == classes[1], theirs[i][:, 1])
            if a is not None and b is not None:
                diffs.append(a - b)
    return [float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))]


def compare(name, path, answers):
    from flaml import AutoML
    t = time.time()
    f = features(path, answers=answers)
    prep = time.time() - t
    t = time.time()
    m = model_featured(f)
    ours_seconds = time.time() - t
    task = m.task
    X_all = f.table.to_numpy(dtype=float)
    y_all, has = outcome(f, task)
    train = np.array([i for i in f.train if has[i]])
    test = m.predictions["row"].to_numpy()
    classes = m.classes
    prior = shares(y_all[train], classes) if classes else None
    by_time = bool(f.split and f.split.get("method") == "by time")
    order = train
    if by_time:                                    # FLAML's time split wants the rows in time order
        tcol = rel.as_time(f.cleaned.frame.reset_index(drop=True)[f.split["column"]])
        order = train[np.argsort(tcol.iloc[train].to_numpy(), kind="stable")]
    budget = max(MIN_SECONDS, int(round(ours_seconds)))
    automl = AutoML()
    t = time.time()
    automl.fit(X_all[order], y_all[order], task=task, metric="mae" if task == "regression" else "roc_auc" if len(classes or []) == 2
               else "macro_f1", time_budget=budget, eval_method="cv", n_splits=5, seed=SEED, verbose=0,
               split_type="time" if by_time else "auto")
    flaml_seconds = time.time() - t
    y = y_all[test]
    if task == "regression":
        ours_pred = m.predictions["predicted"].to_numpy(dtype=float)
        theirs_pred = automl.predict(X_all[test]).astype(float)
        ours_s = scores(task, y.astype(float), ours_pred, None, None, None)
        theirs_s = scores(task, y.astype(float), theirs_pred, None, None, None)
        ci = paired(task, y.astype(float), ours_pred, theirs_pred, None, np.random.default_rng(SEED))
        lower = (ours_s["mae"] - theirs_s["mae"]) / ours_s["mae"]           # share of our error FLAML removes
        worth = lower >= GAP_ERROR and ci[0] > 0
        gap = {"flaml_lower_error_by": lower, "mae_difference_ci": ci}
    else:
        ours_p = _proba(m.estimator, X_all[test], classes)
        tp = automl.predict_proba(X_all[test])
        have = [str(c) for c in automl.classes_]
        theirs_p = np.column_stack([tp[:, have.index(c)] if c in have else np.zeros(len(test)) for c in classes])
        ours_s = scores(task, y, None, ours_p, classes, prior)
        theirs_s = scores(task, y, None, theirs_p, classes, prior)
        if len(classes) == 2:
            ci = paired(task, y, ours_p, theirs_p, classes, np.random.default_rng(SEED))
            higher = theirs_s["auc"] - ours_s["auc"]
            worth = higher >= GAP_AUC and ci[1] < 0
            gap = {"flaml_higher_auc_by": higher, "auc_difference_ci": ci}
        else:
            higher = theirs_s["balanced_accuracy"] - ours_s["balanced_accuracy"]
            worth, gap = higher >= GAP_AUC, {"flaml_higher_balanced_accuracy_by": higher}
    best = automl.best_config or {}
    return {"name": name, "task": task, "rows": {"train": int(len(train)), "test": int(len(test))},
            "ours": {"chosen": m.chosen, "seconds": round(ours_seconds, 1), "test": ours_s},
            "flaml": {"chosen": automl.best_estimator, "settings": {k: (round(v, 6) if isinstance(v, float) else v)
                                                                    for k, v in best.items()},
                      "seconds": round(flaml_seconds, 1), "budget": budget, "test": theirs_s},
            "gap": gap, "verdict": "a gap worth closing" if worth else "ours holds up",
            "prep_seconds": round(prep, 1)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    which = set(sys.argv[1:]) or {"dev", "titanic", "property"}
    results = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for name, path, answers in jobs(which):
        r = compare(name, path, answers)
        results[name] = r
        OUT.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        o, t = r["ours"]["test"], r["flaml"]["test"]
        nums = lambda s: ", ".join(f"{k} {v:.4g}" for k, v in s.items() if v is not None)   # noqa: E731
        print(f"\n== {name} ({r['task']}, {r['rows']['train']:,} train / {r['rows']['test']:,} unseen)", flush=True)
        print(f"   ours : {r['ours']['chosen']} ({r['ours']['seconds']} s): {nums(o)}")
        print(f"   FLAML: {r['flaml']['chosen']} ({r['flaml']['seconds']} s of {r['flaml']['budget']}): {nums(t)}")
        print(f"   {r['verdict'].upper()}  {r['gap']}")
        print(f"   FLAML settings: {r['flaml']['settings']}", flush=True)


if __name__ == "__main__":
    main()
