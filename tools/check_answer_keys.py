"""Test the tests: change one answer key at a time on purpose; the test suite must fail each time.

    python tools/check_answer_keys.py

If a deliberately wrong answer key passes, the tests can't tell a right answer
key from a wrong one, and every score graded against them means nothing.
Each key is restored afterwards, even if the run is interrupted.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "testdata" / "expected"

MUTATIONS = [
    ("27_late_surprises.csv.json", lambda e: e["late_rows"].update(first_non_ascii_row=e["late_rows"]["first_non_ascii_row"] + 1)),
    ("28_lookalikes.csv.json", lambda e: e["columns"][1].update(missing_tokens=["NA"])),
    ("32_duplicate_rows.csv.json", lambda e: e.update(duplicate_rows=3)),
    ("23_quoted_newlines.csv.json", lambda e: e["table"].update(n_rows=31)),
    ("10_numeric_codes.csv.json", lambda e: e.update(key=["pincode"])),
    ("12_ambiguous_dates.csv.json", lambda e: e["columns"][1].update(date_format="%Y-%m-%d")),
]


def main():
    all_caught = True
    for fname, mutate in MUTATIONS:
        p = E / fname
        original = p.read_text(encoding="utf-8")
        e = json.loads(original)
        mutate(e)
        try:
            p.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-x",
                                "tests/test_cases.py", "--deselect", "tests/test_cases.py::test_build_is_deterministic"],
                               cwd=ROOT, capture_output=True, text=True)
        finally:
            p.write_text(original, encoding="utf-8")
        caught = r.returncode != 0
        all_caught &= caught
        print(f"{fname:32s} wrong answer caught: {caught}")
    sys.exit(0 if all_caught else 1)


if __name__ == "__main__":
    main()
