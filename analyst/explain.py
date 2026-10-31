"""What each finding means, for someone who has never seen the data.

    explain(pick, goal)                    # adds f["meaning"] to the chosen review's findings (built in, instant)
    explain_with_model(pick, goal, model)  # a local language model rewrites the meanings; each one passes a gate

The finding says the fact ("Oxygen used: highest for yes (78%), lowest for no (26%)"). The meaning says it the
way a person would: "Success happens in about 8 of every 10 cases where oxygen was used, and about 3 in 10 where
it was not. Comparing only people in the same role, the gap is still there, so it isn't just who they were."

Built in: a sentence from the review's own numbers, with codes spelled out where they are well known
('M' in a sex column is men) and shares as 'about 8 in 10'.

With a model (Ollama, on this computer): it may write more naturally and use the question's own words. Its
sentence is kept only if it passes the gate: every number in it is one the facts already have, it claims no
cause the data can't show, and it is short. Otherwise the built-in sentence stays. Answers are kept on disk, so a
finding is explained once.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path

CODES = {  # well-known codes, by what the column holds
    "sex": {"m": "men", "f": "women", "male": "men", "female": "women"},
    "gender": {"m": "men", "f": "women", "male": "men", "female": "women", "non-binary": "non-binary people"},
}
YES = {"yes", "true", "1", "y"}
NO = {"no", "false", "0", "n"}
CAUSE = re.compile(r"\b(causes?|caused|because of|leads? to|results? in|due to|makes? (?:people|them|it))\b", re.I)


def plain_value(column: str, v) -> str:
    s = str(v).strip()
    words = set(re.findall(r"[a-z]+", str(column).lower()))
    for key, table in CODES.items():
        if key in words and s.lower() in table:
            return table[s.lower()]
    return s


def _about(share: float) -> str:
    n = round(share * 10)
    return "almost none" if n == 0 and share < 0.05 else "about 1" if n == 0 else f"about {n}"


def _where(name: str, column: str, value) -> str:
    v = str(value).strip()
    if v.lower() in YES:
        return f"where {name.lower()} is yes"
    if v.lower() in NO:
        return f"where {name.lower()} is no"
    shown = plain_value(column, v)
    if shown != v:
        return f"for {shown}"
    return f"where {name.lower()} is {v}"


def _mostly_plain(g) -> str:
    m = g.get("mostly")
    if not m:
        return ""
    many = "nearly all" if m["share"] >= 0.95 else f"{_about(m['share'])} in 10"
    return (f" Careful: most of the {g['high']['group']} cases ({many}) have {m['name'].lower()} = "
            f"{m['level']}, so the difference may be more about that than about {g['name'].lower()}.")


def _fair_plain(g, main_name) -> str:
    f = g.get("fair")
    if not f:
        return ""
    if f[0] == "holds":
        return (f" Comparing only cases with the same {main_name}, the gap is still there, so it is not just "
                f"down to {main_name}." if main_name else " The gap stays when otherwise similar cases are compared.")
    if f[0] == "mixed":
        return (f" But most of this gap comes from {main_name}: among cases with the same {main_name}, much of it "
                "goes away.")
    return " Whether it matters on its own is not clear from this data."


def _outcome_meanings(O) -> None:
    from .outcome import _fmt, _pct
    t, unit = O["target_name"].lower(), O.get("unit")
    main = O.get("main_name")
    groups = {g["column"]: g for g in O.get("groups", [])}
    for f in O.get("findings", []):
        g = groups.get(f["topic"].split("#")[0])
        if f["topic"] == "overall" and O["kind"] == "rate":
            f["meaning"] = (f"Out of every 10 cases in this file, {_about(O['overall'])} "
                            + (f"are marked {t}. " if str(O["yes"]).lower() in YES else f"have {t} = {O['yes']}. ") +
                            "The findings below show where that is much higher or lower.")
        elif g and O["kind"] == "rate" and g["kind"] in ("category", "number"):
            hi, lo = g["high"], g["low"]
            what = f"are marked {t}" if str(O["yes"]).lower() in YES else f"have {t} = {O['yes']}"
            f["meaning"] = (f"{_about(hi['value']).capitalize()} of every 10 cases {_where(g['name'], g['column'], hi['group'])} "
                            f"{what}, against {_about(lo['value'])} in 10 {_where(g['name'], g['column'], lo['group'])}."
                            + _fair_plain(g, main) + _mostly_plain(g))
        elif g and O["kind"] == "value" and g["kind"] in ("category", "number") and lo_ok(g):
            hi, lo = g["high"], g["low"]
            ratio = hi["value"] / lo["value"]
            f["meaning"] = (f"The typical {t} is {_fmt(hi['value'], unit)} {_where(g['name'], g['column'], hi['group'])}, "
                            f"against {_fmt(lo['value'], unit)} {_where(g['name'], g['column'], lo['group'])}"
                            + (f": about {ratio:.1f} times as much." if ratio >= 1.15 else ".") + _fair_plain(g, main))
        elif O["kind"] == "classes" and f["topic"] == "overall" and O.get("classes"):
            c = O["classes"]
            f["meaning"] = (f"The most common {t} is {c[0]['kind']} ({_about(c[0]['share'])} in 10), then "
                            + ", ".join(x["kind"] for x in c[1:3]) + ".")
        elif O["kind"] == "classes" and g and g.get("rows"):
            pure = [r for r in g["rows"] if r["value"] >= 0.9]
            r0 = pure[0] if pure else max(g["rows"], key=lambda r: r["value"])
            f["meaning"] = (f"{g['name']} goes a long way to telling the kinds apart: where it is {r0['group']}, "
                            
                            + ("all of them are" if r0["value"] >= 0.97 else f"{_about(r0['value'])} in 10 are")
                            + f" {r0['kind']}."
                            + (f" {g['name']} is where they were recorded, so this tells you where each kind is found, "
                               "not something about the kind itself." if g.get("place") else ""))
        elif f["topic"] == "rule":
            f["meaning"] = ("Two quick checks on the measurements tell the kinds apart most of the time: "
                            "the rule above was tested on rows it was not made from.")


def lo_ok(g) -> bool:
    return g["low"]["value"] and g["low"]["value"] > 0


def explain(pick: dict, goal: str | None = None) -> dict:
    """Built-in meanings, in place. Returns the pick."""
    kind = pick.get("kind")
    body = pick.get(kind) if kind else None
    if not isinstance(body, dict):
        return pick
    if kind == "outcome":
        _outcome_meanings(body)
    elif kind == "time":
        _time_meanings(body)
    elif kind == "describe":
        _describe_meanings(body)
    return pick


def _in10(share: float) -> str:
    return f"{_about(share)} in 10"


def _time_meanings(T) -> None:
    from .outcome import _fmt
    things = T.get("things") or "groups"
    series = {s["column"]: s for s in T.get("series", [])}
    for f in T.get("findings", []):
        kind, _, col = f["topic"].partition(":")
        col = col.split("#")[0]
        s = series.get(col)
        if not s:
            continue
        name = re.sub(r"^(total|cumulative)\s+", "", s["name"].lower()) if s.get("running") else s["name"].lower()
        if s.get("running") and re.fullmatch(r"[a-z]+", name) and not name.endswith("s"):
            name += "s"                                   # 40,699 deaths, not 'death'
        unit = s.get("unit")
        if kind == "total" and s.get("total"):
            f["meaning"] = (f"By the last date in the file, {_fmt(s['total'], unit)} {name} had been counted across "
                            f"all {T['entities']} {things}. Each place's latest count is used, because the file "
                            "keeps a running count rather than new numbers each day.")
        elif kind == "leaders" and s.get("leaders"):
            top = s["leaders"]
            if s.get("running") and s.get("total"):
                f["meaning"] = (f"{top[0]['entity']} alone has {_in10(top[0]['value'] / s['total'])} of all {name}, "
                                f"followed by {top[1]['entity']} and {top[2]['entity']}." if len(top) > 2 else
                                f"{top[0]['entity']} has the most {name}.")
            else:
                low = s.get("laggards") or []
                f["meaning"] = (f"In the latest period {top[0]['entity']} has the highest {name}"
                                + (f" and {low[-1]['entity'] if low else ''} the lowest." if low else "."))
        elif kind == "fastest" and s.get("fastest"):
            fa = s["fastest"]
            r = fa["rows"][0]
            f["meaning"] = (f"From one month to the next, new {name} in {r['entity']} grew about "
                            f"{r['times']:.0f} times over, while across all {things} they grew about "
                            f"{fa['all']:.0f} times: {r['entity']} was where it was spreading fastest.")
        elif kind == "peak":
            f["meaning"] = f"{f['title'].split(': ', 1)[-1]} had more new {name} than any other full month in the file."
        elif kind == "trend" and s.get("by_period"):
            a, b = s["by_period"][0], s["by_period"][-1]
            who = f"For a typical one of the {things}, " if s.get("agg") == "median" else "In total, "
            f["meaning"] = (f"{who}{name} went from {_fmt(a['value'], unit)} in {a['period']} to "
                            f"{_fmt(b['value'], unit)} in {b['period']}.")
        elif kind == "season" and s.get("season"):
            se = s["season"]
            f["meaning"] = (f"Every year {name} tends to be highest in {se['high']} and lowest in {se['low']}, "
                            "so compare a month with the same month of other years, not with the month before.")


def _describe_meanings(D) -> None:
    for f in D.get("findings", []):
        kind, _, col = f["topic"].partition(":")
        rows = (f.get("chart") or {}).get("rows") or []
        if not rows:
            continue
        if kind == "answer":
            top = rows[0]
            f["meaning"] = (f"The most common answer is {top['label']}: {_in10(top['value'])} people gave it."
                            + (f" Next comes {rows[1]['label']}." if len(rows) > 1 else ""))
        elif kind == "depends":
            parts = [r["label"].split(" → ") for r in rows if " → " in r["label"]]
            seg = f["title"].split(" depends on ")[-1].strip().rstrip(".")
            who = lambda g: (plain_value(seg, g) if plain_value(seg, g) != g else
                             f"people with {seg} {g}" if re.match(r"^[\d<>]", g) else f"{g} people").capitalize()
            if len(parts) >= 2:
                f["meaning"] = (f"Different groups prefer different things. {who(parts[0][0])} mostly chose "
                                f"{parts[0][1]}, while {who(parts[-1][0]).lower()} mostly chose {parts[-1][1]}. "
                                "One overall winner would hide this.")
        elif kind == "family":
            thing = f["title"].split(":")[0].lower()
            f["meaning"] = (f"Comparing average {thing} scores, {rows[0]['label']} came out best "
                            f"and {rows[-1]['label']} worst.")
        elif kind == "biggest":
            total = sum(r["value"] for r in rows) or 1
            f["meaning"] = f"{rows[0]['label']} comes first, ahead of {rows[1]['label']}." if len(rows) > 1 else ""
        elif kind == "parts":
            f["meaning"] = f"The biggest part is {rows[0]['label']}: {_in10(rows[0]['value'])} of the total."
        elif kind == "who":
            f["meaning"] = f"The largest group is {rows[0]['label']}: {_in10(rows[0]['value'])} of the people in the file."


# ---------------------------------------------------------------- with a local model

OLLAMA = "http://localhost:11434/api/generate"
PROMPT = """You explain one finding from a data analysis to someone who has never seen this data and has no
statistics training (a shop owner, a parent, a teacher). At most two short sentences.

How to write it:
1. Name the people or things: "customers", "climbers", "passengers", never "rows" or "cases". Spell out codes
   (M = men, F = women, "H-A Assistant" = hired high-altitude support staff) and give units ("months", "1 to 5").
2. Turn percentages into "about 8 in 10" or "fewer than 3 in 100". Keep exact figures only for money and totals.
   Use only numbers from the finding; never make up another number.
3. Use the second sentence for the one thing a reader would get wrong: a job or role behind the gap, a factor
   that overlaps, or that this is a link and not proof that one thing causes the other.
4. Say method notes plainly: "holds when compared like for like" means "still true among people on the same
   plan" (name what was kept the same, if the finding says it).
5. Never say one thing causes another. Plain English, no jargon, no "points", no "95%".

Examples:
Finding: Contract: highest for Month-to-month (43%), lowest for Two year (2.8%)
Explanation: Customers on a month-to-month plan left far more often (more than 4 in 10) than those on a two-year
contract (fewer than 3 in 100). People who already planned to stay are also the ones who sign long contracts, so
this does not prove the contract itself keeps them.

Finding: Expedition role: highest for H-A Assistant (75%), lowest for BC Manager (0.3%)
Explanation: Hired high-altitude assistants, the local staff who carry loads up the mountain, reached the top
about 3 times in 4. Base-camp managers almost never summit because their job is to stay at base camp.

Finding: Busiest month: Jul 2020. The most new confirmed cases came in Jul 2020: 10,79,034.
Explanation: July 2020 had the most new cases of any month: 10,79,034. August is left out because the data stops
early that month.

Now the real one.
The question asked: {goal}
The finding: {finding}
Details: {text}
A plain version to improve on: {meaning}
Values in this column and what they likely mean: {codes}

Write only the explanation."""

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM.findall(text)}


RATIO = re.compile(r"\b(\d{1,2})(?: times)? (?:in|out of|of every) (\d{1,3})\b")
PCT = re.compile(r"(\d+(?:\.\d+)?)\s?%")


def gate(answer: str, facts: str) -> str | None:
    """Why the model's sentence is not used, or None when it passes. 'About 3 in 4' is allowed when the facts
    have a percentage close to it (75%); every other number must be one the facts already have."""
    if not answer or len(answer.split()) > 70:
        return "too long or empty"
    shares = [float(p) / 100 for p in PCT.findall(facts)]
    rest = answer
    for m in RATIO.finditer(answer):
        a, b = int(m.group(1)), int(m.group(2))
        if b == 0 or not any(abs(a / b - s) <= max(0.06, 0.5 / b) for s in shares) and \
                not ({m.group(1), m.group(2)} <= _nums(facts)):
            return f"'{m.group(0)}' matches no share in the facts"
        rest = rest.replace(m.group(0), " ")
    extra = _nums(rest) - _nums(facts)
    if extra:
        return "a number the facts don't have: " + ", ".join(sorted(extra)[:3])
    if CAUSE.search(answer) and not CAUSE.search(facts):
        return "claims a cause"
    return None


def model_ready(timeout: float = 2.0) -> bool:
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=timeout)
        return True
    except OSError:
        return False


def _ask(model: str, prompt: str, timeout: float = 600) -> str:
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "keep_alive": "30m",
                       "options": {"temperature": 0.2, "num_predict": 160}}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())["response"].strip().strip('"')


def warm_up(model: str) -> float:
    """Load the model into memory once (the first answer waits for this: 10 s to a few minutes). Returns seconds."""
    import time
    t = time.time()
    _ask(model, "Say OK.", timeout=900)
    return time.time() - t


def _save(store: dict, cache: Path) -> None:
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(store, ensure_ascii=False, indent=0), encoding="utf-8")
    except OSError:
        pass


def explain_with_model(pick: dict, goal: str | None, model: str, cache: Path, codes: dict | None = None,
                       progress=None) -> dict:
    """Ask the local model for each finding's meaning; keep only answers that pass the gate. Returns counts.
    Each answer is saved as soon as it arrives, so a stopped run carries on where it left off next time.
    progress(i, n, title, seconds_or_None) is called after each finding (None: it came from the saved answers)."""
    import time
    kind = pick.get("kind")
    body = pick.get(kind) if kind else None
    done = {"asked": 0, "kept": 0, "refused": []}
    if not isinstance(body, dict):
        return done
    try:
        store = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    except (OSError, ValueError):
        store = {}
    findings = body.get("findings", [])
    for i, f in enumerate(findings, 1):
        col = f["topic"].split(":")[-1].split("#")[0]
        hints = ", ".join(f"{v} = {plain_value(col, v)}" for v in (codes or {}).get(col, [])[:8]) or "none given"
        prompt = PROMPT.format(goal=goal or "(none given)", finding=f["title"], text=f["text"],
                               meaning=f.get("meaning") or "(none)", codes=hints)
        key = hashlib.sha256(f"{model}\n{prompt}".encode()).hexdigest()[:20]
        took = None
        if key not in store:
            t = time.time()
            try:
                store[key] = _ask(model, prompt)
            except OSError:
                break                                      # the model stopped answering: built-in meanings stay
            took = time.time() - t
            done["asked"] += 1
            _save(store, cache)
        if progress:
            progress(i, len(findings), f["title"], took)
        answer = store[key]
        why = gate(answer, f"{f['title']} {f['text']} {f.get('meaning') or ''}")
        if why is None:
            f["meaning"], f["meaning_by"] = answer, model
            done["kept"] += 1
        else:
            done["refused"].append({"finding": f["title"], "answer": answer, "why": why})
    _save(store, cache)
    return done
