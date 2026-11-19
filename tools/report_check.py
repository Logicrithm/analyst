"""The reader's check: does each report say every number once and the same way, in plain words, without repeating
itself? Run on the exam files; it fails a report on any of these, with the lines that show it.

    python tools/report_check.py                  # every exam file
    python tools/report_check.py telco_churn titanic

  counts      the same group shown with two different row counts (3,875 rows here, 3,126 there)
  rates       the same group, or the whole file, shown with two different rates (26.5% here, 27% there)
  headline    the headline's "highest" group is not the highest in the chart under it
  jargon      a statistics word in the main part of the report (it belongs in the technical part, explained)
  repeats     the same sentence twice in the main part
  long        the main part is over 1,050 words (900, then 1,000 for the how-to-read note, then 1,050 for the column names each finding lists; both asked for by real readers)
  method      an outcome report says 'at the same contract' while its model holds every column equal
  summary     a number in the summary that no finding or action has (the summary and the detail disagree)
  evidence    'strong evidence' without the two groups it compares
  overclaim   'real reason', 'loses money', 'causes' in the main part (links are not proof of cause)
  crash       the review step failed and the report silently fell back to a plainer one
  competing   a finding's like-for-like figure given again elsewhere in the main part in another form
  units       a price or amount report speaking of 'points'
  wording     wording the baseline readers could not follow ('Known before the outcome?')
"""
from __future__ import annotations

import re
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

TECHNICAL = {"How to test each action", "The exact numbers", "How this was worked out", "More findings", "Fair comparisons", "What matters most", "Other links in the data", "What was done to it",
             "Words used in this report", "How well it predicts", "Technical details"}
JARGON = re.compile(r"cram[eé]r|false discovery|p-value|\bAUC\b|standard deviation|(?<!95% )confidence interval|"
                    r"95% (?:range|interval)|coefficient|regression|statistically|significan|\bR²|\bR2\b|"
                    r"correlat|variance|logistic|marginal effect", re.I)
NUM = r"(?<![\d,.])(\d[\d,]*(?:\.\d+)?)"
ROWS = re.compile(r"(?:for|when|where|of)\s+([^():;,]{1,40}?)\s*\(" + NUM + r" [a-z]+\)")
LABELLED = re.compile(r"(?:^|[.;]\s)([^.:;()]{1,40}):[^()]{0,60}\((?:typical\s+)?" + NUM + r"%?,\s*" + NUM + r" [a-z]+\)")
RATE_FOR = re.compile(NUM + r"%\s+(?:for|when|where)\s+([^,;()]{1,40}?)(?=\s*(?:\(|,|;|\.|$| vs| against))")
OVERALL = re.compile(NUM + r"%\s+overall|^[^.:]*\b(?:rate|share)(?: is)?:\s+" + NUM + r"%\.", re.I | re.M)


def _key(g: str, column: str = "") -> str:
    """'x is 7 and over' -> 'x = 7 and over': the column stays in the key, so x and y never get mixed up."""
    g = re.sub(r"\s+(?:is|=)\s+", " = ", g.strip().lower())
    g = re.sub(r"\s+", " ", g).strip(" '\"")
    return g if " = " in g or not column else f"{column.strip().lower()} = {g}"


def _column_before(text: str, at: int) -> str:
    """The column a clause is about: 'years at company: 35% for under 2' -> 'years at company'."""
    seg = re.split(r"[;.]\s", text[:at])[-1]
    return seg.split(":")[0] if ":" in seg else ""


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 6]


def check(rep) -> dict:
    body, tech = [], []
    for s in rep.sections:
        (tech if s["title"] in TECHNICAL else body).extend(it["text"] for it in s["items"])
    body_text, all_text = " ".join(body), " ".join(body + tech)
    out = defaultdict(list)
    counts, rates = defaultdict(set), defaultdict(set)
    for m in ROWS.finditer(all_text):
        counts[_key(m.group(1), _column_before(all_text, m.start()))].add(m.group(2))
    for m in LABELLED.finditer(all_text):
        counts[_key(m.group(1))].add(m.group(3))
    for m in RATE_FOR.finditer(all_text):
        rates[_key(m.group(2), _column_before(all_text, m.start()))].add(float(m.group(1).replace(",", "")))
    for g, c in counts.items():
        if len(c) > 1:
            out["counts"].append(f"{g}: {' vs '.join(sorted(c))} rows")
    for g, r in rates.items():
        near = sorted(r)
        if any(0 < b - a < 1.5 for a, b in zip(near, near[1:])):   # one group, two roundings (2.8% and 3%)
            out["rates"].append(f"{g}: {' vs '.join(f'{x:g}%' for x in sorted(r))}")
    overall = {float(x.replace(",", "")) for m in OVERALL.finditer(all_text) for x in m.groups() if x}
    if overall and max(overall) - min(overall) > 0.05 and len({round(x) for x in overall} | {round(min(overall), 1)}) > 1:
        out["rates"].append("whole file: " + " vs ".join(f"{x:g}%" for x in sorted(overall)))
    O = rep.records.get("outcome") if rep.records.get("pick") == "outcome" else None
    for g in (O or {}).get("groups", []):
        hi, rows = g.get("high"), g.get("rows") or []
        if hi and rows and g.get("kind") == "category":
            top = max(rows, key=lambda r: r["value"])
            if top["value"] > hi["value"]:
                out["headline"].append(f"{g['name']}: headline says {hi['group']} is highest, chart shows "
                                       f"{top['group']} higher")
    for s in _sentences(body_text):
        for m in JARGON.finditer(s):
            out["jargon"].append(f"'{m.group(0)}' in: {s[:90]}")
    seen = defaultdict(int)
    # the summary may quote a finding's sentence word for word (one number, one form); repeats elsewhere count
    not_summary = " ".join(it["text"] for s in rep.sections if s["title"] not in TECHNICAL and s["title"] != "Summary"
                           for it in s["items"])
    for s in _sentences(not_summary):
        seen[s.lower()] += 1
    out["repeats"] = [f"x{n}: {s[:90]}" for s, n in seen.items() if n > 1]
    if rep.records.get("review_error"):
        out["crash"].append("the review crashed and the report fell back: " + rep.records["review_error"][:120])
    # contradictions between parts of the same report (the reviewer's 'contradiction detection')
    if rep.records.get("pick") == "outcome":
        for s in _sentences(all_text) + [x for x in all_text.split(". ") if "at the same" in x]:
            if re.search(r"\bat the same (?!size)\w", s) and "every other column" not in s:
                out["method"].append(f"says 'at the same ...' but the model holds every column equal: {s[:90]}")
                break
        nums = lambda x: {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", x)}
        summary = " ".join(it["text"] for s in rep.sections if s["title"] == "Summary" for it in s["items"]
                           if it["kind"] == "summary")
        rest = " ".join(it["text"] + " " + str(it.get("detail") or "") for s in rep.sections
                        if s["title"] != "Summary" for it in s["items"])
        rest += " ".join(f"{w.get('value_low', '')} {w.get('value_high', '')}" for w in rep.records["outcome"].get("whatif") or [])
        rest += " ".join(f["title"] + " " + f["text"] for f in rep.records["outcome"].get("findings", [])
                         if f["topic"] == "overall")
        missing = nums(summary) - nums(rest) - {"1", "5"}
        if summary and missing:
            out["summary"].append(f"numbers in the summary found nowhere else in the report: {sorted(missing)[:5]}")
        for s in rep.sections:
            for it in s["items"]:
                if it["kind"] == "evidence" and not re.search(r" against | than | as much as | comparing | doubling | twice the |^Can.t be told apart", it["text"]):
                    out["evidence"].append(f"says how strong without naming what it compares: {it['text'][:80]}")
    # one finding, one number: outside its own card (and the summary that quotes it), no other like-for-like figure
    # for the same column in the main part
    O_ = rep.records.get("outcome") if rep.records.get("pick") == "outcome" else None
    def nums_of(x):                                      # 1.40 and 1.4 are one number; group counts aren't results
        x = re.sub(r"among \d+ [a-z ]+? groups of \d+ rows or more", "", x)
        return {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", x)}
    for c in (O_ or {}).get("cards") or []:
        own = nums_of(" ".join(str(c.get(k, "")) for k in ("shows", "fair", "sure", "detail", "matters")))
        name = c["title"].lower()
        pair = [str(x).lower() for x in c.get("pair") or []]
        for sec in rep.sections:
            if sec["title"] in ("Summary", "What we found"):
                continue
            if sec["title"] in TECHNICAL:
                # the technical half too: the same two groups compared must carry the card's own numbers
                for it in sec["items"]:
                    low = it["text"].lower()
                    if pair and name in low and re.search(r"held equal|95% range|confidence interval|alike|similar", low) and \
                            all(re.search(rf"\b{re.escape(p)}\b", low) for p in pair):
                        # only the clauses about the card's own level: other levels of the column are other pairs
                        parts = re.split(r";|\) and ", it["text"])
                        lead = re.match(r"compared with (.+?)(?: at the same [^,]+)?,", low)
                        base = lead.group(1) if lead else None    # the item's own reference group
                        mine = " ".join(x for x in parts if re.search(rf"\b{re.escape(pair[0])}\b", x.lower())
                                        and (base is None or base == pair[1] or pair[1] in x.lower()))
                        extra = nums_of(mine) - own - {1.0, 5.0, 10.0, 2.0, 95.0}
                        if extra:
                            out["competing"].append(f"{c['title']} (technical): {sorted(extra)[:4]} besides its card in: {it['text'][:160]}")
                continue
            for it in sec["items"]:
                for sent in re.split(r"(?<=[.;])\s+", it["text"]):
                    if name in sent.lower() and re.search(r"like for like|alike in every", sent, re.I):
                        extra = nums_of(sent) - own - {1.0, 5.0, 10.0, 2.0}
                        if extra:
                            out["competing"].append(f"{c['title']}: '{sent[:90]}' has {sorted(extra)[:4]} besides its card")
    # units: a gap between two percentages is in points; a price gap never is
    if O_ and O_.get("kind") == "value" and re.search(r"\d percentage points|\d points", body_text):
        out["units"].append("a price or amount report speaks of 'points'")
    for old_ in ("Known before the outcome", "less than a quarter of each gap"):
        if old_ in body_text:
            out["wording"].append(f"old wording readers didn't follow: '{old_}'")
    for m in re.finditer(r"real reasons?|loses money|lose money|\b(?:causes|caused|is the cause)\b(?! the other)",
                         body_text, re.I):
        if not re.search(r"not proof of cause|cause\b.{0,3}$", body_text[max(0, m.start() - 20):m.end() + 2]):
            out["overclaim"].append(f"'{m.group(0)}' in: {body_text[max(0, m.start() - 60):m.end() + 30]}")
    words = len(body_text.split())
    if words > 1050:
        out["long"].append(f"{words} words in the main part")
    out["_words"] = [words, len(all_text.split())]
    return out


def main() -> int:
    warnings.filterwarnings("ignore")
    import real_exam as E
    names = sys.argv[1:] or list(E.EXAM)
    totals, failed = defaultdict(int), 0
    for name in names:
        spec = E.EXAM[name]
        path = E.fetch(name, spec)
        if path is None:
            continue
        t = time.time()
        rep = E.analysis(path, {**spec["answers"], "pii": "keep"})
        res = check(rep)
        words = res.pop("_words")
        bad = {k: v for k, v in res.items() if v}
        failed += bool(bad)
        for k, v in bad.items():
            totals[k] += len(v)
        print(f"{'FAIL' if bad else 'ok  '} {name}: {words[0]} words main / {words[1]} total ({time.time() - t:.0f}s)")
        for k, v in bad.items():
            for line in v[:6]:
                print(f"       {k:9} {line}")
            if len(v) > 6:
                print(f"       {k:9} ... and {len(v) - 6} more")
    print(f"\n{failed} of {len(names)} reports fail. Problems: " +
          (", ".join(f"{k} {n}" for k, n in sorted(totals.items())) or "none"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
