"""Part 3: exploration.

    explored = explore(path, answers={...})      # Parts 1 and 2 first (no judgement fix applied), then this
    explored = explore_cleaned(cleaned)          # from a cleaning already made

1. Profile every column (explore_profile).
2. Decide the plan from the goal and the column types, before any result is seen (plan_for).
3. Run every comparison in the plan; hold the false discovery rate at 5% across all of them
   (explore_relations).
4. Check each candidate: ranks agree, it survives without the extreme 1%, no reversal inside another
   column's groups, no third column that explains it away, small groups labelled.
5. Say what was found in plain words, ranked by how much it matters to the goal.

tools/grade.py --suite explore measures it against tables with planted findings and traps.
"""
from __future__ import annotations

import hashlib
import itertools
import math
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import explore_relations as rel
from .numfmt import indian, share
from .explore_profile import profile_table
from .meaning import header_words
from .table import _EXPERIMENT_WORDS

SPLIT_FRACTION = 0.2              # predictive goals: the last 20% (in time) or a random 20% is kept unseen
CURRENCY = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


@dataclass
class Explored:
    profile: dict = field(default_factory=dict)          # column -> summary numbers
    findings: list[dict] = field(default_factory=list)   # every relationship looked at, reported or held back
    plan: list[dict] = field(default_factory=list)       # what was run and why, decided before results
    split: dict | None = None                             # predictive goals: which rows were explored
    roles: dict = field(default_factory=dict)             # column -> num | cat | bool | time (the rest left out)
    goal: dict = field(default_factory=dict)              # the goal, its type, the target
    tests: int = 0                                        # how many tests the false discovery rate covers
    rows: object = field(default=None, repr=False)       # the rows explored (predictive goals: the training part)
    cleaned: object = field(default=None, repr=False)    # Part 2's result the exploration started from


def explore(path, answers: dict | None = None) -> Explored:
    from .clean import clean
    return explore_cleaned(clean(path, answers=answers))


def meanings(cleaned) -> dict:
    """Part 1's meaning of each clean column (a reshaped 'value' column takes its period columns')."""
    by_name = {c["name"]: c["meaning"] for c in cleaned.intake["columns"]}
    out = {}
    for col, src in cleaned.names.items():
        src = src[0] if isinstance(src, list) else src
        out[col] = by_name.get(src)
    return out


# ---------------------------------------------------------------- the plan (decided before results)

def _clean_name(cleaned, file_name):
    if file_name is None:
        return None
    for col, src in cleaned.names.items():
        if src == file_name or (isinstance(src, list) and file_name in src):
            return col
    return file_name if file_name in cleaned.frame.columns else None


def _variant(frame, roles):
    """The column that assigned rows to groups in an experiment (Part 1's rule)."""
    for col, role in roles.items():
        if role not in ("cat", "bool"):
            continue
        values = {str(v).strip().lower() for v in frame[col].dropna().unique()}
        if len(values) <= 5 and (header_words(col) & _EXPERIMENT_WORDS or "control" in values):
            return col
    return None


def _pair_kind(ra, rb):
    if ra == rb == "num":
        return "correlation"
    if {ra, rb} <= {"cat", "bool"}:
        return "association"
    if "num" in (ra, rb) and ({ra, rb} & {"cat", "bool"}):
        return "group_difference"
    return None


def _ordered(kind, a, b, roles, target):
    """group_difference: [group, number]; association: the target last, so it reads as the outcome."""
    if kind == "group_difference":
        return [a, b] if roles[a] != "num" else [b, a]
    if kind == "association" and (a == target or (roles[a] == "bool" and roles[b] != "bool" and b != target)):
        return [b, a]
    return [a, b]


def plan_for(frame, roles, goal_type, target, time_col, variant) -> list[dict]:
    plan = []
    usable = [c for c in roles if roles[c] != "time"]
    effect_why = "a randomised experiment: the difference between its groups is the effect"
    if variant:
        outcomes = [target] if target in usable and target != variant else \
                   [y for y in usable if y != variant and roles[y] in ("num", "bool")]
        plan += [{"kind": "experiment_effect", "columns": [variant, y], "why": effect_why} for y in outcomes]
    done = {tuple(sorted(p["columns"])) for p in plan}
    focused = goal_type in ("predictive", "prescriptive") and target in usable
    for a, b in itertools.combinations(usable, 2):
        if (focused and target not in (a, b)) or tuple(sorted((a, b))) in done:
            continue
        kind = _pair_kind(roles[a], roles[b])
        if kind:
            plan.append({"kind": kind, "columns": _ordered(kind, a, b, roles, target),
                         "why": f"every pair with the target ({target})" if focused else "every pair of usable columns"})
    if time_col:
        for y in usable:
            if roles[y] == "num" and (not focused or y == target):
                plan.append({"kind": "seasonal", "columns": [time_col, y], "why": "a time column: is there a yearly cycle?"})
                plan.append({"kind": "trend", "columns": [time_col, y], "why": "a time column: does it rise or fall?"})
    groups = [c for c in usable if roles[c] in ("cat", "bool")]
    for c in frame.columns:
        if 0.01 <= frame[c].isna().mean() <= 0.99:
            plan += [{"kind": "missing_with", "columns": [c, g], "why": f"{c} has gaps: do they go with a group?"}
                     for g in groups if g != c]
    return plan


def _imbalance(frame, variant, roles, target) -> str | None:
    """A randomised experiment's groups look alike on everything recorded before the outcome. A clear
    difference (p < 0.01 and at least a small effect) means they were not assigned at random."""
    for col, role in roles.items():
        if col in (variant, target) or role == "time":
            continue
        if role == "num":
            res = rel.group_difference(rel.labels(frame[variant]), rel.numbers(frame[col]))
            big = res and abs(res["effect"]["value"]) >= rel.MIN_EFFECT[res["effect"]["name"]]
        else:
            res = rel.association(rel.labels(frame[variant]), rel.labels(frame[col]))
            big = res and res["effect"]["value"] >= rel.MIN_EFFECT["V"]
        if res and big and res["p"] < 0.01:
            return (f"{variant}'s groups differ in {col} (p = {res['p']:.1g}), so they were not assigned at random; "
                    "its comparisons are treated as observations, not as an experiment")
    return None


NEAR_COPY_MIN = 0.005      # near-copies on fewer rows than this share are left to chance
NEAR_COPY_MAX = 0.01       # one 'copy' group bigger than this share: the columns are too coarse to call rows copies


def near_copies(frame) -> np.ndarray | None:
    """A group label per row: rows equal in every column except free text and ids are one group. The same listing
    posted twice with new wording is one group, so a random split cannot put one copy in training and the other
    in the test rows. Measured numbers (with decimals) always count: two rows with the same 1043.7 are copies,
    two rows with only the same category are not. None when there are too few, or when the groups are so big
    that the columns left are too coarse to say 'copy'."""
    n = len(frame)
    if n < 50:
        return None
    keep = []
    for c in frame.columns:
        s = frame[c]
        unique = s.nunique(dropna=True) >= 0.9 * n
        numeric = pd.api.types.is_numeric_dtype(s) or str(s.dtype) in ("Int64", "Float64")
        if unique and not (numeric and str(s.dtype).lower().startswith("float")):
            continue                                   # free text or an id: says which row, not what it is
        keep.append(c)
    if not keep:
        return None
    key = pd.util.hash_pandas_object(frame[keep].astype(str), index=False).to_numpy()
    _, inverse, counts = np.unique(key, return_inverse=True, return_counts=True)
    if (counts[inverse] > 1).sum() < NEAR_COPY_MIN * n or counts.max() > NEAR_COPY_MAX * n:
        return None
    return inverse


def make_split(frame, time_col) -> tuple[np.ndarray, dict]:
    """Rows to explore, and the record Part 5 needs to rebuild the same split."""
    n = len(frame)
    if time_col:
        order = np.argsort(rel.as_time(frame[time_col]).to_numpy(), kind="stable")
        cut = int(round(n * (1 - SPLIT_FRACTION)))
        train, test = np.sort(order[:cut]), np.sort(order[cut:])
        how = {"method": "by time", "column": time_col}
    else:
        rng = np.random.default_rng(rel.SEED)
        groups = near_copies(frame)
        if groups is None:
            test = np.sort(rng.choice(n, size=int(round(n * SPLIT_FRACTION)), replace=False))
            how = {"method": "random", "seed": rel.SEED}
        else:                                  # whole groups of near-copies go to one side, never both
            keys, inverse, sizes = np.unique(groups, return_inverse=True, return_counts=True)
            order = rng.permutation(len(keys))
            take = np.cumsum(sizes[order]) <= round(n * SPLIT_FRACTION)
            test = np.sort(np.flatnonzero(np.isin(inverse, order[take])))
            how = {"method": "random, near-copies kept together", "seed": rel.SEED,
                   "near_copy_rows": int(sizes[sizes > 1].sum())}
        train = np.setdiff1d(np.arange(n), test)
    digest = hashlib.sha256(",".join(map(str, test.tolist())).encode()).hexdigest()[:16]
    return train, {**how, "fraction_held_out": SPLIT_FRACTION, "explored_rows": int(len(train)),
                   "held_out_rows": int(len(test)), "held_out_sha": digest,
                   "why": "a predictive goal: the held-out rows stay unseen so Part 5 can test the model honestly"}


# ---------------------------------------------------------------- run, correct, check

def _lab(frame, col, roles):
    """Group labels; a yes/no column (even one stored as 1/0) reads True/False."""
    if roles.get(col) == "bool":
        x = rel.numbers(frame[col])
        return pd.Series([None if math.isnan(v) else "True" if v > 0 else "False" for v in x], index=frame.index, dtype=object)
    return rel.labels(frame[col])


def _run(frame, item, roles, seasons):
    kind, cols = item["kind"], item["columns"]
    if kind == "correlation":
        return rel.correlation(rel.numbers(frame[cols[0]]), rel.numbers(frame[cols[1]]))
    if kind in ("group_difference", "experiment_effect"):
        g, y = _lab(frame, cols[0], roles), rel.numbers(frame[cols[1]])
        res = rel.group_difference(g, y, yes_no=roles.get(cols[1]) == "bool")
        if res and roles.get(cols[1]) == "bool":
            res["rates"] = rel.rates(g, frame[cols[1]])
        if res and kind == "experiment_effect":
            names = [x["group"] for x in res["groups"]]
            res["control"] = next((x for x in names if x.strip().lower() in ("control", "a")), sorted(names)[0])
            res["direction"] = "+" if res["high"] != res["control"] else "-"
        if res and roles.get(cols[0]) == "bool":
            res["direction"] = "+" if res["high"] == "True" else "-"
        return res
    if kind == "association":
        res = rel.association(_lab(frame, cols[0], roles), _lab(frame, cols[1], roles))
        if res and roles.get(cols[1]) == "bool":
            res["rates"] = rel.rates(_lab(frame, cols[0], roles), frame[cols[1]])
            res["high"] = max(res["rates"], key=lambda r: r["rate"])["group"]
        return res
    if kind == "seasonal":
        return rel.seasonal(frame, *cols)
    if kind == "trend":
        return rel.trend(frame, *cols, remove_season=seasons.get(cols[1], False))
    if kind == "missing_with":
        return rel.missing_with(frame[cols[0]], _lab(frame, cols[1], roles))
    return None


BLOCKING = ["simpson", "confounded", "one_point", "rank_disagrees"]       # most telling first


def _two_groups(frame, col, roles):
    return roles.get(col) in ("cat", "bool") and frame[col].nunique() == 2


def _checks(frame, f, roles):
    caveats = []
    lab = lambda c: _lab(frame, c, roles)         # noqa: E731  the same group names as the finding
    kind, cols = f["kind"], f["columns"]
    # On ranks already (a heavy-tailed column), the 'other' test is the one a few values swamp: not a check.
    if kind in ("correlation", "group_difference") and f.get("rank") and f["rank"]["p"] >= rel.ALPHA and not f.get("on_ranks"):
        caveats.append({"kind": "rank_disagrees", "measure": f["rank"]["name"], "p": f["rank"]["p"]})
    if kind in ("correlation", "group_difference"):
        caveats.append(rel.check_extremes(frame, f, roles, lab))
    if kind == "group_difference" and _two_groups(frame, cols[0], roles):
        caveats.append(rel.check_simpson(frame, f, roles, lab))
    if kind == "association":
        if roles.get(cols[1]) == "bool" and _two_groups(frame, cols[0], roles):
            caveats.append(rel.check_simpson(frame, f, roles, lab))
        elif roles.get(cols[0]) == "bool" and _two_groups(frame, cols[1], roles):
            caveats.append(rel.check_simpson(frame, {**f, "columns": [cols[1], cols[0]]}, roles, lab))
    if kind == "correlation":
        caveats.append(rel.check_confounded(frame, f, roles, None))
    caveats.append(rel.check_small({"groups": f.get("groups") or f.get("rates") or []}))
    return [c for c in caveats if c]


_KEPT_AS = re.compile(r"'\s*([<>]=?)\s*[\d.,]+\s*' has no exact value: kept as ([\d.]+)")


def open_ended_groups(frame, flags, roles) -> pd.DataFrame:
    """Part 2 keeps '> 10' as its bound, 10, and flags it. Compared as groups, that value is '10 or more' (or
    'or less'): calling the group '10' would hide that most of it may be more. Only grouping columns change."""
    bounds = {}
    for f in flags:
        m = _KEPT_AS.search(str(f.get("evidence", ""))) if f.get("flag") == "open_ended" else None
        if m and roles.get(f["column"]) in ("cat", "bool"):
            bounds.setdefault(f["column"], {})[float(m.group(2))] = "or more" if m.group(1).startswith(">") else "or less"
    if not bounds:
        return frame
    frame = frame.copy()
    for col, ends in bounds.items():
        def label(v, ends=ends):
            if pd.isna(v):
                return None
            x = float(v)
            text = str(int(x)) if x.is_integer() else str(x)
            return f"{text} {ends[x]}" if x in ends else text
        frame[col] = pd.Series([label(v) for v in frame[col]], index=frame.index, dtype=object)
    return frame


def explore_cleaned(cleaned) -> Explored:
    from .screen import screen
    cleaned = screen(cleaned)            # rows with an impossible value are left out of the analysis (screen.py)
    from .report import _remember_names
    _remember_names(cleaned)
    record = cleaned.intake
    frame = cleaned.frame.reset_index(drop=True)
    means = meanings(cleaned)
    profile = profile_table(frame, cleaned.units, means)
    person, ds = record["person"], record["dataset"]
    goal_type = person.get("analysis_type") or "descriptive"
    target = _clean_name(cleaned, person.get("target"))
    roles = rel.column_roles(frame, profile, means)
    frame = open_ended_groups(frame, cleaned.flags, roles)
    time_col = _clean_name(cleaned, ds.get("time_column"))
    if roles.get(time_col) != "time":
        time_col = next((c for c, r in roles.items() if r == "time"), None)
    variant = _variant(frame, roles) if ds.get("kind") == "experiment" else None
    unbalanced = _imbalance(frame, variant, roles, target) if variant else None
    if unbalanced:                       # groups that differ before the outcome were not assigned at random
        variant = None

    split, rows = None, frame
    if goal_type in ("predictive", "prescriptive") and target in roles:
        keep, split = make_split(frame, time_col)
        rows = frame.iloc[keep].reset_index(drop=True)

    plan = plan_for(rows, roles, goal_type, target, time_col, variant)
    results, seasons = [], {}
    for item in sorted(plan, key=lambda p: p["kind"] != "seasonal"):      # a cycle is removed before a trend
        res = _run(rows, item, roles, seasons)
        if item["kind"] == "seasonal":
            seasons[item["columns"][1]] = bool(res and res["p"] < rel.ALPHA)
        if res is not None:
            results.append({"kind": item["kind"], "columns": item["columns"], "direction": None, "high": None, **res})

    goal_words = header_words(person.get("goal") or "")
    for f, q in zip(results, rel.benjamini_hochberg([r["p"] for r in results])):
        f["q"] = q
        f["significant"] = q < rel.ALPHA
        f["big_enough"] = rel.big_enough(f)
        if f["kind"] == "experiment_effect":
            f["big_enough"] = True       # the one comparison the experiment was run for: any clear effect counts
        f["about_goal"] = bool(target and target in f["columns"]) or any(header_words(c) & goal_words for c in f["columns"])
        # The checks run on candidates, and on everything about the goal: the person reads those numbers anyway.
        f["caveats"] = _checks(rows, f, roles) if (f["significant"] and f["big_enough"]) or f["about_goal"] else []
        blocked = sorted((c for c in f["caveats"] if c["kind"] in BLOCKING), key=lambda c: BLOCKING.index(c["kind"]))
        f["reported"] = f["significant"] and f["big_enough"] and not blocked
        swamped = f.get("on_ranks") and not f["significant"] and f["rank"]["p"] < rel.ALPHA
        f["why_not"] = None if f["reported"] else (
            caveat_text(blocked[0], f) if blocked
            else "Only a few extreme rows make it look linked: compared by rank, there is no clear link." if swamped
            else "Not clear enough once every test is counted: it could be chance." if not f["significant"]
            else "Real, but too small to matter.")
        # written with the file's own headers in words ('online security', not 'onlinesecurity')
        fd = {**f, "columns": [shown(c) for c in f["columns"]]}
        roles_d = {shown(k): v for k, v in roles.items()}
        units_d = {shown(k): v for k, v in (cleaned.units or {}).items()}
        f["summary"] = words(fd, roles_d, units_d)
        f["headline"] = headline(fd, roles_d, units_d)
        f["notes"] = [caveat_text(c, f) for c in f["caveats"] if c["kind"] not in BLOCKING]

    results.sort(key=lambda f: (not f["reported"], f["kind"] == "missing_with", not f["about_goal"], -strength(f)))
    return Explored(profile=profile, findings=results, plan=plan, split=split, roles=roles,
                    goal={"text": person.get("goal"), "type": goal_type, "target": target,
                          "experiment": variant, "time": time_col, "randomised": bool(variant),
                          "not_randomised": unbalanced},
                    tests=len(results), rows=rows, cleaned=cleaned)


def strength(f) -> float:
    e = f.get("effect") or {}
    v = abs(e.get("value") or 0)
    return {"r": v, "rho": v, "V": v, "d": min(1, v / 2), "eta2": math.sqrt(v), "eta2_rank": math.sqrt(v),
            "change": min(1, v / 5)}.get(e.get("name"), v)


# ---------------------------------------------------------------- plain words

def num(v, unit=None) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "–"
    a = abs(v)
    if unit == "INR" and a >= 1e5:                 # Indian amounts read in lakh and crore
        return ("-" if v < 0 else "") + (f"₹{a / 1e7:,.2f} Cr" if a >= 1e7 else f"₹{a / 1e5:,.2f} L")
    from .numfmt import indian, short
    s = short(v) if a >= 100 else f"{v:,.1f}" if a >= 10 else f"{v:,.2f}"
    if unit in CURRENCY:
        return ("-" if v < 0 else "") + CURRENCY[unit] + s.lstrip("-")
    if unit == "%":
        return s + "%"
    return f"{s} {unit}" if unit else s


def _label(col, value, roles):
    if roles.get(col) == "bool":
        return f"{col} = {'yes' if value == 'True' else 'no' if value == 'False' else value}"
    return f"{col} = {value}"


def _trusted(items):
    """The groups with at least 30 rows, when two or more have; otherwise all of them."""
    big = [x for x in items if x["n"] >= rel.SMALL_GROUP]
    return big if len(big) >= 2 else items


def words(f, roles, units) -> str:
    k, c = f["kind"], f["columns"]
    e = f.get("effect") or {}
    ci = e.get("ci")
    ci_text = f" (95% interval {ci[0]:.2f} to {ci[1]:.2f})" if ci else ""
    if k == "correlation":
        r = e["value"]
        strong = "strongly " if abs(r) >= 0.5 else "" if abs(r) >= 0.3 else "slightly "
        if f.get("on_ranks"):
            return (f"Higher {c[0]} {strong}goes with {'higher' if r > 0 else 'lower'} {c[1]}: rank correlation "
                    f"{r:.2f}{ci_text}, {indian(f['n'])} rows. Compared by rank: a few very large values would swamp "
                    f"the ordinary measure (r = {f['rank']['value']:.2f}).")
        return (f"Higher {c[0]} {strong}goes with {'higher' if r > 0 else 'lower'} {c[1]}: r = {r:.2f}{ci_text}, "
                f"{indian(f['n'])} rows.")
    if k in ("group_difference", "experiment_effect"):
        u = units.get(c[1])
        if f.get("rates"):
            rs = sorted(_trusted(f["rates"]), key=lambda x: -x["rate"])
            head = f"{c[1]} is yes for " + ", ".join(
                f"{share(x['rate'])} of {_label(c[0], x['group'], roles)} ({indian(x['yes'])} of {indian(x['n'])})" for x in rs[:4])
            g = f["gap"]
            gap = f"a gap of {g['value'] * 100:.1f} points (95% interval {g['ci'][0] * 100:.1f} to {g['ci'][1] * 100:.1f})"
        else:
            mid = "median" if f.get("on_ranks") else "mean"
            gs = sorted(_trusted(f["groups"]), key=lambda x: -x[mid])
            head = (f"Typical (middle) {c[1]}: " if f.get("on_ranks") else f"Average {c[1]}: ") \
                + ", ".join(f"{num(x[mid], u)} for {_label(c[0], x['group'], roles)}" for x in gs[:4]) + (", …" if len(gs) > 4 else "")
            g = f["gap"]
            gap = f"a gap of {num(g['value'], u)} (95% interval {num(g['ci'][0], u)} to {num(g['ci'][1], u)})"

        if k == "experiment_effect":
            return (f"{head}; {gap}. The groups were assigned at random, so the difference was most likely caused by "
                    f"{c[0]} = {f['high']}.")
        return f"{head}; {gap} between the highest and the lowest." + (
            " Compared by rank and middle values: a few very large values would swamp the averages."
            if f.get("on_ranks") else "")
    if k == "association":
        if f.get("rates"):
            rs = sorted(_trusted(f["rates"]), key=lambda x: -x["rate"])
            return (f"{c[1]} goes with {c[0]}: yes for {share(rs[0]['rate'])} of {c[0]} = {rs[0]['group']} ({indian(rs[0]['yes'])} of "
                    f"{indian(rs[0]['n'])}) against {share(rs[-1]['rate'])} of {c[0]} = {rs[-1]['group']} ({indian(rs[-1]['yes'])} of "
                    f"{indian(rs[-1]['n'])}); Cramér's V {e['value']:.2f}{ci_text}.")
        m = f["most_over"]
        if "share" in m:                                 # the headline already gives the shares: say what else matters
            return f"Counted on {indian(f['n'])} rows; the other kinds of {c[0]} are closer to the overall share."
        return (f"{c[0]} and {c[1]} go together (Cramér's V {e['value']:.2f}{ci_text}): {c[0]} = {m['row']} comes with "
                f"{c[1]} = {m['column']} {m['lift']:.1f} times as often as chance would give.")
    if k == "trend":
        u, p = units.get(c[1]), f["per_year"]
        return (f"{c[1]} {'rose' if p['value'] > 0 else 'fell'} by about {num(abs(p['value']), u)} a year "
                f"(95% interval {num(p['ci'][0], u)} to {num(p['ci'][1], u)}): from about {num(f['start'], u)} to "
                f"{num(f['end'], u)} between {f['first']} and {f['last']}.")
    if k == "seasonal":
        tops, lows = f.get("highs") or [f["high"]], f.get("lows") or [f["low"]]
        both = lambda xs: xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]   # noqa: E731
        return (f"{c[1]} follows a yearly cycle: highest around {both(tops)}, lowest around {both(lows)}, a swing of "
                f"about {num(f['swing'], units.get(c[1]))}.")
    if k == "missing_with":
        gs = sorted(_trusted(f["groups"]), key=lambda x: -x["rate"])
        rest = gs[1:]
        other = sum(x["missing"] for x in rest) / max(1, sum(x["n"] for x in rest))
        against = _label(c[1], rest[0]["group"], roles) if len(rest) == 1 else "the rest"
        return (f"{c[0]} is empty for {share(gs[0]['rate'])} of {_label(c[1], gs[0]['group'], roles)} against {share(other)} of "
                f"{against}, so anything worked out from {c[0]} leans away from that group.")
    return ""


def _who(col, value, roles) -> str:
    """How a group is named in a headline: 'survived = yes', 'pclass 1', or just 'female'."""
    if roles.get(col) == "bool":
        return f"{col} = {'yes' if value == 'True' else 'no' if value == 'False' else value}"
    v = str(value)
    number = v.replace(".", "", 1).lstrip("-").isdigit() or v.endswith((" or more", " or less"))
    return f"{col} {v}" if number else v


def _months(names) -> str:
    """Months as a run around the year: [Jan, Nov, Dec] -> 'Nov–Jan'; a set that is not one run is listed."""
    idx = sorted(rel.MONTHS.index(m) for m in names)
    if len(idx) == 1:
        return rel.MONTHS[idx[0]][:3]
    starts = [i for i in idx if (i - 1) % 12 not in idx]
    if len(starts) == 1:
        first = starts[0]
        last = max(idx, key=lambda i: (i - first) % 12)
        return f"{rel.MONTHS[first][:3]}–{rel.MONTHS[last][:3]}"
    return ", ".join(rel.MONTHS[i][:3] for i in idx)


def _readable(text: str) -> str:
    """A headline reads as a sentence: 'stone_size and ...' -> 'Stone size and ...'."""
    text = text.replace("_", " ")
    return text[:1].upper() + text[1:]


def shown(c) -> str:
    from .report import SHOWN_NAMES
    return SHOWN_NAMES.get(str(c), str(c))


def headline(f, roles, units) -> str:
    return _readable(_headline(f, roles, units))


def _headline(f, roles, units) -> str:
    """The finding in one short line: what goes with what, and the two numbers that show it."""
    k, c = f["kind"], f["columns"]
    e = f.get("effect") or {}
    if k == "correlation":
        r = e["value"]
        return f"Higher {c[0]} goes with {'higher' if r > 0 else 'lower'} {c[1]}"
    if f.get("rates") and k in ("group_difference", "experiment_effect", "association"):
        rs = sorted(_trusted(f["rates"]), key=lambda x: -x["rate"])
        top, low = rs[0], rs[-1]
        return f"{c[1]}: {share(top['rate'])} for {_who(c[0], top['group'], roles)} vs {share(low['rate'])} for {_who(c[0], low['group'], roles)}"
    if k in ("group_difference", "experiment_effect"):
        u = units.get(c[1])
        gs = {g["group"]: g for g in f["groups"]}
        hi, lo = gs.get(f["high"]), gs.get(f["low"])
        mid = "median" if f.get("on_ranks") else "mean"
        if hi and lo:
            yr = re.fullmatch(r"(year|yr)s?", str(c[1]).lower()) is not None     # 2004, never 2,004
            f_ = (lambda v: f"{v:.0f}") if yr else (lambda v: num(v, u))
            return f"{c[1]} is higher for {_who(c[0], hi['group'], roles)}: {f_(hi[mid])} vs {f_(lo[mid])}"
    if k == "association":
        m = f["most_over"]
        if "share" in m:
            return (f"{share(m['share'])} of rows with {c[0]} '{m['row']}' have {c[1]} '{m['column']}', "
                    f"against {share(m['overall'])} of all rows")
        return f"{c[0]} and {c[1]} go together ({_who(c[0], m['row'], roles)} with {_who(c[1], m['column'], roles)})"
    if k == "trend":
        p = f["per_year"]
        return f"{c[1]} {'rises' if p['value'] > 0 else 'falls'} by about {num(abs(p['value']), units.get(c[1]))} a year"
    if k == "seasonal":
        tops, lows = f.get("highs") or [f["high"]], f.get("lows") or [f["low"]]
        return f"{c[1]} peaks in {_months(tops)}, lowest in {_months(lows)}"
    if k == "missing_with":
        gs = sorted(_trusted(f["groups"]), key=lambda x: -x["rate"])
        rest = gs[1:]
        other = sum(x["missing"] for x in rest) / max(1, sum(x["n"] for x in rest))
        return f"{c[0]} is missing more for {_who(c[1], gs[0]['group'], roles)}: {share(gs[0]['rate'])} vs {share(other)}"
    return f"{c[0]} and {c[1]}"


CAVEAT_WORDS = {
    "one_point": lambda c, f: f"It comes from a few extreme rows: without the most extreme {c['rows']} it is not there.",
    "rank_disagrees": lambda c, f: f"A test that looks only at the order of values ({c['measure']}) does not see it, so it rests on a few values.",
    "simpson": lambda c, f: _simpson_words(c, f),
    "confounded": lambda c, f: (f"{f['columns'][0]} and {f['columns'][1]} go together only through {c['by']}: with {c['by']} "
                                f"held fixed the link is gone ({'rank correlation' if f.get('on_ranks') else 'r'} "
                                f"{c['r']:.2f} becomes {c['r_held']:.2f})."),
    "small_groups": lambda c, f: (f"Some groups are small (under 30 rows: {', '.join(map(str, c['groups'][:5]))}), so "
                                  "their numbers are rough."),
}


def _simpson_words(c, f) -> str:
    share = bool(f.get("rates"))
    gap = (lambda v: f"{v * 100:+.0f} points") if share else (lambda v: f"{v:+.2f}")
    inside = "; ".join(f"{c['by']} = {x['level']}: {gap(x['gap'])}" for x in c["inside"][:6])
    first, second = ({'True': 'yes', 'False': 'no'}.get(c[k], c[k]) for k in ('first', 'second'))
    return (f"It reverses once {c['by']} is taken into account. Overall {first} minus {second} is "
            f"{gap(c['overall_gap'])}, but inside the {c['by']} groups it points the other way ({inside}). "
            f"{c['by']} explains the overall picture.")


def caveat_text(c, f) -> str:
    fn = CAVEAT_WORDS.get(c["kind"])
    return fn(c, f) if fn else c["kind"]


def _strength_word(v: float) -> str:
    """0.05 weak, 0.15 moderate, 0.3 strong: how tightly two columns go together, in words."""
    v = abs(v)
    return "strongly" if v >= 0.3 else "moderately" if v >= 0.15 else "weakly"
