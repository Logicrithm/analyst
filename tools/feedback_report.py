"""Read the owner's feedback from Analyst Studio, grouped by file, with the files they checked.

    python tools/feedback_report.py              everything
    python tools/feedback_report.py --wrong      only "something's wrong"

Feedback lives in output/feedback/feedback.jsonl (one note per line, with what the app showed at the
time); the files checked are in output/checked/log.jsonl, with copies of files kept outside the project
in output/checked/files/, so the same version can be re-run.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEEDBACK = ROOT / "output" / "feedback" / "feedback.jsonl"
CHECKED = ROOT / "output" / "checked" / "log.jsonl"


def _lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--wrong", action="store_true", help="only notes saying something is wrong")
    args = ap.parse_args()

    checked = _lines(CHECKED)
    latest = {}
    for c in checked:
        latest[c["sha256"]] = c
    print(f"Files checked: {len(latest)} different files, {len(checked)} times opened")
    for c in sorted(latest.values(), key=lambda c: c["time"]):
        where = c["copy"] or c["path"]
        print(f"  {c['time']}  {c['name']}  ({c['rows']:,} rows x {c['columns']} cols)  -> {where}")

    notes = [n for n in _lines(FEEDBACK) if not args.wrong or n["verdict"] == "wrong"]
    by_file = defaultdict(list)
    for n in notes:
        by_file[(n["file"].get("name"), n["file"].get("sha256"))].append(n)
    print(f"\nFeedback: {len(notes)} notes")
    for (name, sha), items in by_file.items():
        copy = latest.get(sha, {}).get("copy") or latest.get(sha, {}).get("path")
        print(f"\n== {name}  [{(sha or '')[:12]}]  {copy or ''}")
        for n in items:
            print(f"  - {n['verdict'].upper():5s} {n['time']}  on {n['about'].get('label', n['about'].get('kind'))}")
            if n["text"]:
                print(f"      says: {n['text']}")
            ctx = n.get("context") or {}
            shown = {k: ctx[k] for k in ("summary", "shown_as", "meaning", "unit", "question", "answer", "text") if k in ctx}
            if "group" in ctx:
                g = ctx["group"]
                shown["fix"] = f"{g['column']}: {g['rule']} x{g['count']}, e.g. {g['examples'][:2]}"
            if shown:
                print(f"      app showed: {json.dumps(shown, ensure_ascii=False)[:400]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
