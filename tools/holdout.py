"""Files the tool was never tuned on: run them, check their reports, save the pages. Nothing here is a fact the
code was fitted to; it shows whether what works on the exam files works on new ones.

    python tools/holdout.py          # pages in output/holdout/
"""
from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
FOLDER = ROOT / "external" / "holdout"
HOLDOUT = {
    "bank_churn": ("Churn_Modelling.csv", {"goal": "Why do bank customers leave?", "target": "Exited"}),
    "bank_marketing": ("bank-full.csv", {"goal": "Who says yes to the term deposit offer?", "target": "y"}),
    "diabetes": ("diabetes.csv", {"goal": "What goes with diabetes?", "target": "Outcome"}),
    "insurance": ("insurance.csv", {"goal": "What drives insurance charges?", "target": "charges"}),
}
URLS = {"Churn_Modelling.csv": "https://raw.githubusercontent.com/selva86/datasets/master/Churn_Modelling.csv",
        "bank-full.csv": "https://raw.githubusercontent.com/selva86/datasets/master/bank-full.csv",
        "diabetes.csv": "https://raw.githubusercontent.com/plotly/datasets/master/diabetes.csv",
        "insurance.csv": "https://raw.githubusercontent.com/stedy/Machine-Learning-with-R-datasets/master/insurance.csv"}


def _fetch(file: str) -> Path | None:
    import urllib.request
    path = FOLDER / file
    if not path.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(URLS[file], timeout=60) as r:
                path.write_bytes(r.read())
        except OSError as exc:
            print(f"  could not download {file}: {exc}")
            return None
    return path


def main() -> int:
    warnings.filterwarnings("ignore")
    import real_exam as E
    from analyst.report import to_html, untraced
    from report_check import check
    out = ROOT / "output" / "holdout"
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    for name, (file, answers) in HOLDOUT.items():
        path = _fetch(file)
        if path is None:
            continue
        t = time.time()
        rep = E.analysis(path, {**answers, "pii": "keep"})
        res = check(rep)
        words = res.pop("_words")
        problems = {k: v for k, v in res.items() if v}
        tr = untraced(rep)
        bad += bool(problems or tr)
        (out / f"{name}.html").write_text(to_html(rep), encoding="utf-8")
        R = rep.records
        print(f"{'FAIL' if problems or tr else 'ok  '} {name}: kind {R.get('pick')}, {words[0]} words main "
              f"({time.time() - t:.0f}s)")
        for k, v in problems.items():
            for line in v[:4]:
                print(f"       {k:9} {line}")
        for line in tr[:3]:
            print(f"       untraced  {line}")
        for s in (R.get("outcome") or {}).get("summary") or []:
            print(f"       summary   {s}")
    print(f"\n{bad} of {len(HOLDOUT)} hold-out reports have problems.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
