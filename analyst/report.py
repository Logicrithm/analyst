"""Part 7: the report. What Parts 1-6 found, in the order an analyst's report has, in plain words.

    rep = report(path, answers={...})                              # Parts 1-6 first, then this
    rep = build_report(records)                                    # from the parts' records
    to_markdown(rep), to_html(rep)                                 # report.md, report.html (one file, offline)

Nothing is analysed here. Every number is read from a part's record (the same dicts saved as intake.json,
cleaning.json, exploration.json, features.json, model.json, review.json) and each statement keeps where it came
from, so a test can check every figure. Sentences the parts already wrote (a finding's summary, a check's words)
are quoted as they are. No AI writes the report.
"""
from __future__ import annotations

import html
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1
MAX_FINDINGS = 8
MAX_HELD = 5
MAX_QUESTIONS = 5
KINDS = {"cross_sectional": "a snapshot: each row is one thing, seen once", "time_series": "a series over time",
         "panel": "several things, each followed over time", "event_log": "a log of events",
         "experiment": "an experiment: groups given different treatments", "aggregated": "a summary table"}
VERDICT_TONE = {"ready to use": "good", "use with care": "warn", "don't use yet": "bad"}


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
    return f"₹{v:,.0f}"


FORMATS = {
    "count": lambda v: f"{int(v):,}",
    "pct": lambda v: f"{100 * v:.0f}%",
    "pct1": lambda v: f"{100 * v:.1f}%",
    "num": lambda v: f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.2f}",
    "money": money,
    "text": lambda v: str(v),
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

    def length(self, part, path):
        """How many items a list in the record has."""
        shown = f"{len(resolve(self.records, part, path)):,}"
        self.parts.append(shown)
        self.sources.append({"part": part, "path": path, "length": True, "shown": shown})
        return self

    def count(self, part, path, key, value=True):
        """How many items of a list have item[key] == value (a count the test can redo)."""
        items = resolve(self.records, part, path)
        n = sum(1 for x in items if x.get(key) == value)
        shown = f"{n:,}"
        self.parts.append(shown)
        self.sources.append({"part": part, "path": path, "count_of": [key, value], "shown": shown})
        return self

    def done(self):
        return {"text": "".join(self.parts), "sources": self.sources, "kind": self.kind}


def _unit_format(records, column):
    for c in (records.get("cleaning") or {}).get("table", {}).get("columns", []):
        if c["name"] == column and c.get("unit") == "INR":
            return "money"
    return "num"


# ---------------------------------------------------------------- the sections

def _leaks(R) -> set:
    """Columns Part 4 left out because they give the answer away (computed from it, or recorded after it)."""
    plan = (R.get("features") or {}).get("plan", [])
    return {p["column"] for p in plan if p.get("use") == "left out" and "leak" in str(p.get("why", "")).lower()}


def _answer(R) -> list[dict]:
    out = []
    person = R["intake"]["person"]
    if person.get("goal"):
        out.append(Statement(R, "goal").say("The question: ").fact("intake", "person.goal", "text").done())
    leaks = _leaks(R)
    found = [i for i, f in enumerate(R["exploration"]["findings"]) if f["reported"] and not set(f["columns"]) & leaks] \
        if R.get("exploration") else []
    goal_first = sorted(found, key=lambda i: not R["exploration"]["findings"][i]["about_goal"])[:3]
    for i in goal_first:
        out.append(Statement(R, "finding").fact("exploration", f"findings.{i}.headline", "text").say(".").done())
    if R.get("exploration") and not found:
        out.append(Statement(R).say("No relationship was clear enough to report.").done())
    if R.get("model"):
        out.append(Statement(R, "model").fact("model", "headline", "text").done())
        if not R["model"]["beats_baseline"]:
            out.append(Statement(R, "problem").say("The model is not clearly better than guessing: its predictions "
                                                   "should not be used.").done())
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
    out = [Statement(R).say("The file ").fact("intake", "file.name", "text").say(" has ")
           .fact("intake", "dataset.n_rows", "count").say(" rows and ").fact("intake", "dataset.n_columns", "count")
           .say(" columns; " if grain.startswith("one row per") else " columns. What one row stands for: ")
           .fact("intake", "dataset.grain", "text").say(".").done()]
    if d.get("kind") in KINDS:
        out.append(Statement(R).say("Kind of data: " + KINDS[d["kind"]] + ".").done())
    if d.get("time_column"):
        out.append(Statement(R).say("Dated by ").fact("intake", "dataset.time_column", "text").say(".").done())
    if d.get("key"):
        out.append(Statement(R).say("Each row is told apart by ").fact("intake", "dataset.key.0", "text").say(".").done())
    if R.get("cleaning"):
        t = R["cleaning"]["table"]
        out.append(Statement(R).say("After cleaning: ").fact("cleaning", "table.n_rows", "count").say(" rows, ")
                   .fact("cleaning", "table.n_columns", "count").say(" columns.").done())
        gaps = [i for i, c in enumerate(t["columns"]) if c["missing"]]
        if gaps:
            worst = max(gaps, key=lambda i: t["columns"][i]["missing"])
            out.append(Statement(R).say("Most gaps: ").fact("cleaning", f"table.columns.{worst}.name", "text")
                       .say(", empty in ").fact("cleaning", f"table.columns.{worst}.missing", "count").say(" rows.").done())
    return out


def _done(R) -> list[dict]:
    c = R.get("cleaning")
    if not c:
        return []
    out = [Statement(R).fact("cleaning", "counts.changes", "count").say(" values were changed to a clean form "
           "(every change is listed in changes.csv, with the value before and after).").done()
           if c["counts"]["changes"] else Statement(R).say("No values needed changing.").done()]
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
                   .say(" unusual values were flagged and left as they are.").done())
    for i, q in enumerate(c["open_questions"][:MAX_QUESTIONS]):
        out.append(Statement(R, "open").say("Left at its default, not confirmed: ")
                   .fact("cleaning", f"open_questions.{i}.question", "text").done())
    return out


def _findings(R) -> list[dict]:
    e = R.get("exploration")
    if not e:
        return []
    out = [Statement(R).fact("exploration", "tests", "count").say(" comparisons were run; ")
           .count("exploration", "findings", "reported").say(" were clear enough to report (each one survives the "
           "false discovery rate and checks for a few extreme rows, a third column explaining it away, and groups "
           "that reverse it).").done()]
    leaks = _leaks(R)
    found = [i for i, f in enumerate(e["findings"]) if f["reported"]]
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
    held = [i for i, f in enumerate(e["findings"]) if not f["reported"] and f["about_goal"]][:MAX_HELD]
    for i in held:
        out.append(Statement(R, "held").say("Held back: ").fact("exploration", f"findings.{i}.headline", "text")
                   .say(". Why: ").fact("exploration", f"findings.{i}.why_not", "text").done())
    return out


def _model(R) -> list[dict]:
    m = R.get("model")
    if not m:
        why = (R.get("model_missing") or "No outcome was chosen, so no model was trained. Choose what to predict "
               "to get one.")
        return [Statement(R).say(why).done()]
    fmt = _unit_format(R, m["target"])
    out = [Statement(R, "model").fact("model", "headline", "text").done(),
           Statement(R).say("Chosen: ").fact("model", "chosen", "text").say(", trained on ")
           .fact("model", "trained_on_rows", "count").say(" rows and tested once on ")
           .fact("model", "held_out_rows", "count").say(" rows it never saw.").done()]
    t = m["test"]
    if m["task"] == "regression":
        st = Statement(R).say("Average miss: ").fact("model", "test.mae.value", fmt)
        if t["mae"].get("ci") and t["mae"]["ci"][0] is not None:
            st.say(" (likely between ").fact("model", "test.mae.ci.0", fmt).say(" and ").fact("model", "test.mae.ci.1", fmt).say(")")
        st.say("; guessing the average would miss by ").fact("model", "baseline_test.mae", fmt).say(".")
        out.append(st.done())
        if "pct" in t:
            out.append(Statement(R).say("Typical miss as a share of the value: ").fact("model", "test.pct.value", "pct")
                       .say(" (half the predictions are closer than this).").done())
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
            st.say(", " if k else "").fact("model", f"importance.{i}.column", "text").say(" ")\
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


def _limits(R) -> list[dict]:
    out = []
    goal = (R.get("exploration") or {}).get("goal") or {}
    if goal.get("randomised"):
        out.append(Statement(R).say("The groups were assigned at random, so the experiment's own comparison can "
                                    "speak of cause. Nothing else in this report can.").done())
    else:
        out.append(Statement(R).say("These are links in the data, not proof of cause: something not recorded may "
                                    "drive both sides. Only a randomised experiment can show cause.").done())
    if goal.get("not_randomised"):
        out.append(Statement(R, "caution").fact("exploration", "goal.not_randomised", "text").say(".").done())
    if R.get("cleaning") and R["cleaning"]["open_questions"]:
        out.append(Statement(R).fact("cleaning", "counts.not_confirmed", "count")
                   .say(" questions were left at their suggestion without a person's answer; answering them may "
                        "change the results.").done())
    nxt = {"drift": "collect newer rows and train again", "groups": "look closer at the groups named above, or add "
           "what makes them different", "rows": "more rows", "guessing": "columns that may drive the outcome",
           "chances": "do not read the model's percentages as real chances", "grows": "judge the biggest values with "
           "extra care", "impossible": "put a floor under predictions that can't go below zero"}
    todo = [nxt[c["id"]] for c in (R.get("review") or {}).get("checks", []) if c["level"] in ("caution", "problem")
            and c["id"] in nxt]
    if todo:
        out.append(Statement(R, "next").say("What would make it better: " + "; ".join(todo) + ".").done())
    return out


def build_report(records: dict) -> Report:
    """records: intake, cleaning, exploration (optional), features (optional), model (optional), review (optional)."""
    R = records
    name = R["intake"]["file"]["name"]
    sections = [("The answer", _answer(R)), ("The data", _data(R)), ("What was done to it", _done(R)),
                ("What goes with what", _findings(R)), ("The model", _model(R)), ("Can you trust it", _trust(R)),
                ("Limits and next steps", _limits(R))]
    return Report(title=f"Analysis of {name}", sections=[{"title": t, "items": items} for t, items in sections if items],
                  records=R, verdict=(R.get("review") or {}).get("verdict"))


def records_of(cleaned, explored=None, featured=None, modelled=None, reviewed=None, model_missing=None) -> dict:
    from .clean_output import cleaning_record
    from .explore_output import exploration_record
    from .features_output import summary as features_summary
    from .model import model_record
    from .review import summary as review_summary
    R = {"intake": json.loads(json.dumps(cleaned.intake, default=str)), "cleaning": cleaning_record(cleaned)}
    if explored is not None:
        R["exploration"] = exploration_record(explored)
    if featured is not None:
        R["features"] = features_summary(featured)
    if modelled is not None:
        R["model"] = model_record(modelled)
    if reviewed is not None:
        R["review"] = json.loads(json.dumps(review_summary(reviewed), default=float))
    if model_missing:
        R["model_missing"] = model_missing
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
        "ready to use": "READY TO USE", "held": "HELD BACK", "open": "OPEN"}


def to_markdown(rep: Report) -> str:
    lines = [f"# {rep.title}", ""]
    for s in rep.sections:
        lines += [f"## {s['title']}", ""]
        for it in s["items"]:
            tag = MARK.get(it["kind"])
            lines.append(f"- {'**' + tag + '** ' if tag and it['kind'] not in ('held', 'open') else ''}{it['text']}")
        lines.append("")
    lines.append("_Every number above comes from the analysis records saved next to this report. Made on this computer._")
    return "\n".join(lines) + "\n"


CSS = """
:root{--ink:#1f2433;--muted:#5b6275;--line:#e3e6ee;--good:#047857;--good-bg:#ecfdf5;--warn:#b45309;--warn-bg:#fffbeb;
--bad:#b91c1c;--bad-bg:#fef2f2;--accent:#4f46e5;--bg:#ffffff}
@media (prefers-color-scheme:dark){:root{--ink:#e7e9f0;--muted:#a3a9b8;--line:#2c3140;--good:#34d399;--good-bg:#0f2a21;
--warn:#fbbf24;--warn-bg:#2a2110;--bad:#f87171;--bad-bg:#2c1515;--accent:#818cf8;--bg:#14161d}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:820px;margin:0 auto;padding:32px 20px 60px}
h1{font-size:28px;margin:0 0 6px}h2{font-size:19px;margin:34px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.sub{color:var(--muted);margin:0 0 20px}
ul{list-style:none;padding:0;margin:0}li{padding:9px 12px;border-radius:8px;margin:4px 0}
li.finding,li.model{background:rgba(79,70,229,.06)}li.caution,li.use-with-care{background:var(--warn-bg)}
li.problem,li.don-t-use-yet{background:var(--bad-bg)}li.ready-to-use{background:var(--good-bg)}
li.held,li.passed,li.open{color:var(--muted)}
.tag{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.4px;padding:1px 8px;border-radius:99px;margin-right:6px;vertical-align:1px}
.tag.caution,.tag.use-with-care{background:var(--warn);color:var(--bg)}.tag.problem,.tag.don-t-use-yet{background:var(--bad);color:var(--bg)}
.tag.ready-to-use{background:var(--good);color:var(--bg)}
.verdict{display:inline-block;font-weight:700;padding:6px 14px;border-radius:99px;margin:4px 0 8px}
.verdict.good{background:var(--good-bg);color:var(--good)}.verdict.warn{background:var(--warn-bg);color:var(--warn)}
.verdict.bad{background:var(--bad-bg);color:var(--bad)}
.bars{margin:6px 0 4px}.bar{display:grid;grid-template-columns:160px 1fr 48px;gap:10px;align-items:center;font-size:14px;margin:4px 0}
.bar span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.track{height:10px;border-radius:99px;background:var(--line)}
.fill{height:100%;border-radius:99px;background:var(--accent)}
footer{margin-top:40px;color:var(--muted);font-size:13px}
@media print{body{font-size:12pt}li{break-inside:avoid}main{padding:0}}
@media (max-width:600px){.bar{grid-template-columns:100px 1fr 44px}}
"""


def _slug(kind):
    return re.sub(r"[^a-z]+", "-", kind.lower()).strip("-")


def _drivers_html(R) -> str:
    m = R.get("model") or {}
    rows = [x for x in m.get("importance", []) if x.get("clear")][:8]
    if not rows:
        return ""
    top = max(x["share"] for x in rows) or 1
    bars = "".join(f'<div class="bar"><span title="{html.escape(x["column"])}">{html.escape(x["column"])}</span>'
                   f'<div class="track"><div class="fill" style="width:{100 * x["share"] / top:.1f}%"></div></div>'
                   f'<span>{100 * x["share"]:.0f}%</span></div>' for x in rows)
    return f'<div class="bars" aria-label="What the predictions lean on">{bars}</div>'


def to_html(rep: Report) -> str:
    R = rep.records
    parts = [f"<h1>{html.escape(rep.title)}</h1>",
             '<p class="sub">Made by the local analyst from the file and the answers given. Every number comes from '
             "the analysis records saved alongside.</p>"]
    if rep.verdict:
        parts.append(f'<div class="verdict {VERDICT_TONE.get(rep.verdict, "warn")}">{html.escape(rep.verdict.capitalize())}</div>')
    for s in rep.sections:
        parts.append(f"<h2>{html.escape(s['title'])}</h2><ul>")
        for it in s["items"]:
            k = _slug(it["kind"])
            tag = MARK.get(it["kind"])
            badge = f'<span class="tag {k}">{tag}</span>' if tag and it["kind"] not in ("held", "open") else ""
            parts.append(f'<li class="{k}">{badge}{html.escape(it["text"])}</li>')
        parts.append("</ul>")
        if s["title"] == "The model":
            parts.append(_drivers_html(R))
    parts.append("<footer>Made on this computer; nothing was sent anywhere.</footer>")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(rep.title)}</title><style>{CSS}</style></head><body><main>"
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


def untraced(rep: Report) -> list[str]:
    """Statements with a digit that no source accounts for, or a source whose shown text the record doesn't give."""
    bad = []
    for s in rep.sections:
        for it in s["items"]:
            text = it["text"]
            for src in sorted(it["sources"], key=lambda x: -len(x["shown"])):     # '30' before '3'
                if src.get("length"):
                    expect = f"{len(resolve(rep.records, src['part'], src['path'])):,}"
                elif "count_of" in src:
                    key, value = src["count_of"]
                    expect = f"{sum(1 for x in resolve(rep.records, src['part'], src['path']) if x.get(key) == value):,}"
                else:
                    expect = FORMATS[src["format"]](resolve(rep.records, src["part"], src["path"]))
                if expect != src["shown"] or expect not in text:
                    bad.append(f"{s['title']}: {src} does not match the record")
                text = text.replace(src["shown"], " ", 1)
            if re.search(r"\d", text):
                bad.append(f"{s['title']}: a number with no source in: {it['text'][:120]}")
    return bad
