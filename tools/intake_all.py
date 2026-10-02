"""Run `intake` end to end (keeping every suggestion) on every test file and report only
whether a valid record came out and how long it took. Contents are not printed, so the
holdout files stay unseen until the final exam.

    python tools/intake_all.py            records go to output/intake/
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testdata"))

from analyst.intake import build_record, load_record, open_table, save_record  # noqa: E402
from truth import load_expected, path_of  # noqa: E402


def files() -> list[tuple[str, Path]]:
    out = [(c["split"], path_of(c)) for c in load_expected(include_real=True)]
    manual = ROOT / "external" / "manual"
    out += [("owner", p) for p in sorted(manual.glob("*")) if p.is_file()] if manual.exists() else []
    return out


def main() -> int:
    failed = 0
    for split, path in files():
        if not path.exists():
            print(f"skip  {split:8s} {path.name} (not downloaded)")
            continue
        t = time.time()
        try:
            record = build_record(path)
            load_record(save_record(record))          # the saved file is valid on its own
            open_table(record)                         # and reopens the same data
            print(f"ok    {split:8s} {path.name:40s} {time.time() - t:6.1f}s")
        except Exception as exc:                       # report every failure, keep going
            failed += 1
            print(f"FAIL  {split:8s} {path.name:40s} {type(exc).__name__}: {exc}")
    print(f"\n{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
