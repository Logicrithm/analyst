"""Part 7: the report. What the parts found, in the order an analyst's report has, in plain words.

    rep = report(path, answers={...})                              # every part first, then this
    rep = build_report(records)                                    # from the parts' records
    to_markdown(rep), to_html(rep)                                 # report.md, report.html (one file, offline)

The order is the one a reader needs: the answer first; whether the data is fit to use; what matters most;
fair comparisons (each kind compared with rows of the same main group and size, next to the raw gap a simple
comparison shows); whether it can be predicted, against the best simple rule as well as a plain guess; whether
to trust it; the limits. The details (every cleaning step, every link tested) come last.

Nothing is analysed here. Every number is read from a part's record (the same dicts saved as intake.json,
cleaning.json, exploration.json, features.json, model.json, review.json, and the screen and drivers records)
and each statement keeps where it came from, so a test can check every figure. No AI writes the report.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .numfmt import indian, short, share

SCHEMA_VERSION = 2
MAX_FINDINGS = 5
MAX_HELD = 5
MAX_QUESTIONS = 5
MAX_EXPLAINED = 6
MAX_EFFECTS = 10
TOP_GROUPS, BOTTOM_GROUPS = 5, 3
MIN_EFFECT_ROWS = 30
KINDS = {"cross_sectional": "a snapshot: each row is one thing, seen once", "time_series": "a series over time",
         "panel": "several things, each followed over time", "event_log": "a log of events",
         "experiment": "an experiment: groups given different treatments", "aggregated": "a summary table"}
VERDICT_TONE = {"ready to use": "good", "use with care": "warn", "don't use yet": "bad"}
PLAIN_MODELS = {"straight-line model (ridge)": "a straight-line model",
                "straight-line model (logistic)": "a straight-line model",
                "random forest": "a random forest (many decision trees, averaged)",
                "gradient boosting": "gradient boosting (decision trees, each fixing the last one's misses)",
                "gradient boosting, slower and steadier": "gradient boosting (decision trees, each fixing the last "
                                                          "one's misses)"}


@dataclass
class Report:
    title: str
    sections: list[dict]                            # {"title", "items": [statement]}; statement: {"text", "sources", "kind"}
    records: dict = field(default_factory=dict, repr=False)
    verdict: str | None = None


# ---------------------------------------------------------------- reading records, keeping sources

def resolve(records: dict, part: str, path: str):
    v = records[part]
    for step in path.split("."):
        v = v[int(step)] if isinstance(v, list) else v[step]
    return v


def money(v):
    a = abs(v)
    if a >= 1e7:
        return f"₹{v / 1e7:,.2f} Cr"
    if a >= 1e5:
        return f"₹{v / 1e5:,.2f} L"
    return "₹" + indian(v)


def _sign(v):
    return "+" if v > 0 else "−" if v < 0 else ""


FORMATS = {
    "count": lambda v: indian(int(v)),
    "pct": share,
    "pct1": lambda v: f"{100 * v:.1f}%",
    "num": lambda v: short(v) if abs(v) >= 100 else indian(v, 2),
    "money": money,
    "text": lambda v: str(v),
    "signed": lambda v: f"{_sign(v)}{abs(v):.1f}%",
    "pct_times": lambda v: _times(1 + v / 100),                     # +5,700% reads as 58×, −54% as 0.46×
    "points": lambda v: f"{_sign(v)}{abs(v):.1f} points",           # an effect in percentage points
    "pts": lambda v: f"{abs(v):.0f}",                               # a gap in whole points, no sign
    "signed_num": lambda v: f"{_sign(v)}{short(abs(v))}" if abs(v) >= 100 else f"{_sign(v)}{indian(abs(v), 2)}",
    "signed_money": lambda v: f"{_sign(v)}{money(abs(v))}",
    "times": lambda v: f"{v:.1f}×",
    "times2": lambda v: f"{v:.2f}×",
    "val": lambda v: f"{v:.0f}" if 100 <= abs(v) < 10000 else short(v) if abs(v) >= 10000 else f"{v:.3g}",
}


class Statement:
    """One sentence and where each of its numbers and names came from."""

    def __init__(self, records, kind="text"):
        self.records, self.kind, self.parts, self.sources = records, kind, [], []

    def say(self, text):
        self.parts.append(text)
        return self

    def fact(self, part, path, fmt="num"):
        shown = FORMATS[fmt](resolve(self.records, part, path))
        self.parts.append(shown)
        self.sources.append({"part": part, "path": path, "format": fmt, "shown": shown})
        return self

    def name(self, part, path):
        """A column or group name as people read it ('amount_in_rupees' -> 'amount in rupees')."""
        shown = _readable(resolve(self.records, part, path))
        m = re.fullmatch(r"effects\.(\d+)\.(level|reference)", str(path))
        if part == "drivers" and m:
            shown = _yes_no(self.records["drivers"]["effects"][int(m.group(1))], shown)
        self.parts.append(shown)
        self.sources.append({"part": part, "path": path, "format": "name", "shown": shown})
        return self

    def length(self, part, path):
        """How many items a list in the record has."""
        shown = f"{indian(len(resolve(self.records, part, path)))}"
        self.parts.append(shown)
        self.sources.append({"part": part, "path": path, "length": True, "shown": shown})
        return self

    def count(self, part, path, key, value=True):
        """How many items of a list have item[key] == value (a count the test can redo)."""
        items = resolve(self.records, part, path)
        n = sum(1 for x in items if x.get(key) == value)
        shown = f"{indian(n)}"
        self.parts.append(shown)
        self.sources.append({"part": part, "path": path, "count_of": [key, value], "shown": shown})
        return self

    def done(self):
        return {"text": "".join(self.parts), "sources": self.sources, "kind": self.kind}


SHOWN_NAMES: dict = {}          # cleaned name -> the file's own header in words ('internetservice' -> 'internet service')


def _readable(v) -> str:
    s = str(v)
    if s in ("True", "False"):
        return "yes" if s == "True" else "no"
    if s in SHOWN_NAMES:
        return SHOWN_NAMES[s]
    return re.sub(r"_+", " ", s).strip()


def _yes_no(e, shown) -> str:
    """A 0/1 column ('is active member') reads yes/no, as the findings say it, never 0 and 1."""
    if {str(e.get("level")), str(e.get("reference"))} == {"0", "1"} and shown in ("0", "1"):
        return {"0": "no", "1": "yes"}[shown]
    return shown


def _remember_names(cleaned) -> None:
    SHOWN_NAMES.clear()                                  # this file's names only: another file's can't leak in
    for clean, src in (getattr(cleaned, "names", None) or {}).items():
        if isinstance(src, str) and clean != src:
            words = re.sub(r"([a-z])([A-Z])", r"\1 \2", src)
            words = re.sub(r"\s*\((in|per|as)\b[^)]*\)", "", words)
            words = re.sub(r"[_\s]+", " ", words).strip()
            SHOWN_NAMES[clean] = words.lower() if not re.search(r"[A-Z]{2,}", words) else words


def _unit_format(records, column):
    for c in (records.get("cleaning") or {}).get("table", {}).get("columns", []):
        if c["name"] == column and c.get("unit") == "INR":
            return "money"
    return "num"


def _effect_format(D) -> str:
    return {"log": "signed", "yes/no": "points"}.get(D["scale"], "signed_money" if D.get("unit") == "INR" else "signed_num")


def _value_format(D) -> str:
    return "pct" if D["scale"] == "yes/no" else "money" if D.get("unit") == "INR" else "num"


def _shown_effects(D) -> list[int]:
    """Kinds worth showing: real kinds (not 'other' or 'not given') with enough rows, clear ones first."""
    out = [i for i, e in enumerate(D.get("effects", [])) if e["kind"] == "category"
           and e["level"] not in ("other", "not given") and e.get("rows", 0) >= MIN_EFFECT_ROWS]
    return sorted(out, key=lambda i: (not D["effects"][i]["clear"], -abs(D["effects"][i]["fair"])))


def _held_for_groups(D) -> str:
    return f"{_same_size(D)}, every other column held equal" if D.get("size") else "every other column held equal"


def _same_size(D) -> str:
    """'the same age', 'the same carpet area or super area': the size the model holds equal, by its own name."""
    return f"the same {_readable(D['size']).lower()}"


def _typical_word(D) -> str:
    return "The share with " if D["scale"] == "yes/no" else "Typical "


def _held_equal(D) -> str:
    """What a fair comparison holds equal, in words. One model of every column at once (drivers.py): every
    other column is held equal, not only the main one."""
    return "every other column held equal" + (f", {_readable(D['size']).lower()} included" if D.get("size") else "")


# ---------------------------------------------------------------- the sections

def _leaks(R) -> set:
    """Columns Part 4 left out because they give the answer away (computed from it, or recorded after it)."""
    plan = (R.get("features") or {}).get("plan", [])
    return {p["column"] for p in plan if p.get("use") == "left out" and "leak" in str(p.get("why", "")).lower()}


def _matters(R, kind="finding") -> list[dict]:
    """How much the strongest columns explain, alone and together."""
    D = R.get("drivers")
    if not D or not D.get("explained"):
        return []
    top = [i for i, e in enumerate(D["explained"][:2]) if e["share"] >= 0.01]
    if not top:
        return [Statement(R, kind).say("No single column explains much of ").name("drivers", "target")
                .say(" on its own.").done()]
    st = Statement(R, kind).say("What matters most: ")
    for k, i in enumerate(top):
        if k == 0:
            st.name("drivers", f"explained.{i}.column").say(" alone explains ") \
                .fact("drivers", f"explained.{i}.share", "pct").say(" of the ups and downs in ").name("drivers", "target")
        else:
            st.say("; ").name("drivers", f"explained.{i}.column").say(" alone, ").fact("drivers", f"explained.{i}.share", "pct")
    if D.get("together") is not None:
        st.say(". ").name("drivers", "main").say(" and ").name("drivers", "size").say(" together explain ") \
            .fact("drivers", "together", "pct")
    return [st.say(".").done()]


def _group_line(R, kind="finding") -> list[dict]:
    D = R.get("drivers") or {}
    g = D.get("groups")
    if not g or (g["by"] != "fair" and not g.get("ratio")):
        return []
    hi, lo = 0, len(g["rows"]) - 1
    if g["by"] == "rate":
        fmt = "money" if D.get("unit") == "INR" else "num"
        return [Statement(R, kind).name("drivers", "target").say(" per ").name("drivers", "groups.rate_basis")
                .say(" is ").fact("drivers", "groups.ratio", "times").say(" as high in ").name("drivers", f"groups.rows.{hi}.group")
                .say(" (").fact("drivers", f"groups.rows.{hi}.rate", fmt).say(") as in ").name("drivers", f"groups.rows.{lo}.group")
                .say(" (").fact("drivers", f"groups.rows.{lo}.rate", fmt).say("), the highest and lowest of ")
                .length("drivers", "groups.rows").say(" ").name("drivers", "groups.column").say(" groups of 30 rows or more.").done()]
    if g["by"] == "fair":
        fmt = _effect_format(D)
        rows = g["rows"]
        if fmt == "signed" and any(v >= 200 or v <= -50 for r in rows for v in (r["fair"], r["low"], r["high"])):
            fmt = "pct_times"                            # one unit across the whole sentence
        ref = next(i for i, r in enumerate(rows) if r.get("reference"))
        st = Statement(R, kind).say("Compared with ").name("drivers", f"groups.rows.{ref}.group") \
            .say(f" at {_same_size(D)}" if D.get("size") else "").say(", with every other column held equal, ") \
            .name("drivers", "target").say(" is ")
        ends = [i for i in (0, len(rows) - 1) if i != ref]
        for k, i in enumerate(ends):
            st.say(" and " if k else "").fact("drivers", f"groups.rows.{i}.fair", fmt).say(" in ") \
                .name("drivers", f"groups.rows.{i}.group").say(" (95% confidence interval ").fact("drivers", f"groups.rows.{i}.low", fmt) \
                .say(" to ").fact("drivers", f"groups.rows.{i}.high", fmt) \
                .say(": not a clear difference)" if round(rows[i]["low"], 1) <= 0 <= round(rows[i]["high"], 1) else ")")
        return [st.say(", among ").length("drivers", "groups.rows").say(" ").name("drivers", "groups.column").say(" groups of 30 rows or more.").done()]
    fmt = _value_format(D)
    return [Statement(R, kind).say(_typical_word(D)).name("drivers", "target").say(" is highest in ")
            .name("drivers", f"groups.rows.{hi}.group").say(" (").fact("drivers", f"groups.rows.{hi}.typical", fmt)
            .say(") and lowest in ").name("drivers", f"groups.rows.{lo}.group").say(" (")
            .fact("drivers", f"groups.rows.{lo}.typical", fmt).say("), among ").length("drivers", "groups.rows")
            .say(" ").name("drivers", "groups.column").say(" groups of 30 rows or more.").done()]


def _effect_line(R, i, kind) -> dict:
    D = R["drivers"]
    e = D["effects"][i]
    fmt = _effect_format(D)
    if fmt == "signed" and any(v is not None and (v >= 200 or v <= -50) for v in (e["fair"], e["low"], e["high"], e.get("raw"))):
        fmt = "pct_times"                                # 0.46× (0.39× to 0.53×): one unit for the whole line
    st = Statement(R, kind).say("With ").say(_held_equal(D)).say(", ").name("drivers", f"effects.{i}.column").say(" ") \
        .name("drivers", f"effects.{i}.level").say(" goes with ").fact("drivers", f"effects.{i}.fair", fmt) \
        .say(" in ").name("drivers", "target").say(" compared with ").name("drivers", f"effects.{i}.reference") \
        .say(" (95% confidence interval ").fact("drivers", f"effects.{i}.low", fmt).say(" to ").fact("drivers", f"effects.{i}.high", fmt).say(")")
    if not e["clear"]:
        st.say(": not a clear difference")
    if e.get("raw") is not None:
        st.say("; a simple comparison shows ").fact("drivers", f"effects.{i}.raw", fmt)
        if e.get("misleading"):
            st.say(", which mostly comes from the other columns instead")
    return st.say(".").done()


def _prediction_line(R) -> list[dict]:
    m = R.get("model")
    if not m:
        return []
    out = []
    rule = m.get("rule")
    t = m["test"]
    if m["task"] == "regression" and "pct" in t:
        st = Statement(R, "model").say("Prediction: on rows it never saw, the model's typical miss is ") \
            .fact("model", "test.pct.value", "pct")
        if "within20" in t:
            st.say(", and ").fact("model", "test.within20.value", "pct").say(" of its predictions are within 20%")
        if rule and "pct" in rule["test"]:
            st.say(". The best simple rule (").fact("model", "rule.rule", "text").say(") misses by ") \
                .fact("model", "rule.test.pct", "pct")
        st.say("; guessing the typical value misses by ").fact("model", "baseline_test.pct", "pct").say(".")
        out.append(st.done())
    elif m["task"] == "regression":
        fmt = _unit_format(R, m["target"])
        st = Statement(R, "model").say("Prediction: on rows it never saw, the model is off by ") \
            .fact("model", "test.mae.value", fmt).say(" on average")
        if rule and "mae" in rule["test"]:
            st.say(", against ").fact("model", "rule.test.mae", fmt).say(" for the best simple rule (") \
                .fact("model", "rule.rule", "text").say(")")
        out.append(st.say(" and ").fact("model", "baseline_test.mae", fmt).say(" for guessing the average.").done())
    else:
        st = Statement(R, "model").say("Prediction: on rows it never saw, the model gets ") \
            .fact("model", "test.balanced_accuracy.value", "pct").say(" right (balanced across the answers)")
        if rule and "balanced_accuracy" in rule["test"]:
            st.say(", against ").fact("model", "rule.test.balanced_accuracy", "pct").say(" for the best simple rule (") \
                .fact("model", "rule.rule", "text").say(")")
        out.append(st.say(" and ").fact("model", "baseline_test.balanced_accuracy", "pct")
                   .say(" for guessing the most common answer.").done())
    if not m["beats_baseline"]:
        out.append(Statement(R, "problem").say("The model is not clearly better than guessing: its predictions "
                                               "should not be used.").done())
    elif rule and _rule_wins(m):
        out.append(Statement(R, "caution").say("The model is no better than the simple rule: use the rule, it is "
                                               "easier to explain and check.").done())
    return out


def _rule_wins(m) -> bool:
    rule = m.get("rule") or {}
    t, r = m["test"], rule.get("test", {})
    if "pct" in t and "pct" in r:
        return r["pct"] <= t["pct"]["value"]
    if "mae" in t and "mae" in r:
        return r["mae"] <= t["mae"]["value"]
    if "balanced_accuracy" in t and "balanced_accuracy" in r:
        return r["balanced_accuracy"] >= t["balanced_accuracy"]["value"]
    return False


def _answer(R) -> list[dict]:
    out = []
    person = R["intake"]["person"]
    if person.get("goal"):
        out.append(Statement(R, "goal").say("The question: ").fact("intake", "person.goal", "text").done())
    D = R.get("drivers")
    out += _matters(R)
    out += _group_line(R)
    if D:
        shown = _shown_effects(D)
        clear = [i for i in shown if D["effects"][i]["clear"] and not D["effects"][i].get("misleading")][:2]
        for i in clear:
            out.append(_effect_line(R, i, "finding"))
        tricky = sorted([i for i in shown if D["effects"][i].get("misleading")],
                        key=lambda i: -abs(D["effects"][i]["raw"] or 0))[:1]
        for i in tricky:
            out.append(_effect_line(R, i, "finding"))
    elif not R.get("model") and not (R.get("features") or {}).get("target"):
        out.append(Statement(R, "open").say("No outcome was chosen. Say which column matters most to you (a price, "
                                            "sales, a yes/no result) in 'Your answers': the report then says what goes "
                                            "with it, compares groups fairly and tests whether it can be predicted. "
                                            "Until then, these are the strongest plain links in the file:").done())
    if not D and R.get("exploration"):             # no outcome to explain: the exploration's own findings
        leaks = _leaks(R)
        found = [i for i, f in enumerate(R["exploration"]["findings"]) if f["reported"] and not set(f["columns"]) & leaks]
        for i in sorted(found, key=lambda i: not R["exploration"]["findings"][i]["about_goal"])[:3]:
            out.append(Statement(R, "finding").fact("exploration", f"findings.{i}.headline", "text").say(".").done())
        if not found:
            out.append(Statement(R).say("No relationship was clear enough to report.").done())
    out += _prediction_line(R)
    if R.get("review"):
        out.append(Statement(R, R["review"]["verdict"]).say("Can you trust it: ").fact("review", "verdict", "text")
                   .say(". ").fact("review", "headline", "text").done())
        for i, c in enumerate(R["review"]["checks"]):
            if c["level"] in ("problem", "caution"):
                out.append(Statement(R, c["level"]).fact("review", f"checks.{i}.title", "text").say(": ")
                           .fact("review", f"checks.{i}.says", "text").done())
    if person.get("causal_warning"):
        out.append(Statement(R, "caution").fact("intake", "person.causal_warning", "text").done())
    return out


def _data(R) -> list[dict]:
    d = R["intake"]["dataset"]
    grain = str(d.get("grain") or "")
    st = Statement(R).say("The file ").fact("intake", "file.name", "text").say(" has ") \
        .fact("intake", "dataset.n_rows", "count").say(" rows and ").fact("intake", "dataset.n_columns", "count")
    if grain.strip() == "one row per row":                # a row-number key names nothing: say so plainly
        st.say(" columns; no column says what one row stands for.")
    else:
        st.say(" columns; " if grain.startswith("one row per") else " columns. What one row stands for: ") \
            .fact("intake", "dataset.grain", "text").say(".")
    out = [st.done()]
    if d.get("kind") in KINDS:
        out.append(Statement(R).say("Kind of data: " + KINDS[d["kind"]] + ".").done())
    if d.get("time_column"):
        out.append(Statement(R).say("Dated by ").fact("intake", "dataset.time_column", "text").say(".").done())
    c = R.get("cleaning")
    if c:
        for i, s in enumerate(c["steps"]):
            if s.get("step") == "duplicates" and s.get("done") and s.get("removed_rows"):
                out.append(Statement(R, "caution").length("cleaning", f"steps.{i}.removed_rows")
                           .say(" rows were exact copies of another row and were removed (each one is kept in "
                                "cleaning.json).").done())
    S = R.get("screen")
    if S:
        for i, r in enumerate(S["rules"]):
            if r["kind"] == "currency" and r["rows"]:
                out.append(Statement(R, "caution").fact("screen", "currency.kinds", "count").say(" currencies are mixed in ")
                           .name("screen", f"rules.{i}.column").say(": only the ")
                           .fact("screen", "currency.kept", "text").say(" rows are analysed, since amounts in different "
                                                                       "currencies can't be compared without exchange rates (")
                           .fact("screen", f"rules.{i}.rows", "count").say(" rows in other currencies left out).").done())
        if S.get("impossible", S["left_out"]) > 0:
            one = S.get("impossible", S["left_out"]) == 1
            out.append(Statement(R, "caution").fact("screen", "impossible" if "impossible" in S else "left_out", "count")
                       .say((" row was" if one else " rows were") + " left out of the analysis because a value in "
                            + ("it" if one else "them") + " cannot be right (" + ("it stays" if one else "they stay")
                            + " in the cleaned files):").done())
            for i, r in enumerate(S["rules"]):
                if not r["rows"] or r["kind"] == "currency":
                    continue
                st = Statement(R, "detail").fact("screen", f"rules.{i}.rows", "count").say(" row with " if r["rows"] == 1 else " rows with ") \
                    .fact("screen", f"rules.{i}.why", "text")
                if r.get("examples"):
                    st.say(", such as ")
                    for k in range(len(r["examples"])):
                        st.say(", " if k else "").fact("screen", f"rules.{i}.examples.{k}", "text")
                out.append(st.say(".").done())
                out[-1]["rule_detail"] = True                # the list: kept in 'What was done to it'
        for i, r in enumerate(S["rules"]):
            if r.get("skipped"):
                out.append(Statement(R, "detail").name("screen", f"rules.{i}.column").say(": ")
                           .fact("screen", f"rules.{i}.why", "text").say(".").done())
        for k in range(len(S.get("notes", []))):
            out.append(Statement(R, "caution").say("Note: ").fact("screen", f"notes.{k}", "text").say(".").done())
        out.append(Statement(R).say("Used for the analysis: ").fact("screen", "rows_after", "count").say(" rows.").done())
    elif c:
        out.append(Statement(R).say("After cleaning: ").fact("cleaning", "table.n_rows", "count").say(" rows, ")
                   .fact("cleaning", "table.n_columns", "count").say(" columns.").done())
    if c:
        t = c["table"]
        gaps = [i for i, col in enumerate(t["columns"]) if col["missing"]]
        explained = {b["column"] for b in R.get("blanks") or []}
        if gaps:
            worst = max(gaps, key=lambda i: t["columns"][i]["missing"])
            if t["columns"][worst]["name"] not in explained:
                out.append(Statement(R).say("Most gaps: ").fact("cleaning", f"table.columns.{worst}.name", "text")
                           .say(", empty in ").fact("cleaning", f"table.columns.{worst}.missing", "count").say(" rows.").done())
        for i, b in enumerate(R.get("blanks") or []):
            # empty only where another column has one value: explained, not missing (new customers, not yet billed)
            out.append(Statement(R, "detail").fact("blanks", f"{i}.name", "text").say(" is empty in ")
                       .fact("blanks", f"{i}.rows", "count").say(" rows: exactly the rows with " if b["every"] else " rows, all with ")
                       .fact("blanks", f"{i}.other_name", "text").say(" = ").fact("blanks", f"{i}.value", "text")
                       .say(", so these are not random gaps.").done())
        if c["open_questions"]:
            out.append(Statement(R, "open").fact("cleaning", "counts.not_confirmed", "count")
                       .say(" cleaning questions were left at their suggestion; they are listed under "
                            "'What was done to it'.").done())
    return out


def _what_matters(R) -> list[dict]:
    D = R.get("drivers")
    if not D:
        return []
    out = [Statement(R).say("How much smaller the error gets when ").name("drivers", "target")
           .say(" is guessed from one column instead of the overall average (squared error, on rows not used to "
                "make the guess). The exact measure is an out-of-sample R squared: one minus the sum of squared errors "
                "when each row gets the average of its group, worked out on the other 4 of 5 random parts of the file, "
                "divided by the sum of squared differences from the overall average. A number is split into 20 "
                "equal-sized bands first.").say(" Worked on the log of " if (R.get("drivers") or {}).get("scale") == "log" else " Worked on ")
           .name("drivers", "target").say(" itself." if (R.get("drivers") or {}).get("scale") != "log" else ".")
           .say(" These shares overlap, so they don't add up:").done()]
    for i, e in enumerate(D["explained"][:MAX_EXPLAINED]):
        out.append(Statement(R, "detail").name("drivers", f"explained.{i}.column").say(": ")
                   .fact("drivers", f"explained.{i}.share", "pct").done())
    if D.get("combined"):
        out.append(Statement(R, "caution").name("drivers", "combined.from.0").say(" and ")
                   .name("drivers", "combined.from.1").say(" were taken together as one size: each row gives one of them.")
                   .done())
    if D.get("together") is not None:
        out.append(Statement(R, "finding").name("drivers", "main").say(" and ").name("drivers", "size")
                   .say(" together explain ").fact("drivers", "together", "pct").say("; every column together, ")
                   .fact("drivers", "all_together", "pct").say(".").done())
    else:
        out.append(Statement(R, "finding").say("Every column together explains ").fact("drivers", "all_together", "pct")
                   .say(".").done())
    out += _group_line(R, "finding")
    for i, r in enumerate(D.get("redundant") or []):
        if r.get("constant"):
            out.append(Statement(R, "detail").name("drivers", f"redundant.{i}.column")
                       .say(" has the same value in every row, so it says nothing and is left out.").done())
            continue
        out.append(Statement(R, "detail").name("drivers", f"redundant.{i}.column").say(" and ")
                   .name("drivers", f"redundant.{i}.said_by").say(" always go together (in " if r["share"] >= 0.995
                                                                  else " nearly always go together (in ")
                   .fact("drivers", f"redundant.{i}.share", "pct").say(" of rows), so only ")
                   .name("drivers", f"redundant.{i}.said_by").say(" is compared.").done())
    g = D.get("groups")
    if g and g["by"] == "fair":
        efmt, vfmt = _effect_format(D), _value_format(D)
        if efmt == "signed" and any(r["fair"] >= 200 or r["fair"] <= -50 for r in g["rows"]):
            efmt = "pct_times"
        for i, r in enumerate(g["rows"]):
            st = Statement(R, "detail").name("drivers", f"groups.rows.{i}.group").say(": ")
            if r.get("reference"):
                st.say("the one compared with")
            else:
                st.fact("drivers", f"groups.rows.{i}.fair", efmt)
            out.append(st.say(".").done())            # counts and rates are in the findings, on all rows
        g = None
    if g:
        key, fmt = ("rate", "money" if D.get("unit") == "INR" else "num") if g["by"] == "rate" else ("typical", _value_format(D))
        n = len(g["rows"])
        picks = list(range(min(TOP_GROUPS, n))) + [i for i in range(max(n - BOTTOM_GROUPS, TOP_GROUPS), n)]
        for i in picks:
            out.append(Statement(R, "detail").name("drivers", f"groups.rows.{i}.group").say(": ")
                       .fact("drivers", f"groups.rows.{i}.{key}", fmt).say(" (")
                       .fact("drivers", f"groups.rows.{i}.{'rate_rows' if key == 'rate' else 'rows'}", "count")
                       .say(" rows)").done())
        if g.get("small_groups_left_out"):
            out.append(Statement(R, "detail").fact("drivers", "groups.small_groups_left_out", "count")
                       .say(" smaller groups (under 30 rows) are not shown: their numbers would be rough.").done())
    return out


def _fair(R) -> list[dict]:
    D = R.get("drivers")
    if not D or not D.get("effects"):
        return []
    out = [Statement(R).say("A simple comparison of two kinds mixes in everything else that differs between them. "
                            "Here each kind is compared with the most common kind of its column, with "
                            + _held_equal(D) + " (one model of all of them at once). These are links, not proof of "
                            "cause.").done()]
    for i, e in enumerate(D["effects"]):
        if e["kind"] == "size":
            out.append(Statement(R, "finding").say("Doubling ").name("drivers", f"effects.{i}.column").say(" goes with ")
                       .fact("drivers", f"effects.{i}.double", "times2").say(" the ").name("drivers", "target")
                       .say(" (95% confidence interval ").fact("drivers", f"effects.{i}.low", "times2").say(" to ")
                       .fact("drivers", f"effects.{i}.high", "times2").say(")")
                       .say(", with every other column held equal").say(".").done())
    for i in _shown_effects(D)[:MAX_EFFECTS]:
        e = D["effects"][i]
        out.append(_effect_line(R, i, "finding" if e["clear"] else "held"))
    fmt = _effect_format(D)
    for i, e in enumerate(D["effects"]):
        if e["kind"] == "number" and e["clear"]:
            out.append(Statement(R, "finding").say("With " + _held_equal(D) + ", rows with ")
                       .name("drivers", f"effects.{i}.column").say(" at ").fact("drivers", f"effects.{i}.to", "val")
                       .say(" instead of ").fact("drivers", f"effects.{i}.from", "val").say(" have ")
                       .fact("drivers", f"effects.{i}.fair", fmt).say(" in ").name("drivers", "target").say(" (95% confidence interval ")
                       .fact("drivers", f"effects.{i}.low", fmt).say(" to ").fact("drivers", f"effects.{i}.high", fmt)
                       .say(").").done())
    return out


def _model(R) -> list[dict]:
    m = R.get("model")
    if not m:
        why = (R.get("model_missing") or "No outcome was chosen, so no model was trained. Choose what to predict "
               "to get one.")
        return [Statement(R).say(why).done()]
    fmt = _unit_format(R, m["target"])
    out = _prediction_line(R)
    chosen = m["chosen"]
    plain = PLAIN_MODELS.get(chosen.replace(", on the log of the target", ""), chosen)
    split = m.get("split") or {}
    out.append(Statement(R).say("The model: " + plain + (", fitted on the log scale" if "log of the target" in chosen else "")
                            + "; trained on ").fact("model", "trained_on_rows", "count").say(" rows and tested once on ")
               .fact("model", "held_out_rows", "count").say(" rows it never saw"
                    + (" (copies of the same row were kept on one side)" if "near-copies" in str(split.get("method")) else "")
                    + ".").done())
    t = m["test"]
    if m["task"] == "regression":
        st = Statement(R).say("Average miss: ").fact("model", "test.mae.value", fmt)
        if t["mae"].get("ci") and t["mae"]["ci"][0] is not None:
            st.say(" (likely between ").fact("model", "test.mae.ci.0", fmt).say(" and ").fact("model", "test.mae.ci.1", fmt).say(")")
        if m.get("rule") and "mae" in m["rule"]["test"]:
            st.say("; the simple rule: ").fact("model", "rule.test.mae", fmt)
        st.say("; guessing the average: ").fact("model", "baseline_test.mae", fmt).say(".")
        out.append(st.done())
        if "r2" in t:
            st = Statement(R).say("Share of the ups and downs it explains on unseen rows (R squared): ") \
                .fact("model", "test.r2.value", "pct")
            if m.get("rule") and "r2" in m["rule"]["test"]:
                st.say("; the simple rule: ").fact("model", "rule.test.r2", "pct")
            out.append(st.say(".").done())
    elif "auc" in t:
        st = Statement(R).say("Ranking skill (how often it rates a real 'yes' above a real 'no'; a coin toss scores "
                              "one half, perfect is one): ").fact("model", "test.auc.value", "num")
        if t["auc"].get("ci") and t["auc"]["ci"][0] is not None:
            st.say(" (likely between ").fact("model", "test.auc.ci.0", "num").say(" and ").fact("model", "test.auc.ci.1", "num").say(")")
        out.append(st.say(".").done())
    drivers = [i for i, x in enumerate(m["importance"]) if x.get("clear")]
    if drivers:
        st = Statement(R, "drivers").say("What the predictions lean on: ")
        for k, i in enumerate(drivers[:6]):
            st.say(", " if k else "").name("model", f"importance.{i}.column").say(" ")\
                .fact("model", f"importance.{i}.share", "pct")
        out.append(st.say(". This is what the model relies on, not proof that changing it would change the outcome.").done())
    for k in range(len(m["notes"])):
        out.append(Statement(R, "note").fact("model", f"notes.{k}", "text").done())
    return out


def _trust(R) -> list[dict]:
    r = R.get("review")
    if not r:
        return []
    out = [Statement(R, r["verdict"]).say("Verdict: ").fact("review", "verdict", "text").say(". ")
           .fact("review", "headline", "text").done()]
    for i, c in enumerate(r["checks"]):
        if c["level"] == "pass":
            continue
        out.append(Statement(R, c["level"]).fact("review", f"checks.{i}.title", "text").say(": ")
                   .fact("review", f"checks.{i}.says", "text").done())
    passed = [i for i, c in enumerate(r["checks"]) if c["level"] == "pass"]
    if passed:
        st = Statement(R, "passed").say("Passed: ")
        for k, i in enumerate(passed):
            st.say("; " if k else "").fact("review", f"checks.{i}.title", "text")
        out.append(st.say(".").done())
    return out


def _links(R) -> list[dict]:
    """The exploration's links: plain two-column comparisons, before anything is held equal."""
    e = R.get("exploration")
    if not e:
        return []
    out = [Statement(R).fact("exploration", "tests", "count").say(" two-column comparisons were run; ")
           .count("exploration", "findings", "reported").say(" were clear enough to report (each one survives the "
           "false discovery rate and checks for a few extreme rows, a third column explaining it away, and groups "
           "that reverse it)." + (" They compare two columns at a time; the fair comparisons above hold the rest "
                                  "equal and come first." if R.get("drivers") else "")).done()]
    leaks = _leaks(R)
    running = {x["column"] for x in ((R.get("time") or {}).get("series") or []) if x.get("running")}
    grouped = set(R.get("group_level") or []) | set(R.get("sparse") or [])
    from .describe import obvious_pair
    time_col = ((R.get("intake") or {}).get("dataset") or {}).get("time_column")
    panel = bool((R.get("time") or {}).get("panel"))
    # links among a panel's measures (cases and recoveries both grow) and straight lines through time are what the
    # time review already says properly; same-topic pairs and repeated group numbers say nothing
    pointless = lambda cols: (len(set(cols) & running) == 2) or bool(set(cols) & grouped) or obvious_pair(cols) \
        or (R.get("pick") == "time" and (panel or any(time_col and str(time_col).lower().replace(" ", "_") in str(c).lower()
                                                     or re.search(r"date|year|month|day|time", str(c), re.I) for c in cols)))
    target = ((R.get("intake") or {}).get("person") or {}).get("target")
    tcol = str(target).lower().replace(" ", "_") if target and target != "none" else None
    from .describe import STOP as GOAL_STOP, SYNONYMS, _col_words, _stem
    goal = str(((R.get("intake") or {}).get("person") or {}).get("goal") or "").lower()
    gw = {_stem(w) for w in re.findall(r"[a-z]+", goal) if w not in GOAL_STOP and len(w) > 2}
    gw |= set().union(*(SYNONYMS.get(w, set()) for w in gw)) if gw else set()

    def about(cols):
        if R.get("pick") == "outcome" and tcol is not None:
            return any(str(c).lower() == tcol for c in cols)       # 'what goes with churn': links with churn only
        if R.get("pick") == "describe" and gw:
            return bool(set().union(*(_col_words(c) for c in cols)) & gw)   # a survey: links about the question
        return True
    found = [i for i, f in enumerate(e["findings"]) if f["reported"] and not pointless(f["columns"]) and about(f["columns"])]
    found = sorted(found, key=lambda i: (bool(set(e["findings"][i]["columns"]) & leaks),
                                         not e["findings"][i]["about_goal"]))[:MAX_FINDINGS]
    for i in found:
        st = Statement(R, "finding").fact("exploration", f"findings.{i}.headline", "text").say(". ")\
            .fact("exploration", f"findings.{i}.summary", "text")
        for col in sorted(set(e["findings"][i]["columns"]) & leaks):
            st.say(" Note: ").fact("exploration", f"findings.{i}.columns.{e['findings'][i]['columns'].index(col)}", "text")\
                .say(" gives the answer away (it is worked out from the outcome, or recorded after it), so the model "
                     "leaves it out and this link is no surprise.")
        for k in range(len(e["findings"][i]["notes"])):
            st.say(" Note: ").fact("exploration", f"findings.{i}.notes.{k}", "text")
        out.append(st.done())
    # 'Held back: too small to matter' next to a review that reports the same thing reads as a contradiction
    if not found:
        out = []                                         # nothing left worth listing: no intro line over nothing
    held = [] if R.get("pick") in ("sales", "time", "outcome", "describe") else \
        [i for i, f in enumerate(e["findings"]) if not f["reported"] and f["about_goal"]][:MAX_HELD]
    for i in held:
        out.append(Statement(R, "held").say("Held back: ").fact("exploration", f"findings.{i}.headline", "text")
                   .say(". Why: ").fact("exploration", f"findings.{i}.why_not", "text").done())
    return out


def _done(R) -> list[dict]:
    c = R.get("cleaning")
    if not c:
        return []
    out = [Statement(R).fact("cleaning", "counts.changes", "count").say(" values were changed to a clean form "
           "(every change is listed in changes.csv, with the value before and after).").done()
           ] if c["counts"]["changes"] else []          # nothing changed: nothing to say
    for i, s in enumerate(c["steps"]):
        if s.get("step") == "duplicates" and s.get("done") and s.get("removed_rows"):
            out.append(Statement(R).length("cleaning", f"steps.{i}.removed_rows")
                       .say(" repeated rows were removed (each one is kept in cleaning.json).").done())
        elif s.get("step") == "personal" and s.get("columns"):
            out.append(Statement(R).say("Personal information was hidden: ").fact("cleaning", f"steps.{i}.why", "text")
                       .say(".").done())
    if c["counts"]["proposals"]:
        out.append(Statement(R).fact("cleaning", "counts.applied", "count").say(" of ")
                   .fact("cleaning", "counts.proposals", "count")
                   .say(" suggested fixes that need a person's judgement were applied, with a yes.").done())
    if c["counts"]["flags"]:
        out.append(Statement(R).fact("cleaning", "counts.flags", "count")
                   .say(" unusual value was flagged in the cleaned files and left as it is." if c["counts"]["flags"] == 1
                        else " unusual values were flagged in the cleaned files and left as they are.").done())
    for i, q in enumerate(c["open_questions"][:MAX_QUESTIONS]):
        out.append(Statement(R, "open").say("Left at its default, not confirmed: ")
                   .fact("cleaning", f"open_questions.{i}.question", "text").done())
    return out


def _limits(R) -> list[dict]:
    out = []
    goal = (R.get("exploration") or {}).get("goal") or {}
    if goal.get("randomised"):
        out.append(Statement(R).say("The groups were assigned at random, so the experiment's own comparison can "
                                    "speak of cause. Nothing else in this report can.").done())
    else:
        out.append(Statement(R).say("These are links in the data, not proof of cause: something not recorded may "
                                    "be behind both sides. Only a randomised experiment can show cause.").done())
    if goal.get("not_randomised"):
        out.append(Statement(R, "caution").fact("exploration", "goal.not_randomised", "text").say(".").done())
    if (R["intake"]["person"].get("population") or "") != "all":
        out.append(Statement(R).say("The rows may be a sample rather than everything there is: numbers about groups "
                                    "describe these rows, and may not hold for all.").done())
    if R.get("cleaning") and R["cleaning"]["open_questions"]:
        out.append(Statement(R).fact("cleaning", "counts.not_confirmed", "count")
                   .say(" questions were left at their suggestion without a person's answer; answering them may "
                        "change the results.").done())
    nxt = {"drift": "collect newer rows and train again", "groups": "look closer at the groups named above, or add "
           "what makes them different", "rows": "more rows", "guessing": "columns that may be behind the outcome",
           "chances": "do not read the model's percentages as real chances", "grows": "judge the biggest values with "
           "extra care", "impossible": "put a floor under predictions that can't go below zero"}
    todo = [nxt[c["id"]] for c in (R.get("review") or {}).get("checks", []) if c["level"] in ("caution", "problem")
            and c["id"] in nxt]
    if todo:
        out.append(Statement(R, "next").say("What would make it better: " + "; ".join(todo) + ".").done())
    return out


# ---------------------------------------------------------------- sales data: the sales review leads

def _sales_answer(R) -> list[dict]:
    S = R["sales"]
    out = []
    if R["intake"]["person"].get("goal"):
        out.append(Statement(R, "goal").say("Your question: ").fact("intake", "person.goal", "text").done())
    if S.get("answer"):
        out.append(Statement(R, "finding").fact("sales", "answer.title", "text").say(". ").fact("sales", "answer.text", "text").done())
    for i, f in enumerate(S["findings"]):
        if S.get("answer") and f["topic"] == S["answer"]["topic"]:
            continue
        out.append(Statement(R, "finding").fact("sales", f"findings.{i}.title", "text").say(".").done())
        if len(out) >= 5:
            break
    return out


def _sales_found(R) -> list[dict]:
    """Each finding once: the answer's own finding is not repeated, and a headline already in the answer is not
    written again, only its details."""
    S, out = R["sales"], []
    shown = {x["text"].rstrip(".") for x in _sales_answer(R)}
    for i, f in enumerate(S["findings"]):
        if S.get("answer") and f["topic"] == S["answer"]["topic"]:
            continue
        st = Statement(R, "finding")
        if f["title"].rstrip(".") not in shown:
            st.fact("sales", f"findings.{i}.title", "text").say(". ")
        out.append(st.fact("sales", f"findings.{i}.text", "text").done())
    return out


def _sales_actions(R) -> list[dict]:
    acts = R["sales"]["actions"]
    if not acts:
        return [Statement(R).say("Nothing here calls for a change: the data shows no clear risk or opening.").done()]
    return [Statement(R, "action").fact("sales", f"actions.{i}.title", "text").say(" ").fact("sales", f"actions.{i}.text", "text").done()
            for i in range(len(acts))]


def _sales_months(R) -> list[dict]:
    S = R["sales"]
    out = [Statement(R).say("Sales each month, from ").fact("sales", "period.first", "text").say(" to ")
           .fact("sales", "period.last", "text").say(".").done()]
    for k in range(len(S["period"]["partial"])):
        out.append(Statement(R, "caution").fact("sales", f"period.partial.{k}", "text")
                   .say(" is only partly covered by the data, so it is shown but not compared.").done())
    for i, m in enumerate(S["monthly"]):
        out.append(Statement(R, "detail").fact("sales", f"monthly.{i}.label", "text").say(": ")
                   .fact("sales", f"monthly.{i}.sales_text", "text").say(" (part of the month)" if m["partial"] else "").done())
    return out


def _sales_data(R) -> list[dict]:
    S = R["sales"]
    roles = S["roles"]
    out = [Statement(R).say("Columns used: the date from ").fact("sales", "roles.date", "text")
           .say(", the amount from " + (" and ".join(f"{_readable(roles[k])}" for k in ("quantity", "price") if k in roles)
                                       if "amount" not in roles else _readable(roles["amount"]))
                + ". Change these in 'Your answers' if they are wrong.").done()]
    f = S["funnel"]
    nothing = all(x["rows"] == f[0]["rows"] for x in f)
    out.append(Statement(R).fact("sales", "funnel.0.rows", "count").say(
        " lines in the table; nothing needed setting aside before counting sales (no cancellations, returns, postage "
        "or zero-price lines)." if nothing else " lines in the table; what was set aside before counting sales:").done())
    for i in range(1, len(f)):
        if f[i]["rows"] == f[i - 1]["rows"]:
            continue                                     # nothing set aside at this step: not worth a line
        out.append(Statement(R, "detail").fact("sales", f"funnel.{i}.step", "text").say(": ")
                   .fact("sales", f"funnel.{i - 1}.rows", "count").say(" → ").fact("sales", f"funnel.{i}.rows", "count")
                   .say(" lines").done())
    if S.get("currency_note"):
        out.append(Statement(R, "caution").say("Currency ").fact("sales", "currency_note", "text").say(".").done())
    return out + [x for x in _data(R) if x["kind"] in ("caution",) and "copies" in x["text"]]


def _sales_limits(R) -> list[dict]:
    S = R["sales"]
    out = [Statement(R).say("The data shows what was sold, not why: reasons need someone who knows the business.").done()]
    if "price" not in S.get("roles", {}) or "quantity" not in S.get("roles", {}):
        out.append(Statement(R).say("Without both a quantity and a price, the price question can't be answered.").done())
    out.append(Statement(R).say("There are no costs in the file, so this shows sales, not profit.").done())
    return out


SALES_SECTIONS = [("The answer", _sales_answer), ("What we found", _sales_found), ("What we recommend", _sales_actions),
                  ("Sales month by month", _sales_months), ("Is the data fit to use", _sales_data),
                  ("Limits and next steps", _sales_limits),
                  ("What matters most", _what_matters), ("Fair comparisons", _fair), ("Can it be predicted", _model),
                  ("Can you trust it", _trust), ("Other links in the data", _links), ("What was done to it", _done)]
SALES_DETAILS = {"Words used in this report", "What matters most", "Fair comparisons", "Can it be predicted", "Can you trust it",
                 "Other links in the data", "What was done to it"}

ANSWER_FINDINGS = 4                  # headlines in 'The answer'; 'What we found' does not repeat them


def _review_answer(key):
    def fn(R):
        S, out = R[key], []
        if R["intake"]["person"].get("goal"):
            out.append(Statement(R, "goal").say("Your question: ").fact("intake", "person.goal", "text").done())
        if key == "outcome" and S.get("did") and (R["intake"]["person"].get("followups") or {}).get("outcome_means"):
            out.append(Statement(R, "goal").name("outcome", "target").say(" = ").fact("outcome", "yes", "text")
                       .say(" means, in your words: ").fact("intake", "person.followups.outcome_means", "text").say(".").done())
        for i in range(len(S["findings"])):
            if i >= ANSWER_FINDINGS:
                break
            out.append(Statement(R, "finding").fact(key, f"findings.{i}.title", "text").say(".").done())
        return out
    return fn


MAIN_FINDINGS = 3                    # factors in the main part; the rest go to 'More findings', one click away


def _main_finding(f, rank) -> bool:
    return f["topic"] in ("overall", "real") or f["topic"].startswith("segment:") or rank < MAIN_FINDINGS


def _ranked(findings):
    """Each finding with its place among the plain factor findings (overall, combination and real are not counted)."""
    k, out = 0, []
    for i, f in enumerate(findings):
        special = f["topic"] in ("overall", "real", "also") or f["topic"].startswith("segment:")
        out.append((i, f, k if not special else -1))
        k += 0 if special else 1
    return out


def _review_found(key, more=False):
    """Each finding once: the headline is already in the answer above, so here its meaning, then the exact numbers in
    a smaller line. A finding past the answer's first ones keeps its headline. more: the findings past the main
    ones, for 'More findings'."""
    def fn(R):
        out = []
        for i, f, rank in _ranked(R[key]["findings"]):
            if key == "outcome" and _main_finding(f, rank) == more:
                continue
            st = Statement(R, "finding")
            if i >= ANSWER_FINDINGS:
                st.fact(key, f"findings.{i}.title", "text").say(". ")
            if f.get("meaning"):
                out.append(st.fact(key, f"findings.{i}.meaning", "text").done())
                if f.get("text") and f["topic"] != "real":       # 'real': its chart shows these numbers, row by row
                    out.append(Statement(R, "detail").say("The numbers: ").fact(key, f"findings.{i}.text", "text").done())
            elif i >= ANSWER_FINDINGS and f.get("text") and key != "outcome":
                out.append(Statement(R, "finding").fact(key, f"findings.{i}.title", "text").say(".").done())
                out.append(Statement(R, "detail").say("The numbers: ").fact(key, f"findings.{i}.text", "text").done())
            elif i >= ANSWER_FINDINGS or f.get("text"):
                out.append(st.fact(key, f"findings.{i}.text", "text").done())
        return out
    return fn


def _review_actions(key):
    def fn(R):
        acts = R[key].get("actions") or []
        if not acts:
            return []
        return [Statement(R, "action").fact(key, f"actions.{i}.title", "text").say(" ").fact(key, f"actions.{i}.text", "text").done()
                for i in range(len(acts))]
    return fn


def _review_data(R) -> list[dict]:
    out = [x for x in _data(R) if x["kind"] in ("caution", "detail") or "rows" in x["text"]]
    T = R.get("time")
    if T and T.get("note"):
        out.append(Statement(R, "caution").fact("time", "note", "text").done())
    return out


def _review_limits(R) -> list[dict]:
    out = [Statement(R).say("These are patterns in the data, not proof of cause: something not recorded may be behind "
                            "them.").done()]
    T = R.get("time")
    if T:
        days = (pd.Timestamp(T["last"]) - pd.Timestamp(T["first"])).days
        if days < 730:
            if days < 365 and T.get("months"):
                out.append(Statement(R).say("The data covers about ").fact("time", "months", "count")
                           .say(" months, so a pattern in it may not last.").done())
            else:
                out.append(Statement(R).say("The data covers less than two years, so a pattern in it may not last.").done())
        elif len(T.get("full_years", [])) <= 5 and not T.get("panel"):
            out.append(Statement(R).say("With few years of data, one unusual year can look like a trend.").done())
    return out


# ---------------------------------------------------------------- the outcome report, answer first
# Summary -> About the data -> What we found (ranked) -> Like for like -> What to do -> Limits and confidence ->
# technical detail (folded). Each fact once; words like 'strong' always come with their numbers.

EVIDENCE = {"strong": "Strong evidence", "suggestive": "Suggestive evidence", "weak": "Weak evidence"}


def _summary(R) -> list[dict]:
    S = R["outcome"].get("summary") or []
    if not S:
        return _review_answer("outcome")(R)
    return [Statement(R, "summary").fact("outcome", f"summary.{i}", "text").done() for i in range(len(S))]


def _about(R) -> list[dict]:
    out = []
    fu = (R["intake"]["person"].get("followups") or {})
    if R["outcome"].get("did") and fu.get("outcome_means"):
        out.append(Statement(R, "detail").name("outcome", "target").say(" = ").fact("outcome", "yes", "text")
                   .say(" means, in your words: ").fact("intake", "person.followups.outcome_means", "text").say(".").done())
    n = R["intake"]["dataset"].get("n_rows")
    used = (R.get("screen") or {}).get("rows_after")
    known = []
    if used and R["outcome"]["known"] < used:
        known.append(Statement(R, "detail").fact("outcome", "known", "count").say(" of the ")
                   .fact("screen", "rows_after", "count").say(" rows used have ").name("outcome", "target")
                   .say(" filled in; the findings are about those.").done())
    out += [x for x in _review_data(R)                   # 'used: 7,043 rows' says nothing when every row was used
            if not (x["text"].startswith("Used for the analysis") and f"{indian(n)} rows" in x["text"])
            and not x.get("rule_detail")]                # each broken value is listed under 'What was done to it'
    for x in out:
        if x["text"].endswith("in the cleaned files):"):
            x["text"] = x["text"][:-2] + "; each is listed under 'What was done to it')."
    at = next((i + 1 for i, x in enumerate(out) if x["text"].startswith("Used for the analysis")), len(out))
    out[at:at] = known                                   # the row counts in order: file, removed, used, with an answer
    return out                                           # 'no dates' is said once, under what it can't tell


def _evidence_line(R, gi) -> dict | None:
    g = R["outcome"]["groups"][gi]
    ev = g.get("evidence")
    if not ev:
        return None
    if ev.get("text"):                                   # said in the outcome review, with its own units
        return Statement(R, "evidence").fact("outcome", f"groups.{gi}.evidence.text", "text").done()
    p = f"groups.{gi}.evidence"
    st = Statement(R, "evidence").say(EVIDENCE[ev["level"]] + ": compared like for like, ")
    if ev["clear"]:
        st.say("the gap is still ").fact("outcome", f"{p}.low", "pts").say(" to ").fact("outcome", f"{p}.high", "pts")
    else:
        st.say("there may be no gap at all (between none and ").fact("outcome", f"{p}.high", "pts").say(")")
    st.say(" points")
    if ev.get("level_name") is not None and ev.get("reference") is not None:
        # which two groups the range compares: no internet against fibre is not fibre against DSL
        st.say(", ").fact("outcome", f"{p}.level_name", "text").say(" against ").fact("outcome", f"{p}.reference", "text")
    if ev.get("from") is not None and ev.get("to") is not None:
        st.say(", comparing ").name("outcome", f"groups.{gi}.name").say(" ").fact("outcome", f"{p}.to", "val") \
            .say(" with ").fact("outcome", f"{p}.from", "val")
    return st.say(".").done()


def _how_to_read(R) -> dict:
    """What 'at first sight' and 'among otherwise similar' mean, with the columns held the same named (a reader
    could not tell what 'similar' covered)."""
    O, D = R["outcome"], R.get("drivers") or {}
    noun = O.get("noun") or "cases"
    cols = list(dict.fromkeys(e["column"] for e in D.get("effects") or []))
    held = ", ".join(_readable(c) for c in cols[:3]) + (" and the rest" if len(cols) > 3 else "")
    first = (O.get("cards") or [{}])[0].get("title", "")
    it = Statement(R, "key").say(
        "How to read each finding: first the plain figures. A plain gap can come partly from other differences "
        "between the groups, so each finding then compares them as if alike in every other column (each finding names "
        "them). "
        "'Details' gives the exact figures. These are patterns, not proof of cause: they don't show that changing "
        f"{first.lower()} would change {O['target_name'].lower()}.").done()
    it["finding"] = "key"
    return it


def _found_ranked(R) -> list[dict]:
    """The main findings, each once: its meaning, how strong it is, its exact numbers. The like-for-like verdicts
    have their own section."""
    O = R["outcome"]
    col_of = {g["column"]: i for i, g in enumerate(O["groups"])}
    out = []
    if O.get("cards"):                                   # the two measures every card uses, said once, before the first
        out.append(_how_to_read(R))
    for i, f, rank in _ranked(O["findings"]):
        if f["topic"] in ("real", "also") or not _main_finding(f, rank):
            continue
        if f["topic"] == "overall" and O.get("summary"):
            continue                                     # the summary's first sentence says it
        items = []
        k = next((k for k, c in enumerate(O.get("cards") or []) if c["finding"] == i), None)
        if k is not None:
            c = O["cards"][k]
            items.append(Statement(R, "finding").fact("outcome", f"cards.{k}.title", "text").say(": ")
                         .fact("outcome", f"cards.{k}.shows", "text").done())
            for part, kind_ in (("fair", "evidence"), ("sure", "sure"), ("cause", "cause"), ("detail", "detail"),
                                ("matters", "importance")):
                if c.get(part):
                    items.append(Statement(R, kind_).fact("outcome", f"cards.{k}.{part}", "text").done())
            for it in items:
                it["finding"] = i
            out += items
            continue
        st = Statement(R, "finding")
        if f["topic"].startswith("segment:"):
            st.fact("outcome", f"findings.{i}.title", "text").say(". ")
        if f.get("meaning"):
            items.append(st.fact("outcome", f"findings.{i}.meaning", "text").done())
        elif not O.get("summary") and i < ANSWER_FINDINGS:   # its headline is in the summary already
            items.append(st.fact("outcome", f"findings.{i}.text", "text").done())
        else:
            items.append(st.fact("outcome", f"findings.{i}.title", "text").say(". ").fact("outcome", f"findings.{i}.text", "text").done())
        gi = col_of.get(f["topic"])
        ev = _evidence_line(R, gi) if gi is not None else None
        if ev:
            items.append(ev)
        if gi is not None and O["groups"][gi].get("importance"):
            items.append(Statement(R, "importance").fact("outcome", f"groups.{gi}.importance.text", "text").done())
        elif f["topic"].startswith("segment:") and (O.get("segment") or {}).get("importance"):
            items.append(Statement(R, "importance").fact("outcome", "segment.importance.text", "text").done())
        for it in items:
            it["finding"] = i
        out += items
    return out


def _exact(R) -> list[dict]:
    """Each main finding's exact numbers, kept with the finding in the page (a fold-out under it), here as a list."""
    O = R["outcome"]
    out = []
    for i, f, rank in _ranked(O["findings"]):
        if f["topic"] in ("real", "also", "overall") or not _main_finding(f, rank) or not (f.get("meaning") and f.get("text")):
            continue
        it = Statement(R, "detail").fact("outcome", f"findings.{i}.text", "text").done()
        it["finding"] = i
        out.append(it)
    return out


def _like(R) -> list[dict]:
    O = R["outcome"]
    i = next((k for k, f in enumerate(O["findings"]) if f["topic"] == "real" and f.get("meaning")), None)
    out = [] if i is None else [Statement(R, "finding").fact("outcome", f"findings.{i}.meaning", "text").done()]
    out += [Statement(R, "finding").fact("outcome", f"two_measures.{k}", "text").done()
            for k in range(len(O.get("two_measures") or []))]
    return out


def _todo(R) -> list[dict]:
    """The actions, the surest big win first: what-ifs by their low end; one that loses money after them."""
    O = R["outcome"]
    acts = O.get("actions") or []
    W = {w["column"]: w for w in O.get("whatif") or []}
    def key(k):
        w = W.get(acts[k].get("lever"))
        if not w:
            return (2, 0)
        loses = w.get("value_moved", 0) + w.get("value_high", 0) < 0
        return (1 if loses else 0, -w["low"])
    out = []
    for k in sorted(range(len(acts)), key=key):
        part = "short" if acts[k].get("short") else "text"
        it = Statement(R, "action").fact("outcome", f"actions.{k}.title", "text").say(" ") \
            .fact("outcome", f"actions.{k}.{part}", "text").done()
        if part == "short":
            it["detail"] = Statement(R, "action").fact("outcome", f"actions.{k}.text", "text").done()["text"]
        w = W.get(acts[k].get("lever"))
        it["loses"] = bool(w and w.get("value_moved", 0) + w.get("value_high", 0) < 0)
        out.append(it)
        it["lever"] = acts[k].get("lever")
    return out


def _plans(R) -> list[dict]:
    """How to test each action that is worth testing, kept with its action in the page (a fold-out under it)."""
    O = R["outcome"]
    out = []
    for wi, w in enumerate(O.get("whatif") or []):
        if not w.get("plan") or w.get("value_moved", 0) + w.get("value_high", 0) < 0:
            continue
        for j in range(len(w["plan"]["lines"])):
            p = Statement(R, "plan").fact("outcome", f"whatif.{wi}.plan.lines.{j}.0", "text").say(": ") \
                .fact("outcome", f"whatif.{wi}.plan.lines.{j}.1", "text").say(".").done()
            p["lever"] = w["column"]
            out.append(p)
    return out


def _cant_tell(R) -> list[dict]:
    U = R["outcome"].get("unknown") or []
    return [Statement(R, "detail").fact("outcome", f"unknown.{i}", "text").done() for i in range(len(U))]


def _limits_conf(R) -> list[dict]:
    O = R["outcome"]
    noun = O.get("noun") or "cases"
    out = _review_limits(R)[1:]                          # 'not proof of cause': said under what it can't tell
    bar = {"%": "10%", "units": "5% of the typical value"}.get(O.get("gap_unit"), "5 points")
    size = any("doubling" in (g.get("evidence") or {}).get("text", "") for g in O.get("groups", []))
    out.append(Statement(R).say(f"How sure: 'strong' means even the smallest likely gap is "
                                f"at least {bar}" + (" (for a size: doubling it goes with at least 10% more)" if size else "")
                                + "; 'weak' means there may be no gap at all.").done())
    if O.get("whatif"):
        out.append(Statement(R).say(f"What would make this surer: trying a change on a random half of the {noun} "
                                    "and comparing after a few months.").done())
    return out


def _method(R) -> list[dict]:
    """The method as it was actually run on this file: no part that this report does not have."""
    O = R["outcome"]
    D = R.get("drivers") or {}
    model = {"yes/no": "logistic regression, as the outcome is yes or no",
             "log": f"a straight-line regression on the logarithm of {O['target_name'].lower()}, so gaps are in %",
             "units": f"a straight-line regression of {O['target_name'].lower()}"}.get(D.get("scale"), "a regression")
    text = ("rows, as counted. 'Like for like' comes from one model of every column at once (" + model + "), which "
            "gives each column's gap with the others held equal, and its 95% confidence interval.")
    if O.get("segment"):
        text += " The combination is the pair of groups with the most extra cases beyond both on their own."
    if O.get("whatif"):
        text += " Scenarios move 1 in 5 of a group to the next better one and use both gaps as the range."
    if O.get("benchmark"):
        text += " The benchmark divides each row's value by its size and takes the middle value in each place."
    return [Statement(R).say("Each finding compares groups on all ").fact("outcome", "known", "count")
            .say(" " + text + " Every number in this report is read from the analysis records saved with it.").done()]


def _use(R) -> list[dict]:
    B = R["outcome"].get("benchmark")
    return [Statement(R, "finding").fact("outcome", "benchmark.text", "text").done()] if B else []


OUTCOME_SECTIONS = [("Summary", _summary), ("About the data", _about), ("What we found", _found_ranked),
                    ("Like for like", _like), ("What to do", _todo), ("What to use it for", _use),
                    ("What this data can't tell you", _cant_tell),
                    ("Limits and confidence", _limits_conf),
                    ("The exact numbers", _exact), ("How to test each action", _plans), ("How this was worked out", _method), ("More findings", _review_found("outcome", more=True)),
                    ("Fair comparisons", _fair), ("What matters most", _what_matters), ("Can it be predicted", _model),
                    ("Can you trust it", _trust), ("What was done to it", _done)]
TIME_SECTIONS = [("The answer", _review_answer("time")), ("What we found", _review_found("time")),
                 ("What we recommend", _review_actions("time")), ("Is the data fit to use", _review_data),
                 ("Limits and next steps", _review_limits), ("What was done to it", _done)]
DESCRIBE_SECTIONS = [("The answer", _review_answer("describe")), ("What we found", _review_found("describe")),
                     ("Is the data fit to use", _review_data), ("Limits and next steps", _review_limits),
                     ("Other links in the data", _links), ("What was done to it", _done)]
REVIEW_DETAILS = {"How this was worked out", "More findings", "Words used in this report", "Fair comparisons", "What matters most", "Can it be predicted", "Can you trust it",
                  "Other links in the data", "What was done to it"}
MODEL_SECTIONS = {"Can it be predicted", "Can you trust it"}      # only when a model was asked for

SECTIONS = [("The answer", _answer), ("Is the data fit to use", _data), ("What matters most", _what_matters),
            ("Fair comparisons", _fair), ("Can it be predicted", _model), ("Can you trust it", _trust),
            ("Limits and next steps", _limits), ("Other links in the data", _links), ("What was done to it", _done)]
DETAILS = {"Words used in this report", "Other links in the data", "What was done to it"}       # folded away in the page, kept in full


def build_report(records: dict) -> Report:
    """records: intake, cleaning, and when they ran: screen, exploration, features, drivers, model, review."""
    R = records
    name = R["intake"]["file"]["name"]
    target = (R.get("drivers") or {}).get("target") or (R.get("model") or {}).get("target")
    title = f"What matters for {_readable(target)}" if target else f"Analysis of {name}"
    kind = R.get("pick") or ("sales" if R.get("sales") else "none")
    if kind == "sales":
        title = "What your sales data says"
        sections = [(t, fn(R)) for t, fn in SALES_SECTIONS]
    elif kind == "outcome":
        O_ = R["outcome"]
        from .cards import make_cards, card_summary
        O_.setdefault("summary_base", list(O_.get("summary") or []))
        O_["summary"] = list(O_["summary_base"])
        O_["cards"] = make_cards(R)                      # each finding once, whole (cards.py)
        O_["summary"] = card_summary(R, O_["cards"])
        from .cards import two_measures
        O_["two_measures"] = two_measures(R)
        title = (f"Which {O_['noun']} {O_['did']}, and what goes with it" if O_.get("noun") and O_.get("did")
                 else f"What goes with {O_['target_name'].lower()}")
        sections = [(t, fn(R)) for t, fn in OUTCOME_SECTIONS if t not in MODEL_SECTIONS or R.get("model")]
    elif kind == "describe":
        title = f"What is in {name}"
        sections = [(t, fn(R)) for t, fn in DESCRIBE_SECTIONS]
    elif kind == "time":
        T = R["time"]
        names = [re.sub(r"^(total|cumulative)\s+", "", s_["name"].lower()) for s_ in T["series"]]
        span = f"{pd.Timestamp(T['first']).strftime('%b %Y')} to {pd.Timestamp(T['last']).strftime('%b %Y')}"
        title = (f"How {names[0]} grew across {T['things']}, {span}" if T.get("panel") else
                 f"How {', '.join(names[:2])}{' and more' if len(names) > 2 else ''} changed, {span}")
        sections = [(t, fn(R)) for t, fn in TIME_SECTIONS]
    else:
        sections = [(t, fn(R)) for t, fn in SECTIONS]
    sections = [(t, items) for t, items in sections if items]
    words = _glossary([{"items": items} for _, items in sections])
    if words:
        sections.append((GLOSSARY_TITLE, words))
    return Report(title=title, sections=[{"title": t, "items": items} for t, items in sections],
                  records=R, verdict=(R.get("review") or {}).get("verdict") if kind == "none" else None)


# Words the report uses, in plain terms. Only the ones that appear in a report are listed at its end.
GLOSSARY_TITLE = "Words used in this report"
GLOSSARY = [
    (r"alike in|taken into account|otherwise similar|like for like|held equal|with the same|at the same",
     "Alike in every other column (taken into account)",
     "comparing rows as if they matched in every other column the file records (one model of all the columns at "
     "once), so the gap left is not just what usually comes with this column. It is still a link, not proof of "
     "cause: something the file doesn't record can be behind it."),
    (r"95% confidence interval", "95% confidence interval", "the range worked out around the best estimate. If "
     "the data were collected again many times, ranges worked out this way would contain the true figure about 95 "
     "times in 100; it is not a 95% chance for this one range. It assumes the comparison model fits the data. More "
     "rows give a narrower range. A range that reaches zero means the data don't show a clear difference; it "
     "doesn't show there is none."),
    (r"\bpoints\b", "Points", "percentage points: going from thirty percent to forty percent is ten points (not "
     "ten percent)."),
    (r"\btypical\b|middle value|middle one", "Typical (middle) value", "half the rows are above it and half below. "
     "Unlike the average, a few huge values don't pull it up."),
    (r"\baverage\b", "Average", "all values added up and divided by how many there are."),
    (r"\brate\b", "Rate", "the share of rows where the answer is yes."),
    (r"running total", "Running total", "a number that only adds up over time (cases so far). Its latest value "
     "is the total; adding up every row would count the same cases again and again."),
    (r"gives? the answer away|left out because they give|filled in only after", "Gives the answer away",
     "a column filled in once the result was known. Using it would look clever "
     "and explain nothing."),
    (r"\bexplains?\b|prediction error", "Explains a share", "how much smaller the prediction error gets "
     "(squared error, measured on rows not used to make the prediction) when the outcome is guessed from this "
     "column instead of from the overall average. Shares of single columns don't add up: columns overlap."),
    (r"not proof of cause|a link, not", "A link, not a cause", "two things that go together. Something not "
     "in the file may be behind both."),
    (r"×", "× (times)", "how many times as much: 2× is double, 0.5× is half."),
    (r"rows it never saw|rows the .{0,20}not (see|made)|held[- ]out|training rows", "Rows it never saw",
     "rows kept aside while the analysis learned, and used only to check it. A result that holds on them is "
     "not just memorised."),
    (r"left out of the analysis|cannot be right|set aside", "Set aside", "rows kept in your cleaned file but not "
     "counted, because a value in them is far off from everything else (often a typing slip)."),
]


def _glossary(sections) -> list[dict]:
    text = " ".join(it["text"] for s in sections for it in s["items"]).lower()
    out = []
    for pattern, word, meaning in GLOSSARY:
        if re.search(pattern, text, re.I):
            out.append({"kind": "detail", "text": f"{word}: {meaning}", "sources": []})
    return out


def _times(x: float) -> str:
    """A ratio as people say it: 57×, 3.4×, 0.45×."""
    return f"{indian(x)}×" if x >= 10 else f"{x:.1f}×" if x >= 1 else f"{x:.2f}×"


def sparse_columns(frame) -> list[str]:
    """Columns that say nothing in a link: filled for few rows (death height), a flag true for very few
    (died), or one answer for almost everyone (97% said yes)."""
    out = []
    for c in frame.columns:
        s = frame[c]
        filled = s.notna().mean()
        vc = s.dropna().astype(str).value_counts(normalize=True)
        if filled < 0.15 or (len(vc) and vc.iloc[0] >= 0.95) or (len(vc) == 2 and vc.iloc[-1] < 0.03):
            out.append(str(c))
    return out


def group_level(frame) -> list[str]:
    """Numbers that are one value per group, repeated on every row of it: volunteers per country and year next
    to each company's count. A link between them and a row's own numbers is an artefact of the repeat."""
    from . import explore_relations as rel
    n = len(frame)
    if n < 100:
        return []
    years = [c for c in frame.columns if re.fullmatch(r"(year|yr)s?", str(c).lower())]
    labels = [c for c in frame.columns if 3 <= frame[c].nunique(dropna=True) <= n / 3
              and np.isnan(rel.numbers(frame[c])).mean() > 0.9]
    out = []
    for c in frame.columns:
        x = pd.Series(rel.numbers(frame[c]))
        if x.notna().mean() < 0.5 or x.nunique() < 3 or c in years:
            continue
        for g in labels:
            keys = [frame[g].astype(str)] + [frame[y].astype(str) for y in years]
            per = x.groupby(keys).nunique()
            back = frame[g].astype(str).groupby(x).nunique()          # pclass 1 = class 'First': a copy, not a repeat
            if len(per) >= 3 and (per <= 1).mean() >= 0.95 and len(per) < 0.5 * x.notna().sum() \
                    and not (back <= 1).mean() >= 0.95:
                out.append(str(c))
                break
    return out


def records_of(cleaned, explored=None, featured=None, modelled=None, reviewed=None, model_missing=None,
               drivers=None, sales=None, pick=None) -> dict:
    from .clean_output import cleaning_record
    from .explore_output import exploration_record
    from .features_output import summary as features_summary
    from .model import model_record
    from .review import summary as review_summary
    _remember_names(cleaned)
    R = {"intake": json.loads(json.dumps(cleaned.intake, default=str)), "cleaning": cleaning_record(cleaned)}
    from .blanks import blank_notes
    R["blanks"] = [{**b, "name": _readable(b["column"]), "other_name": _readable(b["other"])}
                   for b in blank_notes(cleaned.frame)]
    screened = getattr(getattr(featured, "cleaned", None), "screen", None) or \
        getattr(getattr(explored, "cleaned", None), "screen", None)
    if screened:
        R["screen"] = json.loads(json.dumps(screened, default=str))
    if explored is not None:
        R["exploration"] = exploration_record(explored)
    if featured is not None:
        R["features"] = features_summary(featured)
        if drivers is None and featured.target is not None:
            from .drivers import drivers_featured
            drivers = drivers_featured(featured)
    if drivers is not None and drivers.record:
        R["drivers"] = json.loads(json.dumps(drivers.record, default=float))
    if pick is None:
        if sales:                                          # the caller already made the sales review
            pick = {"kind": "sales", "sales": sales}
        else:
            from .insights import choose
            try:
                pick = choose(cleaned, featured, drivers, explored)
            except Exception as exc:                       # a review that fails must not stop the report,
                import traceback                           # but it must never fail silently
                traceback.print_exc()
                pick = {"kind": "none"}
                R["review_error"] = f"{type(exc).__name__}: {exc}"
    R["pick"] = pick.get("kind", "none")
    for k in ("sales", "time", "outcome", "describe"):
        if pick.get(k):
            R[k] = json.loads(json.dumps(pick[k], default=str))
    if modelled is not None:
        R["model"] = model_record(modelled)
    if reviewed is not None:
        R["review"] = json.loads(json.dumps(review_summary(reviewed), default=float))
    if model_missing:
        R["model_missing"] = model_missing
    R["group_level"] = group_level(cleaned.frame)
    R["sparse"] = sparse_columns(cleaned.frame)
    return R


def report(path, answers: dict | None = None) -> Report:
    from .clean import clean
    from .explore import explore_cleaned
    from .features import features_cleaned
    from .model import model_featured
    from .review import review_modelled
    cleaned = clean(path, answers=answers)
    explored = explore_cleaned(cleaned)
    featured = features_cleaned(cleaned)
    modelled = reviewed = missing = None
    if featured.target is not None:
        try:
            modelled = model_featured(featured)
            reviewed = review_modelled(modelled, explored)
        except ValueError as exc:
            missing = f"No model: {exc}"
    return build_report(records_of(cleaned, explored, featured, modelled, reviewed, missing))


# ---------------------------------------------------------------- writing it out

MARK = {"problem": "PROBLEM", "caution": "CAUTION", "don't use yet": "DON'T USE YET", "use with care": "USE WITH CARE",
        "ready to use": "READY TO USE", "held": "NOT CLEAR", "open": "OPEN"}


def _cap(text: str) -> str:
    """A sentence that starts with a column name still starts with a capital letter, on the page."""
    return text[:1].upper() + text[1:] if text else text


def to_markdown(rep: Report) -> str:
    lines = [f"# {rep.title}", ""]
    for s in rep.sections:
        lines += [f"## {s['title']}", ""]
        for it in s["items"]:
            tag = MARK.get(it["kind"])
            pad = "  " if it["kind"] == "detail" else ""
            lines.append(f"{pad}- {'**' + tag + '** ' if tag and it['kind'] != 'open' else ''}{_cap(it['text'])}")
        lines.append("")
    lines.append("_Every number above comes from the analysis records saved next to this report. Made on this computer._")
    return "\n".join(lines) + "\n"


CSS = """
:root{--ink:#1d2230;--muted:#5d6577;--line:#e2e5ec;--soft:#f5f6f9;--good:#047857;--good-bg:#ecfdf5;--warn:#a85a07;
--warn-bg:#fff8eb;--bad:#b91c1c;--bad-bg:#fef2f2;--accent:#3653c9;--accent-soft:#c9d3f5;--bg:#ffffff}
@media (prefers-color-scheme:dark){:root{--ink:#e7e9f0;--muted:#a3a9b8;--line:#2c3140;--soft:#1b1e27;--good:#34d399;
--good-bg:#0f2a21;--warn:#fbbf24;--warn-bg:#2a2110;--bad:#f87171;--bad-bg:#2c1515;--accent:#8ea2f0;--accent-soft:#2f3a66;
--bg:#14161d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:860px;margin:0 auto;padding:32px 20px 60px}
h1{font-size:30px;line-height:1.2;margin:0 0 6px}
h2{font-size:20px;margin:40px 0 12px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.sub{color:var(--muted);margin:0 0 18px}
ul{list-style:none;padding:0;margin:0}li{padding:8px 12px;border-radius:8px;margin:4px 0}
li.detail{padding:2px 12px 2px 28px;margin:0;color:var(--muted);font-size:15px}
li.finding,li.model{background:var(--soft)}li.action{background:var(--warn-bg);border-left:3px solid var(--warn)}li.caution,li.use-with-care{background:var(--warn-bg)}
li.problem,li.don-t-use-yet{background:var(--bad-bg)}li.ready-to-use{background:var(--good-bg)}
li.held,li.passed,li.open,li.note{color:var(--muted)}
.answer li{font-size:17px}.answer li.goal{font-weight:600;background:none;padding-left:0}
.tag{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.4px;padding:1px 8px;border-radius:99px;margin-right:6px;vertical-align:1px}
.tag.caution,.tag.use-with-care{background:var(--warn);color:var(--bg)}.tag.problem,.tag.don-t-use-yet{background:var(--bad);color:var(--bg)}
.tag.ready-to-use{background:var(--good);color:var(--bg)}.tag.held{background:var(--line);color:var(--muted)}
.verdict{display:inline-block;font-weight:700;padding:6px 14px;border-radius:99px;margin:4px 0 8px}
.verdict.good{background:var(--good-bg);color:var(--good)}.verdict.warn{background:var(--warn-bg);color:var(--warn)}
.verdict.bad{background:var(--bad-bg);color:var(--bad)}
figure{margin:16px 0 8px;padding:14px 16px;border:1px solid var(--line);border-radius:10px}
figcaption{font-size:14px;color:var(--muted);margin-bottom:8px}
.pair{display:grid;grid-template-columns:minmax(0,230px) 1fr 90px;gap:10px;align-items:center;font-size:14px;margin:6px 0}.track2{display:grid;gap:3px}.track2 .fill{height:8px;border-radius:4px;background:var(--accent)}.track2 .fill.raw{background:var(--muted);opacity:.45}.bar{display:grid;grid-template-columns:minmax(0,190px) 1fr 76px;gap:10px;align-items:center;font-size:14px;margin:3px 0}
.bar span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.bar span:last-child{text-align:right;font-variant-numeric:tabular-nums}
.track{height:10px;border-radius:99px;background:var(--line)}.fill{height:100%;border-radius:99px;background:var(--accent)}
.fill.muted{background:var(--accent-soft)}.gap{text-align:center;color:var(--muted);font-size:13px}
svg{display:block;width:100%;height:auto}svg text{font:12px system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink)}
svg .m{fill:var(--muted)}svg .grid{stroke:var(--line)}svg .zero{stroke:var(--muted)}
svg .ci{stroke:var(--accent);stroke-width:3;stroke-linecap:round}svg .ci.no{stroke:var(--accent-soft)}
svg .dot{fill:var(--accent)}svg .dot.no{fill:var(--accent-soft)}svg .raw{fill:var(--bg);stroke:var(--muted);stroke-width:1.5}
svg .link{stroke:var(--muted);stroke-dasharray:2 3}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--muted);margin:2px 0 6px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}
details{margin-top:36px;border-top:1px solid var(--line);padding-top:10px}summary{cursor:pointer;font-weight:600;font-size:18px}
div>details{margin-top:12px;border:0;padding:0}div>details>summary{font-size:15px;color:var(--accent)}
footer{margin-top:40px;color:var(--muted);font-size:13px}
@media print{body{font-size:12pt}li,figure{break-inside:avoid}main{padding:0}details{display:block}}
@media (max-width:600px){.bar{grid-template-columns:110px 1fr 64px}h1{font-size:24px}}
"""


def _slug(kind):
    return re.sub(r"[^a-z]+", "-", kind.lower()).strip("-")


def _e(v) -> str:
    return html.escape(str(v))


def _bars(rows, caption, muted_from=None) -> str:
    """rows: (label, value, shown). One shared scale from zero."""
    if not rows:
        return ""
    top = max(v for _, v, _ in rows if v is not None) or 1
    out = []
    for i, (label, v, shown) in enumerate(rows):
        if label is None:
            out.append('<div class="gap">…</div>')
            continue
        cls = " muted" if muted_from is not None and i >= muted_from else ""
        out.append(f'<div class="bar"><span title="{_e(label)}">{_e(label)}</span><div class="track">'
                   f'<div class="fill{cls}" style="width:{max(0.5, 100 * v / top):.1f}%"></div></div><span>{_e(shown)}</span></div>')
    return f'<figure><figcaption>{_e(caption)}</figcaption>{"".join(out)}</figure>'


def _pairs(c) -> str:
    """Two bars per row on one scale: the gap at first sight (grey) and among rows alike (blue)."""
    top = max([r["a"] for r in c["rows"]] + [r["b"] for r in c["rows"]] + [0.01])
    rows = "".join(
        f'<div class="pair"><span>{_e(r["label"])}</span><div class="track2">'
        f'<div class="fill raw" style="width:{100 * r["a"] / top:.1f}%"></div>'
        f'<div class="fill" style="width:{100 * r["b"] / top:.1f}%"></div></div>'
        f'<span>{_e(r["a_shown"].replace(" points", ""))} → {_e(r["b_shown"].replace(" points", ""))}</span></div>'
        for r in c["rows"])
    legend = (f'<div class="legend"><span><i style="background:var(--muted)"></i>{_e(c["a"])}</span>'
              f'<span><i style="background:var(--accent)"></i>{_e(c["b"])}</span></div>')
    return f'<figure><figcaption>{_e(c["title"])}</figcaption>{legend}{rows}</figure>'


def _explained_html(R) -> str:
    D = R.get("drivers") or {}
    rows = [(_readable(e["column"]), e["share"], FORMATS["pct"](e["share"])) for e in D.get("explained", [])[:8]]
    return _bars(rows, f"Prediction error saved by each column on its own, for {_readable(D.get('target', ''))} "
                       "(at first sight: some of it only comes along with other columns)")


def _groups_html(R) -> str:
    D = R.get("drivers") or {}
    g = D.get("groups")
    if not g:
        return ""
    if g["by"] == "fair":
        rows = [(_readable(r["group"]) + (" (compared with)" if r.get("reference") else ""), r["fair"], r["low"],
                 r["high"], None, r.get("reference") or r["low"] > 0 or r["high"] < 0) for r in g["rows"]]
        if len(rows) > 24:
            rows = rows[:14] + rows[-8:]
        return _dots(rows, FORMATS[_effect_format(D)], f"{_readable(D['target'])} by {_readable(g['column'])}, "
                     f"compared with {_readable(g['reference'])} at {_held_for_groups(D)}",
                     '<div class="legend"><span><i style="background:var(--accent)"></i>With its 95% confidence interval</span>'
                     '<span><i style="background:var(--accent-soft)"></i>Range crosses zero: not clear</span></div>')
    key = "rate" if g["by"] == "rate" else "typical"
    fmt = FORMATS["money" if D.get("unit") == "INR" else "num"] if key == "rate" else FORMATS[_value_format(D)]
    rows = g["rows"]
    pick = rows if len(rows) <= 24 else rows[:14] + [None] + rows[-8:]
    out = [(None, None, None) if r is None else (_readable(r["group"]), r[key], fmt(r[key])) for r in pick]
    what = (f"typical {_readable(D['target'])} per {_readable(g['rate_basis'])}" if key == "rate"
            else f"typical {_readable(D['target'])}")
    return _bars(out, f"{what[:1].upper() + what[1:]} by {_readable(g['column'])} (groups with at least 30 rows)")


def _dots(rows, fmt, caption, legend) -> str:
    """rows: (label, fair, low, high, raw or None, clear). A dot and its 95% range per row, the raw gap hollow."""
    if not rows:
        return ""
    vals = [v for r in rows for v in (r[1], r[2], r[3], r[4] if r[4] is not None else 0)] + [0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    lo, hi = lo - 0.06 * span, hi + 0.06 * span
    longest = max(len(str(r[0])) for r in rows)
    left = min(400, max(150, int(6.9 * longest) + 24))   # the longest label fits: 'payment method: Credit card (automatic)'
    W, right, row = left + 490, 118, 34              # room for '+57.4 points' at the right
    H = 28 + row * len(rows)
    x = lambda v: left + (v - lo) / (hi - lo) * (W - left - right)
    parts = [f'<line class="zero" x1="{x(0):.1f}" x2="{x(0):.1f}" y1="14" y2="{H - 4}"/>',
             f'<text class="m" x="{x(0):.1f}" y="11" text-anchor="middle">0</text>']
    for k, (label, fair, low, high, raw, clear) in enumerate(rows):
        y = 30 + k * row
        no = "" if clear else " no"
        parts.append(f'<text x="{left - 10}" y="{y + 4}" text-anchor="end">{_e(label)}</text>')
        if raw is not None:
            parts.append(f'<line class="link" x1="{x(fair):.1f}" x2="{x(raw):.1f}" y1="{y}" y2="{y}"/>')
            parts.append(f'<circle class="raw" cx="{x(raw):.1f}" cy="{y}" r="5"/>')
        parts.append(f'<line class="ci{no}" x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{y}" y2="{y}"/>')
        parts.append(f'<circle class="dot{no}" cx="{x(fair):.1f}" cy="{y}" r="5.5"/>')
        parts.append(f'<text class="m" x="{W - right + 8}" y="{y + 4}">{_e(fmt(fair))}</text>')
    return (f'<figure><figcaption>{_e(caption)}</figcaption>{legend}'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{_e(caption)}">{"".join(parts)}</svg></figure>')


def _legend(held) -> str:
    return ('<div class="legend"><span><i style="background:var(--accent)"></i>With ' + _e(held)
            + ', and its 95% confidence interval</span><span><i style="border:1.5px solid var(--muted)"></i>Simple comparison'
            '</span><span><i style="background:var(--accent-soft)"></i>Range includes zero: no clear difference shown'
            '</span></div>')


def _fair_html(R) -> str:
    D = R.get("drivers") or {}
    idx = _shown_effects(D)[:MAX_EFFECTS] if D else []
    rows = [(f"{_readable(e['column'])}: {_yes_no(e, _readable(e['level']))}", e["fair"], e["low"], e["high"], e["raw"], e["clear"])
            for e in (D["effects"][i] for i in idx)]
    fmt = _effect_format(D) if D else None
    if fmt == "signed" and any(v >= 100 for r in rows for v in r[1:4]):
        fmt = "pct_times"                                # +380.6% reads as 4.81×, as everywhere else
    return _dots(rows, FORMATS[fmt] if fmt else str, "Each kind against the most common kind of its column",
                 _legend(_held_equal(D)) if D else "")


def _model_html(R) -> str:
    m = R.get("model")
    if not m:
        return ""
    t, rule, base = m["test"], (m.get("rule") or {}).get("test", {}), m["baseline_test"]
    if "pct" in t:
        key, f, cap = "pct", FORMATS["pct"], "Typical miss on rows never seen (smaller is better)"
        rows = [("The model", t["pct"]["value"]), ("The best simple rule", rule.get("pct")), ("Guessing the typical value", base.get("pct"))]
    elif "mae" in t:
        f = FORMATS[_unit_format(R, m["target"])]
        cap = "Average miss on rows never seen (smaller is better)"
        rows = [("The model", t["mae"]["value"]), ("The best simple rule", rule.get("mae")), ("Guessing the average", base.get("mae"))]
    else:
        f, cap = FORMATS["pct"], "Right answers on rows never seen, balanced across the answers (bigger is better)"
        rows = [("The model", t["balanced_accuracy"]["value"]), ("The best simple rule", rule.get("balanced_accuracy")),
                ("Guessing the most common answer", base.get("balanced_accuracy"))]
    rows = [(a, v, f(v)) for a, v in rows if v is not None]
    return _bars(rows, cap, muted_from=1)


def _sales_month_html(R) -> str:
    S = R.get("sales") or {}
    months = S.get("monthly") or []
    if len(months) < 2:
        return ""
    W, H, L, Rr, T, B = 680, 230, 64, 16, 16, 34
    vals = [m["sales"] for m in months]
    hi = max(vals) * 1.08
    step = max(1, len(months) // 12)
    x = lambda i: L + i * (W - L - Rr) / (len(months) - 1)
    y = lambda v: T + (hi - v) / hi * (H - T - B)
    p = []
    for k in range(5):
        v = hi * k / 4
        p.append(f'<line class="grid" x1="{L}" x2="{W - Rr}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                 f'<text class="m" x="{L - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{_e(_compact(v))}</text>')
    pts = [(x(i), y(m["sales"])) for i, m in enumerate(months)]
    full = [pt for pt, m in zip(pts, months) if not m["partial"]]
    p.append('<path class="ci" fill="none" d="M' + " L".join(f"{a:.1f},{b:.1f}" for a, b in full) + '"/>')
    for (a, b), m in zip(pts, months):
        p.append(f'<circle class="{"dot no" if m["partial"] else "dot"}" cx="{a:.1f}" cy="{b:.1f}" r="3.5"><title>{_e(m["label"])}: '
                 f'{_e(m["sales_text"])}{" (part of the month)" if m["partial"] else ""}</title></circle>')
    for i, m in enumerate(months):
        if i % step == 0 or i == len(months) - 1:
            p.append(f'<text class="m" x="{x(i):.1f}" y="{H - 10}" text-anchor="middle">{_e(m["label"][:3])} {_e(m["label"][-2:])}</text>')
    return (f'<figure><figcaption>Sales each month (a pale dot is a month the data only partly covers)</figcaption>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Sales each month">{"".join(p)}</svg></figure>')


def _compact(v) -> str:
    return f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}k" if v >= 1e3 else f"{v:.0f}"


def _sales_found_html(R) -> str:
    S = R.get("sales") or {}
    out = ""
    rg = S.get("regions")
    if rg and rg["n"] > 1:
        out += _bars([(r["name"], r["share"], FORMATS["pct1"](r["share"])) for r in rg["top"]], "Share of sales by "
                     + _readable(rg["column"]))
    pr = S.get("products")
    if pr:
        rows = "".join(f"<tr><td>{i + 1}</td><td>{_e(t['name'])}</td><td style='text-align:right'>{_e(_compact(t['sales']))}</td></tr>"
                       for i, t in enumerate(pr["top"]))
        out += (f'<figure><figcaption>The ten best-selling products</figcaption><table style="width:100%;border-collapse:collapse">'
                f"{rows}</table></figure>")
    return out


def _review_found_html(R) -> str:
    from .outcome import _fmt as ofmt, _pct as opct
    kind = R.get("pick")
    if kind == "sales" or (kind is None and R.get("sales")):
        return _sales_found_html(R)
    out = ""
    if kind == "outcome":
        O = R["outcome"]
        if O["kind"] == "classes":                     # several answers: the answer each group mostly is
            for g in O["groups"][:3]:
                out += _bars([(f"{r['group']} → {r['kind']}", r["value"], opct(r["value"]))
                              for r in g["rows"]], f"Most common {O['target_name'].lower()} by {g['name'].lower()}")
            return out
        show = (lambda v: opct(v)) if O["kind"] == "rate" else (lambda v: ofmt(v, O.get("unit")))
        what = f"{O['target_name']} rate" if O["kind"] == "rate" else f"Typical {O['target_name'].lower()}"
        for g in O["groups"][:3]:
            out += _bars([(str(r["group"]), r["value"], show(r["value"])) for r in g["rows"]],
                         f"{what} by {g['name'].lower()}")
        f = next((f for f in O["findings"] if f["topic"] == "real"), None)
        if f:
            out += _pairs(f["chart"])
    elif kind == "time":
        from .outcome import _fmt as tfmt
        for s_ in R["time"]["series"][:3]:
            if "by_period" in s_:                      # one row per place per period: the panel's own series
                what = {"latest": "New", "sum": "Total", "median": "Middle"}.get(s_["agg"], "")
                name = re.sub(r"^(total|cumulative)\s+", "", s_["name"].lower())
                out += _bars([(str(p["period"]), p["value"], tfmt(p["value"], s_.get("unit"))) for p in s_["by_period"]],
                             f"{what} {name} by period")
                continue
            what = "Total" if s_["agg"] == "sum" else "Average"
            out += _bars([(str(y["year"]) + ("" if y["full"] else " (part)"), y["value"], tfmt(y["value"], s_.get("unit")))
                          for y in s_["yearly"]], f"{what} {s_['name'].lower()} by year")
    return out


CHARTS = {"What matters most": lambda R: _explained_html(R) + _groups_html(R), "Fair comparisons": _fair_html,
          "Can it be predicted": _model_html, "Sales month by month": _sales_month_html, "What we found": _review_found_html}


def _items_html(items) -> str:
    out = []
    for it in items:
        k = _slug(it["kind"])
        tag = MARK.get(it["kind"])
        badge = f'<span class="tag {k}">{tag}</span>' if tag and it["kind"] not in ("open",) else ""
        if it["kind"] == "detail" and it["text"].startswith("The numbers: "):    # the figures, one click away
            out.append(f'<li class="detail"><details class="o-num"><summary>Details: the numbers</summary>'
                       f'{_e(_cap(it["text"][len("The numbers: "):]))}</details></li>')
            continue
        out.append(f'<li class="{k}">{badge}{_e(_cap(it["text"]))}</li>')
    return "<ul>" + "".join(out) + "</ul>"


OUTCOME_CSS = """
.o-meta{color:var(--muted);font-size:14px;margin:0 0 24px}.o-meta b{color:var(--ink);font-weight:600}
.o-summary{background:var(--soft);border-radius:14px;padding:20px 22px;margin:0 0 8px}
.o-summary p{margin:0 0 10px;font-size:16px}.o-summary p:last-child{margin:0}
.o-summary .o-sumhead{font-size:13px;margin:0 0 8px;color:var(--muted);font-weight:600}
.o-note{font-size:14px;color:var(--muted);margin:0 0 8px}
ul.o-about{list-style:none;padding:0;margin:0}ul.o-about li{padding:4px 0;font-size:15px}
ol.o-found{list-style:none;padding:0;margin:0;counter-reset:f}
ol.o-found>li{counter-increment:f;display:grid;grid-template-columns:34px 1fr;gap:4px 12px;padding:18px 0;
border-bottom:1px solid var(--line)}
ol.o-found>li::before{content:counter(f);font-size:15px;font-weight:700;color:var(--accent);background:var(--accent-soft);
width:28px;height:28px;border-radius:50%;display:grid;place-items:center;margin-top:2px}
.o-head{font-weight:400;font-size:15px;line-height:1.5;margin:0 0 8px}
.o-title{font-weight:700;font-size:18px;margin:0 0 6px;color:var(--accent)}
.o-sure{display:inline-block;border-radius:8px;padding:3px 10px;margin:0 0 8px;font-size:14.5px}
.o-cause{color:var(--muted);font-size:13.5px;margin:0 0 8px}
.o-ev{display:inline-block;font-size:13px;font-weight:600;padding:2px 10px;border-radius:999px;margin:0 0 8px}
.o-ev.strong{color:var(--good);background:var(--good-bg)}.o-ev.suggestive{color:var(--warn);background:var(--warn-bg)}
.o-ev.weak{color:var(--muted);background:var(--soft)}
.o-fair{margin:0 0 10px;font-size:15.5px;font-weight:600;line-height:1.5}
.o-key{background:var(--warn-bg);border-left:3px solid var(--accent);padding:10px 14px;margin:0 0 14px;font-size:15px}
dl.o-card{display:grid;grid-template-columns:150px 1fr;gap:6px 14px;margin:0 0 10px;font-size:14px}
dl.o-card dt{color:var(--muted);font-weight:600}dl.o-card dd{margin:0}
dl.o-card dd.o-ev{display:block;border-radius:8px;padding:2px 8px;font-weight:500}
.o-ev.tied{color:var(--warn);background:var(--warn-bg)}
@media (max-width:560px){dl.o-card{grid-template-columns:1fr}dl.o-card dt{margin-top:4px}}
.o-nums{font-size:13.5px;color:var(--muted);margin:6px 0 0}
.bar .track{position:relative}.bar .refl{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink);opacity:.35}
.o-act{border:1px solid var(--line);border-radius:14px;padding:16px 20px;margin:12px 0}
.o-act h3{margin:0 0 6px;font-size:16.5px}.o-act p{margin:0;font-size:14.5px;color:var(--muted)}
.o-act.no{background:var(--soft)}.o-act.no h3{color:var(--muted)}
.o-tech{margin-top:44px;padding-top:12px;border-top:1px solid var(--line)}
details.o-num{border:0;padding:4px 0 0}details.o-num summary{font-weight:500;font-size:13.5px;color:var(--muted)}
.o-tags{margin:0 0 8px}.o-im{display:inline-block;font-size:13px;font-weight:600;padding:2px 10px;border-radius:999px;margin:0 0 4px 0;
color:var(--accent);background:var(--accent-soft)}
.o-plan-h{margin:12px 0 4px !important;font-weight:600;color:var(--ink) !important;font-size:14px}
dl.o-plan{display:grid;grid-template-columns:120px 1fr;gap:4px 12px;margin:0;font-size:14px}
dl.o-plan dt{color:var(--muted)}dl.o-plan dd{margin:0}
@media (max-width:600px){dl.o-plan{grid-template-columns:1fr}}
"""


def _bars_ref(c) -> str:
    """A finding's own chart: one bar per group on one scale, with the overall line through all of them."""
    rows = c.get("rows") or []
    if not rows:
        return ""
    top = max([r["value"] for r in rows] + [c.get("ref") or 0]) or 1
    ref = c.get("ref")
    line = f'<span class="refl" style="left:{100 * ref / top:.1f}%"></span>' if ref is not None else ""
    out = "".join(f'<div class="bar"><span title="{_e(r["label"])}">{_e(r["label"])}</span><div class="track">'
                  f'<div class="fill" style="width:{max(0.5, 100 * r["value"] / top):.1f}%"></div>{line}</div>'
                  f'<span>{_e(r["shown"])}</span></div>' for r in rows)
    cap = _e(c.get("title", "")) + (f" · line: {_e(c.get('ref_label', 'overall'))} {_e(c.get('ref_shown', ''))}"
                                     if ref is not None else "")
    return f'<figure><figcaption>{cap}</figcaption>{out}</figure>'


def _outcome_html(rep) -> str:
    """The outcome report, answer first (see OUTCOME_SECTIONS)."""
    R = rep.records
    O = R["outcome"]
    by = {s["title"]: s["items"] for s in rep.sections}
    goal = R["intake"]["person"].get("goal")
    parts = [f"<h1>{_e(rep.title)}</h1>",
             f'<p class="o-meta">{_e(R["intake"]["file"]["name"])} · {indian(O["known"])} '
             f'{_e(O.get("noun") or "rows")}' + (f' · Your question: <b>{_e(goal)}</b>' if goal else "") + "</p>"]
    if by.get("Summary"):
        parts.append('<div class="o-summary"><h2 class="o-sumhead">Summary</h2>' + "".join(f"<p>{_e(it['text'])}</p>" for it in by["Summary"]) + "</div>")
        parts.append('<p class="o-note">Patterns in the data, not proof of cause.' + (
            " Scenarios are not promises: try any change on a random half first." if O.get("whatif") else "") + "</p>")
    if by.get("About the data"):
        parts.append("<h2>About the data</h2><ul class='o-about'>" +
                     "".join(f"<li>{_e(_cap(it['text']))}</li>" for it in by["About the data"]) + "</ul>")
    found = by.get("What we found") or []
    key = [it for it in found if it["kind"] == "key"]
    found = [it for it in found if it["kind"] != "key"]
    key_html = '<p class="o-key">' + _e(key[0]["text"]) + "</p>" if key else ""
    if found:
        groups, order = {}, []
        for it in found:
            k = it.get("finding")
            if k not in groups:
                groups[k] = []
                order.append(k)
            groups[k].append(it)
        lis = []
        for k in order:
            items = groups[k]
            head = next((i for i in items if i["kind"] == "finding"), None)
            ev = next((i for i in items if i["kind"] == "evidence"), None)
            im = next((i for i in items if i["kind"] == "importance"), None)
            sure = next((i for i in items if i["kind"] == "sure"), None)
            cause = next((i for i in items if i["kind"] == "cause"), None)
            det = next((i for i in items if i["kind"] == "detail"), None)
            nums = [i for i in by.get("The exact numbers") or [] if i.get("finding") == k]
            f = O["findings"][k] if k is not None else {}
            level = (next((g.get("evidence") for g in O["groups"] if g["column"] == f.get("topic")), None) or {}).get("level")
            chart = _bars_ref(f["chart"]) if f.get("chart") and f["chart"].get("type") == "bars" else ""
            if sure:                                     # a card: what it shows, like for like, how sure, how much
                title, _, shows = head["text"].partition(": ")
                # main part: what the plain figures show, the comparison with other columns taken into account, how
                # sure, and that it is a pattern; the figures behind it in one fold (real readers asked for this)
                inner = ((f'<p>{_e(det["text"])}</p>' if det else "") +
                         (f'<p><b>How much it matters on its own.</b> {_e(im["text"])}</p>' if im else "") + chart +
                         "".join(f'<p class="o-nums">{_e(i["text"])}</p>' for i in nums))
                lis.append("<li><div>" + f'<p class="o-title">{_e(title)}</p>' +
                           f'<p class="o-head">{_e(shows[:1].upper() + shows[1:])}</p>' +
                           (f'<p class="o-fair">{_e(ev["text"])}</p>' if ev else "") +
                           f'<p class="o-sure o-ev {level}"><b>How sure.</b> {_e(sure["text"])}</p>' +
                           (f'<p class="o-cause">{_e(cause["text"])}</p>' if cause else "") +
                           (f'<details class="o-num"><summary>Details: exact figures and how much it matters'
                            f'</summary>{inner}</details>' if inner else "") + "</div></li>")
                continue
            lis.append("<li><div>" + (f'<p class="o-head">{_e(head["text"])}</p>' if head else "") +
                       ('<div class="o-tags">' + (f'<span class="o-ev {level}">{_e(ev["text"])}</span> ' if ev else "") +
                        (f'<span class="o-im">{_e(im["text"])}</span>' if im else "") + "</div>" if ev or im else "") + chart +
                       "".join(f'<details class="o-num"><summary>The exact numbers</summary><p class="o-nums">'
                               f'{_e(i["text"])}</p></details>' for i in nums) + "</div></li>")
        parts.append("<h2>What we found, most important first</h2>" + key_html + "<ol class='o-found'>" + "".join(lis) + "</ol>")
    if by.get("Like for like"):
        f = next((f for f in O["findings"] if f["topic"] == "real"), None)
        parts.append("<h2>Which gaps hold up when other columns are taken into account</h2>" +
                     "".join(f"<p>{_e(it['text'])}</p>" for it in by["Like for like"]) +
                     (_pairs(f["chart"]) if f and f.get("chart") else ""))
    if by.get("What to do"):
        cards = []
        plans = by.get("How to test each action") or []
        for it in by["What to do"]:
            title, _, rest = it["text"].partition(". ")
            mine = [p for p in plans if it.get("lever") and p.get("lever") == it["lever"]]
            plan = ("<details class='o-num'><summary>How to test it</summary><dl class='o-plan'>" + "".join(
                f"<dt>{_e(p['text'].partition(': ')[0])}</dt><dd>{_e(p['text'].partition(': ')[2])}</dd>" for p in mine)
                + "</dl></details>") if mine else ""
            worth = (f"<details class='o-num'><summary>Details: what it might be worth</summary><p>{_e(it['detail'])}"
                     "</p></details>") if it.get("detail") else ""
            cards.append(f'<div class="o-act{" no" if it.get("loses") else ""}"><h3>{_e(title)}</h3><p>{_e(rest)}</p>'
                         f"{worth}{plan}</div>")
        parts.append("<h2>What to do</h2>" + "".join(cards) + (
                     '<p class="o-note">Scenarios, not promises. Only things that can be changed are listed (age, region '
                     "and the like are left out).</p>" if O.get("whatif") else ""))
    if by.get("What to use it for"):
        B = O["benchmark"]
        parts.append("<h2>What to use it for</h2>" + "".join(f"<p>{_e(it['text'])}</p>" for it in by["What to use it for"])
                     + _bars_ref(B["chart"]))
    if by.get("What this data can't tell you"):
        parts.append("<h2>What this data can't tell you</h2><ul class='o-about'>" +
                     "".join(f"<li>{_e(it['text'])}</li>" for it in by["What this data can't tell you"]) + "</ul>")
    if by.get("Limits and confidence"):
        parts.append("<h2>Limits and confidence</h2>" + "".join(f"<p>{_e(it['text'])}</p>" for it in by["Limits and confidence"]))
    tech = [s for s in rep.sections if s["title"] not in MAIN_OUTCOME
            and s["title"] not in ("The exact numbers", "How to test each action")]
    if tech:
        parts.append('<div class="o-tech"><h2>Technical detail</h2>')
        for s in tech:
            chart = CHARTS.get(s["title"], lambda R: "")(R) if s["title"] != "What we found" else ""
            each = [i for i in s["items"] if i["kind"] == "detail" or i["text"].startswith("At ")] if chart else []
            rest = [i for i in s["items"] if i not in each]
            body = _items_html(rest[:1]) + chart + _items_html(rest[1:]) + (
                f'<details class="inner"><summary>Show each row in words</summary>{_items_html(each)}</details>' if each else "")
            parts.append(f"<details><summary>{_e(s['title'])}</summary>{body}</details>")
        parts.append("</div>")
    parts.append("<footer>Made on this computer; nothing was sent anywhere. Every number comes from the analysis "
                 "records saved alongside.</footer>")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{_e(rep.title)}</title><style>{CSS}{OUTCOME_CSS}</style></head><body><main>"
            + "".join(parts) + "</main></body></html>")


MAIN_OUTCOME = {"Summary", "About the data", "What we found", "Like for like", "What to do", "What to use it for",
                "What this data can't tell you", "Limits and confidence"}


def to_html(rep: Report) -> str:
    R = rep.records
    if R.get("pick") == "outcome" and (R.get("outcome") or {}).get("summary"):
        return _outcome_html(rep)
    parts = [f"<h1>{_e(rep.title)}</h1>",
             f'<p class="sub">{_e(R["intake"]["file"]["name"])} · made by the local analyst from the file and the answers '
             "given. Every number comes from the analysis records saved alongside.</p>"]
    if rep.verdict:
        parts.append(f'<div class="verdict {VERDICT_TONE.get(rep.verdict, "warn")}">{_e(rep.verdict.capitalize())}</div>')
    for s in rep.sections:
        body = _items_html(s["items"])
        chart = CHARTS.get(s["title"], lambda R: "")(R)
        kind = R.get("pick") or ("sales" if R.get("sales") else "none")
        folded = SALES_DETAILS if kind == "sales" else REVIEW_DETAILS if kind in ("outcome", "time", "describe") else DETAILS
        if s["title"] in folded:
            if chart and s["title"] != "What we found":
                # the chart already shows each row: the same numbers in sentences sit one click further in
                each = [i for i in s["items"] if i["kind"] == "detail" or i["text"].startswith("At ")]
                rest = [i for i in s["items"] if i not in each]
                body = _items_html(rest[:1]) + chart + _items_html(rest[1:]) + (
                    f'<details class="inner"><summary>Show each row in words</summary>{_items_html(each)}</details>'
                    if each else "")
                chart = ""
            parts.append(f"<details><summary>{_e(s['title'])}</summary>{chart}{body}</details>")
            continue
        cls = ' class="answer"' if s["title"] == "The answer" else ""
        intro, rest = (s["items"][:1], s["items"][1:]) if chart and s["title"] != "Can it be predicted" else ([], s["items"])
        if s["title"] == "Fair comparisons" and chart:
            each = [i for i in s["items"][1:] if i["text"].startswith("At ")]
            rest = [i for i in s["items"][1:] if i not in each]
            parts.append(f"<h2>{_e(s['title'])}</h2><div>{_items_html(s['items'][:1])}{chart}{_items_html(rest)}"
                         f"<details><summary>Each comparison in words</summary>{_items_html(each)}</details></div>")
            continue
        if s["title"] == "What we found":
            parts.append(f"<h2>{_e(s['title'])}</h2><div>{body}{chart}</div>")
            continue
        if s["title"] == "Can it be predicted":
            first = [it for it in s["items"] if it["kind"] == "model"][:1]
            parts.append(f"<h2>{_e(s['title'])}</h2><div{cls}>{_items_html(first)}{chart}{_items_html([i for i in s['items'] if i not in first])}</div>")
            continue
        parts.append(f"<h2>{_e(s['title'])}</h2><div{cls}>{_items_html(intro) if intro else ''}{chart}"
                     f"{_items_html([i for i in rest if not (chart and i['kind'] == 'detail')])}</div>")
    parts.append("<footer>Made on this computer; nothing was sent anywhere.</footer>")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{_e(rep.title)}</title><style>{CSS}</style></head><body><main>"
            + "".join(parts) + "</main></body></html>")


def save_report(rep: Report, folder) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = [folder / "report.html", folder / "report.md"]
    out[0].write_text(to_html(rep), encoding="utf-8")
    out[1].write_text(to_markdown(rep), encoding="utf-8")
    return out


# ---------------------------------------------------------------- the checks the tests run

CAUSE = re.compile(r"\b(caus(e|ed|es|ing)|leads? to|results? in|because of|due to|drives?|driven)\b", re.I)


def _expected(rep, src) -> str:
    if src.get("length"):
        return f"{indian(len(resolve(rep.records, src['part'], src['path'])))}"
    if "count_of" in src:
        key, value = src["count_of"]
        return f"{indian(sum(1 for x in resolve(rep.records, src['part'], src['path']) if x.get(key) == value))}"
    v = resolve(rep.records, src["part"], src["path"])
    if src["format"] != "name":
        return FORMATS[src["format"]](v)
    m = re.fullmatch(r"effects\.(\d+)\.(level|reference)", str(src["path"]))
    if src["part"] == "drivers" and m:                    # the same 0/1 -> no/yes the statement applied
        return _yes_no(rep.records["drivers"]["effects"][int(m.group(1))], _readable(v))
    return _readable(v)


def untraced(rep: Report) -> list[str]:
    """Statements with a digit that no source accounts for, or a source whose shown text the record doesn't give."""
    bad = []
    cols = [c["name"] for c in (rep.records.get("intake") or {}).get("columns", []) if isinstance(c, dict) and "name" in c]
    names = sorted({v for c in cols for v in (str(c), str(c).replace("_", " ")) if re.search(r"\d", v)}, key=len, reverse=True)
    for s in rep.sections:
        if s["title"] == GLOSSARY_TITLE:
            continue                                     # definitions, not findings: their numbers are examples
        for it in s["items"]:
            text = it["text"]
            # numbers the report itself fixes (a 95% range, within 20%, a 30-row floor) are part of the wording;
            # taken out first, so a sourced '9' can't be matched inside '95%'
            fixed = lambda t: re.sub(r"(95% confidence interval|95% range|4 of 5 random parts|20 equal-sized bands|within 20%|under 30 rows|R squared|at least 5 points|at least 10%|5% of the typical value|at least 10% more|1 in 5|30 rows or more|at least 30 rows)", " ", t)
            text = fixed(text)
            for src in sorted(it["sources"], key=lambda x: -len(x["shown"])):     # '30' before '3'
                expect = _expected(rep, src)
                if expect != src["shown"] or expect not in it["text"]:
                    bad.append(f"{s['title']}: {src} does not match the record")
                text = text.replace(fixed(src["shown"]), " ", 1)
            for name in names:                                    # 'region 1' is a column's name, not a number
                text = re.sub(rf"(?i)\b{re.escape(name)}\b", " ", text)
            if re.search(r"\d", text):
                bad.append(f"{s['title']}: a number with no source in: {it['text'][:120]}")
    return bad
