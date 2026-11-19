"""One card per finding: the reader gets each finding once, whole, instead of piecing it together from six sections.

    title     the column, in plain words
    shows     what the data shows at first sight: both groups, the unit, how many rows
    fair      the canonical number: the same comparison among rows alike in every other column, both groups named,
              the gap called a gap, the unit said ('percentage points' for a gap between two percentages)
    sure      how sure, in plain words, apart from how much it matters
    matters   how much it matters, apart from how sure (and a tie with another column, said as a tie)

A part that does not apply is left out, never shown empty. Only numbers the analysis records already hold are
used: this module words them, it computes nothing new. The summary reuses a card's sentences word for word.
"""
from __future__ import annotations

import re

from .explain import YES, _who, _and
from .numfmt import indian
from .outcome import IMPORTANCE, _first_sight, _fmt, _pct, _ratio



def _bar(scale: str | None) -> str:
    return {"yes/no": "5 percentage points", "log": "10%", "units": "5% of the typical value"}.get(scale, "a clear gap")


def _happened(O) -> str:
    t = O["target_name"].lower()
    did = O.get("did")
    return did or (f"are marked {t}" if str(O.get("yes", "")).lower() in YES else f"have {t} = {O.get('yes')}")


NO_ = {"no", "false", "0", "n"}
IRREGULAR = {"children": "child", "people": "person", "men": "man", "women": "woman"}


def _count(name: str, v: str) -> str:
    """'3 children', '1 child', '2 bathrooms': a small whole number read as a count of the column's thing."""
    n = name.lower()
    one = IRREGULAR.get(n) or (n[:-1] if n.endswith("s") and not n.endswith("ss") else n)
    many = n if (n in IRREGULAR or n.endswith("s")) else n + "s"
    return f"{v} {one if v == '1' else many}"


def _group(O, g, level) -> str:
    """One side of a comparison, as a reader says it: 'customers with contract Two year', 'cases marked smoker',
    'cases with 3 children'. A reader could not tell what 'children 3 against 1' meant."""
    noun = O.get("noun") or "cases"
    name = g["name"].lower()
    v = str(level).strip()
    if v.isdigit() and int(v) <= 20 and g.get("kind") == "number":
        return f"{noun} with {_count(name, v)}"
    if v.lower() in YES:
        return f"{noun} with {name} yes"
    if v.lower() in NO_:
        return f"{noun} with {name} no"
    if v.isdigit() and int(v) <= 20:
        return f"{noun} with {_count(name, v)}"
    return f"{noun} with {name} {v}"


def _pair(O, g, ev) -> tuple[str, str, str] | None:
    """The two groups the canonical figure compares, and a note when they are picked values of a number."""
    lv, ref = ev.get("level_name"), ev.get("reference")
    if lv is not None and ref is not None:
        return _group(O, g, lv), _group(O, g, ref), ""
    if ev.get("from") is not None and ev.get("to") is not None:
        noun = O.get("noun") or "cases"
        show = lambda v: indian(v) if float(v).is_integer() or abs(v) >= 100 else f"{v:.3g}"
        name = g["name"].lower()
        return (f"{noun} with {name} {show(ev['to'])}", f"{noun} with {name} {show(ev['from'])}",
                " (a typical high and a typical low value in the file)")
    return None


def _alike(R, O, g) -> str:
    """'alike in age, sex, bmi, children and region': the other columns the comparison holds the same, named, so
    the reader knows what 'alike' covers (the phrase 'otherwise similar' failed with real readers twice)."""
    from .report import _readable
    D = R.get("drivers") or {}
    order = [e["column"] for e in D.get("explained", [])] + [e["column"] for e in D.get("effects") or []]
    cols = [c for c in dict.fromkeys(order) if c != g["column"]]
    names = [_readable(c) for c in cols]
    if len(names) <= 5:
        return _and(names)
    return ", ".join(names[:3]) + " and the rest"


def _verb(t: str) -> str:
    return "are" if t.endswith("s") else "is"


def _num(v, scale, unit, big=False) -> str:
    """One figure in the form the whole card uses: points 16.9, % +17.4%, times 4.8, units 1,537."""
    if scale == "yes/no":
        return f"{abs(v):.1f}"
    if scale == "log":
        return f"{_ratio(1 + v / 100)}" if big else f"{abs(v):.1f}%"
    return _fmt(abs(v), unit)


def _fair(R, O, g, ev, scale) -> str | None:
    """The canonical comparison in plain words: what is compared, with what held the same, and the best estimate."""
    if not ev:
        return None
    noun = O.get("noun") or "cases"
    t = O["target_name"].lower()
    held = f"When {noun} are alike in {_alike(R, O, g)}"
    if ev.get("level") == "tied":
        return ev["text"]
    if "doubling" in ev.get("text", ""):
        if not ev.get("clear"):
            return f"{held}, the data can't tell whether twice the {g['name'].lower()} goes with any difference in {t}."
        return f"{held}, twice the {g['name'].lower()} goes with {ev['low']:.2f} to {ev['high']:.2f} times the {t}."
    pr = _pair(O, g, ev)
    if not pr:
        return None
    a, b, note = pr
    if not ev.get("clear"):
        top = (f"{ev['high']:.1f} in every 100" if scale == "yes/no" else
               f"{ev['high']:.1f}%" if scale == "log" else _fmt(ev["high"], O.get("unit")))
        return (f"{held}, the data can't tell whether {a} and {b} differ at all{note} (the gap could be anywhere from "
                f"none to {top}).")
    up, point = ev.get("up", True), ev.get("point")
    if point is None:
        return None
    if scale == "yes/no":
        return (f"{held}, {_num(point, scale, None)} {'more' if up else 'fewer'} in every 100 {a} "
                f"{_happened(O)} than {b}{note}.")
    if scale == "log":
        big = point >= 100
        how = (f"{_num(point, scale, None, True)} times as much as" if big else
               f"{_num(point, scale, None)} {'higher' if up else 'lower'} than")
        return f"{held}, {t} for {a} {_verb(t)} {how} for {b}{note}."
    return (f"{held}, {t} for {a} {_verb(t)} {_num(point, scale, O.get('unit'))} {'higher' if up else 'lower'} "
            f"than for {b}{note}.")


def _detail(O, g, ev, scale) -> str | None:
    """The exact figure, its 95% confidence interval and the plain figure before other columns are taken into
    account: kept under the finding, in the same rounding as the main sentence."""
    if not ev or ev.get("level") == "tied":
        return None
    unit = O.get("unit")
    lo, hi = ev["low"], ev["high"]
    if "doubling" in ev.get("text", ""):
        return f"Exact figure: twice the {g['name'].lower()} goes with {lo:.2f} to {hi:.2f} times (95% confidence interval)."
    point, first = ev.get("point"), ev.get("first")
    if scale == "yes/no":
        u = " percentage points"
        line = (f"Exact figure: {abs(point):.1f}{u} (95% confidence interval {lo:.1f} to {hi:.1f})" if point is not None
                else f"95% confidence interval: {lo:.1f} to {hi:.1f}{u}")
        if first is not None and abs(first) >= 1:
            line += f". Before other columns are taken into account: {abs(first):.1f}{u}"
        return line + "."
    if scale == "log":
        big = point is not None and point >= 100
        f_ = (lambda v: f"{_ratio(1 + v / 100)} times") if big else (lambda v: f"{'+' if v >= 0 else '−'}{abs(v):.1f}%")
        line = (f"Exact figure: {f_(point)} (95% confidence interval "
                f"{f_(lo if ev.get('up', True) else -lo)} to {f_(hi if ev.get('up', True) else -hi)})"
                if point is not None else f"95% confidence interval: {f_(lo)} to {f_(hi)}")
        if first is not None and abs(first) >= 1:
            line += f". Before other columns are taken into account: {_first_sight(first, scale, unit)}"
        return line + "."
    line = (f"Exact figure: {_fmt(abs(point), unit)} (95% confidence interval {_fmt(lo, unit)} to {_fmt(hi, unit)})"
            if point is not None else f"95% confidence interval: {_fmt(lo, unit)} to {_fmt(hi, unit)}")
    if first is not None and abs(first) >= 1:
        line += f". Before other columns are taken into account: {_fmt(abs(first), unit)}"
    return line + "."


def _sure(ev, scale, name="", unit=None, others="") -> str | None:
    """How sure, in plain words, with the same figure as the confidence interval's cautious end."""
    if not ev:
        return None
    level = ev.get("level")
    if level == "tied":
        return "Can't be told apart from the columns it moves with, so the data can't say which one matters."
    if level == "weak":
        return "Not clear: the data can't rule out that there is no gap at all."
    size = "doubling" in ev.get("text", "")
    lo = ev["low"]
    end = (f"{lo:.2f} times for twice the {name.lower()}" if size else f"{lo:.1f} in every 100" if scale == "yes/no"
           else f"{lo:.1f}%" if scale == "log" and lo < 100 else f"{_ratio(1 + lo / 100)} times" if scale == "log"
           else _fmt(lo, unit))
    if level == "strong":
        return f"Strong: even the smallest likely gap, {end}, is a clear difference."
    if level == "suggestive":
        return f"Probably real, but it may be small: the smallest likely gap is {end}."
    return None


def _matters(R, O, g) -> str | None:
    im = g.get("importance")
    if not im:
        return None
    if O.get("kind") != "value":
        return im["text"]                                # a share of the outcome rows, with its count
    D = R.get("drivers") or {}
    shares = {e["column"]: e["share"] for e in D.get("explained", [])}
    sh = shares.get(g["column"])
    if sh is None:
        return im["text"]
    t = O["target_name"].lower()
    noun = O.get("noun") or "cases"
    # what the share is (drivers._oof_r2): each row predicted by the average of its group (a band, for a number),
    # against the overall average for every row, on rows the averages were not taken from; squared error
    text = (f"{IMPORTANCE[im['level']]}: predicting each {t} as the average for its {g['name'].lower()} makes the "
            f"prediction error {_pct(sh)} smaller than predicting the overall average every time (tested on {noun} "
            "not used to make the prediction).")
    ties = [c for c, v in shares.items() if c != g["column"] and _pct(v) == _pct(sh) and v >= 0.05]
    if ties:
        from .report import _readable
        other = _and([_readable(c) for c in ties])
        text += (f" {other[:1].upper() + other[1:]} {'does' if len(ties) == 1 else 'do'} as well on its own "
                 f"({_pct(sh)}): they go together, so this alone can't say which matters more.")
    return text


def _per100(v) -> str:
    x = v * 100
    return f"{x:.0f}" if x >= 10 else f"{x:.1f}"


def _side(O, g, group) -> str:
    v = str(group).strip()
    if v.lower() in YES or v.lower() in NO_ or (v.isdigit() and int(v) <= 20 and g.get("kind") == "number"):
        return _group(O, g, v)
    return _who(O, g, group)


def _shows(O, g, first_card: bool) -> str:
    noun = O.get("noun") or "cases"
    hi, lo = g["high"], g["low"]
    hw, lw = _side(O, g, hi["group"]), _side(O, g, lo["group"])
    if O.get("kind") == "rate":
        return (f"In the plain figures, {_per100(hi['value'])} in every 100 {hw} {_happened(O)} "
                f"({indian(hi['rows'])} {noun}), against {_per100(lo['value'])} in every 100 {lw} "
                f"({indian(lo['rows'])}).")
    unit = O.get("unit")
    t = O["target_name"].lower()
    return (f"In the plain figures, typical {t}: {_fmt(hi['value'], unit)} for {hw} ({indian(hi['rows'])} {noun}), "
            f"against {_fmt(lo['value'], unit)} for {lw} ({indian(lo['rows'])}).")


def make_cards(R) -> list[dict]:
    """A card for each finding about one column; other findings (the combination, the overall rate) keep theirs."""
    O = R["outcome"]
    scale = (R.get("drivers") or {}).get("scale")
    groups = {g["column"]: g for g in O.get("groups", [])}
    cards = []
    for i, f in enumerate(O.get("findings", [])):
        g = groups.get(f["topic"])
        if not g or g.get("kind") not in ("category", "number") or not g.get("high") or not g.get("low"):
            continue
        ev = g.get("evidence")
        card = {"finding": i, "topic": f["topic"], "title": g["name"],
                "shows": _shows(O, g, not cards), "fair": _fair(R, O, g, ev, scale), "sure": _sure(ev, scale, g["name"], O.get("unit")),
                "detail": _detail(O, g, ev, scale),
                "level": (ev or {}).get("level"), "matters": _matters(R, O, g),
                "pair": [str(x) for x in ((ev or {}).get("level_name"), (ev or {}).get("reference"))]
                if (ev or {}).get("level_name") is not None else None}
        cards.append({k: v for k, v in card.items() if v is not None})
    return cards


def two_measures(R) -> list[str]:
    """A column that predicts little on its own but shows a clear gap among similar cases: both said in one place,
    so neither reads as a mistake. Uses the record's own reference group."""
    O = R["outcome"]
    D = R.get("drivers") or {}
    scale = D.get("scale")
    shares = {e["column"]: e["share"] for e in D.get("explained", [])}
    carded = {c["topic"] for c in O.get("cards") or []}
    noun = O.get("noun") or "cases"
    t = O["target_name"].lower()
    out = []
    for r in sorted(O.get("real") or [], key=lambda r: -abs(r.get("fair") or 0)):
        sh = shares.get(r["column"])
        if r["column"] in carded or sh is None or sh >= 0.05 or r["verdict"] not in ("real", "partly") or \
                r.get("level") is None or r.get("reference") is None:
            continue
        raw = r.get("raw")
        if raw is None:
            continue
        g = {"name": r["name"], "column": r["column"], "kind": "number" if r.get("number") else "category"}
        A, B = _group(O, g, r["level"]), _group(O, g, r["reference"])
        word = lambda v: "higher" if v > 0 else "lower"
        size = lambda v: (f"{_ratio(1 + v / 100)} times as much as" if scale == "log" and v >= 100 else
                          f"{abs(v):.1f}% {word(v)} than" if scale == "log" else
                          f"{abs(v):.1f} percentage points {word(v)} than" if scale == "yes/no" else
                          f"{_fmt(abs(v), O.get('unit'))} {word(v)} than")
        why = (" Other differences between the groups were hiding part of the gap." if raw * r["fair"] > 0 and
               abs(r["fair"]) > abs(raw) else
               " The gap turns the other way once the other columns are taken into account." if raw * r["fair"] < 0
               else "")
        out.append(f"{r['name']}: in the plain figures, {t} for {A} {_verb(t)} {'only ' if abs(raw) < abs(r['fair']) and raw * r['fair'] > 0 else ''}"
                   f"{size(raw)} for {B}. When {noun} are alike in {_alike(R, O, g)}, {t} for {A} {_verb(t)} "
                   f"{size(r['fair'])} for {B}.{why}")
    out = out[:2]                                        # the clearest two: more would crowd the main part
    if out:
        out[-1] += " Both are patterns in the data, not proof of cause."
    return out


def card_summary(R, cards) -> list[str]:
    """The summary refers to the cards: the same sentences, never a new form of their numbers."""
    O = R["outcome"]
    out = list(O.get("summary") or [])
    if not cards:
        return out
    order = [c["title"] for c in cards]
    lead = f"Main findings, in order: {_and(order)}."
    if O.get("kind") == "value":
        keep = out[:1]                                   # the typical value and its spread
        for c in cards[:2]:                              # the canonical number, word for word from the card
            if c.get("fair"):
                keep.append(f"{c['title']}: {c['fair'][:1].lower() + c['fair'][1:]}")
        per = [s for s in out[1:] if s.startswith("Compared per ")]       # places per unit of size: no card of its own
        tail = [s for s in out[1:] if s.startswith("Once other columns")]
        return keep + per + [lead] + tail
    return out[:1] + [lead] + out[1:]
