"""Part 2, Step 4: suspicious values. Found and proposed with evidence; changed only when confirmed.

Four checks, each independent (no single detector finds most errors: Abedjan et al., 2016):
  typo             a rare spelling one or two letters away from a frequent value of the same column
                   ('Bangaluru' once, 'Bengaluru' 23 times). Never for names, ids or free text, never
                   when only digits differ (codes), never when the rare value is a real place name
  entity_conflict  a value that disagrees with what the rest of the table says about its entity
                   (pincode 600028 is Chennai in 8 rows and Pune in 1). If the other direction also
                   disagrees, it is unclear which cell is wrong: listed with no proposed value
  impossible       ages below 0 or above 120, negative counts, dates before 1900 or more than a year
                   ahead (unless the header says due/expiry/planned). Proposed: empty
  outlier          far from the column's usual values (robust z over 5, on a log scale for positive
                   numbers). Flagged only, never changed: a huge real bill is still real
A proposal is applied only when the person confirms it (confirm_all plays a person who says yes).
"""
from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter

import pandas as pd

TEXT_MEANINGS = {"nominal", "ordinal", "geo"}
AGE_WORDS = {"age", "aged"}
NONNEG_WORDS = {"count", "counts", "qty", "quantity", "visits", "items", "units", "num", "pieces", "children",
                "members", "employees", "orders", "votes", "cases", "clicks", "views", "sold", "stock"}
FUTURE_WORDS = {"due", "expiry", "expires", "expiration", "maturity", "planned", "scheduled", "target", "valid",
                "renewal", "end", "deadline", "forecast"}
OUTLIER_Z = 5.0


def _words(name) -> set[str]:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    return {w.lower() for w in re.split(r"[^0-9A-Za-z]+", s) if w}


def _distance(a: str, b: str, limit: int) -> int:
    """Damerau-Levenshtein distance (adjacent swaps count once), stopping early past limit. Only the band of
    cells within `limit` of the diagonal can stay under the limit, so only those are computed."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    big = limit + 1
    n = len(b)
    prev2, prev = None, [j if j <= limit else big for j in range(n + 1)]
    for i, ca in enumerate(a, 1):
        lo, hi = max(1, i - limit), min(n, i + limit)
        cur = [big] * (n + 1)
        cur[0] = i if i <= limit else big
        for j in range(lo, hi + 1):
            cb = b[j - 1]
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                v = min(v, prev2[j - 2] + 1)
            cur[j] = min(v, big)
        if min(cur[lo - 1:hi + 1]) > limit:
            return big
        prev2, prev = prev, cur
    return min(prev[-1], big)


def _distance_full(a: str, b: str, limit: int) -> int:
    """The previous, unbanded version: kept for the equivalence test."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def _plain(v):
    """numpy and pandas scalars as plain Python values, so evidence reads '600028', not 'np.int64(600028)'."""
    return v.item() if hasattr(v, "item") and not isinstance(v, str) else v


def _deletions(word: str, k: int) -> set[str]:
    """The word and every string left after deleting up to k of its letters."""
    out, layer = {word}, {word}
    for _ in range(k):
        layer = {w[:i] + w[i + 1:] for w in layer for i in range(len(w))}
        out |= layer
    return out


def _messier(proposed, current) -> bool:
    """True when the proposal is the current value's letters with extra punctuation added."""
    if not isinstance(proposed, str) or not isinstance(current, str):
        return False
    letters = lambda v: re.sub(r"[^0-9a-z]", "", v.casefold())   # noqa: E731
    junk = lambda v: len(re.sub(r"[0-9A-Za-z\s]", "", v))        # noqa: E731
    return letters(proposed) == letters(current) and junk(proposed) > junk(current)


def _propose(out, row, col, value, proposed, kind, evidence, group):
    out.proposals.append({"row": row, "origin": out.origin[row], "column": col, "value": _plain(value),
                          "proposed": _plain(proposed), "kind": kind, "evidence": evidence, "group": group,
                          "applied": False})


def _meaning(out, record, col):
    src = out.names.get(col)
    src = src[0] if isinstance(src, list) else src
    for c in record["columns"]:
        if c["name"] == src:
            return c["meaning"], src
    return None, src


def _typos(out, record):
    from .places import place_names
    places = None
    for col in out.frame.columns:
        meaning, src = _meaning(out, record, col)
        if meaning not in TEXT_MEANINGS and col != "section":
            continue
        values = [v for v in out.frame[col] if isinstance(v, str) and v]
        if len(values) < 20:
            continue
        counts = Counter(values)
        frequent = {v for v, n in counts.items() if n >= 5 and len(v) >= 4}
        # Only in a small vocabulary (nearly every row holds a frequent value). In a long tail of real
        # names (US small towns in Raha's tax data) a rare value is normal, and one letter away from
        # another town is not a typo: there 883 proposals held 5 real errors.
        if sum(counts[f] for f in frequent) < 0.95 * len(values):
            continue
        # Two spellings within 1-2 edits share a string left after deleting up to 2 letters from each,
        # so only frequent values that share one are compared in full.
        index = {}
        for f in frequent:
            for d in _deletions(f.casefold(), 2):
                index.setdefault(d, set()).add(f)
        rows = None
        for rare, n in counts.items():
            if n > 2 or n * 5 > len(values) or rare in frequent:
                continue
            low = rare.casefold()
            limit = 2 if len(rare) >= 8 else 1
            candidates = set().union(*(index.get(d, ()) for d in _deletions(low, limit)))
            near = [f for f in candidates if counts[f] >= 5 * n
                    and _distance(low, f.casefold(), limit) <= limit
                    and re.findall(r"\d+", low) == re.findall(r"\d+", f.casefold())]
            # A different number is a different fact, never a misspelling: '66 Covered' is not '6 Covered,',
            # and codes one digit apart ('A12', 'A13') are different codes.
            if len(near) != 1:
                continue                                   # none, or ambiguous between two
            places = places if places is not None else place_names()
            if low in places:
                continue                                   # a real place seen rarely is not a typo
            f = near[0]
            if rows is None:
                rows = {}
                for i, v in enumerate(out.frame[col]):
                    if isinstance(v, str):
                        rows.setdefault(v, []).append(i)
            for i in rows.get(rare, []):
                _propose(out, i, col, rare, f, "typo",
                         f"{rare!r} appears {n} time(s); {f!r} appears {counts[f]} times and is spelt "
                         f"almost the same", f"typo:{col}:{rare}")


SKIP_PROSE = True
PROSE_LENGTH = 50              # average characters (listing titles 60, descriptions 398; names and codes far less)
PROSE_DISTINCT = 0.1           # and this share of rows different (a repeated label like measure_name: 6%)


def _entity_conflicts(out, record=None):
    frame = out.frame
    n = len(frame)
    if n < 20:
        return
    keyish = [c for c in frame.columns if frame[c].dtype == object or str(frame[c].dtype) == "Int64"]
    personal = {c for c in frame.columns if record and str(_meaning(out, record, c)[0]).startswith("pii_")}
    # Free text and columns that hardly repeat can't decide anything; skipping them before any grouping
    # keeps big tables fast (a 500-character description, unique per row, was most of the time).
    distinct = {c: frame[c].nunique() for c in frame.columns}
    # Free text only: long AND mostly different per row (a listing's description). A long label repeated
    # across rows ('Heart Attack Patients Given Aspirin at Arrival') is a category, and it decides things.
    prose = {c for c in frame.columns if SKIP_PROSE and frame[c].dtype == object
             and frame[c].dropna().astype(str).head(2000).str.len().mean() >= PROSE_LENGTH
             and distinct[c] >= PROSE_DISTINCT * max(1, frame[c].notna().sum())}
    usable = {c for c in frame.columns if c not in personal and c not in prose and 2 <= distinct[c] <= 0.5 * n}
    measures = {c for c in frame.columns if record and _meaning(out, record, c)[0] in ("measure", "currency", "count", "percentage")}
    keyish = [c for c in keyish if c in usable and c not in measures]   # a measurement (price per sqft) decides nothing
    cats = [c for c in frame.columns if frame[c].dtype == object and c in usable]   # never propose names
    seen = {(p["row"], p["column"]) for p in out.proposals}
    memo = {}

    def strength(a, b):
        """How well a decides b: (share of rows agreeing with their group's usual b, usual b per a,
        that share per a, group sizes). None when a doesn't repeat enough to say."""
        if a not in usable or b not in usable:
            return None
        if frame[a].notna().mean() < 0.5:
            return None                                   # a cause of death (empty for 99%) can't decide anyone's sex
        if (a, b) in memo:
            return memo[(a, b)]
        result = None
        sub = frame[[a, b]].dropna()
        nd_a = sub[a].nunique() if not sub.empty else 0
        if 2 <= nd_a <= 0.5 * len(sub):
            grouped = sub.groupby(a)[b]
            size = grouped.size()
            big = size[size >= 3].index
            if len(big) >= 2:
                counts = sub.groupby([a, b]).size()
                top = counts.groupby(level=0).idxmax().map(lambda t: t[1])
                share = counts.groupby(level=0).max() / size
                rows = sub[sub[a].isin(big)]
                result = ((rows[b] == rows[a].map(top)).mean(), top, share, size)
        memo[(a, b)] = result
        return result

    def usual(a, b, va):
        st = strength(a, b)
        if st is None or st[0] < 0.95 or st[3].get(va, 0) < 3:
            return None
        return st[1].get(va)

    for a in keyish:
        for b in cats:
            if a == b:
                continue
            st = strength(a, b)
            if st is None or st[0] < 0.95 or st[0] == 1.0:
                continue
            _, top, share, size = st
            # Only rows whose b disagrees with their group's usual b, in a clear group, are looked at.
            fa, fb = frame[a], frame[b]
            usual_b = fa.map(top)
            # The usual value must stand on at least 3 agreeing rows: in a group of 3 where 2 are wrong
            # the same way ('ARCADIA-*' twice), the majority is the error.
            clear = (fa.map(size * share).fillna(0) >= 3) & (fa.map(share).fillna(0) >= 0.75)
            odd = (fa.notna() & fb.notna() & clear & (fb.astype(object) != usual_b.astype(object))).fillna(False)
            pairs = frame.groupby([a, b], dropna=True).size() if odd.any() else None
            for i in odd[odd].index:
                va, vb = _plain(frame.at[i, a]), _plain(frame.at[i, b])
                if (i, b) in seen or (i, a) in seen:
                    continue
                # A combination seen in several rows is real, not a slip (several Alaska rows in a mostly
                # Alabama file; Springfield in two states). And if another strong fact of the table backs
                # the current value (the brewery's state), the evidence is split: no proposal either.
                if pairs.get((frame.at[i, a], frame.at[i, b]), 0) >= 2:
                    continue
                rest = [c for c in frame.columns if c not in (a, b) and pd.notna(frame.at[i, c])]
                if any(usual(c, b, _plain(frame.at[i, c])) == vb for c in rest):
                    continue
                evidence = f"{a} {va!r} goes with {b} {top[va]!r} in {share[va]:.0%} of its {size[va]} rows"
                other = _plain(usual(b, a, vb))
                if other is None or other == va:
                    target, value, proposed = b, vb, top[va]
                else:
                    # Both cells disagree with each other's usual partner. Let the row's other columns
                    # vote: the cell that agrees with them is right.
                    rest = [c for c in frame.columns if c not in (a, b) and pd.notna(frame.at[i, c])]
                    with_a = sum(usual(a, c, va) == frame.at[i, c] for c in rest)
                    with_b = sum(usual(b, c, vb) == frame.at[i, c] for c in rest)
                    evidence += (f"; but {b} {vb!r} usually goes with {a} {other!r}. The row's other columns "
                                 f"agree with {a} in {with_a} and with {b} in {with_b} places")
                    if with_a > with_b:
                        target, value, proposed = b, vb, top[va]
                    elif with_b > with_a:
                        target, value, proposed = a, va, other
                    else:
                        target, value, proposed = b, vb, None          # unclear: listed, never applied
                if _messier(proposed, value):
                    continue       # 'ARCADIA' -> 'ARCADIA-*': same letters plus junk is never a correction
                _propose(out, i, target, value, proposed, "entity_conflict", evidence, f"entity:{a}->{b}")
                seen.add((i, target))


def _impossible(out, record):
    today = dt.date.today()
    late = today + dt.timedelta(days=365)
    for col in out.frame.columns:
        meaning, src = _meaning(out, record, col)
        words = _words(src or col)
        s = out.frame[col]
        dtype = str(s.dtype)
        if dtype in ("Int64", "Float64"):
            nums = s.dropna()
            if nums.empty:
                continue
            if words & AGE_WORDS:
                bad = [(i, v, "an age below 0" if v < 0 else "an age over 120") for i, v in s.items()
                       if pd.notna(v) and (v < 0 or v > 120)]
            elif words & NONNEG_WORDS or meaning == "count":
                bad = [(i, v, "a negative count") for i, v in s.items() if pd.notna(v) and v < 0]
                if len(bad) > max(2, 0.01 * len(nums)):
                    continue                               # many negatives: not a count after all
            else:
                continue
            for i, v, why in bad:
                _propose(out, i, col, v, None, "impossible", f"{v} is {why}", f"impossible:{col}")
        elif s.dtype == object and any(isinstance(v, dt.date) for v in s.dropna()):
            future_ok = bool(words & FUTURE_WORDS)
            for i, v in s.items():
                if not isinstance(v, dt.date):
                    continue
                d = v.date() if isinstance(v, dt.datetime) else v
                if d < dt.date(1900, 1, 1):
                    _propose(out, i, col, v, None, "impossible", f"{d} is before 1900", f"impossible:{col}")
                elif d > late and not future_ok:
                    _propose(out, i, col, v, None, "impossible", f"{d} is more than a year from today",
                             f"impossible:{col}")


def _outliers(out, record):
    """Values far from the rest, flagged only. Non-negative numbers are compared on a log scale
    (log(1+x), so zeros are fine): money and counts spread over orders of magnitude. If more than a
    very few values in a column look far out, the column is heavy-tailed, not full of outliers:
    one note for the column instead of a flag per cell (the owner's RBI file had 311 such flags)."""
    marked = {(p["row"], p["column"]) for p in out.proposals}
    for col in out.frame.columns:
        meaning, _ = _meaning(out, record, col)
        if str(out.frame[col].dtype) not in ("Int64", "Float64") or meaning not in ("measure", "currency", "count"):
            continue
        s = out.frame[col].dropna().astype(float)
        if len(s) < 20 or s.nunique() < 10:
            continue
        # A log scale only for values spread over orders of magnitude: on an even 0-590 column, a log
        # makes 0 look extreme.
        logged = bool((s >= 0).all()) and s.quantile(0.99) >= 10 * max(s.median(), 1e-9)
        x = s.map(math.log1p) if logged else s
        med = x.median()
        mad = (x - med).abs().median() * 1.4826
        if not mad:
            continue
        z = (x - med).abs() / mad
        far = [i for i in z[z > OUTLIER_Z].index if (i, col) not in marked]
        if not far:
            continue
        if len(far) > max(1, 0.005 * len(s)):
            out.steps.append({"step": "outliers", "done": False, "column": col,
                              "why": f"{len(far)} values are far from the usual {s.median():g}: the column is "
                                     "heavy-tailed, so no single value is flagged"})
            continue
        typical = s.median()
        for i in far:
            v = float(out.frame.at[i, col])
            ratio = v / typical if typical else float("inf")
            out.flags.append({"row": i, "column": col, "flag": "outlier",
                              "evidence": f"{v:g} is far from the usual {typical:g} (about {ratio:.3g} times; "
                                          f"robust z {float(z[i]):.1f}); flagged, not changed"})


SHORT_SKIP = {"and", "of", "the", "for", "&", "in", "on", "at", "to", "a", "an"}


def _initials(text: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z]+", text) if w.lower() not in SHORT_SKIP]
    return "".join(w[0] for w in words).upper()


def _short_forms(out, record):
    """'HR' and 'Human Resources' in one column: the short form's letters are the long name's initials. Could be
    two different things (a team called HR next to one called Human Resources), so it is proposed, not done."""
    for col in out.frame.columns:
        meaning, _ = _meaning(out, record, col)
        if meaning not in TEXT_MEANINGS and col != "section":
            continue
        values = [v for v in out.frame[col] if isinstance(v, str) and v]
        counts = Counter(values)
        if len(counts) < 2 or len(counts) > max(60, 0.3 * len(values)):
            continue
        longs = {}
        for v in counts:
            if re.search(r"[/,;|]", v):
                continue                                  # 'UK/Kenya' is two values in one cell, not UK's long form
            words = [w for w in re.findall(r"[A-Za-z]+", v) if w.lower() not in SHORT_SKIP]
            if len(words) >= 2 and all(len(w) >= 2 for w in words):          # 'R&D' itself is not a long name
                longs.setdefault(_initials(v), []).append(v)
        rows = None
        for v in counts:
            short = re.sub(r"[.\s&/]", "", v)                       # 'R&D', 'Q.A.': marks between letters
            if not (2 <= len(short) <= 6 and short.isalpha() and short.isupper()):
                continue
            match = longs.get(short)
            if not match or len(match) != 1:
                continue                                      # none, or two long names with these initials
            long = match[0]
            if rows is None:
                rows = {}
                for i, x in enumerate(out.frame[col]):
                    if isinstance(x, str):
                        rows.setdefault(x, []).append(i)
            for i in rows.get(v, []):
                _propose(out, i, col, v, long, "short_form",
                         f"the letters of {v!r} are the first letters of {long!r}, and both are in this column "
                         f"({counts[v]} and {counts[long]} rows)", f"short:{col}:{v}")


def find_suspicious(out, record, confirm_all: bool = False, answers: dict | None = None) -> None:
    _typos(out, record)
    _short_forms(out, record)
    _entity_conflicts(out, record)
    _impossible(out, record)
    _outliers(out, record)
    for p in out.proposals:
        p.setdefault("family", p["group"] if p["kind"] == "entity_conflict" else f"{p['kind']}s:{p['column']}")
    apply_proposals(out, answers or {}, confirm_all)


def apply_proposals(out, answers: dict, confirm_all: bool = False) -> int:
    """Apply the proposals the person said yes to, by their own group ('typo:city:Bangaluru') or by
    their family ('typos:city', every typo in that column). Returns how many were applied now."""
    applied = 0
    for p in out.proposals:
        if p["applied"]:
            continue
        yes = confirm_all or answers.get(p["group"]) == "yes" or answers.get(p.get("family")) == "yes"
        if not yes or p["proposed"] is None and p["kind"] == "entity_conflict":
            continue                                       # unclear conflicts are never applied
        before = out.frame.at[p["row"], p["column"]]
        out.frame.at[p["row"], p["column"]] = p["proposed"]
        p["applied"] = True
        applied += 1
        out.changes.append({"row": p["row"], "origin": p["origin"], "column": p["column"], "before": before,
                            "after": p["proposed"], "rule": f"{p['kind']} (confirmed)", "evidence": p["evidence"]})
    step = next((x for x in out.steps if x["step"] == "suspicious"), None)
    if step is None:
        step = {"step": "suspicious", "done": True}
        out.steps.append(step)
    step["why"] = (f"{len(out.proposals)} proposals ({sum(p['applied'] for p in out.proposals)} applied), "
                   f"{sum(f['flag'] == 'outlier' for f in out.flags)} outliers flagged")
    return applied
