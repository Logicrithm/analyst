"""The reader's check: does each report say every number once and the same way, in plain words, without repeating
itself? Run on the exam files; it fails a report on any of these, with the lines that show it.

    python tools/report_check.py                  # every exam file
    python tools/report_check.py telco_churn titanic

  counts      the same group shown with two different row counts (3,875 rows here, 3,126 there)
  rates       the same group, or the whole file, shown with two different rates (26.5% here, 27% there)
  headline    the headline's "highest" group is not the highest in the chart under it
  jargon      a statistics word in the main part of the report (it belongs in the technical part, explained)
  repeats     the same sentence twice in the main part
  long        the main part is over 900 words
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

TECHNICAL = {"How this was worked out", "More findings", "Fair comparisons", "What matters most", "Other links in the data", "What was done to it",
             "Words used in this report", "How well it predicts", "Technical details"}
JARGON = re.compile(r"cram[eé]r|false discovery|p-value|\bAUC\b|standard deviation|confidence interval|"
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
    for s in _sentences(body_text):
        seen[s.lower()] += 1
    out["repeats"] = [f"x{n}: {s[:90]}" for s, n in seen.items() if n > 1]
    words = len(body_text.split())
    if words > 900:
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
