"""A file with no outcome chosen and no time axis (a survey, a list of products), described the way an analyst
would brief it: who is in it, what most of them said or are, how a set of ratings compares, and the strongest
real links.

    review = describe_review(cleaned, explored=None)

Columns are picked by the question asked (its words against the column names), then by how informative they are
(a handful of kinds, mostly filled in). A set of columns that differ by one letter or number (coffee_a_rating,
coffee_b_rating, ...) is read as one question about several things, and compared. A column of answers separated
by commas ('Pour over, Espresso') is split into its choices.
"""
from __future__ import annotations

import re
from collections import Counter

import numpy as np
import pandas as pd

from . import explore_relations as rel
from .outcome import _fmt, _pct, display
from .numfmt import indian

WHO_WORDS = {"age", "gender", "sex", "country", "state", "city", "region", "education", "edu", "role", "job",
             "experience", "income", "employment", "ethnicity", "race", "segment", "industry", "department"}
STOP = {"what", "which", "who", "how", "does", "do", "the", "a", "an", "of", "in", "on", "for", "is", "are", "and",
        "or", "most", "people", "to", "with", "by", "much", "many", "data", "this", "that", "their", "from",
        "about", "file", "me", "tell", "show", "my", "our", "there", "any", "can", "we"}
MAX_FINDINGS = 7
PERSON_WORDS = {"expertise", "expert", "skill", "seniority", "tenure", "generation", "household", "kids",
                "children", "married", "marital", "occupation", "profession"}


def _stem(w):
    return w[:5]


SYNONYMS = {"like": {"favor", "prefe", "love", "enjoy"}, "favou": {"favor", "prefe"}, "best": {"favor", "prefe", "top"},
            "prefe": {"favor", "prefe"}, "buy": {"purch", "spend", "paid"}, "spend": {"spend", "paid", "cost", "price"},
            "pay": {"paid", "spend", "price", "cost"}, "think": {"opini", "feel"}, "drink": {"drink", "cups", "brew"}}


def _goal_words(cleaned):
    goal = str(((cleaned.intake or {}).get("person") or {}).get("goal") or "").lower()
    words = {_stem(w) for w in re.findall(r"[a-z]+", goal) if w not in STOP and len(w) > 2}
    return words | set().union(*(SYNONYMS.get(w, set()) for w in words)) if words else words


def _col_words(c):
    return {_stem(w) for w in re.findall(r"[a-z]+", str(c).lower()) if len(w) > 2}


def _multi(s: pd.Series):
    """Choices split from 'a, b, c' answers, or None when the column isn't a list of choices."""
    v = s.dropna().astype(str)
    if len(v) < 30 or v.str.contains(", ").mean() < 0.2 or v.nunique() > 0.5 * len(v):
        return None                                   # free text (tasting notes) is not a list of choices
    items = Counter(x.strip() for cell in v for x in re.split(r",\s+(?![^()]*\))", cell) if x.strip())
    common = [(k, n) for k, n in items.most_common() if n >= 0.02 * len(v)]
    if not 2 <= len(common) <= 30:
        return None
    return [{"label": k, "value": n / len(v), "n": int(n)} for k, n in common[:12]], int(len(v))


TOPIC_SKIP = {"of", "in", "the", "a", "an", "and", "or", "to", "for", "per", "is", "how", "what", "do", "you", "your",
              "num", "number", "total", "id", "name", "type", "value", "mm", "cm", "kg", "g", "in", "usd"}


def obvious_pair(cols) -> bool:
    """Two columns about the same topic ('years of experience' and 'overall years of experience', 'most paid' and
    'most willing'): that they go together says nothing new."""
    if len(cols) != 2:
        return False
    w = [{x for x in re.findall(r"[a-z]+", str(c).lower()) if x not in TOPIC_SKIP and len(x) > 2} for c in cols]
    return bool(w[0] & w[1])


def describe_review(cleaned, explored=None) -> dict | None:
    from .explore import meanings
    frame = cleaned.frame.reset_index(drop=True)
    if len(frame) < 30:
        return None
    means = meanings(cleaned)
    goal = _goal_words(cleaned)
    n = len(frame)
    cats, scores, multis = [], [], {}
    for c in frame.columns:
        m = means.get(c)
        if m in ("id", "personal", "date", "datetime") or str(c).lower().endswith("_id"):
            continue
        s = frame[c]
        filled = s.notna().mean()
        if filled < 0.3:
            continue
        x = rel.numbers(s)
        if not np.isnan(x).all() and np.mean(~np.isnan(x)) >= 0.9 * filled:
            vals = np.unique(x[~np.isnan(x)])
            if len(vals) <= 11 and vals.min() >= 0 and vals.max() <= 10 and np.allclose(vals, np.round(vals)):
                scores.append(c)                      # a rating on a 1-5 or 0-10 scale
                continue
            if m not in ("nominal", "ordinal", "boolean", "geo"):
                continue
        mu = _multi(s)
        if mu:
            multis[c] = mu
            continue
        k = s.nunique(dropna=True)
        if 2 <= k <= 15:
            cats.append(c)
    rel_score = lambda c: (len(_col_words(c) & goal) + 0.5 * bool(_col_words(c) & {"overa", "total", "final"}),
                           frame[c].notna().mean())
    R = {"rows": n, "findings": [], "actions": []}
    F = R["findings"]

    # who has the most: a measured amount added up by the names in the file (companies, countries)
    parts_of = _biggest(cleaned, frame, means, goal, F)

    # who is in the file
    who = [c for c in cats if {w for w in re.findall(r"[a-z]+", str(c).lower())} & WHO_WORDS][:3]
    if who:
        parts, rows0 = [], None
        for c in who:
            vc = rel.labels(frame[c]).value_counts(normalize=True)
            parts.append(f"{display(cleaned, c).lower()}: {vc.index[0]} ({_pct(vc.iloc[0])})")
            if rows0 is None:
                rows0 = [{"label": str(k), "value": float(v), "shown": _pct(v)} for k, v in vc.head(8).items()]
        F.append({"topic": "who", "title": "Who is in the data: " + parts[0].split(": ", 1)[1].split(" (")[0] + " is the biggest group",
                  "text": f"{indian(n)} rows. The biggest groups by " + "; ".join(parts) + ".",
                  "chart": {"type": "bars", "title": f"By {display(cleaned, who[0]).lower()}", "rows": rows0}})

    # families of ratings: one question about several things
    fam = {}
    for c in scores:
        key = re.sub(r"(^|_)([a-z0-9])(_|$)", r"\1*\3", str(c).lower(), count=1)
        if key != str(c).lower():
            fam.setdefault(key, []).append(c)
    fams = sorted([(k, v) for k, v in fam.items() if len(v) >= 3],
                  key=lambda kv: (-len(_col_words(kv[0]) & goal), kv[0]))
    for key, members in fams[:2]:
        avgs = sorted(((float(np.nanmean(rel.numbers(frame[c]))), c) for c in members), reverse=True)
        tag = lambda c: re.search(r"(?:^|_)([a-z0-9])(?:_|$)", str(c).lower()).group(1).upper()
        thing = display(cleaned, re.sub(r"\*", "", key)).strip().lower()
        hi, lo = avgs[0], avgs[-1]
        F.append({"topic": f"family:{key}", "title": f"{thing.capitalize()}: {tag(hi[1])} scores highest ({hi[0]:.2f}), {tag(lo[1])} lowest ({lo[0]:.2f})",
                  "text": "Average " + thing + ": " + ", ".join(f"{tag(c)} {a:.2f}" for a, c in avgs) + ".",
                  "chart": {"type": "bars", "title": f"Average {thing}",
                            "rows": [{"label": tag(c), "value": a, "shown": f"{a:.2f}"} for a, c in avgs]}})

    # the answers that matter for the question
    in_family = {c for _, v in fams for c in v}
    for c in sorted(cats, key=rel_score, reverse=True):
        if len(F) >= MAX_FINDINGS - 2 or c in who or c in in_family:
            continue
        if not (_col_words(c) & goal) and F and len([f for f in F if f["topic"].startswith("answer:")]) >= 2:
            break
        vc = rel.labels(frame[c]).value_counts(normalize=True)
        if vc.iloc[0] > 0.97:
            continue
        top = vc.head(3)
        F.append({"topic": f"answer:{c}", "title": f"{display(cleaned, c)}: {top.index[0]} ({_pct(top.iloc[0])})",
                  "text": f"Among {indian(int(frame[c].notna().sum()))} answers, the most common is {top.index[0]} ({_pct(top.iloc[0])}), "
                          f"then " + ", ".join(f"{k} ({_pct(v)})" for k, v in list(top.items())[1:]) + ".",
                  "chart": {"type": "bars", "title": display(cleaned, c),
                            "rows": [{"label": str(k), "value": float(v), "shown": _pct(v)} for k, v in vc.head(10).items()]}})
    answers = [f["topic"].split(":", 1)[1] for f in F if f["topic"].startswith("answer:")]
    if answers:
        person = lambda c: bool(set(re.findall(r"[a-z]+", str(c).lower())) & (WHO_WORDS | PERSON_WORDS))
        segs = [c for c in dict.fromkeys(who + scores + cats) if c != answers[0] and c not in in_family and person(c)
                and not obvious_pair([c, answers[0]])]
        at = next(i for i, f in enumerate(F) if f["topic"] == f"answer:{answers[0]}") + 1
        deps = _depends(cleaned, frame, answers[0], segs)[:2]
        if deps:                                                         # the headline must not give one winner
            F[at - 1]["title"] += " — but it depends on " + " and ".join(d["title"].split(" depends on ")[1] for d in deps)
        F[at:at] = deps                                                  # right under the answer it qualifies
    for c, (rows, k) in sorted(multis.items(), key=lambda kv: rel_score(kv[0]), reverse=True)[:1]:
        F.append({"topic": f"choices:{c}", "title": f"{display(cleaned, c)}: {rows[0]['label']} is chosen most ({_pct(rows[0]['value'])})",
                  "text": f"{indian(k)} people could pick several. Most picked: " + ", ".join(f"{r['label']} ({_pct(r['value'])})" for r in rows[:4]) + ".",
                  "chart": {"type": "bars", "title": f"{display(cleaned, c)} (several choices allowed)",
                            "rows": [{**r, "shown": _pct(r["value"])} for r in rows]}})

    # the strongest real links (from Findings), about the question first
    if explored is not None:
        from .explore import strength
        from .report import group_level
        repeated = set(group_level(frame))                # volunteers per country and year, on every company row
        picked = 0
        for f in sorted((f for f in explored.findings if f.get("reported")),
                        key=lambda f: (-len(set().union(*(_col_words(c) for c in f["columns"])) & goal), -abs(strength(f)))):
            if picked >= 2:
                break
            if goal and not (set().union(*(_col_words(c) for c in f["columns"])) & goal):
                continue                                 # only links about what was asked
            head = f.get("headline") or ""
            if not head or "NA" in head or set(f["columns"]) <= parts_of or obvious_pair(f["columns"]) \
                    or set(f["columns"]) & repeated or any(_one_answer(frame, c) for c in f["columns"]):
                continue                              # a part goes with its own total: true, and says nothing
            eff = f.get("effect") or {}
            how = (f" (strength {abs(eff['value']):.2f} on a 0 to 1 scale, {indian(f.get('n', 0))} rows)"
                   if isinstance(eff.get("value"), (int, float)) else "")
            F.append({"topic": "link", "title": head,
                      "text": f"Counted on {indian(f.get('n', 0))} rows."
                              + ("" if picked else " A link, not proof that one causes the other.")})
            picked += 1
    if goal and F:                                       # what answers the question first, who is in it after
        col_of = lambda f: f["topic"].split(":", 1)[-1].split("#")[0]
        score = lambda f: len(_col_words(col_of(f)) & goal) + (0.6 if f["topic"].startswith("answer:") else 0.5 if
                                                               f["topic"].startswith(("depends:", "biggest:")) else 0)
        F.sort(key=lambda f: (f["topic"] == "link", -score(f)))
        deps = [f for f in F if f["topic"].startswith("depends:")]
        for d in deps:                                   # each split stays right under the answer it qualifies
            F.remove(d)
            at = next((i for i, f in enumerate(F) if f["topic"] == "answer:" + col_of(d)), len(F) - 1)
            F.insert(at + 1, d)
    return R if F else None


NOT_ONE = {"unbranded", "unknown", "other", "others", "none", "null", "na", "n/a", "not available", "misc",
           "miscellaneous", "various", "no brand", "generic", "empty", "unspecified", "not known"}


def _parts(frame, total, nums):
    """The columns that add up to `total` in each row (plastic types adding up to the grand total)."""
    t = pd.Series(rel.numbers(frame[total]))
    cand = [c for c in nums if c != total]
    if len(cand) < 2:
        return []
    X = pd.DataFrame({c: rel.numbers(frame[c]) for c in cand}).fillna(0)
    ok = t.notna() & (t > 0)
    if ok.sum() < 30:
        return []
    for k in range(len(cand), 1, -1):              # drop the column that fits worst, until the rest add up
        diff = (X.loc[ok].sum(axis=1) - t[ok]).abs() <= 0.01 * t[ok] + 0.5
        if diff.mean() >= 0.9:
            return list(X.columns)
        # leave out the column whose removal brings the sums closest
        best = min(X.columns, key=lambda c: ((X.loc[ok].drop(columns=c).sum(axis=1) - t[ok]).abs()).median())
        X = X.drop(columns=best)
    return []


def _biggest(cleaned, frame, means, goal, F) -> set:
    nums = [c for c in frame.columns if means.get(c) in ("measure", "count", "currency")
            and not re.fullmatch(r"(year|yr|month|day|week)s?", str(c).lower())
            and np.mean(~np.isnan(rel.numbers(frame[c]))) >= 0.5 and np.nanmin(rel.numbers(frame[c])) >= 0]
    if not nums:
        return set()
    score = lambda c: (len(_col_words(c) & goal), bool(_col_words(c) & {"total", "grand", "amoun", "sales", "reven", "count"}))
    main = max(nums, key=score)
    if score(main) == (0, False):
        return set()
    names = []
    for c in frame.columns:
        if c == main or means.get(c) not in ("nominal", "geo", "text", "id") or str(c).lower().endswith("_id"):
            continue
        lab = rel.labels(frame[c])
        k = lab.nunique()
        asked = bool(_col_words(c) & goal)
        if 3 <= k <= (0.95 if asked else 0.5) * len(frame) and lab.notna().mean() >= 0.7:
            names.append(c)
    names.sort(key=lambda c: -len(_col_words(c) & goal))
    x = pd.Series(rel.numbers(frame[main]))
    whole = float(x.sum())
    mname = display(cleaned, main).lower()
    for c in names[:2]:
        lab = rel.labels(frame[c])
        tot = x.groupby(lab).sum().sort_values(ascending=False)
        if len(tot) < 3 or whole <= 0:
            continue
        top = tot.head(5)
        cname = display(cleaned, c).lower()
        text = f"{mname.capitalize()} added up by {cname}: " + "; ".join(
            f"{k} {_fmt(v)} ({_pct(v / whole)})" for k, v in top.items()) + f", of {_fmt(whole)} in all ({indian(len(tot))} different values)."
        odd = [k for k in top.index if str(k).strip().lower() in NOT_ONE]
        if odd:
            text += (f" {odd[0]} is not one {cname}: it groups everything that could not be named, so the first "
                     "real name is " + next((str(k) for k in top.index if k not in odd), "–") + ".")
        real3 = [str(k) for k in tot.index if str(k).strip().lower() not in NOT_ONE][:3]
        F.append({"topic": f"biggest:{c}", "title": f"Highest {mname} by {cname}: " + ", ".join(real3)
                  + (f" (not counting '{odd[0]}', which groups rows with no {cname})" if odd else ""),
                  "text": text,
                  "chart": {"type": "bars", "title": f"{mname.capitalize()} by {cname}, top 10", "sort": True,
                            "rows": [{"label": str(k), "value": float(v), "shown": _fmt(v)} for k, v in tot.head(10).items()]}})
    parts = _parts(frame, main, nums)
    if parts:
        sums = {c: float(np.nansum(rel.numbers(frame[c]))) for c in parts}
        all_ = sum(sums.values()) or 1.0
        order = sorted(sums.items(), key=lambda kv: -kv[1])
        F.append({"topic": f"parts:{main}", "title": f"{mname.capitalize()} is made of: " + ", ".join(
                      f"{display(cleaned, c)} {_pct(v / all_)}" for c, v in order[:3]),
                  "text": f"In each row {mname} is the sum of " + ", ".join(display(cleaned, c) for c in parts) +
                          ". Over the whole file: " + "; ".join(f"{display(cleaned, c)} {_fmt(v)} ({_pct(v / all_)})" for c, v in order) + ".",
                  "chart": {"type": "bars", "title": f"Share of {mname}", "sort": True,
                            "rows": [{"label": display(cleaned, c), "value": v / all_, "shown": _pct(v / all_)} for c, v in order]}})
    return set(parts) | ({main} if parts else set())


def _bands(x: pd.Series):
    """Low / middle / high thirds of a number (expertise 1-10), or None."""
    v = rel.numbers(x)
    ok = ~np.isnan(v)
    if ok.sum() < 90 or len(np.unique(v[ok])) < 3:
        return None
    lo, hi = np.quantile(v[ok], [1 / 3, 2 / 3])
    if lo == hi:
        return None
    f = lambda a: f"{a:g}"
    whole = bool(np.all(v[ok] == np.round(v[ok])))
    mn, mx = v[ok].min(), v[ok].max()
    names = ((f"{f(mn)} to {f(lo)}", f"{f(lo + 1)} to {f(hi)}", f"{f(hi + 1)} to {f(mx)}") if whole else
             (f"up to {f(lo)}", f"above {f(lo)} to {f(hi)}", f"above {f(hi)}"))
    lab = np.where(~ok, None, np.where(v <= lo, names[0], np.where(v > hi, names[2], names[1])))
    return pd.Series(lab, index=x.index, dtype=object)


def _depends(cleaned, frame, answer, segments):
    """The most common answer is not the same for everyone: novices pick B, experts D. The group column where
    the top answer changes most, with each group's top answer. None when it holds for every group."""
    ans = rel.labels(frame[answer])
    found = []
    for s in segments:
        lab = _bands(frame[s]) if not np.isnan(rel.numbers(frame[s])).all() and frame[s].nunique() > 6 else rel.labels(frame[s])
        if lab is None:
            continue
        d = pd.DataFrame({"g": lab, "a": ans}).dropna()
        sizes = d["g"].value_counts()
        groups = sizes[sizes >= max(50, 0.05 * len(d))].index
        if len(groups) < 2 or len(groups) > 8:
            continue
        rows = []
        for g in groups:
            sh = d.loc[d["g"] == g, "a"].value_counts(normalize=True)
            tie = len(sh) > 1 and sh.iloc[0] - sh.iloc[1] < 0.02          # 27.5% against 26.9% is a tie
            rows.append({"group": str(g), "top": f"{sh.index[0]} and {sh.index[1]} (a tie)" if tie else str(sh.index[0]),
                         "share": float(sh.iloc[0]), "n": int(sizes[g]), "shares": sh, "first": str(sh.index[0])})
        tops = {r["first"] for r in rows}
        if len(tops) < 2:
            continue
        # how strongly it flips: the top answer of one group against its share in another group
        gap = max(r["shares"].get(r["first"], 0) - q["shares"].get(r["first"], 0) for r in rows for q in rows)
        if gap >= 0.1:
            found.append((gap, s, rows))
    return [_depends_finding(cleaned, answer, s, rows, k == 0)
            for k, (_, s, rows) in enumerate(sorted(found, key=lambda t: -t[0]))]


def _depends_finding(cleaned, answer, s, rows, first=True):
    sname, aname = display(cleaned, s), display(cleaned, answer)
    rows.sort(key=lambda r: r["group"])
    return {"topic": f"depends:{answer}", "title": f"{aname}: the answer depends on {sname.lower()}",
            "text": f"The most common {aname.lower()} is not the same in every {sname.lower()} group: " + "; ".join(
                f"{r['group']}: {r['top']} ({_pct(r['share'])} of {indian(r['n'])})" for r in rows) + (". A single overall answer hides this." if first else "."),
            "chart": {"type": "bars", "title": f"Most common {aname.lower()} by {sname.lower()}",
                      "rows": [{"label": f"{r['group']} → {r['top']}", "value": r["share"], "shown": _pct(r["share"])} for r in rows]}}


def _one_answer(frame, c) -> bool:
    """97% gave the same answer: a link with it tells the reader nothing."""
    if c not in frame.columns:
        return False
    vc = rel.labels(frame[c]).value_counts(normalize=True)
    return len(vc) > 0 and vc.iloc[0] >= 0.95
