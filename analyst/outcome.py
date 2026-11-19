"""The answer for a chosen outcome, in the words a client reads: how often (or how much), for whom, and what to do.

    review = outcome_review(featured, drivers_record)     # None when there is no outcome to explain

A churn file is read the way an analyst reads it: 26.5% of customers left; month-to-month customers left at 43%
against 3% on two-year contracts; customers in their first six months left at 53%. Every finding is a rate (or a
typical value) per group, with the number of rows behind it, straight from the rows: nothing modelled, nothing
that can't be checked with a pivot table. The fair comparisons (drivers.py) then say whether a gap holds when
the rest is held equal, in one plain sentence.

Columns are taken in the order drivers.py found them to matter (out-of-fold), leaks and copies left out. A group
with fewer than MIN_GROUP rows is not shown on its own.
"""
from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd

from . import explore_relations as rel
from .numfmt import indian, short, share

MIN_GROUP = 30
MAX_LEVELS = 10            # kinds shown per column; the rest are 'other'
MAX_KINDS = 50             # a column with more kinds (a society, a job title) shows only extremes: not a finding
TOP_COLUMNS = 5            # columns turned into findings
BAD_WORDS = {"churn", "attrition", "cancel", "canceled", "cancelled", "cancellation", "left", "leave", "default",
             "fraud", "fail", "failed", "failure", "dropout", "lapse", "complaint", "readmitted", "death", "died",
             "exited", "exit", "lost"}
GOOD_WORDS = {"survived", "converted", "conversion", "purchased", "bought", "approved", "won", "success",
              "subscribed", "retained", "clicked", "passed", "hired", "accepted"}


def display(cleaned, col) -> str:
    """The column as its header was written, in plain words: 'MonthlyCharges' -> 'Monthly charges'."""
    src = (getattr(cleaned, "names", None) or {}).get(col)
    src = src[0] if isinstance(src, list) else src
    name = str(src or col)
    name = re.sub(r"\s*\((in|per|as)\b[^)]*\)", "", name)        # 'Amount(in rupees)' -> 'Amount': the unit is shown
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    name = re.sub(r"[_\s]+", " ", name).strip()
    if " or " in str(col) and not src:
        return " or ".join(display(cleaned, p) for p in str(col).split(" or "))
    return name[:1].upper() + name[1:].lower() if name.isupper() or name.islower() or " " in name else name


MISSING = {"nan", "none", "<na>", "nat", "", "null"}


def _lab(v, words=True):
    """A label as people write it, or None when it is really empty ('nan' is not an answer; 5.0 is 5)."""
    if v is None or (isinstance(v, float) and v != v):
        return None
    s = str(v).strip()
    if s.lower() in MISSING:
        return None
    if re.fullmatch(r"-?\d+\.0", s):
        s = s[:-2]
    return _word(s) if words else s


def _word(v) -> str:
    s = str(v)
    return {"True": "yes", "False": "no", "1": "yes", "0": "no", "1.0": "yes", "0.0": "no"}.get(s, s)


def _nice(v: float) -> float:
    if v == 0 or not np.isfinite(v):
        return v
    mag = 10 ** math.floor(math.log10(abs(v)))
    for step in (1, 2, 2.5, 5, 10):
        if abs(v) <= step * mag:
            return math.copysign(round(abs(v) / (step * mag / 10)) * (step * mag / 10), v)
    return v


def _fmt(v, unit=None) -> str:
    if v is None or not np.isfinite(v):
        return "–"
    a = abs(v)
    if unit == "INR":
        s = f"₹{a / 1e7:,.2f} Cr" if a >= 1e7 else f"₹{a / 1e5:,.2f} L" if a >= 1e5 else "₹" + indian(a)
        return ("−" if v < 0 else "") + s
    cur = {"USD": "$", "GBP": "£", "EUR": "€"}.get(unit or "", "")
    if cur and (a >= 100 or float(a).is_integer()):
        s = f"{round(a):,}"                      # a foreign currency in its own grouping: $139,131, not $1,39,131
    elif a >= 100 or float(a).is_integer():
        s = short(round(a))                      # Indian grouping: 19,64,536; from one crore up, '2.35 crore'
    else:
        s = f"{a:,.2f}".rstrip("0").rstrip(".")
    return ("−" if v < 0 else "") + cur + s


def _numeric(x: pd.Series, xn: np.ndarray, kinds: int = 2) -> bool:
    """A column of numbers, even when most rows leave it empty (sqft known for a third of the listings)."""
    have = ~np.isnan(xn)
    filled = int(rel.labels(x).notna().sum())
    return bool(have.sum() >= MIN_GROUP and have.sum() >= 0.95 * filled and len(np.unique(xn[have])) > kinds)


def _is_year(ok: np.ndarray) -> bool:
    return len(ok) > 0 and bool(np.all(ok == np.round(ok))) and ok.min() >= 1800 and ok.max() <= 2100


def _merge_small(out, ok, year=False):
    """Join a band with too few rows to its neighbour, so no row is silently left out of the groups."""
    edges = [b[0] for b in out] + [out[-1][1]]
    while len(edges) > 3:
        counts = [int(((ok >= edges[i]) & (ok < edges[i + 1])).sum()) for i in range(len(edges) - 1)]
        i = int(np.argmin(counts))
        if counts[i] >= MIN_GROUP:
            break
        if i == 0:
            del edges[1]
        elif i == len(counts) - 1:
            del edges[-2]
        else:
            del edges[i if counts[i - 1] <= counts[i + 1] else i + 1]
    name = (lambda v: str(int(v))) if year else _fmt
    res = []
    for k in range(len(edges) - 1):
        lo, hi = edges[k], edges[k + 1]
        label = (f"before {name(hi)}" if year else f"under {name(hi)}") if lo == -np.inf else \
            (f"{name(lo)} and later" if year else f"{name(lo)} and over") if hi == np.inf else \
            (f"{name(lo)} to {name(hi - 1)}" if year else f"{name(lo)} to {name(hi)}")
        res.append((lo, hi, label))
    return res


def _bins(x: np.ndarray):
    """Four or five groups with round edges, about equal in size: 'under 6', '6–12', ..."""
    ok = x[~np.isnan(x)]
    if len(np.unique(ok)) <= 6:                       # a few values: each its own group
        vals = sorted(np.unique(ok))
        return [(v, v, _fmt(v)) for v in vals]
    qs = np.quantile(ok, [0.2, 0.4, 0.6, 0.8])
    if _is_year(ok):                                   # years: edges on 5-year steps, written without a comma
        edges = sorted({float(round(q / 5) * 5) for q in qs})
        edges = [e for e in edges if ok.min() < e <= ok.max()]
        if not edges:
            return None
        y = lambda v: str(int(v))
        out, lo = [], -np.inf
        for e in edges:
            out.append((lo, e, f"before {y(e)}" if lo == -np.inf else f"{y(lo)} to {y(e - 1)}"))
            lo = e
        out.append((lo, np.inf, f"{y(lo)} and later"))
        return _merge_small(out, ok, year=True)
    edges = sorted({_nice(float(q)) for q in qs})
    edges = [e for e in edges if ok.min() < e <= ok.max()]
    if not edges:
        return None
    out, lo = [], -np.inf
    for e in edges:
        out.append((lo, e, f"under {_fmt(e)}" if lo == -np.inf else f"{_fmt(lo)} to {_fmt(e)}"))
        lo = e
    out.append((lo, np.inf, f"{_fmt(lo)} and over"))
    return _merge_small(out, ok)


def outcome_review(f, D: dict | None) -> dict | None:
    if f is None or f.target is None:
        return None
    cleaned = f.cleaned
    frame = cleaned.frame.reset_index(drop=True)
    target = f.target_name
    if target not in frame.columns:
        return None
    from .meanings import did_of, noun_of, said
    rec = getattr(cleaned, "intake", None) or {}
    fu = (rec.get("person") or {}).get("followups") or {}
    S = said(cleaned, fu.get("codebook"))                # the person's words: units, currencies, codes
    unit = (cleaned.units or {}).get(target) or S["currency"].get(target)
    named = lambda c: display(cleaned, c) + (f" ({S['units'][c]})" if c in S["units"] else "")
    lab = rel.labels(frame[target])
    num = rel.numbers(frame[target])
    kinds = sorted({_lab(v) for v in lab} - {None}) if np.isnan(num).all() else sorted(set(np.unique(num[~np.isnan(num)])))
    yesno = len(kinds) == 2
    tname = display(cleaned, target)
    R = {"target": target, "target_name": tname, "unit": unit, "rows": int(len(frame))}
    R["noun"] = noun_of((rec.get("dataset") or {}).get("grain"))          # 'customers'
    R["did"] = did_of(fu.get("outcome_means"), R["noun"]) if yesno else None   # 'left'
    R["codes"] = S["codes"]
    if np.isnan(num).all() and len(kinds) >= 3:
        return _classes_review(f, frame, target, lab, kinds, R)
    if yesno:
        yes = next((k for k in kinds if str(k).lower() in ("yes", "true", "1", "1.0", "y")), kinds[1])
        labm = lab.map(_lab)                           # 'nan' written as text is empty, not a 'no'
        y = (labm.astype(str) == str(yes)).astype(float) if np.isnan(num).all() else (num == float(yes)).astype(float)
        y = pd.Series(np.where((labm.isna() if np.isnan(num).all() else np.isnan(num)), np.nan, y))
        words = set(re.findall(r"[a-z]+", target.lower()))
        tone = "bad" if words & BAD_WORDS else "good" if words & GOOD_WORDS else "neutral"
        R.update(kind="rate", yes=_word(yes), tone=tone, overall=float(y.mean()), count=int(y.sum()),
                 known=int(y.notna().sum()), _kinds=[str(k) for k in kinds])
    else:
        y = pd.Series(num)
        if y.notna().sum() < MIN_GROUP:
            return None
        # a score on a few steps (ratings of 2.75, 3, 3.25) is compared by its average: medians would all tie
        steps = y.nunique() <= 20
        R.update(kind="value", overall=float(y.mean() if steps else y.median()), mean=float(y.mean()),
                 known=int(y.notna().sum()), q25=float(y.quantile(0.25)), q75=float(y.quantile(0.75)),
                 stat="average" if steps else "typical", zero_share=float((y == 0).mean()))
    stat = (lambda s: float(s.mean())) if yesno or R.get("stat") == "average" else (lambda s: float(s.median()))
    if not yesno:                                       # how the values spread: rows per band, for the first chart
        yv = y.to_numpy(dtype=float)
        bands = _bins(yv) or []
        R["_spread"] = [{"label": label, "value": int(((yv == lo) if lo == hi else (yv >= lo) & (yv < hi)).sum()),
                         "shown": f"{indian(int(((yv == lo) if lo == hi else (yv >= lo) & (yv < hi)).sum()))} rows"}
                        for lo, hi, label in bands]
    cur = (getattr(cleaned, "screen", None) or {}).get("currency")
    if cur:
        R["currency"] = cur

    # the columns, in the order they matter
    left_out = {p["column"]: p.get("why", "") for p in f.plan if p.get("use") == "left out"}
    leaks = [{"column": c, "name": display(cleaned, c), "why": w,
              "plain": f"{display(cleaned, c)} is worked out from {display(cleaned, target).lower()} (or filled in after it), "
                       "so using it would give the answer away"}
             for c, w in left_out.items() if _gives_away(w)]
    R["leaks"] = leaks
    order = [e["column"] for e in (D or {}).get("explained", []) if e["share"] >= 0.005]
    shares = {e["column"]: e["share"] for e in (D or {}).get("explained", [])}
    redundant = {r["column"] for r in (D or {}).get("redundant", [])}
    groups = []
    row_labels = {}                                      # column -> each row's group label, for impact and combinations
    same_rows = _same_rows(frame, order)                 # a kind that is the same rows in several columns
    for col in order:
        if len(groups) >= TOP_COLUMNS:
            break
        parts = col.split(" or ")
        if col in frame.columns:
            x = frame[col]
        elif len(parts) == 2 and all(p in frame.columns for p in parts):
            a, b = rel.numbers(frame[parts[0]]), rel.numbers(frame[parts[1]])
            x = pd.Series(np.where(np.isnan(a), b, a))
        else:
            continue
        if col in redundant:
            continue
        G = (D or {}).get("groups") or {}
        if col == (D or {}).get("main") and G.get("by") == "rate" and G.get("rows"):
            # the main group, priced per unit of size (per sqft): the fair way to compare places
            basis = G.get("rate_basis") or G.get("size") or ""
            per = (cleaned.units or {}).get(basis) or display(cleaned, basis)
            nice = lambda v: str(v).title() if str(v).islower() else str(v)
            rows = [{"group": nice(r["group"]), "value": float(r["rate"]), "rows": int(r.get("rate_rows") or r["rows"]),
                     "typical": float(r["typical"])} for r in G["rows"] if r.get("rate") is not None]
            rows.sort(key=lambda r: -r["value"])
            if len(rows) >= 2:
                groups.append({"column": col, "name": display(cleaned, col), "kind": "per", "per": per,
                               "share": shares.get(col, 0.0), "rows": rows, "high": rows[0], "low": rows[-1], "fair": None})
            continue
        if rel.labels(x).notna().mean() < 0.2:
            continue                                     # death height: filled only for the few who died
        xn = rel.numbers(x)
        numeric = _numeric(x, xn)
        rows = []
        if numeric:
            bins = _bins(xn)
            if not bins:
                continue
            lab_of = np.full(len(xn), None, dtype=object)
            for lo, hi, label in bins:
                m = (xn == lo) if lo == hi else (xn >= lo) & (xn < hi) if np.isfinite(lo) else (xn < hi)
                m = m & ~np.isnan(xn)
                lab_of[np.asarray(m)] = label
                part = y[m].dropna()
                if len(part) >= MIN_GROUP:
                    rows.append({"group": label, "value": stat(part), "rows": int(len(part))})
            kind = "number"
            row_labels[col] = lab_of
        else:
            labs = rel.labels(x).map(_lab)
            top = labs.value_counts()
            need = max(MIN_GROUP, min(0.01 * R["known"], 100))       # 1% of rows, but 100 rows is always enough
            big = top[top >= need]
            if len(big) > 300:                            # too many kinds to compare fairly: the most common ones
                big = big.iloc[:300]
            many = len(big)
            capped = len(top[top >= need]) > len(big)
            yv, lv = y.to_numpy(dtype=float), labs.to_numpy(dtype=object)
            row_labels[col] = np.array([None if v is None else str(v) for v in lv], dtype=object)
            okm = ~np.isnan(yv)
            for level in big.index:
                key = hash((lv == level).tobytes())
                if key in same_rows and same_rows[key] != (col, str(level)):
                    continue                              # 'No internet service': the same rows as internet = No
                part = pd.Series(yv[(lv == level) & okm])
                if len(part) >= MIN_GROUP:
                    rows.append({"group": str(level), "value": stat(part), "rows": int(len(part))})
            kind = "category"
            # only groups big enough to lead a headline are shown (2% of rows, or 500 rows): the chart and the
            # headline then name the same highest and lowest. 385 base-camp managers out of 76,519 climbers are real,
            # but not what the answer is about; 908 Mumbai flats are.
            lead = min(0.02 * R["known"], 500)
            if sum(r["rows"] >= lead for r in rows) >= 2:
                small = sum(r["rows"] < lead for r in rows)
                rows = [r for r in rows if r["rows"] >= lead]
                many -= small
            rows.sort(key=lambda r: -r["value"])
            if len(rows) > MAX_LEVELS + 2:                # the highest and the lowest groups, and the 3 commonest
                common = {r["group"] for r in sorted(rows, key=lambda r: -r["rows"])[:3]}
                ends = rows[:MAX_LEVELS // 2] + rows[-(MAX_LEVELS // 2):]
                rows = [r for r in rows if r in ends or r["group"] in common]
        if len(rows) < 2:
            continue
        hi_, lo_ = max(rows, key=lambda r: r["value"]), min(rows, key=lambda r: r["value"])
        if hi_["value"] == lo_["value"]:
            continue                                     # every group the same: nothing to say
        g = {"column": col, "name": named(col), "kind": kind, "share": shares.get(col, 0.0), "rows": rows,
             "high": hi_, "low": lo_, "kinds": many if kind == "category" else None, "capped": kind == "category" and capped,
             "time": bool(numeric and _is_year(xn[~np.isnan(xn)]))}
        if not yesno and kind == "category" and R["zero_share"] < 0.5:
            # a group where the outcome is always exactly 0 while it rarely is elsewhere: probably not recorded there
            labs_ = rel.labels(x).map(lambda v: None if v is None else _word(v))
            for r in rows:
                part = y[(labs_ == r["group"]).to_numpy()].dropna()
                if len(part) >= MIN_GROUP and (part == 0).mean() >= 0.99:
                    g["not_recorded"] = r["group"]
                    break
        g["fair"] = _fair(D, col, display(cleaned, D["main"]) if D and D.get("main") else None)
        groups.append(g)
    _mostly(R, frame, groups, y, [p["column"] for p in f.plan if p.get("use") == "feature"], cleaned)
    R["groups"] = groups
    R["main_name"] = display(cleaned, D["main"]).lower() if D and D.get("main") else None
    if yesno:
        _impact(R, frame, y, groups, row_labels, cleaned, target, {x["column"] for x in leaks}, S["currency"])
        R["real"] = _real(D, groups, cleaned, named, frame=frame, y=y)
        asked = {a["id"]: a for a in (rec.get("person") or {}).get("asked") or []}
        from .meanings import _match
        cant = {c for c in (_match(w.strip(), cleaned.names or {}) for w in
                            re.split(r"[,;\n]", str(fu.get("cant_change") or ""))) if c}
        R["whatif"] = _whatif(R, D, groups, row_labels, y, cant, frame)
        _evidence(R, D, groups)
        _importance(R, groups)
        for w in R["whatif"]:
            w["plan"] = _test_plan(R, w)
        R["unknown"] = _unknown(R, frame, rec, D)
        R["cant_change_said"] = bool((asked.get("cant_change") or {}).get("confirmed"))
    elif D and D.get("scale") in ("log", "units"):
        # a price or an amount: the same questions, with gaps in % (or in the outcome's own units)
        R["gap_unit"] = "%" if D["scale"] == "log" else "units"
        made = {m["column"] for m in D.get("made_of") or []}
        if made and any(g["column"] not in made for g in groups):
            # x, y, z of a diamond: the other columns (carat) almost decide them, so they get no finding of their own
            R["made_of"] = [named(c) for c in made if any(g["column"] == c for g in groups)]
            groups = R["groups"] = [g for g in groups if g["column"] not in made]
        R["real"] = _real(D, groups, cleaned, named, frame=frame, y=y)
        _evidence(R, D, groups)
        _importance(R, groups, D)
        R["whatif"] = []
        R["benchmark"] = _benchmark(R, D, frame, y, cleaned)
        R["unknown"] = _unknown(R, frame, rec, D)
    R["findings"], R["actions"] = _words(R)
    for p in f.plan:                                     # free text: the words that go with a higher or lower outcome
        if p.get("meaning") == "text" and p.get("use") == "left out" and p["column"] in frame.columns:
            w = text_words(frame[p["column"]], y)
            if w:
                R.setdefault("words", []).append({"column": p["column"], "name": display(cleaned, p["column"]), **w})
                R["findings"].insert(min(len(R["findings"]), 1 + len(groups)), _words_finding(R, R["words"][-1],
                                                                                              len(R["words"]) == 1))
    return R


STOP = set("""the and with this that from has have are was were for but not its it's into than then also very more most
some all any one two its their there here which while when what who will would can could just only over under about
after before through well much such been being other these those them they you your our out off yet too nor own same
shows show offers offer""".split())


def text_words(text: pd.Series, y: pd.Series, top: int = 3) -> dict | None:
    """Words in a free-text column whose rows have a clearly higher or lower outcome than the rest.
    Each word: in at least 1% of rows (and 50); ranked by the gap times the square root of its rows."""
    from sklearn.feature_extraction.text import CountVectorizer
    ok = text.notna().to_numpy() & y.notna().to_numpy()
    if ok.sum() < 200:
        return None
    docs = text[ok].astype(str).str.lower()
    if docs.str.split().str.len().median() < 4:          # short labels, not sentences
        return None
    yy = y[ok].to_numpy(dtype=float)
    least = max(50, int(0.01 * len(docs)))
    try:
        vec = CountVectorizer(binary=True, token_pattern=r"(?u)\b[a-z]{3,}\b", min_df=least, max_df=0.5,
                              stop_words=sorted(STOP))
        X = vec.fit_transform(docs)
    except ValueError:
        return None
    n = np.asarray(X.sum(0)).ravel()
    with_sum = X.T @ yy
    total, N = yy.sum(), len(yy)
    mean_with = with_sum / n
    mean_without = (total - with_sum) / (N - n)
    gap = mean_with - mean_without
    sd = yy.std() or 1.0
    score = gap / sd * np.sqrt(n)
    names = vec.get_feature_names_out()
    order = np.argsort(score)
    pick = lambda idx: [{"word": str(names[i]), "rows": int(n[i]), "with": float(mean_with[i]), "without": float(mean_without[i])}
                        for i in idx if abs(gap[i]) >= 0.25 * sd]
    up, down = pick(order[::-1][:top]), pick(order[:top])
    if not up and not down:
        return None
    return {"up": up, "down": down, "rows": int(N), "average": float(yy.mean())}


def _words_finding(R, W, first=True):
    t = R["target_name"]
    show = (lambda v: _pct(v)) if R["kind"] == "rate" else (lambda v: _fmt(round(v, 1) if abs(v) < 100 else v, R["unit"]))
    what = f"{t.lower()} rate" if R["kind"] == "rate" else f"average {t.lower()}"
    say = lambda w: f"'{w['word']}' {show(w['with'])} ({indian(w['rows'])} rows)"
    text = (f"Rows that use these words in {W['name'].lower()} have a higher {what}: "
            + "; ".join(say(w) for w in W["up"]) + (f". Against {show(W['average'])} for all {indian(W['rows'])} rows."
                                                     if first else "."))
    if W["down"]:
        text += " Lower: " + "; ".join(say(w) for w in W["down"]) + "."
    if first:
        text += " Words describe the rows; they show what goes with the outcome, not what causes it."
    rows = [{"label": f"'{w['word']}'", "value": w["with"], "shown": show(w["with"]), "n": w["rows"]} for w in W["up"] + W["down"]]
    return {"topic": W["column"], "title": f"Words in {W['name'].lower()}: " + ", ".join(f"'{w['word']}'" for w in W["up"][:2])
            + (" higher; " + ", ".join(f"'{w['word']}'" for w in W["down"][:2]) + " lower" if W["down"] else " higher"),
            "text": text, "chart": {"type": "bars", "title": f"{what.capitalize()} when the {W['name'].lower()} uses the word",
                                    "ref": W["average"], "ref_label": "all rows", "ref_shown": show(W["average"]), "rows": rows}}


def _same_rows(frame, cols) -> dict:
    """{rows' fingerprint: (column, kind) that keeps it} for kinds that are exactly the same rows in two or more
    columns ('No internet service' in seven service columns = 'No' in internet service). The shortest name
    keeps it: it is the plain one; elsewhere the kind just says 'not applicable'."""
    seen = {}
    for c in cols:
        if c not in frame.columns:
            continue
        lab = rel.labels(frame[c]).map(_lab)
        top = lab.value_counts()
        if len(top) > 30:
            continue
        lv = lab.to_numpy(dtype=object)
        for level in top.index:
            seen.setdefault(hash((lv == level).tobytes()), []).append((c, str(level)))
    return {k: min(v, key=lambda cl: len(cl[1])) for k, v in seen.items() if len(v) >= 2}


def _effect_words(v, D):
    scale = (D or {}).get("scale")
    return f"{abs(v):.1f} points" if scale == "yes/no" else f"{abs(v):.0f}%" if scale == "log" else _fmt(abs(v))


def _mostly(R, frame, groups, y, used, cleaned) -> None:
    """When the top group is mostly one kind of another column that also goes with the outcome (Nepal's
    climbers are mostly hired staff, and hired staff succeed far more), say so: the gap may be about that."""
    yv = np.asarray(y, dtype=float)
    overall = np.nanmean(yv)
    for g in groups:
        if g["kind"] != "category":
            continue
        lab = rel.labels(frame[g["column"]]).map(_lab).to_numpy(dtype=object)
        inside = lab == g["high"]["group"]
        if inside.sum() < MIN_GROUP:
            continue
        best = None
        for c in used:
            if c == g["column"] or c not in frame.columns:
                continue
            other = rel.labels(frame[c]).map(lambda v: _lab(v, words=False))
            if other.nunique() > 12:
                continue
            if other.nunique() <= 2:
                other = other.map(lambda v: None if v is None else _word(v))   # 1/0 is yes/no only in a yes/no column
            ov = other.to_numpy(dtype=object)
            pair = pd.DataFrame({"g": lab, "o": ov}).dropna()
            decided = len(pair) and pair.groupby(["g", "o"]).size().groupby(level=0).max().sum() / len(pair) >= 0.95
            for level, share_all in other.value_counts(normalize=True).items():
                share_in = float(np.mean(ov[inside] == level))
                rate = np.nanmean(yv[ov == level]) if (ov == level).sum() >= MIN_GROUP else overall
                lift = abs(rate - overall) / (abs(overall) or 1)
                if decided and share_in >= 0.98:
                    continue                              # 'woman' is always female: a copy, not a hidden reason
                if share_in >= 0.6 and share_in >= 2 * share_all and lift >= 0.2 and (best is None or share_in > best[2]):
                    best = (c, level, share_in)
        if best:
            c, level, share_in = best
            g["mostly"] = {"column": c, "name": display(cleaned, c), "level": str(level), "share": share_in}


def _gives_away(why) -> bool:
    """Left out because it gives the answer away, whichever check said so."""
    w = str(why).lower()
    return "leak" in w or "after the outcome" in w or "once the outcome is known" in w or "gives the answer away" in w


def _fair(D, col, main_name=None) -> tuple[str, str] | None:
    """Does the gap hold when the rest is held equal (drivers.py)? ('holds' | 'mixed' | 'unclear', a sentence)."""
    if not D:
        return None
    main = (main_name or str(D.get("main") or "").replace("_", " ")).lower()
    effs = [e for e in D.get("effects", []) if e["column"] == col]
    if col == D.get("main"):
        return None
    cats = [e for e in effs if e["kind"] == "category" and e.get("raw") is not None]
    if cats:
        mis = [e for e in cats if e.get("misleading")]
        if mis and len(mis) * 2 >= len(cats):
            clear = sorted([e for e in cats if e["clear"]], key=lambda e: -abs(e["fair"]))
            kept = (f"{clear[0]['level']} against {clear[0]['reference']}: {'+' if clear[0]['fair'] >= 0 else '−'}"
                    f"{_fmt(abs(clear[0]['fair']), (D or {}).get('unit')) if D.get('scale') == 'units' else _effect_words(clear[0]['fair'], D)}"
                    " with every other column held equal") if clear else None
            return "mixed", "most of this gap goes away when every other column is held equal", kept
        if any(e["clear"] for e in cats):
            return "holds", "it holds when every other column is held equal"
        return "unclear", "compared like for like, the difference is not clear"
    nums = [e for e in effs if e["kind"] in ("number", "size")]
    if nums:
        return ("holds", "it holds when compared like for like") if nums[0]["clear"] else \
            ("unclear", "it moves together with other columns, so its own part is not clear")
    return None


def _chart(R, g, show):
    what = f"{R['target_name']} rate" if R["kind"] == "rate" else \
        f"{'Average' if R.get('stat') == 'average' else 'Typical'} {R['target_name'].lower()}"
    return {"type": "bars", "title": f"{what} by {g['name'].lower()}", "ref": R["overall"], "ref_label": "overall",
            "ref_shown": show(R["overall"]), "sort": g["kind"] == "category",
            "rows": [{"label": str(r["group"]), "value": r["value"], "shown": show(r["value"]), "n": r["rows"]} for r in g["rows"]]}


# ---------------------------------------------------------------- so what: how many, how much, which combination

# what a row brings in (a monthly bill, an order's value): never someone's salary, a cost, or an index or rate
VALUE_WORDS = re.compile(r"charge|bill|revenue|sales|amount|spend|fee|payment|price|value", re.I)
NOT_VALUE = re.compile(r"salary|income|wage|cost|idx|index|rate|ratio|pct|percent|score|count|number|age|"
                       r"estimated|est_|year|days?\b|month(?!ly)", re.I)


def _value_column(frame, cleaned, target, skip) -> str | None:
    """A column that holds what each row is worth (monthly charges, salary, order value), to say how much the
    outcome involves. Only by its name, never guessed from its numbers; one that is per month (or year) first."""
    best = None
    for c in frame.columns:
        if c == target or c in skip:
            continue
        name = f"{c} {display(cleaned, c)}"
        if not VALUE_WORDS.search(name) or NOT_VALUE.search(re.sub(r"monthly", "", name, flags=re.I)):
            continue
        v = rel.numbers(frame[c])
        ok = ~np.isnan(v)
        if ok.mean() < 0.9 or not ok.any() or np.nanmin(v) < 0 or np.nanstd(v) == 0:
            continue
        score = (bool(re.search(r"month|annual|year|daily|weekly|per\b", name, re.I)), ok.mean())
        if best is None or score > best[0]:
            best = (score, c)
    return best[1] if best else None


def _impact(R, frame, y, groups, row_labels, cleaned, target, skip, said_currency=None) -> None:
    """For a yes/no outcome: how many of the yes rows each finding's top group holds, and what they are worth;
    then the combination of two findings where the rate is highest beyond both on their own."""
    said_currency = said_currency or {}
    yv = y.to_numpy(dtype=float)
    yes = yv == 1
    total = int(yes.sum())
    if not total:
        return
    vcol = _value_column(frame, cleaned, target, skip)
    val = rel.numbers(frame[vcol]) if vcol else None
    if vcol:
        all_sum, yes_sum = float(np.nansum(val)), float(np.nansum(val[yes]))
        R["value"] = {"column": vcol, "name": display(cleaned, vcol), "unit": (cleaned.units or {}).get(vcol)
                      or said_currency.get(vcol) or R.get("currency"), "yes": yes_sum, "all": all_sum, "share": yes_sum / all_sum if all_sum else None}
    for g in groups:
        labs = row_labels.get(g["column"])
        if labs is None or g["kind"] not in ("category", "number"):
            continue
        m = labs == str(g["high"]["group"])
        k = int((m & yes).sum())
        g["impact"] = {"yes": k, "of": total, "share": k / total}
        if vcol:
            g["impact"]["value"] = float(np.nansum(val[m & yes]))
    R["segment"] = _segment(R, groups, row_labels, yv)


def _via_main(frame, yv, col, e, main) -> bool:
    """True only when, inside each group of the main column, less than half of the first-sight gap is left."""
    if frame is None or yv is None or col == main:
        return False
    w = _within(frame, yv, col, e["level"], e["reference"], main)
    return w is not None and e.get("raw") is not None and abs(w) < 0.5 * abs(e["raw"]) and w * e["raw"] >= 0 or \
        (w is not None and abs(w) < 0.1 * abs(e.get("raw") or 0))


def _num_word(v: float) -> str:
    return indian(v) if float(v).is_integer() or abs(v) >= 100 else f"{v:.3g}"


def _verdict(raw: float, fair: float, clear: bool) -> str:
    """How much of a first-sight gap is left among rows alike in everything else."""
    if raw is None or abs(raw) < 1:                      # nothing at first sight: only what is left counts
        return "real" if clear else "unclear"
    if clear and fair * raw < 0:
        return "flips"                                   # +1% at first sight, −9% like for like: it turns round
    kept = fair / raw if fair * raw > 0 else 0.0
    if not clear or kept < 0.25:
        return "side"
    return "real" if kept >= 0.5 else "partly"


def _within(frame, yv, col, level, ref, main) -> float | None:
    """The gap between two kinds of a column inside each group of the main column, weighted by rows: the check
    behind 'it mostly comes with the contract' (said only when the gap shrinks inside the contract groups too)."""
    if not main or main not in frame.columns or col not in frame.columns:
        return None
    a = rel.labels(frame[col]).astype("string").fillna("(empty)").to_numpy(dtype=object)    # NA never compares
    m = rel.labels(frame[main]).astype("string").fillna("(empty)").to_numpy(dtype=object)
    ok = ~np.isnan(yv)
    num = den = 0.0
    strata = []
    for k in pd.unique(m[ok]):
        inside = ok & (m == k)
        x, z = inside & (a == str(level)), inside & (a == str(ref))
        if x.sum() >= 10 and z.sum() >= 10:
            w = min(x.sum(), z.sum())
            gap = yv[x].mean() - yv[z].mean()
            num += w * gap
            den += w
            strata.append({"group": str(k), "gap": 100 * float(gap), "rows": int(x.sum() + z.sum()), "fewer": int(w)})
    _within.strata = strata                               # the last call's groups, for 'inside one group' notes
    return 100 * num / den if den else None


def _real(D, groups, cleaned, named=None, most: int = 6, frame=None, y=None) -> list[dict]:
    """For a yes/no outcome, each factor's gap at first sight (raw, all rows) against its gap among rows alike in
    everything else (drivers.py, the same rows held equal), in percentage points, with a verdict:
      real     at least half the gap is left       (two-year against monthly: 40 points, then 17)
      partly   a quarter to a half is left
      side     less than a quarter, or not clear    (e-check: 30 points, then 6: it comes with other columns)
      flips    the gap points the other way once alike (streaming TV)
    The main column's own rows come from its groups; the others from drivers' effects."""
    if not D or D.get("scale") not in ("yes/no", "log", "units"):
        return []
    scale = D["scale"]
    typical = float(np.nanmedian(y.to_numpy(dtype=float))) if y is not None else 1.0
    def gap(a, b):                                       # first sight, in the scale's own unit
        return 100 * (a - b) if scale == "yes/no" else 100 * (a / b - 1) if scale == "log" and b else a - b
    small = 3 if scale != "units" else 0.03 * abs(typical)
    out, seen = [], set()
    main = D.get("main")
    G = D.get("groups") or {}
    rates = {g["column"]: {str(r["group"]): r["value"] for r in g["rows"]} for g in groups if g["kind"] == "category"}
    if main and G.get("by") == "fair" and G.get("rows") and scale != "yes/no":
        # every kind's own typical value is in the group table: the reference need not be one shown in a chart
        rates[main] = {str(r["group"]): r["typical"] for r in G["rows"] if r.get("typical")}
    if main and G.get("by") == "fair" and G.get("rows") and main in rates:
        ref = str(G.get("reference"))
        rows = [r for r in G["rows"] if not r.get("reference") and str(r["group"]) in rates[main] and ref in rates[main]]
        if rows:
            r = max(rows, key=lambda r: abs(r["fair"]))
            raw = gap(rates[main][str(r["group"])], rates[main][ref])
            clear = r["low"] > 0 or r["high"] < 0
            out.append({"column": main, "name": (named or (lambda c: display(cleaned, c)))(main), "level": str(r["group"]), "reference": ref,
                        "raw": raw, "fair": float(r["fair"]), "verdict": _verdict(raw, r["fair"], clear), "main": True,
                        "low": float(r["low"]), "high": float(r["high"])})
            seen.add(main)
    by_col = {}
    for e in D.get("effects", []):
        if e["kind"] == "category" and e.get("raw") is not None and e["column"] not in seen:
            if e["column"] not in by_col or abs(e["raw"]) > abs(by_col[e["column"]]["raw"]):
                by_col[e["column"]] = e
    yv = y.to_numpy(dtype=float) if y is not None else None
    order = [g["column"] for g in groups] + sorted(by_col, key=lambda c: -abs(by_col[c]["raw"]))
    for c in order:
        if c in seen or c not in by_col or len(out) >= most:
            continue
        e = by_col[c]
        if abs(e["raw"]) < small and not (e["clear"] and abs(e["fair"]) >= 2 * small and e["fair"] * e["raw"] <= 0):
            continue                                     # nothing much at first sight, and nothing hidden either
        seen.add(c)
        out.append({"column": c, "name": (named or (lambda c: display(cleaned, c)))(c), "level": _word(e["level"]), "reference": _word(e["reference"]),
                    "raw": float(e["raw"]), "fair": float(e["fair"]), "verdict": _verdict(e["raw"], e["fair"], e["clear"]),
                    "low": float(e["low"]), "high": float(e["high"]),
                    "via_main": _via_main(frame, yv, c, e, main) if scale == "yes/no" else False})
        inside = [x for x in getattr(_within, "strata", []) if abs(x["gap"]) >= 10 and x["fewer"] >= 100]
        if out[-1]["verdict"] == "side" and out[-1]["via_main"] and inside:
            # mostly comes with the contract overall, yet inside one contract group the gap is still big
            big = max(inside, key=lambda x: abs(x["gap"]))
            out[-1]["inside"] = {"main": main, "main_name": (named or (lambda c: display(cleaned, c)))(main),
                                 **big}
    # number columns too (glucose, age): the gap from the lower to the upper quarter, at first sight against
    # with every other column held equal
    nums = [e for e in D.get("effects", []) if e["kind"] == "number" and e["column"] not in seen]
    for e in sorted(nums, key=lambda e: -abs(e["fair"])):
        if len(out) >= most or frame is None or yv is None or e["column"] not in frame.columns:
            break
        x = rel.numbers(frame[e["column"]])
        ok = ~np.isnan(x) & ~np.isnan(yv)
        if ok.sum() < 30 or np.var(x[ok]) == 0:
            continue
        yy = np.log(yv) if scale == "log" else yv
        ok = ok & np.isfinite(yy)
        if ok.sum() < 30:
            continue
        slope = np.cov(x[ok], yy[ok])[0, 1] / np.var(x[ok], ddof=1)
        step = slope * (e["to"] - e["from"])
        raw = 100 * step if scale == "yes/no" else 100 * (math.exp(step) - 1) if scale == "log" else step
        if abs(raw) < small:
            continue
        seen.add(e["column"])
        out.append({"column": e["column"], "name": (named or (lambda c: display(cleaned, c)))(e["column"]),
                    "level": _num_word(e["to"]), "reference": _num_word(e["from"]), "number": True,
                    "raw": float(raw), "fair": float(e["fair"]), "verdict": _verdict(raw, e["fair"], e["clear"]),
                    "low": float(e["low"]), "high": float(e["high"]), "via_main": False})
    return out


# 'Holds like for like' is a link that stays when the other columns are held equal: still not proof of cause
VERDICT_WORDS = {"real": "holds like for like", "partly": "holds like for like, but smaller than it looks",
                 "flips": "turns the other way like for like", "unclear": "not clear like for like"}


def _verdict_words(r, main_name) -> str:
    if r["verdict"] == "side":
        return (f"mostly explained by {main_name}" if main_name and r.get("via_main")
                else "mostly explained by other columns")
    return VERDICT_WORDS[r["verdict"]]


def _ratio(x) -> str:
    """A ratio in the technical section's own rounding (report._times): 58, 4.8, 0.46."""
    return indian(x) if x >= 10 else f"{x:.1f}" if x >= 1 else f"{x:.2f}"


def _one_gap(v, gap_unit=None, unit=None) -> str:
    sign = "+" if v > 0 else "−" if v < 0 else ""
    if gap_unit == "%":
        return f"{_ratio(1 + v / 100)}×" if v >= 100 else f"{sign}{abs(v):.1f}%"   # the card's own form and rounding
    if gap_unit == "units":
        return sign + _fmt(abs(v), unit)
    return f"{sign}{abs(v):.1f} points"


def _real_finding(R, real) -> dict:
    main = R.get("main_name")
    whole = R.get("gap_unit") == "units" and any(abs(r.get("raw") or 0) >= 100 for r in real)
    # one precision across the chart: −8,391 → −28, never −28.36 next to thousands
    pts = lambda v: _one_gap(round(v) if whole else v, R.get("gap_unit"), R.get("unit"))
    # a column with a card shows the card's own pair, so one finding never shows two pairs (children 3 against 1,
    # not 2 against 0: the same gap among alike rows, a different plain gap)
    evs = {g["column"]: g.get("evidence") or {} for g in R.get("groups") or []}
    real = [dict(r, level=evs[r["column"]]["level_name"], reference=evs[r["column"]]["reference"],
                 raw=evs[r["column"]].get("first", r["raw"]))
            if evs.get(r["column"], {}).get("level_name") is not None and evs[r["column"]].get("first") is not None
            and abs((evs[r["column"]].get("point") or 0) - r["fair"]) < 0.05 else r for r in real]
    lines = [f"{r['name']} ({r['level']} against {r['reference']}): {pts(r['raw'])} → {pts(r['fair'])}, "
             f"{_verdict_words(r, main)}" for r in real]
    hold = [r["name"].lower() for r in real if r["verdict"] in ("real", "partly")]
    side = [r["name"].lower() for r in real if r["verdict"] == "side"]
    title = "Like for like: " + "; ".join(x for x in (
        (", ".join(hold) + (" hold" if len(hold) > 1 else " holds")) if hold else "",
        (", ".join(side) + (" mostly explained by " if len(side) > 1 else " mostly explained by ")
         + (main if main and all(r.get("via_main") for r in real if r["verdict"] == "side") else "other columns"))
        if side else "") if x)
    return {"topic": "real", "title": title,
            "text": "Plain figures → other columns taken into account: " + "; ".join(lines) + ".",
            "chart": {"type": "pairs", "title": (f"Gap in {R['target_name'].lower()} rate, in percentage points" if R["kind"] == "rate"
                                                 else f"Gap in {R['target_name'].lower()}, in %"
                                                 if R.get("gap_unit") == "%" else f"Gap in {R['target_name'].lower()}"),
                      "a": "Plain figures",
                      "b": "Other columns taken into account",
                      "rows": [{"label": f"{r['name']}: {r['level']}" + (f" vs {r['reference']}" if r.get("reference") is not None else ""),
                                "a": abs(r["raw"]), "b": abs(r["fair"]) if r["fair"] * r["raw"] > 0 else 0.0,
                                "a_shown": pts(r["raw"]), "b_shown": pts(r["fair"])} for r in real]}}


REVENUE = re.compile(r"charge|bill|revenue|sales|fee|payment|price|amount|spend|value", re.I)   # money a row brings in
def _evidence(R, D, groups) -> None:
    """How strong each finding is, in a word paired with numbers (a word alone is read too many ways):
      strong       like for like, the gap is clear and at least 5 points even at the cautious end of its 95% range
      suggestive   clear like for like, but the cautious end is under 5 points
      weak         not clear like for like: the range reaches zero
    g['evidence'] = {'level', 'low', 'high'} in points, the like-for-like range (rows alike in everything else)."""
    real = {r["column"]: r for r in R.get("real") or []}
    nums = {e["column"]: e for e in (D or {}).get("effects", []) if e["kind"] in ("number",)}
    scale = (D or {}).get("scale")
    strong = 5 if scale == "yes/no" else 10 if scale == "log" else 0.05 * abs(R.get("overall") or 1)
    sizes = {e["column"]: e for e in (D or {}).get("effects", []) if e["kind"] == "size"}
    for g in groups:
        z = sizes.get(g["column"])
        if z and not real.get(g["column"]):
            # a size: doubling it goes with N times the outcome, like for like
            clear = z["clear"]
            lo, hi = sorted((z["low"], z["high"]))
            level = "weak" if not clear else "strong" if abs(lo - 1) >= 0.1 else "suggestive"
            word = {"strong": "Strong evidence", "suggestive": "Suggestive evidence", "weak": "Weak evidence"}[level]
            g["evidence"] = {"level": level, "low": lo, "high": hi, "clear": clear,
                             "text": f"{word}: compared like for like, doubling {g['name'].lower()} goes with "
                                     f"{lo:.2f} to {hi:.2f} times the {R['target_name'].lower()}."}
            continue
        r = real.get(g["column"]) or nums.get(g["column"])
        pair = _pair(D, g)
        if pair:                                         # the headline's own two groups, like for like
            r = {**(r or {}), **pair}
        if not r or r.get("low") is None:
            continue
        lo, hi = sorted((abs(r["low"]), abs(r["high"]))) if r["low"] * r["high"] > 0 else (0.0, max(abs(r["low"]), abs(r["high"])))
        clear = r["low"] * r["high"] > 0
        level = "weak" if not clear else "strong" if lo >= strong else "suggestive"
        ev = {"level": level, "low": lo, "high": hi, "clear": clear, "pair": bool(r.get("pair")),
              **({"raw": r["raw"], "fair": r["fair"]} if r.get("pair") else {}),
              "from": r.get("from"), "to": r.get("to"), "level_name": r.get("level"), "reference": r.get("reference")}
        span = _gap_span(lo, hi, scale, R.get("unit"), up=(r["low"] + r["high"]) >= 0)
        ev["up"], ev["span"] = (r["low"] + r["high"]) >= 0, span
        named = isinstance(r.get("level"), str) and r.get("reference") is not None    # a kind, not a number
        bare = named and re.fullmatch(r"[\d.]+", str(r.get("level")))           # children '2 against 0'
        what = (f", {g['name'].lower()} {r.get('level')} against {r.get('reference')}" if bare
                else f", {r.get('level')} against {r.get('reference')}" if named
                else f", comparing {g['name'].lower()} {_num_word(r['level'])} with {_num_word(r['reference'])}"
                if r.get("level") is not None and r.get("reference") is not None else f", comparing {g['name'].lower()} {_num_word(r['to'])} with {_num_word(r['from'])}"
                if r.get("from") is not None else "")
        ev["pair_words"], ev["first"], ev["point"] = what[2:], r.get("raw"), r.get("fair")
        word = {"strong": "Strong evidence", "suggestive": "Suggestive evidence", "weak": "Weak evidence"}[level]
        raw = r.get("raw")
        flips = (r["raw"] * r["fair"] < 0 and abs(r["raw"]) >= 1) if r.get("pair") else r.get("verdict") == "flips"
        flip = ", the other way round" if clear and flips else ""
        first = (f" (at first sight: {_first_sight(raw, scale, R.get('unit'))}{flip})"
                 if raw is not None and abs(raw) >= 1 and (g["column"] in real or r.get("pair")) and scale != "yes/no" else "")
        tied = ((D or {}).get("overlap") or {}).get(g["column"])
        if tied and not clear:
            # engine size moves with horsepower and weight: no gap shown is not 'no effect', it can't be told apart
            ev.update(level="tied", text=f"Can't be told apart like for like: the other columns predict "
                                         f"{g['name'].lower()} almost fully ({_pct(tied)} on rows held back), so "
                                         "its own share can't be measured.")
            g["evidence"] = ev
            continue
        ev["text"] = (f"{word}: compared like for like, the gap is still {span}{what}{first}." if clear else
                      f"{word}: compared like for like, there may be no gap at all (between none and "
                      f"{_gap_span(0, hi, scale, R.get('unit'), True).split(' to ')[-1]}){what}.")
        g["evidence"] = ev


def _pair(D, g) -> dict | None:
    """The headline's two groups (Mumbai and Bhiwadi) compared like for like, from the model's own effects and
    their covariance: b_hi − b_lo with its 95% range. Only where both are kinds of the model (not '(other)')."""
    if (D or {}).get("scale") in (None, "yes/no"):
        return None
    show = (lambda v: (math.exp(v) - 1) * 100) if D["scale"] == "log" else (lambda v: v)
    raw = (g["high"]["value"] / g["low"]["value"] - 1) * 100 if D["scale"] == "log" and g["low"]["value"] else \
        g["high"]["value"] - g["low"]["value"]
    num = lambda v: float(v) if re.fullmatch(r"\d+(?:\.\d+)?", str(v).strip()) else None
    e = next((e for e in D.get("effects", []) if e["column"] == g["column"] and e["kind"] == "number" and "b" in e), None)
    hx, lx = num(g["high"]["group"]), num(g["low"]["group"])
    if e and hx is not None and lx is not None and hx != lx and not (e["logged"] and min(hx, lx) <= 0):
        # a count (3 children against 1): the model's slope over the same step
        step = (math.log(hx) - math.log(lx)) if e["logged"] else hx - lx
        d, se = e["b"] * step, abs(e["se"] * step)
        return {"low": show(d - 1.96 * se), "high": show(d + 1.96 * se), "fair": show(d), "raw": raw,
                "level": str(g["high"]["group"]), "reference": str(g["low"]["group"]), "pair": True}
    C = ((D or {}).get("contrasts") or {}).get(g["column"])
    if not C or g.get("kind") != "category":
        return None
    norm = lambda v: re.sub(r"\s+", " ", str(v)).strip().lower()
    at = {norm(v): i for i, v in enumerate(C["levels"])}
    a, b = at.get(norm(g["high"]["group"])), at.get(norm(g["low"]["group"]))
    if a is None or b is None or a == b:
        return None
    d = C["b"][a] - C["b"][b]
    var = C["cov"][a][a] + C["cov"][b][b] - 2 * C["cov"][a][b]
    se = math.sqrt(max(var, 0.0))
    return {"low": show(d - 1.96 * se), "high": show(d + 1.96 * se), "fair": show(d), "raw": raw,
            "level": str(g["high"]["group"]), "reference": str(g["low"]["group"]), "pair": True}


def _first_sight(v, scale, unit) -> str:
    """The same pair's gap before anything is held equal, in the same form as the range next to it."""
    if scale == "yes/no":
        return f"{abs(v):.0f} points"
    if scale == "log":
        return f"{1 + v / 100:.1f} times as much" if v >= 100 else f"{'+' if v >= 0 else '−'}{abs(v):.0f}%"
    return ("+" if v >= 0 else "−") + _fmt(abs(v), unit)


def _gap_span(lo, hi, scale, unit, up=True) -> str:
    """A like-for-like range said plainly: '13 to 21 points', '+12% to +18%', '4.5 to 5.2 times as much'."""
    if scale == "yes/no":
        return f"{lo:.0f} to {hi:.0f} points"
    if scale == "log":
        if up and lo >= 100:
            return f"{1 + lo / 100:.1f} to {1 + hi / 100:.1f} times as much"
        sign = "+" if up else "−"
        return f"{sign}{lo:.0f}% to {sign}{hi:.0f}%"
    return f"{_fmt(lo, unit)} to {_fmt(hi, unit)}"


IMPORTANCE = {"high": "Matters a lot", "medium": "Matters somewhat", "low": "Matters little"}


def _importance(R, groups, D=None) -> None:
    """How much a finding matters, apart from how sure it is: the share of all outcome rows its top group holds
    (and their value, where there is one). A lot from 30%, somewhat from 10%, little below. Always with its
    numbers. g['importance'] = {'level', 'text'}; the combination gets the same."""
    if R.get("kind") == "value":
        shares = {e["column"]: e["share"] for e in (D or {}).get("explained", [])}
        for g in groups:
            sh = shares.get(g["column"])
            if sh is None:
                continue
            level = "high" if sh >= 0.15 else "medium" if sh >= 0.05 else "low"
            g["importance"] = {"level": level, "text": f"{IMPORTANCE[level]}: on its own, {g['name'].lower()} accounts for "
                                                       f"{_pct(sh)} of the differences in {R['target_name'].lower()}."}
        return
    V = R.get("value")
    n_ = R.get("noun") or "rows"
    did = R.get("did")
    who = f"{n_} who {did}" if did else (f"{n_} marked {R['target_name'].lower()}" if str(R["yes"]).lower() in
                                         ("yes", "true", "1") else f"{n_} with {R['target_name'].lower()} {R['yes']}")
    def label(share, yes, value=None):
        level = "high" if share >= 0.3 else "medium" if share >= 0.1 else "low"
        # 'of all customers with churn = yes (1,655)' read as a puzzle: say where they were
        text = (f"{IMPORTANCE[level]}: {_pct(share)} of all {who} were in this group ({indian(yes)})"
                + (f", with {V['name'].lower()} of {_fmt(value, V['unit'])}" if V and value is not None else "") + ".")
        return {"level": level, "text": text}
    for g in groups:
        imp = g.get("impact")
        if imp and imp["yes"]:
            g["importance"] = label(imp["share"], imp["yes"], imp.get("value"))
    sg = R.get("segment")
    if sg and R.get("count"):
        sg["importance"] = label(sg["yes"] / R["count"], sg["yes"])


def _test_plan(R, w) -> dict:
    """How to find out whether a what-if is real: a random half gets the change, the other half doesn't. The
    smallest difference such a test can see (95% sure, 80% power: about 2.8 standard errors) is said next to the
    difference expected, so a test too small to tell is called that before anyone runs it."""
    n_ = R.get("noun") or "rows"
    t = R["target_name"].lower()
    rate = next((r["value"] for g in R["groups"] if g["column"] == w["column"] for r in g["rows"]
                 if str(r["group"]) == str(w["from"])), R["overall"])
    half = max(w["reach"] // 2, 1)
    can_see = 100 * 2.8 * math.sqrt(2 * rate * (1 - rate) / half)          # points, between the two halves
    lo, hi = 100 * MOVE * abs(w["fair"]) / 100, 100 * MOVE * abs(w["raw"]) / 100   # expected, if 1 in 5 take it
    lo, hi = sorted((lo, hi))
    verdict = ("big enough to see it" if can_see <= lo else
               "may be too small to see the low end" if can_see <= hi else
               f"too small to see it with these {indian(w['reach'])}: it needs a bigger change (more than 1 in 5 "
               "taking it up) or a longer test")
    return {"who": f"the {indian(w['reach'])} {n_} with {w['name'].lower()} {w['from']}",
            "split": "half, picked at random, get the offer; the other half carry on as now",
            "measure": f"the {t} rate in each half after a few months" + (
                f", and {R['value']['name'].lower()}" if R.get("value") else ""),
            "can_see": can_see, "expect_low": lo, "expect_high": hi, "verdict": verdict,
            "decide": "scale up if the offered half is clearly lower (its 95% range stays below the other's); "
                      "otherwise change the offer or stop",
            "yours": "what exactly to offer, and its cost",
            "lines": [["Who", f"the {indian(w['reach'])} {n_} with {w['name'].lower()} {w['from']}"],
                      ["How", "half, picked at random, get the offer; the other half carry on as now"],
                      ["Measure", f"the {t} rate in each half after a few months"
                       + (f", and {R['value']['name'].lower()}" if R.get("value") else "")],
                      ["Size", f"such a test can see a gap of about {can_see:.0f} points; if 1 in 5 take the offer, "
                               f"expect about {lo:.0f}" + (f" to {hi:.0f}" if round(hi) != round(lo) else "") + f": {verdict}"],
                      ["Decide", "scale up if the offered half is clearly lower; otherwise change the offer or stop"],
                      ["Yours to decide", "what exactly to offer, and what it costs"]]}


NOT_HERE = [(r"reason|cause|why|feedback|complain|comment|survey|nps|satisf", "why_",
             "Why {who}: no column says why, so the reasons are not in this file."),
            (r"cost|margin|profit", "cost", "Costs and margins: not in the file, so money here is {value} only, not profit.")]


def _unknown(R, frame, rec, D=None) -> list[str]:
    """What this file can't answer, said from what is actually missing (never a fixed list)."""
    cols = " ".join(str(c) for c in frame.columns)
    display_names = {g["column"]: g["name"].lower() for g in R.get("groups", [])}
    n_ = R.get("noun") or "rows"
    did = R.get("did")
    who = (f"{n_} {did}" if did else f"{n_} have {R['target_name'].lower()} = {R['yes']}") if R["kind"] == "rate" \
        else f"{R['target_name'].lower()} is higher or lower"
    out = []
    if R["kind"] == "rate" and not re.search(NOT_HERE[0][0], cols, re.I):
        out.append(NOT_HERE[0][2].format(who=who))       # a price's 'why' is its columns; a choice's isn't
    if R.get("value") and not re.search(NOT_HERE[1][0], cols, re.I):
        out.append(NOT_HERE[1][2].format(value=R["value"]["name"].lower()))
    if not ((rec.get("dataset") or {}).get("time_column")):
        out.append(f"When: there are no dates, so it can't show when {n_} {did or 'changed'}, or any trend.")
    pop = ((rec.get("person") or {}).get("population") or "not sure")
    if pop != "all":
        out.append(f"Other {n_}: the file may not hold all of them, so the shares may not hold for all.")
    strongest = [e["column"] for e in (D or {}).get("explained", [])[:3]]
    said_after = str(((rec.get("person") or {}).get("followups") or {}).get("after_cols") or "")
    if strongest and not said_after:
        names = ", ".join(display_names.get(c, c) for c in strongest)
        t_ = R["target_name"].lower()
        out.append(f"Order of events: check that {names} are recorded before {t_} is known; one filled in "
                   f"afterwards would only seem to explain {t_} because it follows it.")
    if R["kind"] == "value" and not R.get("unit") and re.search(r"charge|price|amount|cost|salary|fee|income|pay|value|"
                                                              r"spend|revenue", R["target_name"], re.I):
        out.append(f"Currency: the file doesn't say what {R['target_name'].lower()} is measured in.")
    out.append("Cause and effect: these are links; only a test (a random half gets a change) can show that a change "
               "makes the difference.")
    return out


def _benchmark(R, D, frame, y, cleaned) -> dict | None:
    """For a price with a size and a place (flats: amount, area, city): the typical price per unit of size in each
    place, straight from the rows (no model). What a buyer or a seller can hold a single price against."""
    main, size = D.get("main"), D.get("size")
    if not main or not size or main not in frame.columns:
        return None
    from .drivers import REAL_SIZE
    if not REAL_SIZE.search(str(size)):
        return None                                      # 'charges per year of age' is no benchmark: a real size only
    parts = str(size).split(" or ")
    if size in frame.columns:
        area = rel.numbers(frame[size])
    elif len(parts) == 2 and all(p in frame.columns for p in parts):
        a, b = rel.numbers(frame[parts[0]]), rel.numbers(frame[parts[1]])
        area = np.where(np.isnan(a), b, a)
    else:
        return None
    yv = y.to_numpy(dtype=float)
    ok = ~np.isnan(yv) & ~np.isnan(area) & (area > 0)
    per = np.full(len(yv), np.nan)
    per[ok] = yv[ok] / area[ok]
    lab = rel.labels(frame[main]).astype("string").fillna("(empty)").to_numpy(dtype=object)
    rows = []
    for k in pd.unique(lab[ok]):
        m = ok & (lab == k)
        if m.sum() >= 30 and k != "(empty)":
            rows.append({"group": str(k), "value": float(np.nanmedian(per[m])), "rows": int(m.sum())})
    if len(rows) < 3:
        return None
    rows.sort(key=lambda r: -r["value"])
    unit_of = (cleaned.units or {}).get(parts[0]) or (cleaned.units or {}).get(size) or ""
    per_word = f"per {unit_of}" if unit_of else f"per unit of {display(cleaned, parts[0]).lower()}"
    unit = R.get("unit")
    top, low = rows[0], rows[-1]
    text = (f"Typical {R['target_name'].lower()} {per_word}, in each {display(cleaned, main).lower()} with at least 30 "
            f"rows: from {_fmt(top['value'], unit)} in {top['group']} down to {_fmt(low['value'], unit)} in "
            f"{low['group']}.")
    return {"main": display(cleaned, main), "per": per_word, "rows": rows[:40], "text": text,
            "chart": {"type": "bars", "title": f"Typical {R['target_name'].lower()} {per_word}, by "
                                                f"{display(cleaned, main).lower()}",
                      "rows": [{"label": r["group"], "value": r["value"], "shown": _fmt(r["value"], unit), "n": r["rows"]}
                               for r in (rows if len(rows) <= 16 else rows[:8] + rows[-8:])]}}


MOVE = 0.2                 # 'if 1 in 5 of them moved': a modest share, the same for every what-if


def _whatif(R, D, groups, row_labels, y, cant, frame) -> list[dict]:
    """For each real factor the person can change: the rows in its worst group that have not had the outcome yet,
    and how many fewer (or more) would have it if 1 in 5 of them were in the next better group. A range: the low
    end is the like-for-like gap (rows alike in everything else), the high end the gap at first sight. Only a
    test can say where in the range the truth is."""
    tone = R.get("tone")
    if tone not in ("bad", "good") or not D:
        return []
    yv = y.to_numpy(dtype=float)
    V = R.get("value")
    val = rel.numbers(frame[V["column"]]) if V else None
    out = []
    G = D.get("groups") or {}
    for r in R.get("real") or []:
        if r["verdict"] not in ("real", "partly") or r["column"] in cant:
            continue
        g = next((g for g in groups if g["column"] == r["column"] and g["kind"] == "category"), None)
        labs = row_labels.get(r["column"])
        if g is None or labs is None:
            continue
        if r.get("main") and G.get("rows"):
            fair = {_word(x["group"]): float(x["fair"]) for x in G["rows"]}
        else:
            fair = {_word(e["level"]): float(e["fair"]) for e in D.get("effects", []) if e["column"] == r["column"]
                    and e.get("level") is not None}
            ref = next((_word(e["reference"]) for e in D.get("effects", []) if e["column"] == r["column"]), None)
            if ref is not None:
                fair.setdefault(ref, 0.0)
        rates = {_word(x["group"]): x["value"] for x in g["rows"] if _word(x["group"]) in fair}
        lab_of = {_word(x["group"]): str(x["group"]) for x in g["rows"]}
        if len(rates) < 2:
            continue
        worse = max if tone == "bad" else min
        frm = worse(rates, key=rates.get)
        better = [k for k in rates if (rates[k] < rates[frm] if tone == "bad" else rates[k] > rates[frm])]
        if not better:
            continue
        to = min(better, key=lambda k: abs(rates[k] - rates[frm]))           # the next step, not the far end
        d_fair, d_raw = fair[to] - fair[frm], 100 * (rates[to] - rates[frm])
        if d_fair * d_raw <= 0:
            continue                                     # like for like it points the other way: no advice
        reach_m = (labs == lab_of[frm]) & (yv == 0)
        reach = int(reach_m.sum())
        lo, hi = sorted((reach * MOVE * abs(d_fair) / 100, reach * MOVE * abs(d_raw) / 100))
        if hi < max(5, 0.02 * R["count"]):
            continue                                     # a handful of people: not worth a line
        w = {"column": r["column"], "name": r["name"], "from": frm, "to": to, "reach": reach, "move": MOVE,
             "low": lo, "high": hi, "fair": d_fair, "raw": d_raw}
        if V and reach:
            # what a moved row would be worth after the move: the 'to' group's value (a DSL bill, not a fibre bill)
            each = float(np.nanmean(val[(labs == lab_of[to]) & (yv == 0)]))
            was = float(np.nanmean(val[reach_m]))
            moved = reach * MOVE
            # the move itself changes what each moved row brings in: fibre to DSL is $34 less a month each
            w.update(value_each=each, value_low=lo * each, value_high=hi * each, value_was=was,
                     value_moved=moved * (each - was))
        out.append(w)
    return out


def _segment(R, groups, row_labels, yv):
    """The two-column group with the most extra yes rows (rows x how far its rate is above the overall rate),
    kept only when its rate beats both of its parts alone by 5 points: monthly plan and fibre together, 55% left,
    against 43% and 42% apart."""
    # only findings that hold up like for like: tech support's gap mostly comes from the contract
    cols = [g for g in groups if g["kind"] in ("category", "number") and g["column"] in row_labels
            and (not g.get("fair") or g["fair"][0] == "holds")][:3]
    ok = ~np.isnan(yv)
    overall, best = float(np.nanmean(yv)), None
    need = max(MIN_GROUP, 0.02 * ok.sum())
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a, b = cols[i], cols[j]
            la, lb = row_labels[a["column"]], row_labels[b["column"]]
            rate_a = {r["group"]: r["value"] for r in a["rows"]}
            rate_b = {r["group"]: r["value"] for r in b["rows"]}
            for ga in rate_a:
                ma = (la == str(ga)) & ok
                for gb in rate_b:
                    m = ma & (lb == str(gb))
                    n = int(m.sum())
                    if n < need:
                        continue
                    rate = float(yv[m].mean())
                    if rate < max(rate_a[ga], rate_b[gb]) + 0.05:
                        continue
                    extra = n * (rate - overall)
                    if best is None or extra > best["extra"]:
                        best = {"a": a["column"], "a_name": a["name"], "a_group": str(ga), "a_rate": rate_a[ga],
                                "b": b["column"], "b_name": b["name"], "b_group": str(gb), "b_rate": rate_b[gb],
                                "rows": n, "rate": rate, "yes": int((yv[m] == 1).sum()), "extra": float(extra)}
    return best


def _pct(v, d=None):
    if d is None:
        return share(v)
    return f"{v * 100:.{d}f}%"


def _words(R):
    F, A = [], []
    t, unit = R["target_name"], R["unit"]
    n_ = R.get("noun") or "rows"                      # 'customers' when a row is one customer
    kinds = R.get("_kinds", [])
    yes = R.get("yes")
    if R["kind"] == "rate":
        no = next((str(k) for k in kinds if str(k) != str(yes)), "no")
        F.append({"topic": "overall", "title": f"{t} rate: {_pct(R['overall'])}",
                  "text": f"{indian(R['count'])} of {indian(R['known'])} {n_} have {t.lower()} = {R['yes']}. The findings below show "
                          "which groups are far above or below this.",
                  "chart": {"type": "bars", "title": f"Rows by {t.lower()}",
                            "rows": [{"label": R["yes"], "value": R["count"], "shown": f"{indian(R['count'])} ({_pct(R['overall'])})"},
                                     {"label": _word(no), "value": R["known"] - R["count"],
                                      "shown": f"{indian(R['known'] - R['count'])} ({_pct(1 - R['overall'])})"}]}})
    else:
        word = "Average" if R.get("stat") == "average" else "Typical"
        mid = "The average is" if R.get("stat") == "average" else "The middle value is"
        F.append({"topic": "overall", "title": f"{word} {t.lower()}: {_fmt(R['overall'], unit)}",
                  "text": f"{mid} {_fmt(R['overall'], unit)}; half of the {indian(R['known'])} rows lie between "
                          f"{_fmt(R['q25'], unit)} and {_fmt(R['q75'], unit)}."})
    V = R.get("value")
    if R["kind"] == "rate" and V and V.get("share") is not None:
        F[0]["text"] += (f" Together these {indian(R['count'])} {n_} have {V['name'].lower()} of {_fmt(V['yes'], V['unit'])}: "
                         f"{_pct(V['share'])} of the {_fmt(V['all'], V['unit'])} total.")
    if R["kind"] == "value" and R.get("_spread"):
        F[0]["chart"] = {"type": "columns", "title": f"How many rows, by {t.lower()}", "rows": R.pop("_spread")}
    cur = R.get("currency")
    if cur:
        F[0]["text"] += (f" Only rows in {cur['kept']} ({_pct(cur['share'])}) are used: the file mixes {cur['kinds']} "
                         f"currencies, and amounts in different currencies can't be compared.")
    show = (lambda v: _pct(v)) if R["kind"] == "rate" else (lambda v: _fmt(v, unit))
    what = "rate" if R["kind"] == "rate" else "average" if R.get("stat") == "average" else "typical value"
    weak = []
    for g in R["groups"]:
        hi, lo = g["high"], g["low"]
        verdict = g["fair"][0] if g.get("fair") else "holds"
        if verdict != "holds":
            weak.append(g)
            continue
        if g["kind"] == "per":
            per = g["per"].lower()
            pshow = lambda v: f"{_fmt(v, unit)} per {per}"
            F.append({"topic": g["column"], "title": f"{g['name']}: {pshow(hi['value'])} in {hi['group']}, "
                      f"{pshow(lo['value'])} in {lo['group']}",
                      "text": f"Compared per {per}, because bigger ones cost more: {t.lower()} is {pshow(hi['value'])} in "
                              f"{hi['group']} ({indian(hi['rows'])} {n_}) against {pshow(lo['value'])} in {lo['group']} "
                              f"({indian(lo['rows'])} {n_}), about {hi['value'] / lo['value']:.1f}× apart. The typical {t.lower()} "
                              f"alone ({show(hi['typical'])} in {hi['group']}, {show(lo['typical'])} in {lo['group']}) mixes in size.",
                      "chart": {"type": "bars", "title": f"{t} per {per}, by {g['name'].lower()}", "sort": True,
                                "rows": [{"label": r["group"], "value": r["value"], "shown": _fmt(r["value"], unit), "n": r["rows"]}
                                         for r in g["rows"]]}})
            continue
        lead = f"{t} rate" if R["kind"] == "rate" else f"{'Average' if what == 'average' else 'Typical'} {t.lower()}"
        at = (lambda grp: f"when {g['name'].lower()} is {grp}") if g["kind"] == "number" else (lambda grp: f"for {grp}")
        text = (f"{lead}: {show(hi['value'])} {at(hi['group'])} ({indian(hi['rows'])} {n_}), against "
                f"{show(lo['value'])} {at(lo['group'])} ({indian(lo['rows'])} {n_}).")
        imp = g.get("impact")
        if imp and imp["yes"]:
            text += (f" The {hi['group']} {n_} hold {indian(imp['yes'])} of the {indian(imp['of'])} with {t.lower()} = "
                     f"{R['yes']} ({_pct(imp['share'])})"
                     + (f", with {V['name'].lower()} of {_fmt(imp['value'], V['unit'])}." if V and "value" in imp else "."))
        if g.get("mostly"):
            m = g["mostly"]
            text += (f" But {_pct(m['share'])} of the {hi['group']} {n_} have {m['name'].lower()} = {m['level']}, "
                     f"which also goes with {t.lower()}: part of this gap may be about that.")
        if (g.get("kinds") or 0) > MAX_LEVELS + 2:
            text += (f" Shown: the {MAX_LEVELS // 2} highest, the {MAX_LEVELS // 2} lowest and the 3 most common of the "
                     + (f"{indian(g['kinds'])} most common {g['name'].lower()} groups." if g.get("capped") else
                        f"{indian(g['kinds'])} {g['name'].lower()} groups big enough to compare (500 rows, or 2% "
                        "of rows, each)."))
        if g.get("not_recorded"):
            text += (f" Every {g['not_recorded']} row has {t.lower()} = 0: it is probably not recorded for "
                     f"{g['not_recorded']}, rather than truly zero, so this gap says little.")
        elif g.get("fair"):
            text += f" {g['fair'][1][:1].upper() + g['fair'][1][1:]}."
        what_t = f"{t.lower()} rate" if R["kind"] == "rate" else f"{'average' if what == 'average' else 'typical'} {t.lower()}"
        title = (f"{g['name']}: {what_t} {show(hi['value'])} when {hi['group']}, against {show(lo['value'])} when {lo['group']}"
                 if g["kind"] == "number" else
                 f"{g['name']}: highest for {hi['group']} ({show(hi['value'])}), lowest for {lo['group']} ({show(lo['value'])})")
        big = max(g["rows"], key=lambda r: r["rows"])
        if g["kind"] == "category" and big is not hi and big is not lo and big["rows"] >= 0.4 * R["known"]:
            # women are 79% of a salary survey: the headline names them, not only the two ends
            share = _pct(big["rows"] / R["known"])
            what_ = f"{t.lower()} rate" if R["kind"] == "rate" else f"{'average' if what == 'average' else 'typical'} {t.lower()}"
            title += f"; the largest group, {big['group']} ({share} of {n_}): {show(big['value'])}"
            text += f" The largest group is {big['group']} ({share} of {n_}, {indian(big['rows'])}), with a {what_} of {show(big['value'])}."
        F.append({"topic": g["column"], "title": title, "text": text, "chart": _chart(R, g, show)})
    seg = R.get("segment")
    if seg and R["kind"] == "rate":
        part = lambda name, grp: f"{name.lower()} {grp}"
        a, b = part(seg["a_name"], seg["a_group"]), part(seg["b_name"], seg["b_group"])
        F.insert(min(len(F), 4), {
            "topic": f"segment:{seg['a']}+{seg['b']}", "title": f"Together: {a} and {b}, {t.lower()} rate {_pct(seg['rate'])}",
            "text": f"{indian(seg['rows'])} {n_} have both {a} and {b}; {_pct(seg['rate'])} of them have {t.lower()} = "
                    f"{R['yes']}, against {_pct(seg['a_rate'])} for {a} and {_pct(seg['b_rate'])} for {b} on their own. "
                    f"They hold {indian(seg['yes'])} of the {indian(R['count'])} ({_pct(seg['yes'] / R['count'])}).",
            "chart": {"type": "bars", "title": f"{t} rate: both together, and each on its own",
                      "ref": R["overall"], "ref_label": "overall", "ref_shown": _pct(R["overall"]),
                      "rows": [{"label": f"{a} and {b}", "value": seg["rate"], "shown": _pct(seg["rate"]), "n": seg["rows"]},
                               {"label": a, "value": seg["a_rate"], "shown": _pct(seg["a_rate"])},
                               {"label": b, "value": seg["b_rate"], "shown": _pct(seg["b_rate"])}]}})
    real = R.get("real") or []
    if len(real) >= 2:
        F.append(_real_finding(R, real))
        weak = []                                        # said here, line by line, instead of 'also linked'
    if weak:
        names = [g["name"].lower() for g in weak]
        def left(g):                                     # what is left like for like, when it is still clear
            f = g.get("fair") or ()
            return f" (like for like: {f[2]})" if len(f) > 2 and f[2] else ""
        parts = "; ".join(f"{g['name'].lower()}: {show(g['high']['value'])} for {g['high']['group']} vs "
                          f"{show(g['low']['value'])} for {g['low']['group']}{left(g)}" for g in weak)
        mixed = [g for g in weak if g["fair"][0] == "mixed"]
        why = ("Most of each gap goes away when every other column is held equal" if mixed
               else "These columns move together, so the data can't tell which of them matters")
        F.append({"topic": "also", "title": "Also linked, but much less once the rest is the same: " + ", ".join(names),
                  "text": f"{parts}. {why}.",
                  "chart": _chart(R, weak[0], show), "columns": [g["column"] for g in weak]})
    if R["kind"] == "rate" and R.get("tone") in ("bad", "good") and R["groups"]:
        overall = R["overall"]
        best = None
        for g in R["groups"]:
            if (g.get("fair") and g["fair"][0] != "holds") or g.get("time"):    # the past can't be acted on
                continue
            pick = g["high"] if R["tone"] == "bad" else g["low"]
            gap = abs(pick["value"] - overall)
            if pick["rows"] >= 0.05 * R["known"] and (best is None or gap * pick["rows"] > best[0]):
                best = (gap * pick["rows"], g, pick)
        seg = R.get("segment")
        if seg and R["tone"] == "bad" and seg["yes"] >= 0.3 * R["count"] and not R.get("whatif"):
            # with what-ifs, the actions are those; the combination is already a finding
            # the combination holds more of the problem than any one group: the advice points at it, as the finding does
            a, b = f"{seg['a_name'].lower()} = {seg['a_group']}", f"{seg['b_name'].lower()} = {seg['b_group']}"
            A.append({"title": f"Start with the {n_} that have both {a} and {b}.",
                      "text": f"{indian(seg['rows'])} {n_} have both, with a {t.lower()} rate of {_pct(seg['rate'])} against "
                              f"{_pct(overall)} overall, and they hold {indian(seg['yes'])} of the {indian(R['count'])} "
                              f"({_pct(seg['yes'] / R['count'])})."})
            best = None
        if best and not R.get("whatif"):                 # what-ifs say it with a number: no general 'start with'
            _, g, pick = best
            word = "highest" if R["tone"] == "bad" else "lowest"
            A.append({"title": f"Start with {g['name'].lower()} = {pick['group']}.",
                      "text": f"{indian(pick['rows'])} {n_} have {g['name'].lower()} = {pick['group']}, with a {t.lower()} rate of "
                              f"{show(pick['value'])} against {_pct(overall)} overall: the {word} among the big groups"
                              + (f", and {g['fair'][1]}" if g.get("fair") and g["fair"][0] == "holds" else "")
                              + "."})                    # 'a link, not proof of cause' is said once, under Limits
    did = R.get("did")
    for k, w in enumerate(R.get("whatif") or []):
        # one what-if per real factor that can be changed: who it reaches, and a range, never one confident number
        V = R.get("value")
        fewer = "fewer" if R.get("tone") == "bad" else "more"
        happen = f"have {did}" if did else f"be marked {t.lower()}"
        flag = str(w["from"]).lower() in ("yes", "no") and str(w["to"]).lower() in ("yes", "no")
        moved = (f"no longer had {w['name'].lower()}" if flag and str(w["from"]).lower() == "yes" else
                 f"had {w['name'].lower()}" if flag else f"moved to {w['to']}")
        not_yet = f"have not {did}" if did and R.get("tone") == "bad" else f"are not marked {t.lower()}"
        lead = "" if R.get("cant_change_said") else f"If {w['name'].lower()} is something you can change: "
        lo, hi = round(w["low"]), round(w["high"])
        span = f"about {indian(lo)}" if lo == hi else f"between about {indian(lo)} and {indian(hi)}"
        who = (f"with {w['name'].lower()}" if flag and str(w["from"]).lower() == "yes" else
               f"without {w['name'].lower()}" if flag else f"with {w['name'].lower()} {w['from']}")
        text = (f"{lead}{indian(w['reach'])} {n_} {who} {not_yet}. If 1 in 5 of them {moved}, {span} {fewer} {n_} "
                f"would {happen}")
        if V and "value_low" in w and REVENUE.search(f"{V['column']} {V['name']}"):
            text += (f"; at the {w['to']} average {V['name'].lower()} of {_fmt(w['value_each'], V['unit'])}, that keeps "
                     f"{_fmt(w['value_low'], V['unit'])} to {_fmt(w['value_high'], V['unit'])} in {V['name'].lower()}"
                     + (" a month" if re.search(r"month", f"{V['column']} {V['name']}", re.I)
                        and not re.search(r"month", V["name"], re.I) else ""))
            if w.get("value_moved", 0) < -0.1 * w["value_low"]:
                net_hi = w["value_high"] + w["value_moved"]
                text += (f". But the {indian(round(w['reach'] * MOVE))} who move would each bring in "
                         f"{_fmt(w['value_each'], V['unit'])} instead of {_fmt(w['value_was'], V['unit'])}: "
                         f"{_fmt(-w['value_moved'], V['unit'])} less in all, "
                         + (f"more than the gain. On {V['name'].lower()} alone this move loses; costs and "
                            "margins are not in the file" if net_hi < 0 else "which eats into the gain"))
        text += (". The low end uses the gap once other columns are taken into account, the high end the plain gap."
                 if k == 0 else ".")
        loses = w.get("value_moved", 0) + w.get("value_high", 0) < 0
        title = (f"Moving {n_} from {w['from']} to {w['to']} ({w['name'].lower()}): unattractive on "
                 f"{(V or {}).get('name', 'value').lower()} alone." if loses else
                 f"{w['name']}: fewer {n_} {who}." if flag else f"{w['name']}: move {n_} from {w['from']} to {w['to']}.")
        # what to do, in a line; the scenario's arithmetic goes under 'Details' (readers stumbled on it)
        short = (f"Fewer {n_} would {happen}, but the ones who move would bring in less, so on "
                 f"{(V or {}).get('name', 'value').lower()} alone this loses (see Details)." if loses else
                 f"The link holds once other columns are taken into account (see {w['name']} above). Try it first "
                 f"on a random half of the {n_} {who} and compare the two halves.")
        A.append({"title": title, "text": text, "short": short,
                  "lever": w["column"]})
    if R.get("kind") == "value" and not R.get("whatif"):
        # a price or an amount: nothing to move, so the use is judging one value fairly
        rank = {"high": 0, "medium": 1, "low": 2}
        sure = sorted((g for g in R.get("groups", []) if (g.get("evidence") or {}).get("level") == "strong"),
                      key=lambda g: rank.get((g.get("importance") or {}).get("level"), 3))[:3]
        t = R["target_name"].lower()
        if R.get("benchmark"):
            B = R["benchmark"]
            A.append({"title": f"Judge one {t} against its own {B['main'].lower()}.",
                      "text": f"Use the typical {t} {B['per']} for that {B['main'].lower()} (under 'What to use it "
                              f"for'), not the overall typical value: one figure for all of them hides how far they differ."})
        if sure:
            A.append({"title": f"Judge one {t} figure against cases with the same "
                               f"{_num_and([g['name'].lower() for g in sure])}.",
                      "text": "These make the biggest differences once other columns are taken into account (their "
                              "findings above give the figures)."})
    if R.get("leaks"):
        L = [x["name"] for x in R["leaks"]]
        it = "it" if len(L) == 1 else "they"
        A.append({"title": f"Left out because {it} would give the answer away: {_num_and(L)}.",
                  "text": f"{_num_and(L)} {'moves' if len(L) == 1 else 'move'} almost exactly with "
                          f"{R['target_name'].lower()}, so {it} would 'explain' everything and teach nothing."})
    return F, A


def _num_and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _cramer(a: pd.Series, b: pd.Series) -> float:
    t = pd.crosstab(a, b)
    if t.shape[0] < 2 or t.shape[1] < 2:
        return 0.0
    n = t.to_numpy().sum()
    exp = np.outer(t.sum(axis=1), t.sum(axis=0)) / n
    chi = ((t.to_numpy() - exp) ** 2 / np.where(exp == 0, 1, exp)).sum()
    return float(np.sqrt(chi / (n * (min(t.shape) - 1))))


def _classes_review(f, frame, target, lab, kinds, R):
    """An outcome with a few answers (a species, a grade, a plan): which kind each group mostly is."""
    cleaned = f.cleaned
    y = lab.map(_lab)
    counts = y.value_counts()
    if len(counts) > 10:                               # many answers: the 9 commonest, the rest together
        top = counts.iloc[:9]
        if top.sum() < 0.6 * counts.sum():
            # 16,641 wineries: no handful of them covers most rows, so there is nothing to say per answer
            R.update(kind="classes", known=int(counts.sum()), classes=[], groups=[], leaks=[], actions=[],
                     findings=[{"topic": "overall", "title": f"{R['target_name']} has {indian(len(counts))} different values: too many to explain",
                                "text": f"The 9 most common cover only {_pct(top.sum() / counts.sum())} of the rows, so "
                                        f"no handful of them stands for the file. Choose a column with fewer kinds (up to "
                                        "10), or a number, to see what goes with it."}])
            return R
        other = "Other (" + f"{indian(len(counts) - 9)} more)"
        y = y.where(y.isin(top.index) | y.isna(), other)
    ok = y.notna()
    shares = y[ok].value_counts(normalize=True)
    R.update(kind="classes", known=int(ok.sum()), classes=[{"kind": str(k), "share": float(v)} for k, v in shares.items()])
    left_out = {p["column"]: p.get("why", "") for p in f.plan if p.get("use") == "left out"}
    R["leaks"] = [{"column": c, "name": display(cleaned, c), "why": w,
                   "plain": f"{display(cleaned, c)} names the answer itself, so it would give it away"}
                  for c, w in left_out.items() if _gives_away(w)]
    used = [p["column"] for p in f.plan if p.get("use") == "feature" and p["column"] in frame.columns]
    scored = []
    for col in used:
        x = frame[col]
        xn = rel.numbers(x)
        if _numeric(x, xn, 6):
            bins = _bins(xn)
            if not bins:
                continue
            lab_x = pd.Series([next((label for lo, hi, label in bins if (v >= lo) and (v < hi)), None) if v == v else None
                               for v in xn], index=frame.index)
            order = [b[2] for b in bins]
        else:
            lab_x = rel.labels(x).map(_lab)
            top = lab_x.value_counts()
            if len(top) > 30:
                continue
            order = list(top.index[:MAX_LEVELS])
        both = ok & lab_x.notna()
        if both.sum() < MIN_GROUP:
            continue
        scored.append((_cramer(lab_x[both], y[both]), col, lab_x, order))
    scored.sort(key=lambda t: -t[0])
    groups = []
    for v, col, lab_x, order in scored[:TOP_COLUMNS]:
        if v < 0.1:
            break
        rows = []
        for level in order:
            part = y[(lab_x == level) & ok]
            if len(part) < MIN_GROUP:
                continue
            vc = part.value_counts(normalize=True)
            rows.append({"group": str(level), "kind": str(vc.index[0]), "value": float(vc.iloc[0]), "rows": int(len(part)),
                         "mix": {str(k): float(s) for k, s in vc.items()}})
        if len(rows) >= 2:
            from .explore import meanings
            groups.append({"column": col, "name": display(cleaned, col), "strength": v, "rows": rows,
                           "place": meanings(cleaned).get(col) == "geo" or bool(re.search(r"island|site|location|region|place", col, re.I))})
    R["groups"] = groups
    F = [{"topic": "overall", "title": f"{R['target_name']}: " + ", ".join(f"{c['kind']} {_pct(c['share'])}" for c in R["classes"][:4]),
          "text": f"{indian(R['known'])} rows, {len(R['classes'])} kinds of {R['target_name'].lower()}"
                  + (f" (the 9 commonest, and the other {R['classes'][-1]['kind'].split('(')[1].split(' ')[0]} together)."
                     if any(c["kind"].startswith("Other (") for c in R["classes"]) else "."),
          "chart": {"type": "bars", "title": f"Rows by {R['target_name'].lower()}",
                    "rows": [{"label": c["kind"], "value": c["share"], "shown": _pct(c["share"])} for c in R["classes"]]}}]
    for g in groups:
        best = {}
        for r in g["rows"]:                              # for each kind, the group where it is most of the rows
            for k, sh in r["mix"].items():
                if sh > best.get(k, (0, None))[0]:
                    best[k] = (sh, r)
        parts = [f"{k} is {_pct(sh)} of {r['group']}" for k, (sh, r) in sorted(best.items(), key=lambda kv: -kv[1][0])[:3]]
        clean_split = sum(1 for r in g["rows"] if r["value"] >= 0.9)
        F.append({"topic": g["column"], "title": f"{g['name']}: " + "; ".join(parts[:2]),
                  "text": f"By {g['name'].lower()}: " + ". ".join(
                      f"{r['group']}: " + ", ".join(f"{k} {_pct(v)}" for k, v in list(r["mix"].items())[:3]) + f" ({indian(r['rows'])} rows)"
                      for r in g["rows"][:6]) + "."
                          + (f" {clean_split} of its {len(g['rows'])} groups are almost all one kind: it tells the kinds apart well."
                             if clean_split >= 2 else "")
                          + (f" {g['name']} is where they were recorded: it says where each kind is found, not something "
                             "about the kind itself." if g.get("place") else ""),
                  "chart": {"type": "bars", "title": f"Most common {R['target_name'].lower()} in each {g['name'].lower()} group",
                            "rows": [{"label": f"{r['group']} → {r['kind']}", "value": r["value"], "shown": _pct(r["value"]),
                                      "n": r["rows"]} for r in g["rows"]]}})
    rule = _rule(frame, y, used, cleaned)
    if rule:
        R["rule"] = rule
        F.insert(1, {"topic": "rule", "title": f"A simple rule gets {_pct(rule['right'])} right",
                     "text": rule["text"] + f" Checked on rows the rule was not made from: right for {_pct(rule['right'])}, "
                             f"against {_pct(rule['base'])} by always saying the most common kind."})
    R["findings"], R["actions"] = F, []
    return R


def _rule(frame, y, used, cleaned):
    """Two or three questions about numbers that sort the rows into their kinds (a small decision tree), in
    words, with how often it is right on rows it did not see. None when it is not clearly better than a guess."""
    from sklearn.model_selection import cross_val_score
    from sklearn.tree import DecisionTreeClassifier
    nums = [c for c in used if _numeric(frame[c], rel.numbers(frame[c]), 6)]
    ok = y.notna().to_numpy()
    if not nums or ok.sum() < 100:
        return None
    X = np.column_stack([rel.numbers(frame[c]) for c in nums])[ok]
    med = np.nanmedian(X, axis=0)
    X = np.where(np.isnan(X), med, X)
    yy = y[ok].astype(str).to_numpy()
    tree = DecisionTreeClassifier(max_depth=2, min_samples_leaf=max(MIN_GROUP, int(0.02 * len(yy))), random_state=0)
    right = float(cross_val_score(tree, X, yy, cv=5).mean())
    base = float(pd.Series(yy).value_counts(normalize=True).iloc[0])
    if right < base + 0.1:
        return None
    tree.fit(X, yy)
    t = tree.tree_
    name = lambda j: display(cleaned, nums[j]).lower()

    def say(node, depth=0):
        if t.children_left[node] == -1:
            return [tree.classes_[int(np.argmax(t.value[node]))]]
        j, cut = t.feature[node], t.threshold[node]
        lo, hi = say(t.children_left[node], depth + 1), say(t.children_right[node], depth + 1)
        if lo == hi and len(lo) == 1:
            return lo
        return [(name(j), cut, lo, hi)]

    def words(r):
        if isinstance(r[0], str):
            return r[0]
        n, cut, lo, hi = r[0]
        c = _fmt(cut)
        return f"if {n} is above {c}: {words(hi)}; otherwise {words(lo)}"
    tree_said = say(0)
    if isinstance(tree_said[0], str):
        return None
    text = words(tree_said)
    return {"text": text[:1].upper() + text[1:] + ".", "right": right, "base": base}
