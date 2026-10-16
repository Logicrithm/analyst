"""Part 6: review. A second pair of eyes on Parts 1-5 before anyone trusts the model.

    reviewed = review(path, answers={...})            # Parts 1-5 first, then this
    reviewed = review_modelled(modelled, explored)     # from a model already made (findings optional)

Each check says pass / caution / problem (or a note) in plain words, with what it measured and on how many
rows. Overall: any problem -> don't use yet; any caution -> use with care; else ready to use.
Review changes nothing. It reads the training rows and the held-out predictions Part 5 already scored once;
nothing is tuned on the held-out rows. Every bar below was written in DONE.md before building.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold

from . import explore_relations as rel
from .explore import meanings
from .model import SEED, _bootstrap, _fmt, _proba

SCHEMA_VERSION = 1
DRIFT_AUC = 0.70            # telling training rows from unseen rows this well: they differ
DRIFT_ROWS = 10_000
SHIFT_SHARE = 0.20           # a category's share moving this much between training and unseen rows
SHIFT_SPREAD = 0.5           # a number's median moving this share of its training IQR
GROUP_ROWS = 30             # a group needs this many unseen rows to be judged
GROUP_RATIO = 1.5
SKILL_GAP = 0.10            # classes: ranking skill in a group this far below the rest's
BOOT_GROUP = 400
GROW_SHARE, GROW_RATIO = 0.10, 2.0
CALIBRATION_GAP = 0.10
UNSTEADY = 0.25             # fold spread above this share of the gain over the baseline
FEW_TRAIN, FEW_TEST = 200, 50
DRIVER_SHARE = 0.15
LEVELS = ("pass", "note", "caution", "problem")
VERDICTS = {"problem": "don't use yet", "caution": "use with care"}
# A check that did not pass is titled by what is wrong, not by what was hoped for.
FLAGGED = {"guessing": "Not better than guessing", "leak": "Too good to be true", "drift": "Unseen rows differ from training",
           "groups": "A group where it does badly", "grows": "Bigger misses for bigger values",
           "impossible": "Impossible predictions", "chances": "Its chances are off", "steady": "An unsteady score",
           "rows": "Few rows", "simpler": "A simpler model does as well", "drivers": "Drivers and findings differ",
           "cleaning": "Cleaning left open questions"}


@dataclass
class Reviewed:
    verdict: str                                   # ready to use | use with care | don't use yet
    headline: str
    checks: list[dict]                             # id, title, level, says, numbers, chart
    target: str
    task: str
    modelled: object = field(default=None, repr=False)


def review(path, answers: dict | None = None) -> Reviewed:
    from .explore import explore_cleaned
    from .features import features_cleaned
    from .clean import clean
    from .model import model_featured
    cleaned = clean(path, answers=answers)
    return review_modelled(model_featured(features_cleaned(cleaned)), explore_cleaned(cleaned))


def _check(cid, title, level, says, **numbers) -> dict:
    chart = numbers.pop("chart", None)
    out = {"id": cid, "title": title, "level": level, "says": says, "numbers": numbers}
    if chart:
        out["chart"] = chart
    return out


# ---------------------------------------------------------------- what Part 5 already knows

def better_than_guessing(m, _):
    guess = "the average" if m.task == "regression" else "the most common answer"
    if m.beats_baseline:
        return _check("guessing", "Better than guessing", "pass", f"The model is clearly better than always guessing {guess}.")
    return _check("guessing", "Better than guessing", "problem",
                  f"The model is not clearly better than always guessing {guess}: these columns may not hold what "
                  "drives the outcome. Its predictions should not be used.")


def leak(m, _):
    left = [p["column"] for p in m.featured.plan if p.get("use") == "left out" and "leak" in str(p.get("why", ""))]
    if m.leak:
        return _check("leak", "Too good to be true", "caution",
                      f"The score on unseen rows is almost perfect ({m.leak}). Check that no column is recorded after "
                      "the outcome or computed from it.", left_out=left)
    if m.twins.get("without"):
        return _check("leak", "Too good to be true", "caution",
                      f"{m.twins['share']:.0%} of the unseen rows also appear among the training rows, which flatters "
                      "the score; the headline uses the rest. Removing repeated rows in Cleaning fixes it.", left_out=left)
    says = "Nothing looks too good to be true."
    if left:
        says += " Already left out as giving the answer away: " + ", ".join(left) + "."
    return _check("leak", "Too good to be true", "pass", says, left_out=left)


def few_rows(m, _):
    tr, te = len(m.featured.train), len(m.predictions)
    if tr < FEW_TRAIN or te < FEW_TEST:
        return _check("rows", "Enough rows", "caution",
                      f"Only {tr:,} rows to learn from and {te:,} to test on: the scores can move a lot with new data.",
                      train=tr, test=te)
    return _check("rows", "Enough rows", "pass", f"{tr:,} rows to learn from and {te:,} unseen rows to test on.",
                  train=tr, test=te)


def simpler_model(m, _):
    line = next((c for c in m.candidates if c["name"].startswith("straight-line")), None)
    best = next(c for c in m.candidates if c["name"] == m.chosen)
    if line is None or best is line or not m.beats_baseline:
        return _check("simpler", "A simpler model", "pass", "The chosen model is already the simplest that works.")
    low = best["ci"][0]
    if low is not None and line["score"] >= low:
        return _check("simpler", "A simpler model", "note",
                      f"A straight-line model does about as well as the {m.chosen} (within its range of scores). "
                      "It is easier to explain and has less to go wrong.", line=line["score"], chosen=best["score"])
    return _check("simpler", "A simpler model", "pass", f"The {m.chosen} is clearly better than a straight-line model.",
                  line=line["score"], chosen=best["score"])


def unsteady(m, _):
    best = next(c for c in m.candidates if c["name"] == m.chosen)
    base = m.candidates[0]
    gain = best["score"] - base["score"]
    spread = float(np.std(best["folds"]))
    if not m.beats_baseline or gain <= 0:
        return _check("steady", "Steady across samples", "pass", "Not judged: the model does not beat guessing.")
    # A note, not a caution: on small or noisy tables the score always moves between samples (a caution on 20%
    # of clean tables in the false-alarm study), and whether the gain is real is already settled by 'better
    # than guessing' (better in all 5 samples, or a paired interval above zero).
    if spread > UNSTEADY * gain:
        return _check("steady", "Steady across samples", "note",
                      f"Its score moved a lot between the 5 samples it was tested on (spread {spread / gain:.0%} of its "
                      "gain over guessing): expect a different score on new data.", spread=spread, gain=gain)
    return _check("steady", "Steady across samples", "pass",
                  "Its score was much the same on each of the 5 samples it was tested on.", spread=spread, gain=gain)


# ---------------------------------------------------------------- the unseen rows

def _matrix(m):
    return m.featured.table.to_numpy(dtype=float)


def _feature_groups(f, skip=()):
    """Owner column -> positions of its features in the table."""
    names = list(f.table.columns)
    out = {}
    for c in f.recipe["columns"]:
        if c["column"] in skip:
            continue
        idx = [j for j, n in enumerate(names) if n == c["name"] or n.startswith(c["name"] + "_")]
        if idx:
            out[c["column"]] = idx
    return out


def drift(m, _):
    f = m.featured
    by_time = bool(f.split and f.split.get("method") == "by time")
    groups = _feature_groups(f, skip={f.split["column"]} if by_time else ())
    idx = sorted(j for g in groups.values() for j in g)
    title = "Unseen rows look like the training rows"
    if not idx:
        return _check("drift", title, "pass", "Nothing to compare: the only columns describe time itself.")
    X = _matrix(m)[:, idx]
    rows = np.concatenate([f.train, f.test])
    unseen = np.concatenate([np.zeros(len(f.train)), np.ones(len(f.test))])
    rng = np.random.default_rng(SEED)
    if len(rows) > DRIFT_ROWS:
        pick = np.sort(rng.choice(len(rows), DRIFT_ROWS, replace=False))
        rows, unseen = rows[pick], unseen[pick]
    Xr = X[rows]
    score = np.zeros(len(rows))
    for tr, va in StratifiedKFold(5, shuffle=True, random_state=SEED).split(Xr, unseen):
        est = HistGradientBoostingClassifier(max_iter=100, random_state=SEED).fit(Xr[tr], unseen[tr])
        score[va] = est.predict_proba(Xr[va])[:, 1]
    auc = float(roc_auc_score(unseen, score))
    ci = _bootstrap(unseen, score, lambda a, b: roc_auc_score(a, b) if len(set(a)) == 2 else None, rng)
    # which columns differ most: each column's own power to tell the two apart
    pos = {j: k for k, j in enumerate(idx)}
    apart = []
    for col, g in groups.items():
        best = 0.5
        for j in g:
            v = Xr[:, pos[j]]
            if np.nanstd(v) > 0:
                a = roc_auc_score(unseen, np.nan_to_num(v))
                best = max(best, a, 1 - a)
        apart.append({"column": col, "auc": round(float(best), 4)})
    apart = sorted(apart, key=lambda a: -a["auc"])
    named = [a["column"] for a in apart[:3] if a["auc"] >= 0.6]
    shifts = column_shifts(f, list(groups))
    nums = dict(auc=auc, ci=ci, columns=apart[:5], by_time=by_time, shifts=shifts)
    together = auc > DRIFT_AUC and ci[0] is not None and ci[0] > DRIFT_AUC
    if together or shifts:
        when = "Later rows differ from earlier ones" if by_time else "The unseen rows differ from the training rows"
        said = "; ".join(x["says"] for x in shifts[:3])
        if together:
            says = (f"{when}: a model can tell them apart {auc:.0%} of the time (50% = no difference)"
                    + (", mostly by " + ", ".join(named) if named else "") + "." + (f" {said}." if said else ""))
        else:
            says = f"{when}: {said}."
        return _check("drift", title, "caution", says + " The score may not hold on new data.", **nums)
    return _check("drift", title, "pass",
                  f"The unseen rows look like the training rows (told apart {auc:.0%} of the time; 50% = no difference).",
                  **nums)


def column_shifts(f, columns) -> list[dict]:
    """One column at a time, in its own values: a category whose share moves by SHIFT_SHARE or more, or a number
    whose median moves by SHIFT_SPREAD of its training IQR or more; each also clearly more than chance (5% false
    discovery rate across the columns). A single yes/no column can move a lot and still be hard to tell apart
    row by row, which is why the model-based check alone missed it."""
    frame = f.cleaned.frame.reset_index(drop=True)
    kinds = {c["column"]: c["step"]["kind"] for c in f.recipe["columns"]}
    found = []
    for col in columns:
        if kinds.get(col) in ("onehot", "frequency", "yesno"):
            lab = rel.labels(frame[col])
            a, b = lab.iloc[f.train].dropna(), lab.iloc[f.test].dropna()
            if len(a) < GROUP_ROWS or len(b) < GROUP_ROWS:
                continue
            pa, pb = a.value_counts(normalize=True), b.value_counts(normalize=True)
            best = None
            for level in set(pa.index) | set(pb.index):
                x, y = float(pa.get(level, 0.0)), float(pb.get(level, 0.0))
                if best is None or abs(y - x) > abs(best[2] - best[1]):
                    best = (level, x, y)
            level, x, y = best
            pool = (x * len(a) + y * len(b)) / (len(a) + len(b))
            se = np.sqrt(max(pool * (1 - pool), 1e-12) * (1 / len(a) + 1 / len(b)))
            pval = float(2 * stats.norm.sf(abs(y - x) / se))
            if abs(y - x) >= SHIFT_SHARE:
                found.append({"column": col, "p": pval, "size": abs(y - x),
                              "says": f"{col} = {level} went from {x:.0%} of the rows to {y:.0%}"})
        elif kinds.get(col) == "number":
            v = rel.numbers(frame[col])
            a, b = v[f.train], v[f.test]
            a, b = a[~np.isnan(a)], b[~np.isnan(b)]
            if len(a) < GROUP_ROWS or len(b) < GROUP_ROWS:
                continue
            iqr = float(np.subtract(*np.percentile(a, [75, 25])))
            if iqr <= 0:
                continue
            move = (float(np.median(b)) - float(np.median(a))) / iqr
            pval = float(stats.mannwhitneyu(a, b, alternative="two-sided").pvalue)
            if abs(move) >= SHIFT_SPREAD:
                found.append({"column": col, "p": pval, "size": abs(move),
                              "says": f"the typical {col} went from {_fmt(np.median(a))} to {_fmt(np.median(b))}"})
    if not found:
        return []
    for x, q in zip(found, rel.benjamini_hochberg([x["p"] for x in found])):
        x["q"] = q
    return sorted([x for x in found if x["q"] <= rel.ALPHA], key=lambda x: -x["size"])


def _spread(v):
    """How much values vary: the median distance from the median, scaled to match a standard deviation."""
    v = v[~np.isnan(v)]
    return float(1.4826 * np.median(np.abs(v - np.median(v)))) if v.size >= 10 else 0.0


def _skill(y, proba, classes):
    """Ranking skill (AUC) within some rows: can the model still tell the answers apart there?"""
    try:
        if len(classes) == 2:                       # rank formula: the same as roc_auc_score, many times faster
            pos = y == classes[1]
            k, n = int(pos.sum()), len(y)
            if k == 0 or k == n:
                return None
            r = stats.rankdata(proba[:, 1])
            return float((r[pos].sum() - k * (k + 1) / 2) / (k * (n - k)))
        return float(roc_auc_score(y, proba, multi_class="ovr", labels=classes))
    except ValueError:
        return None


def _category_columns(m):
    """Each category column's labels on every row of the cleaned table."""
    frame = m.featured.cleaned.frame.reset_index(drop=True)
    for c in m.featured.recipe["columns"]:
        if c["step"]["kind"] in ("onehot", "frequency", "yesno"):
            yield c["column"], rel.labels(frame[c["column"]]).to_numpy(dtype=object)


def _groups(vals, keep=None):
    """Groups big enough to judge among these rows (keep: rows that may be compared at all)."""
    keep = np.ones(len(vals), dtype=bool) if keep is None else keep
    for g in pd.unique(vals[pd.notna(vals) & keep]):
        inside = (vals == g) & keep
        if inside.sum() >= GROUP_ROWS and (keep & ~inside).sum() >= GROUP_ROWS:
            yield str(g), inside


def _group_tests(m):
    """Regression: each unseen row's miss divided by how much the outcome varies within its own group (from the
    training rows): is the model worse at telling rows apart inside this group than inside the others? For
    amounts, also the miss as a share of the value, and a group is weak only if it is weak both ways: a dearer
    group has bigger rupee misses and a cheaper one bigger percentage misses, and neither is a weak spot.
    Rank test, ratio of medians.
    Classes: a group whose answers sit nearer 50/50 always has more wrong picks, so that is not judged;
    instead, can the model still tell the answers apart within the group (ranking skill, bootstrap)?"""
    tests = []
    p, f = m.predictions, m.featured
    rows = p["row"].to_numpy()
    if m.task == "regression":
        miss = np.abs(p["predicted"].to_numpy(dtype=float) - p["actual"].to_numpy(dtype=float))
        y_all = rel.numbers(f.target.reset_index(drop=True))
        train = np.asarray(f.train)
        actual = p["actual"].to_numpy(dtype=float)
        # Amounts: a group can look worse in rupees because it is dearer, or as a share because it is cheaper.
        amounts = bool(np.nanmin(y_all[train]) >= 0 and (actual > 0).all())
        share = miss / np.where(actual > 0, actual, 1)
        for col, labels in _category_columns(m):
            spread = {g: _spread(y_all[train][labels[train] == g]) for g in pd.unique(labels[rows][pd.notna(labels[rows])])}
            vals = labels[rows]
            own = np.array([spread.get(v, 0.0) if pd.notna(v) else 0.0 for v in vals])
            usable = own > 0
            rel_miss = np.where(usable, miss / np.where(usable, own, 1), np.nan)
            for g, inside in _groups(vals, usable):
                a, b = rel_miss[inside], rel_miss[usable & ~inside]
                ratio = float(np.median(a) / max(np.median(b), 1e-12))
                pval = float(stats.mannwhitneyu(a, b, alternative="greater").pvalue)
                if amounts:                           # also as a share of the value: weak only if weak both ways
                    sa, sb = share[inside], share[usable & ~inside]
                    ratio = min(ratio, float(np.median(sa) / max(np.median(sb), 1e-12)))
                    pval = max(pval, float(stats.mannwhitneyu(sa, sb, alternative="greater").pvalue))
                tests.append({"column": col, "group": g, "rows": int(inside.sum()), "value": float(np.median(a)),
                              "rest": float(np.median(b)), "ratio": ratio, "p": pval, "weak_enough": ratio >= GROUP_RATIO})
        return tests, "spread"
    proba = _proba(m.estimator, _matrix(m)[rows], m.classes)
    y = p["actual"].to_numpy(dtype=object)
    rng = np.random.default_rng(SEED)
    for col, labels in _category_columns(m):
        for g, inside in _groups(labels[rows]):
            if min(min((y[inside] == c).sum(), (y[~inside] == c).sum()) for c in m.classes) < 10:
                continue                                      # too few of some answer to judge skill
            gi, ri = np.flatnonzero(inside), np.flatnonzero(~inside)
            a, b = _skill(y[gi], proba[gi], m.classes), _skill(y[ri], proba[ri], m.classes)
            if a is None or b is None:
                continue
            worse = 0
            for _ in range(BOOT_GROUP):
                x1, x2 = rng.choice(gi, gi.size), rng.choice(ri, ri.size)
                s1, s2 = _skill(y[x1], proba[x1], m.classes), _skill(y[x2], proba[x2], m.classes)
                worse += s1 is None or s2 is None or s1 >= s2
            tests.append({"column": col, "group": g, "rows": int(inside.sum()), "value": a, "rest": b, "ratio": None,
                          "p": (worse + 1) / (BOOT_GROUP + 1), "weak_enough": b - a >= SKILL_GAP})
    return tests, "skill"


def weak_spots(m, _):
    title = "No group where it fails"
    tests, how = _group_tests(m)
    if not tests:
        return _check("groups", title, "pass", "No category column has groups big enough to compare.", tested=0)
    for t, q in zip(tests, rel.benjamini_hochberg([t["p"] for t in tests])):   # many groups: false discovery rate 5%
        t["q"] = q
    weak = [t for t in tests if t["q"] <= rel.ALPHA and t["weak_enough"]]
    gap = (lambda t: t["ratio"]) if how != "skill" else (lambda t: t["rest"] - t["value"])
    weak.sort(key=lambda t: -gap(t))
    worst_col = (weak[0] if weak else max(tests, key=gap))["column"]
    chart = {"column": worst_col, "how": how,
             "groups": [{"group": t["group"], "rows": t["rows"], "error": t["value"]} for t in tests if t["column"] == worst_col]}
    if weak and how == "skill":
        named = "; ".join(f"{t['column']} = {t['group']} (ranking skill {t['value']:.2f} against {t['rest']:.2f} for the "
                          f"rest, {t['rows']} rows)" for t in weak[:3])
        return _check("groups", title, "caution", f"The model can hardly tell the answers apart for: {named}. "
                      "Treat its predictions there with extra care.", tested=len(tests), weak=weak, chart=chart)
    if weak:
        named = "; ".join(f"{t['column']} = {t['group']} ({t['ratio']:.1f}x the miss elsewhere, allowing for each "
                          f"group's own scale; {t['rows']} rows)" for t in weak[:3])
        return _check("groups", title, "caution", f"The model is clearly worse for: {named}. Treat its predictions "
                      "there with extra care.", tested=len(tests), weak=weak, chart=chart)
    return _check("groups", title, "pass", f"No group is clearly worse than the rest ({len(tests)} groups compared).",
                  tested=len(tests), chart=chart)


def error_grows(m, _):
    title = "Misses the same size everywhere"
    if m.task != "regression":
        return None
    p = m.predictions
    y, pred = p["actual"].to_numpy(dtype=float), p["predicted"].to_numpy(dtype=float)
    err = np.abs(pred - y)
    cut = np.quantile(pred, 1 - GROW_SHARE)
    top = pred >= cut
    if top.sum() < GROUP_ROWS:
        return _check("grows", title, "pass", "Too few unseen rows to compare the highest predictions.")
    ratio = float(err[top].mean() / max(err[~top].mean(), 1e-12))
    pval = float(stats.mannwhitneyu(err[top], err[~top], alternative="greater").pvalue)
    unit = m.featured.cleaned.units.get(m.target)
    nums = dict(ratio=ratio, p=pval, above=float(cut), top=float(err[top].mean()), rest=float(err[~top].mean()))
    if ratio >= GROW_RATIO and pval < 0.01:
        share = ""
        if (y > 0).all():
            share = (f" As a share of the value: {np.median(err[top] / y[top]):.0%} against "
                     f"{np.median(err[~top] / y[~top]):.0%}.")
        return _check("grows", title, "caution",
                      f"For the highest 10% of predictions (above {_fmt(cut, unit)}), misses are {ratio:.1f}x larger "
                      f"({_fmt(err[top].mean(), unit)} against {_fmt(err[~top].mean(), unit)})." + share, **nums)
    return _check("grows", title, "pass", f"Misses for the highest predictions are about the same size ({ratio:.1f}x).",
                  **nums)


def impossible(m, _):
    title = "No impossible predictions"
    if m.task != "regression":
        return None
    f = m.featured
    train_y = rel.numbers(f.target.reset_index(drop=True))[f.train]
    train_y = train_y[~np.isnan(train_y)]
    pred = m.predictions["predicted"].to_numpy(dtype=float)
    meaning = meanings(f.cleaned).get(m.target)
    bad, what = np.zeros(len(pred), dtype=bool), ""
    if train_y.min() >= 0:
        bad |= pred < 0
        what = "below zero"
    if meaning == "percentage" and train_y.max() <= 100 and train_y.min() >= 0:
        bad |= pred > 100
        what = "outside 0-100%"
    if not what:
        return _check("impossible", title, "pass", "The outcome can be negative, so no prediction is impossible.")
    if bad.any():
        return _check("impossible", title, "caution",
                      f"{bad.sum():,} of {len(pred):,} unseen rows got a prediction {what}, which can't happen. "
                      "Those predictions need a floor before use.", count=int(bad.sum()), rows=len(pred))
    return _check("impossible", title, "pass", f"No prediction is {what}.", count=0, rows=len(pred))


def calibration(m, _):
    title = "Its chances match what happened"
    if m.task != "classification" or len(m.classes) != 2:
        return None
    p = m.predictions
    chance = p[f"chance_{m.classes[1]}"].to_numpy(dtype=float)
    hit = (p["actual"] == m.classes[1]).to_numpy(dtype=float)
    if len(chance) < 100:
        return _check("chances", title, "pass", "Too few unseen rows to judge its chances.")
    order = np.argsort(chance, kind="stable")
    bins = np.array_split(order, 10)                    # ten groups of equal size, lowest chances first
    said = np.array([chance[b].mean() for b in bins])
    seen = np.array([hit[b].mean() for b in bins])
    sizes = np.array([len(b) for b in bins])
    gap = float(np.sum(sizes * np.abs(said - seen)) / sizes.sum())
    var = sizes * said * (1 - said)
    hl = float(np.sum((sizes * seen - sizes * said) ** 2 / np.maximum(var, 1e-9)))     # Hosmer-Lemeshow
    pval = float(stats.chi2.sf(hl, 8))
    chart = {"said": said.round(4).tolist(), "seen": seen.round(4).tolist(), "rows": sizes.tolist(), "label": m.classes[1]}
    nums = dict(gap=gap, p=pval, chart=chart)
    if gap > CALIBRATION_GAP and pval < 0.01:
        high = "too high" if np.sum(sizes * (said - seen)) > 0 else "too low"
        return _check("chances", title, "caution",
                      f"When it gives a chance of '{m.classes[1]}', it is off by {gap:.0%} on average (its chances are "
                      f"{high}). Its yes/no picks may still be right; don't read its percentages as real chances.", **nums)
    return _check("chances", title, "pass", f"Its chances match what happened (off by {gap:.0%} on average).", **nums)


# ---------------------------------------------------------------- the other parts

def drivers_agree(m, explored):
    title = "Drivers agree with the findings"
    if explored is None or not m.importance:
        return None
    with_target = {}
    for fd in explored.findings:
        if m.target in fd["columns"] and len(fd["columns"]) == 2 and fd["kind"] not in ("missing_with",):
            other = [c for c in fd["columns"] if c != m.target][0]
            with_target[other] = with_target.get(other, False) or bool(fd["reported"])
    share = {i["column"]: i["share"] for i in m.importance}
    found_unused = [c for c, rep in with_target.items() if rep and c in share and share[c] == 0]
    used_unfound = [c for c, s in share.items() if s >= DRIVER_SHARE and c in with_target and not with_target[c]]
    if not found_unused and not used_unfound:
        return _check("drivers", title, "pass", "What drives the model matches what the findings showed.")
    parts = []
    if found_unused:
        parts.append("the findings link " + ", ".join(found_unused) + " to the outcome, but the model barely uses "
                     + ("it" if len(found_unused) == 1 else "them") + " (other columns may carry the same information)")
    if used_unfound:
        parts.append("the model leans on " + ", ".join(used_unfound) + ", which showed no clear link on its own "
                     "(it may matter only together with other columns)")
    says = "; ".join(parts) + "."
    return _check("drivers", title, "note", says[0].upper() + says[1:],
                  found_unused=found_unused, used_unfound=used_unfound)


def cleaning_left(m, _):
    c = m.featured.cleaned
    open_ = sum(1 for p in c.proposals if not p.get("applied"))
    flagged = sum(1 for x in c.flags if x.get("column") == m.target)
    if not open_ and not flagged:
        return _check("cleaning", "Cleaning left nothing unsure", "pass", "Cleaning left no open questions.")
    parts = []
    if open_:
        parts.append(f"{open_:,} suggested fixes were not applied")
    if flagged:
        parts.append(f"{flagged:,} values of '{m.target}' were flagged as unusual")
    return _check("cleaning", "Cleaning left nothing unsure", "note",
                  "; ".join(parts).capitalize() + ": see the Cleaning step if the model looks off.",
                  open=open_, target_flags=flagged)


CHECKS = [better_than_guessing, leak, drift, weak_spots, error_grows, impossible, calibration, unsteady,
          simpler_model, few_rows, drivers_agree, cleaning_left]


def review_modelled(m, explored=None) -> Reviewed:
    checks = [c for c in (fn(m, explored) for fn in CHECKS) if c is not None]
    for c in checks:
        if c["level"] != "pass" and c["id"] in FLAGGED:
            c["title"] = FLAGGED[c["id"]]
    worst = max((c["level"] for c in checks), key=LEVELS.index)
    verdict = VERDICTS.get(worst, "ready to use")
    order = sorted(checks, key=lambda c: -LEVELS.index(c["level"]))
    flagged = [c["title"].lower() for c in order if c["level"] in ("problem", "caution")]
    # The verdict is shown on its own; the headline says why.
    headline = {"ready to use": f"No problems found in {len(checks)} checks.",
                "use with care": "Look at: " + "; ".join(flagged[:3]) + ".",
                "don't use yet": "Failed: " + "; ".join(flagged[:3]) + "."}[verdict]
    return Reviewed(verdict=verdict, headline=headline, checks=order, target=m.target, task=m.task, modelled=m)


def summary(r: Reviewed) -> dict:
    return {"schema_version": SCHEMA_VERSION, "verdict": r.verdict, "headline": r.headline, "target": r.target,
            "task": r.task, "checks": r.checks}


def save_review(r: Reviewed, folder) -> Path:
    path = Path(folder) / "review.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary(r), indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    return path
