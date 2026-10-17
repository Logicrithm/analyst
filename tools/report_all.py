"""Part 7, Step 4: a report for every test file we have, each checked automatically.

    python tools/report_all.py

Files: the explore, features, models and review test tables (dev and spent holdout, with their answers) and the
cleaning test files (no outcome). For each report: every number traces to a record; no cause words in what it
claims unless the data is a randomised experiment; every caution or problem from the review is in the first
section; a model that is not better than guessing says so in the first section. The bar is 100% (DONE.md).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst import report as rp  # noqa: E402

CLAIMS = ("finding", "model", "drivers", "held")


def files():
    for part in ("explore", "features", "models", "review"):
        for k in sorted((ROOT / "testdata" / part / "expected").glob("*.json")):
            key = json.loads(k.read_text(encoding="utf-8"))
            if "file" in key and "answers" in key:
                yield f"{part}/{key['name'] if 'name' in key else k.stem}", ROOT / "testdata" / part / "files" / key["file"], key["answers"]
    for f in sorted((ROOT / "testdata" / "clean" / "files").glob("*.csv")):
        yield f"clean/{f.stem}", f, {}


def problems(rep) -> list[str]:
    out = list(rp.untraced(rep))
    items = [it for s in rep.sections for it in s["items"]]
    randomised = bool(((rep.records.get("exploration") or {}).get("goal") or {}).get("randomised"))
    if not randomised:
        out += [f"cause words: {it['text'][:100]}" for it in items if it["kind"] in CLAIMS and rp.CAUSE.search(it["text"])]
    first = " ".join(it["text"] for it in rep.sections[0]["items"]) if rep.sections else ""
    for c in (rep.records.get("review") or {}).get("checks", []):
        if c["level"] in ("caution", "problem") and c["title"] not in first:
            out.append(f"caution missing from the answer: {c['title']}")
    m = rep.records.get("model")
    if m and not m["beats_baseline"] and "not clearly better than guessing" not in first:
        out.append("'not better than guessing' missing from the answer")
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    done = bad = 0
    start = time.time()
    for name, path, answers in files():
        try:
            rep = rp.report(path, answers=answers)
            found = problems(rep)
        except Exception as exc:                      # a crash is a failure too
            found = [f"crashed: {type(exc).__name__}: {exc}"]
            rep = None
        done += 1
        bad += bool(found)
        verdict = rep.verdict if rep else "-"
        print(f"  {'FAIL' if found else 'ok  '} {name}: {verdict}" + "".join(f"\n        {p}" for p in found), flush=True)
    print(f"\n{done} reports, {done - bad} pass every check ({(done - bad) / max(done, 1):.0%}); "
          f"{time.time() - start:.0f} s")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
