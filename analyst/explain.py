"""What each finding means, for someone who has never seen the data.

    explain(pick, goal)                    # adds f["meaning"] to the chosen review's findings (built in, instant)

The finding says the fact ("Oxygen used: highest for yes (78%), lowest for no (26%)"). The meaning says it the
way a person would: "Success happens in about 8 of every 10 cases where oxygen was used, and about 3 in 10 where
it was not. Comparing only people in the same role, the gap is still there, so it isn't just who they were."

Built in: a sentence from the review's own numbers, with codes spelled out where they are well known
('M' in a sex column is men) and shares as 'about 8 in 10'.
"""
from __future__ import annotations

import re

from .numfmt import indian

CODES = {  # well-known codes, by what the column holds
    "sex": {"m": "men", "f": "women", "male": "men", "female": "women"},
    "gender": {"m": "men", "f": "women", "male": "men", "female": "women", "non-binary": "non-binary people"},
}
YES = {"yes", "true", "1", "y"}
NO = {"no", "false", "0", "n"}


def plain_value(column: str, v) -> str:
    s = str(v).strip()
    words = set(re.findall(r"[a-z]+", str(column).lower()))
    for key, table in CODES.items():
        if key in words and s.lower() in table:
            return table[s.lower()]
    return s


def _of10(share: float) -> str:
    """'About 4 of every 10' — or 'Almost all' from 95%, never 'about 10 of every 10'."""
    return "Almost all" if share >= 0.95 else f"{_about(share).capitalize()} of every 10"


def _about(share: float) -> str:
    n = round(share * 10)
    return "almost none" if n == 0 and share < 0.05 else "about 1" if n == 0 else f"about {n}"


def _where(name: str, column: str, value, number=False) -> str:
    """number: the group is a count or a band of a number column, so 0 is zero, never 'no'."""
    v = str(value).strip()
    if number:
        return f"where {name.lower()} is {v}"
    if v.lower() in YES:
        return f"where {name.lower()} is yes"
    if v.lower() in NO:
        return f"where {name.lower()} is no"
    shown = plain_value(column, v)
    if shown != v:
        return f"for {shown}"
    return f"where {name.lower()} is {v}"


def _with_unit(v: str, unit: str) -> str:
    """'under 6' + months -> 'under 6 months'; '60 and over' -> '60 months and over'."""
    return v.replace(" and over", f" {unit} and over") if " and over" in v else f"{v} {unit}"


def _who(O, g, value) -> str:
    """The people (or things) in a group, as a reader says it: 'customers with contract Month-to-month',
    'customers with tenure under 6 months', 'women'. The noun is the person's ('one row per customer'); 'cases'
    when a row is not one thing."""
    noun = O.get("noun") or "cases"
    v = str(value).strip()
    name = g["name"]
    m = re.fullmatch(r"(.*) \(([^)]+)\)", name)
    base, unit = (m.group(1), m.group(2)) if m else (name, None)
    if g["kind"] == "number":
        return f"{noun} with {base.lower()} {_with_unit(v, unit) if unit else v}"
    code = (O.get("codes") or {}).get(g["column"], {}).get(v)
    if code:
        return f"{noun} with {base.lower()} {code}"
    if v.lower() in YES:
        return f"{noun} with {base.lower()} = yes"
    if v.lower() in NO:
        return f"{noun} with {base.lower()} = no"
    shown = plain_value(g["column"], v)
    if shown != v:
        return shown
    return f"{noun} with {base.lower()} {v}"


def _mostly_plain(g, noun="cases") -> str:
    m = g.get("mostly")
    if not m:
        return ""
    many = "nearly all" if m["share"] >= 0.95 else f"{_about(m['share'])} in 10"
    return (f" Careful: most of the {g['high']['group']} {noun} ({many}) have {m['name'].lower()} = "
            f"{m['level']}, so the difference may be more about that than about {g['name'].lower()}.")


def _fair_plain(g, main_name, first=True, noun="cases") -> str:
    """Said in full once; later findings name their own column, so no sentence is repeated word for word.
    'Held equal' is one model of every column at once; a link to the main column is named only when it was checked
    inside the main column's groups (outcome._within)."""
    f = g.get("fair")
    if not f:
        return ""
    name = g["name"].lower()
    if f[0] == "holds":
        return (f" The gap stays when {noun} are compared with every other column held equal." if first
                else f" The {name} gap also stays with every other column held equal.")
    if f[0] == "mixed":
        return f" But most of the {name} gap goes away when every other column is held equal."
    return f" Whether {name} matters on its own is not clear from this data."


def _outcome_meanings(O) -> None:
    from .outcome import _fmt, _pct
    t, unit = O["target_name"].lower(), O.get("unit")
    main = O.get("main_name")
    noun, did = O.get("noun") or "cases", O.get("did")
    groups = {g["column"]: g for g in O.get("groups", [])}
    said = []
    yes_words = str(O.get("yes", "")).lower() in YES
    what = did or (f"are marked {t}" if yes_words else f"have {t} = {O.get('yes')}")
    who_all = f"{noun} who {did}" if did else (f"{noun} marked {t}" if yes_words else f"{noun} with {t} = {O.get('yes')}")
    def fair(g):
        if g.get("evidence"):
            # the evidence line says it with numbers; the meaning doesn't say it again in words
            sentence = (g.get("fair") or ("", ""))[1]
            if sentence:
                f["text"] = f["text"].replace(" " + sentence[:1].upper() + sentence[1:] + ".", "")
            return ""
        out = _fair_plain(g, main, first=not said, noun=noun)
        if out:
            said.append(g["column"])
            sentence = g["fair"][1][:1].upper() + g["fair"][1][1:] + "."
            f["text"] = f["text"].replace(" " + sentence, "")      # the meaning says it now: not twice
        return out
    for f in O.get("findings", []):
        g = groups.get(f["topic"].split("#")[0])
        if f["topic"] == "overall" and O["kind"] == "rate":
            f["meaning"] = (f"Out of every 10 {noun} in this file, {_about(O['overall'])} {what}. "
                            "The findings below show where that is much higher or lower.")
            f["text"] = re.sub(r"\s*The findings below show\s+which groups are far above or below this\.", "", f["text"])
            V = O.get("value")
            if V and V.get("share") is not None:
                f["meaning"] = f["meaning"].replace(" The findings below", f" Together they make up {_about(V['share'])} "
                                                    f"in 10 of all {V['name'].lower()}. The findings below")
        elif g and O["kind"] == "rate" and g["kind"] in ("category", "number"):
            hi, lo = g["high"], g["low"]
            imp = g.get("impact")
            hi_who, lo_who = _who(O, g, hi["group"]), _who(O, g, lo["group"])
            held = (f" {hi_who[:1].upper() + hi_who[1:]} are {_about(imp['share'])} in 10 of all {who_all}."
                    if imp and imp["yes"] and (did or yes_words) else "")      # the exact count: in the numbers
            f["meaning"] = (f"{_of10(hi['value'])} {hi_who} {what}, against {_about(lo['value'])} in 10 {lo_who}."
                            + held + fair(g) + _mostly_plain(g, noun))
        elif f["topic"] == "real" and O.get("real"):
            sizes = [(g["name"], g["evidence"]) for g in O.get("groups", []) if (g.get("evidence") or {}).get("clear")
                     and "doubling" in g["evidence"].get("text", "")]
            # where a finding compares its own two groups, the words follow that pair (Mumbai against Bhiwadi)
            pairs = {g["column"]: g["evidence"] for g in O.get("groups", []) if (g.get("evidence") or {}).get("pair")}
            real = [{**r, "raw": pairs[r["column"]]["raw"], "fair": pairs[r["column"]]["fair"]}
                    if r["column"] in pairs and r["verdict"] in ("real", "partly") else r for r in O["real"]]
            f["meaning"] = _real_plain(real, main, t, noun, O.get("gap_unit"), sizes)
            if O.get("made_of"):
                f["meaning"] += (f" Not compared on their own: {_and([m.lower() for m in O['made_of']])}, as the other "
                                 "columns almost decide them (measures of the same thing).")
        elif f["topic"].startswith("segment:") and O.get("segment"):
            sg = O["segment"]
            a, b = _about(sg["a_rate"]), _about(sg["b_rate"])
            alone = f"{a} in 10 for each" if a == b else f"{a} and {b.replace('about ', '')} in 10"
            held = sg["yes"] / O["count"]
            from .outcome import _pct
            f["meaning"] = (f"More than for either one on its own ({_pct(sg['a_rate'])} and {_pct(sg['b_rate'])})."
                            + (" This is the group to look at first." if held >= 0.3 and O.get("tone") == "bad" else ""))
            # its share of all of them is in its 'how much it matters' line: one figure, one form
        elif g and O["kind"] == "value" and g["kind"] in ("category", "number") and lo_ok(g):
            hi, lo = g["high"], g["low"]
            ratio = hi["value"] / lo["value"]
            num = g["kind"] == "number"                  # a count of 1 child is 1, never 'yes'
            f["meaning"] = (f"Typical {t}: {_fmt(hi['value'], unit)} {_where(g['name'], g['column'], hi['group'], num)}, "
                            f"against {_fmt(lo['value'], unit)} {_where(g['name'], g['column'], lo['group'], num)}"
                            + "." + fair(g))                 # the size of the link: one figure, in its evidence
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


def _real_plain(real, main, t, noun="cases", gap_unit=None, sizes=()) -> str:
    """Which links stay when the other columns are held equal, and which mostly come along with something else.
    A link that holds like for like is still a link, not proof of cause."""
    out = [f"How each gap changes once other columns are taken into account:"]
    names = lambda rs: ", ".join(r["name"].lower() for r in rs)
    real_ = [r for r in real if r["verdict"] == "real"]
    part = [r for r in real if r["verdict"] == "partly"]
    side = [r for r in real if r["verdict"] == "side"]
    hidden = [r for r in real_ if r.get("raw") is not None and (abs(r["raw"]) < 1 or r["raw"] * r["fair"] < 0)]
    same = [r for r in real_ if r not in hidden and (not r.get("raw") or abs(r["fair"]) <= 1.3 * abs(r["raw"]))]
    bigger = [r for r in real_ if r not in same and r not in hidden]
    if same:
        out.append(f"About the same: {names(same)}.")
    if bigger:
        out.append(f"Bigger: {names(bigger)}.")
    if hidden:                                         # sex: +1% at first sight, −9% like for like
        out.append(f"Almost no gap in the plain figures, but a clear one once other columns are taken into account: {names(hidden)}.")
    if sizes:                                          # the figure is in the size's own finding
        out.append(f"Still there (its finding above gives the figure): {_and([n.lower() for n, _ in sizes])}.")
    if part:
        r = part[0]
        u = "%" if gap_unit == "%" else "" if gap_unit == "units" else " points"
        out.append(f"Smaller, but still there: {names(part)}.")   # its figures are in its card
    if side:
        with_ = main if main and all(r.get("via_main") for r in side) else "other things in the file"
        left = max(round(abs(r["fair"])) for r in side)
        u = "%" if gap_unit == "%" else "" if gap_unit == "units" else " points"
        out.append(f"Mostly explained by {with_}: {names(side)}. Their gaps shrink to little once {with_} is taken "
                   f"into account (the chart below shows how little is left).")
        ins = [r for r in side if r.get("inside")]
        if ins:
            # a simple gap inside one group, not the adjusted figure: said as such, with why both are true
            # (readers took −20 and −5 as rival figures)
            r0, i0 = ins[0], ins[0]["inside"]
            nm = r0["name"].lower()
            side_ = lambda v: (f"with {nm}" if str(v).lower() in ("yes", "1", "true") else
                               f"without {nm}" if str(v).lower() in ("no", "0", "false") else f"with {nm} {v}")
            way = "lower" if r0["raw"] < 0 else "higher"
            out.append(f"Take {nm}. In the plain figures, {noun} {side_(r0['level'])} have a {t} rate "
                       f"{abs(r0['raw']):.1f} points {way} than {noun} {side_(r0['reference'])}. Once {with_} and "
                       f"the other columns are taken into account, the gap is only {abs(r0['fair']):.1f} points: most "
                       f"of it comes with {with_}. Among {noun} with {i0['main_name'].lower()} {i0['group']} only, "
                       f"the gap is still {abs(i0['gap']):.1f} points, but that simpler comparison inside one group "
                       f"doesn't take the other columns into account, so it measures something different from "
                       f"{abs(r0['fair']):.1f}.")
    flips = [r for r in real if r["verdict"] == "flips"]
    if flips:
        out.append(f"Turns the other way once other columns are taken into account: {names(flips)}. The plain figures mislead here.")
    return " ".join(out)


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _outcome_summary(O) -> list[str]:
    """The answer first, in three or four sentences: what happened and what it is worth; who it is about; which
    links hold like for like; the best scenario. Only numbers the review already has."""
    from .outcome import _fmt, _pct
    if O.get("kind") == "value":
        return _value_summary(O)
    if O.get("kind") != "rate":
        return []
    t = O["target_name"].lower()
    noun, did = O.get("noun") or "cases", O.get("did")
    yes_words = str(O.get("yes", "")).lower() in YES
    happened = did or (f"are marked {t}" if yes_words else f"have {t} = {O.get('yes')}")
    out = [f"{indian(O['count'])} of {indian(O['known'])} {noun} {happened} ({_pct(O['overall'])})."]
    V = O.get("value")
    if V and V.get("share") is not None:
        cur = "" if V.get("unit") else " (the file doesn't give the currency)"
        out[0] += (f" Their {V['name'].lower()} add up to {_fmt(V['yes'], V['unit'])}{cur}: "
                   f"{_pct(V['share'])} of all {noun}' {V['name'].lower()}.")
    sg = O.get("segment")
    if sg and sg["yes"] >= 0.3 * O["count"]:
        who = f"{noun} with {sg['a_name'].lower()} {sg['a_group']} and {sg['b_name'].lower()} {sg['b_group']}"
        share = sg["yes"] / O["count"]
        lead = "Most of them are" if share >= 0.5 else f"{_pct(share)} of them are"
        out.append(f"{lead} {who}: {indian(sg['rows'])} {noun}, of whom {_pct(sg['rate'])} {happened}.")
    else:
        g = next((g for g in O.get("groups", []) if g.get("impact")), None)
        if g:
            who = _who(O, g, g["high"]["group"])
            out.append(f"{who[:1].upper() + who[1:]} stand out: {_pct(g['high']['value'])} {happened}, and "
                       f"they are {_pct(g['impact']['share'])} of all of them.")
    real = O.get("real") or []
    hold = [r["name"].lower() for r in real if r["verdict"] in ("real", "partly")]
    side = [r["name"].lower() for r in real if r["verdict"] == "side"]
    if hold or side:
        main = O.get("main_name")
        with_ = main if main and all(r.get("via_main") for r in real if r["verdict"] == "side") else "other columns"
        out.append(" ".join(x for x in (
            (f"Once other columns are taken into account, {_and(hold)} "
             f"{'stay' if len(hold) > 1 else 'stays'} linked to "
             f"{('whether ' + noun + ' ' + did) if did else t}." if hold else ""),
            (f"{_and(side)[:1].upper() + _and(side)[1:]} mostly "
             f"{'come' if len(side) > 1 else 'comes'} along with {with_}." if side else ""))
            if x))
    W = sorted(O.get("whatif") or [], key=lambda w: -w["low"])
    good = [w for w in W if w.get("value_moved", 0) + w.get("value_high", 0) >= 0]
    bad = [w for w in W if w not in good]
    if good:
        w = good[0]
        fewer = "fewer" if O.get("tone") == "bad" else "more"
        flag = {str(w["from"]).lower(), str(w["to"]).lower()} == {"yes", "no"}
        name = w["name"].lower()
        move = ((f"{noun} with {name} no longer had it" if str(w["from"]).lower() == "yes" else
                 f"{noun} without {name} had it") if flag else f"{noun} with {name} {w['from']} moved to {w['to']}")
        V = O.get("value")
        kept = (f", keeping {_fmt(w['value_low'], V['unit'])} to {_fmt(w['value_high'], V['unit'])} in "
                f"{V['name'].lower()}" if V and "value_low" in w else "")
        out.append(f"Best scenario: if 1 in 5 {move}, about "
                   f"{indian(round(w['low']))} to {indian(round(w['high']))} {fewer} would "
                   f"{'have ' + did if did else 'be marked ' + t if yes_words else 'have ' + t + ' = ' + str(O.get('yes'))}"
                   f"{kept}."                         # 'a scenario: test it first' is the note under the summary
                   + (f" Moving {w2['name'].lower()} from {w2['from']} to {w2['to']} looks unattractive on "
                      f"{(O.get('value') or {}).get('name', 'value').lower()} alone."
                      if (w2 := (bad[0] if bad else None)) else ""))
    elif bad:
        out.append(f"Moving {bad[0]['name'].lower()} from {bad[0]['from']} to {bad[0]['to']} would keep some, but looks "
                   f"unattractive on {(O.get('value') or {}).get('name', 'value').lower()} alone.")
    return out


def _value_summary(O) -> list[str]:
    """For a price or an amount: what is typical, the biggest difference (per unit of size where that is the fair
    way), which links hold like for like."""
    from .outcome import _fmt, _pct
    t, unit = O["target_name"].lower(), O.get("unit")
    noun = O.get("noun") or "cases"                  # the same word as the cards use
    word = "average" if O.get("stat") == "average" else "typical"
    cur = "" if unit else " (the file doesn't give the currency or unit)"
    out = [f"{word.capitalize()} {t}: {_fmt(O['overall'], unit)}{cur}. Half of the {indian(O['known'])} {noun} lie between "
           f"{_fmt(O['q25'], unit)} and {_fmt(O['q75'], unit)}."]
    shares = {g["column"]: (g.get("importance") or {}).get("level") for g in O.get("groups", [])}
    shown = {f["topic"] for f in O.get("findings", [])}           # only what the findings show, so the two agree
    ranked = sorted((g for g in O.get("groups", []) if g["kind"] in ("number", "category", "per") and lo_ok(g)
                     and (not shown or g["column"] in shown)),
                    key=lambda g: ({"high": 0, "medium": 1, "low": 2}.get(shares.get(g["column"]), 3)))
    for g in ranked[:2]:
        hi, lo = g["high"], g["low"]
        ratio = hi["value"] / lo["value"]
        if g["kind"] == "per":
            out.append(f"Compared per {g['per'].lower()}, {t} is highest in {hi['group']} ({_fmt(hi['value'], unit)}) "
                       f"and lowest in {lo['group']} ({_fmt(lo['value'], unit)}): about {ratio:.1f} times apart.")
        else:
            hw, lw = _who(O, g, hi["group"]), _who(O, g, lo["group"])
            ev = (g.get("evidence") or {})
            fair_ = re.sub(r"^.*?compared like for like, (the gap is still )?", "", ev.get("text", "")) if ev.get("clear") else ""
            out.append(f"{hw[:1].upper() + hw[1:]}: {word} {t} {_fmt(hi['value'], unit)}, against "
                       f"{_fmt(lo['value'], unit)} for {lw}." + (f" Like for like: {fair_}" if fair_ else ""))
    real = O.get("real") or []
    hold = [r["name"].lower() for r in real if r["verdict"] in ("real", "partly")]
    hold += [g["name"].lower() for g in O.get("groups", []) if "doubling" in (g.get("evidence") or {}).get("text", "")
             and (g.get("evidence") or {}).get("level") == "strong" and g["name"].lower() not in hold]
    side = [r["name"].lower() for r in real if r["verdict"] == "side"]
    flips = [r["name"].lower() for r in real if r["verdict"] == "flips"]
    if hold or side:
        out.append(" ".join(x for x in (
            (f"Once other columns are taken into account, {_and(hold)} "
             f"{'stay' if len(hold) > 1 else 'stays'} linked to {t}." if hold else ""),
            (f"{_and(flips)[:1].upper() + _and(flips)[1:]} {'turn' if len(flips) > 1 else 'turns'} the other way once "
             f"other columns are taken into account." if flips else ""),
            (f"{_and(side)[:1].upper() + _and(side)[1:]} mostly {'come' if len(side) > 1 else 'comes'} along with "
             "other columns." if side else "")) if x))
    return out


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
        body["summary"] = _outcome_summary(body)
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
    said = []                                             # a general note is said once, with the first finding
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
                            f"all {T['entities']} {things}." + ("" if said else " Each place's latest count is used, "
                            "because the file keeps a running count rather than new numbers each day."))
            said.append(col)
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
    said = []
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
                                f"{parts[0][1]}, while {who(parts[-1][0]).lower()} mostly chose {parts[-1][1]}."
                                + ("" if said else " One overall winner would hide this."))
                said.append(f["topic"])
        elif kind == "family":
            thing = f["title"].split(":")[0].lower()
            f["meaning"] = (f"Comparing average {thing} scores, {rows[0]['label']} came out best "
                            f"and {rows[-1]['label']} worst.")
        elif kind == "biggest":
            total = sum(r["value"] for r in rows) or 1
            from .describe import NOT_ONE
            named = [r["label"] for r in rows if str(r["label"]).strip().lower() not in NOT_ONE]
            odd = [r["label"] for r in rows[:1] if str(r["label"]).strip().lower() in NOT_ONE]
            f["meaning"] = ((f"{named[0]} comes first, ahead of {named[1]}" if len(named) > 1 else "")
                            + (f" ('{odd[0]}' rows add up to more, but they are not one name)" if odd and named else "")
                            + ("." if len(named) > 1 else ""))
        elif kind == "parts":
            f["meaning"] = f"The biggest part is {rows[0]['label']}: {_in10(rows[0]['value'])} of the total."
        elif kind == "who":
            f["meaning"] = f"The largest group is {rows[0]['label']}: {_in10(rows[0]['value'])} of the people in the file."
