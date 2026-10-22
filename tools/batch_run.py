"""Run the analysis (no model) on a list of files and save each report's text and records, for checking by hand.

    python tools/batch_run.py specs.json out_folder [name ...]
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run_one(path, answers):
    from analyst.clean import clean
    from analyst.explore import explore_cleaned
    from analyst.features import features_cleaned
    from analyst.report import build_report, records_of, to_markdown
    t = time.time()
    cleaned = clean(path, answers=answers)
    t_clean = time.time() - t
    explored = explore_cleaned(cleaned)
    featured = features_cleaned(cleaned)
    rep = build_report(records_of(cleaned, explored, featured))
    return rep, {"clean_s": round(t_clean, 1), "total_s": round(time.time() - t, 1)}


if __name__ == "__main__":
    specs = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    names = sys.argv[3:] or list(specs)
    for name in names:
        spec = specs[name]
        try:
            rep, times = run_one(spec["path"], {**spec.get("answers", {}), "pii": "keep"})
            from analyst.report import to_markdown
            (out / f"{name}.md").write_text(to_markdown(rep), encoding="utf-8")
            (out / f"{name}.json").write_text(json.dumps(rep.records, default=str, indent=1), encoding="utf-8")
            print(name, "ok", times, flush=True)
        except Exception:
            (out / f"{name}.err").write_text(traceback.format_exc())
            print(name, "ERROR", traceback.format_exc().splitlines()[-1], flush=True)
