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

from .explain import YES, _who, _and
from .numfmt import indian
from .outcome import IMPORTANCE, _first_sight, _fmt, _pct, _ratio



def _bar(scale: str | None) -> str:
    return {"yes/no": "5 percentage points", "log": "10%", "units": "5% of the typical value"}.get(scale, "a clear gap")


def _happened(O) -> str:
    t = O["target_name"].lower()
    did = O.get("did")
    return did or (f"are marked {t}" if str(O.get("yes", "")).lower() in YES else f"have {t} = {O.get('yes')}")


def _pair(O, g, ev) -> str:
    """'contract Two year against Month-to-month'; 'tenure 55 against 9 months (a high and a low value in the file)'."""
    name = g["name"].lower()
    lv, ref = ev.get("level_name"), ev.get("reference")
    if lv is not None and ref is not None:
        if isinstance(lv, str) and not lv.replace(".", "").isdigit():
            return f"{name} {lv} against {ref}"
        return f"{name} {lv} against {ref}"
    if ev.get("from") is not None and ev.get("to") is not None:
        to, fr = ev["to"], ev["from"]
        show = lambda v: indian(v) if float(v).is_integer() or abs(v) >= 100 else f"{v:.3g}"
        return (f"{name} {show(to)} against {show(fr)} (a typical high and low value)")
    return name


def _fair(O, g, ev, scale) -> str | None:
    if not ev:
        return None
    noun = O.get("noun") or "cases"
    t = O["target_name"].lower()
    alike = f"Among otherwise similar {noun}"
    if ev.get("level") == "tied":
        return ev["text"]
    if "doubling" in ev.get("text", ""):
        if not ev.get("clear"):
            return f"{alike}, twice the {g['name'].lower()} may go with no difference in {t} at all."
        return (f"{alike}, twice the {g['name'].lower()} goes with {ev['low']:.2f} to {ev['high']:.2f} times "
                f"the {t}.")
    pair = _pair(O, g, ev)
    if not ev.get("clear"):
        top = (f"{ev['high']:.0f} percentage points" if scale == "yes/no" else
               f"{ev['high']:.0f}%" if scale == "log" else _fmt(ev["high"], O.get("unit")))
        return f"{alike}, {pair}: there may be no gap at all (somewhere from none to {top})."
    # the canonical pair: best estimate and its 95% range, in the technical section's own form and rounding
    up = ev.get("up", True)
    first, point = ev.get("first"), ev.get("point")
    word = "higher" if up else "lower"
    if scale == "yes/no":
        rate = f"the share who {_happened(O)}" if O.get("did") else f"the {t} rate"
        est = f"{abs(point):.1f} percentage points {word}" if point is not None else f"{word}"
        line = (f"{alike}, {pair}: {rate} is {est} (95% confidence interval {ev['low']:.1f} to {ev['high']:.1f})")
        if first is not None and abs(first) >= 1:
            line += f"; at first sight {abs(first):.1f} points {'higher' if first > 0 else 'lower'}"
        return line + "."
    if scale == "log":
        big = point is not None and point >= 100
        est = (f"{_ratio(1 + point / 100)} times as much" if big else f"{point:+.1f}%") if point is not None else ""
        rng = (f"{_ratio(1 + ev['low'] / 100)} to {_ratio(1 + ev['high'] / 100)} times" if big else
               f"{'+' if up else '−'}{ev['low']:.1f}% to {'+' if up else '−'}{ev['high']:.1f}%")
        line = f"{alike}, {pair}: {t} {est} (95% confidence interval {rng})"
    else:
        est = f"{_fmt(abs(point), O.get('unit'))} {word}" if point is not None else word
        line = (f"{alike}, {pair}: {t} {est} (95% confidence interval {_fmt(ev['low'], O.get('unit'))} to "
                f"{_fmt(ev['high'], O.get('unit'))})")
    if first is not None and abs(first) >= 1:
        seen = (_first_sight(first, scale, O.get("unit")) if scale == "log" else
                f"{_fmt(abs(first), O.get('unit'))} {'higher' if first > 0 else 'lower'}")
        line += f"; at first sight {seen}"
    return line + "."


def _sure(ev, scale, name="", unit=None) -> str | None:
    """How sure, with this finding's own cautious end, so each card says something of its own."""
    if not ev:
        return None
    level = ev.get("level")
    if level == "tied":
        return "Can't be separated: the other columns go almost fully with it."
    if level == "weak":
        return "Weak: like for like, the data can't rule out no gap."
    size = "doubling" in ev.get("text", "")
    lo = ev["low"]
    end = (f"{lo:.2f} times for twice the {name.lower()}" if size else f"{lo:.0f} percentage points" if scale == "yes/no"
           else f"{lo:.0f}%" if scale == "log" and lo < 100 else f"{1 + lo / 100:.1f} times" if scale == "log"
           else _fmt(lo, unit))
    bar = f"10% more or less for twice the {name.lower()}" if size else _bar(scale)
    if level == "strong":
        return f"Strong: even the cautious end of its range, {end}, is a clear gap."
    if level == "suggestive":
        return f"Suggestive: it holds like for like, but the cautious end, {end}, is under {bar}."
    return None


def _matters(R, O, g) -> str | None:
    im = g.get("importance")
    if not im:
        return None
    if O.get("kind") != "value":
        return im["text"]                                # a share of the outcome rows: already plain, with its count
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


def _shows(O, g, first_card: bool) -> str:
    noun = O.get("noun") or "cases"
    hi, lo = g["high"], g["low"]
    hw, lw = _who(O, g, hi["group"]), _who(O, g, lo["group"])
    n = lambda r: f"{indian(r['rows'])} {noun}" if r.get("rows") else ""
    if O.get("kind") == "rate":
        return (f"{_pct(hi['value'])} of {hw} {_happened(O)} ({n(hi)}), against {_pct(lo['value'])} of {lw} "
                f"({indian(lo['rows'])}).")
    unit = O.get("unit")
    t = O["target_name"].lower()
    line = (f"typical {t} {_fmt(hi['value'], unit)} for {hw} ({n(hi)}), against {_fmt(lo['value'], unit)} for "
            f"{lw} ({indian(lo['rows'])}).")
    return line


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
                "shows": _shows(O, g, not cards), "fair": _fair(O, g, ev, scale), "sure": _sure(ev, scale, g["name"], O.get("unit")),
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
        gap = (f"{r['fair']:+.1f}%" if scale == "log" and abs(r["fair"]) < 100 else
               f"{_ratio(1 + r['fair'] / 100)} times" if scale == "log" else
               f"{r['fair']:+.1f} percentage points" if scale == "yes/no" else f"{_fmt(r['fair'], O.get('unit'))}")
        raw = r.get("raw")
        seen = (f"{raw:+.1f}%" if scale == "log" and abs(raw) < 100 else f"{_ratio(1 + raw / 100)} times"
                if scale == "log" else f"{raw:+.1f} percentage points" if scale == "yes/no"
                else _fmt(raw, O.get("unit"))) if raw is not None else None
        why = ("" if raw is None else
               " Other differences between the groups were hiding part of the gap." if raw * r["fair"] > 0 and
               abs(r["fair"]) > abs(raw) else
               " The gap turns the other way once other differences are taken out." if raw * r["fair"] < 0 else "")
        out.append(f"{r['name']} on its own barely helps predict {t} ({_pct(sh)})"
                   + (f": at first sight, {t} {'are' if t.endswith('s') else 'is'} {'only ' if abs(raw) < abs(r['fair']) else ''}{seen} for "
                      f"{r['name'].lower()} {r['level']} against {r['reference']}."
                      if seen else ".")
                   + f" Among otherwise similar {noun}, the gap is {gap}.{why}")
    out = out[:2]                                        # the clearest two: more would crowd the main part
    if out:
        out[-1] += " These answer different questions; both are links, not proof of cause."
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
        tail = [s for s in out[1:] if s.startswith("Among ")]
        return keep + per + [lead] + tail
    return out[:1] + [lead] + out[1:]
