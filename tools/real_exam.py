"""The real-data exam: does a whole report get the answer an expert would give, on data it was not built on?

    python tools/real_exam.py              # downloads what is missing into external/real_exam/, runs every file
    python tools/real_exam.py diamonds     # just one

Each file has a few facts that any analyst who has worked with it agrees on, checked against the report's own
records (the same numbers the report prints). They test judgement, not plumbing: a raw comparison that misleads
(colour J diamonds look dearer, but at the same carat they are cheaper), a gap that comes from another column
(Japanese cars look 14 mpg better, far less at the same weight), the right thing named first.

Our own test files are written by the same hands that write the code, so they can share its blind spots. These
files were not: add one whenever a new kind of data shows a mistake, with the fact the report got wrong.
"""
from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FOLDER = ROOT / "external" / "real_exam"
SEABORN = "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/{}.csv"


def _effect(D, column, level):
    return next((e for e in D["effects"] if e.get("column") == column and e.get("level") == level), None)


def _group(D, name):
    return next((r for r in (D.get("groups") or {}).get("rows", []) if r["group"] == name), None)


def _top(D, n=2):
    return [e["column"] for e in D["explained"][:n]]


EXAM = {
    "diamonds": {
        "url": SEABORN.format("diamonds"), "answers": {"goal": "What drives the price of a diamond?", "target": "price"},
        "facts": [
            ("carat (or its dimensions) explains price best", lambda R: _top(R["drivers"], 1)[0] in ("carat", "x", "y", "z")),
            ("colour J looks dearer than G in a raw comparison", lambda R: _effect(R["drivers"], "color", "J")["raw"] > 0),
            ("but at the same size colour J is cheaper than G", lambda R: _effect(R["drivers"], "color", "J")["fair"] < -15),
            ("and the report flags that raw gap as misleading", lambda R: _effect(R["drivers"], "color", "J")["misleading"]),
            ("at the same size the best colour D is dearer than G", lambda R: _effect(R["drivers"], "color", "D")["fair"] > 5),
            ("at the same size the best cut beats Fair", lambda R: (_effect(R["drivers"], "cut", "Fair") or {"fair": 0})["fair"] < -5),
            ("the model clearly beats the best simple rule", lambda R: R["model"]["test"]["pct"]["value"] < R["model"]["rule"]["test"]["pct"]),
        ]},
    "titanic": {
        "url": SEABORN.format("titanic"), "answers": {"goal": "Who survived the Titanic?", "target": "survived"},
        "facts": [
            ("being a woman or a man is what matters most", lambda R: _top(R["drivers"], 1)[0] in ("who", "sex", "adult_male")),
            ("women survived far more than men, other columns held equal", lambda R: (_group(R["drivers"], "woman") or {"fair": 0})["fair"] > 30),
            ("first class beats third class among the same kind of passenger", lambda R: _effect(R["drivers"], "class", "First")["clear"]
             and _effect(R["drivers"], "class", "First")["fair"] > 0),
            ("'alive' (the outcome written again) is not used", lambda R: "alive" not in [e["column"] for e in R["drivers"]["explained"]]),
            ("repeated columns are noticed (embark_town / embarked)", lambda R: any({r["column"], r["said_by"]} == {"embark_town", "embarked"}
                                                                             for r in R["drivers"]["redundant"])),
        ]},
    "mpg": {
        "url": SEABORN.format("mpg"), "answers": {"goal": "What goes with fuel economy (mpg)?", "target": "mpg"},
        "facts": [
            ("weight or engine size is named first", lambda R: _top(R["drivers"], 1)[0] in ("weight", "displacement", "horsepower", "cylinders")),
            ("Japanese cars look about 14 mpg better in a raw comparison, far less at the same weight and engine",
             lambda R: 0 < (_group(R["drivers"], "japan") or {"fair": 99})["fair"] < 7),
        ]},
    "penguins": {
        "url": SEABORN.format("penguins"), "answers": {"goal": "What goes with a penguin's body mass?", "target": "body_mass_g"},
        "facts": [
            ("species or flipper length is named first", lambda R: _top(R["drivers"], 1)[0] in ("species", "flipper_length_mm")),
            ("males are heavier than females of the same species", lambda R: _effect(R["drivers"], "sex", "MALE")["fair"] > 200),
            ("the island gap is the species gap: not clear on its own", lambda R: not _effect(R["drivers"], "island", "Dream")["clear"]),
        ]},
    "tips": {
        "url": SEABORN.format("tips"), "answers": {"goal": "What goes with the size of the tip?", "target": "tip"},
        "facts": [
            ("the bill is named first", lambda R: _top(R["drivers"], 1)[0] == "total_bill"),
            ("with so few rows the report does not oversell the model",
             lambda R: R["review"]["verdict"] != "ready to use" or R["model"]["rule"] is not None),
        ]},
    "house_prices": {
        "url": None, "path": ROOT / "output" / "uploads" / "house_prices.csv",
        "answers": {"goal": "What drives the price of a flat?", "target": "Amount(in rupees)"},
        "facts": [
            ("size and location are what matter", lambda R: R["drivers"]["main"] == "location"
             and "area" in R["drivers"]["size"]),
            ("Mumbai is the dearest city per sqft", lambda R: R["drivers"]["groups"]["highest"] == "mumbai"),
            ("broken rows (₹1,400 Cr flats, billion-sqft areas) are left out", lambda R: R["screen"]["left_out"] > 20),
            ("carpet and super area are noticed as two definitions", lambda R: R["screen"]["pairs"] != []),
            ("new flats look ~18% dearer, but not at the same city and size",
             lambda R: _effect(R["drivers"], "transaction", "New Property")["misleading"]),
            ("the price-per-sqft column is held out as a leak", lambda R: "price_in_rupees" in __import__("analyst.report",
                                                                    fromlist=["x"])._leaks(R)),
            ("the model explains most of the price on unseen rows (R squared over 0.6)",
             lambda R: R["model"]["test"]["r2"]["value"] > 0.6),
        ]},
}


def fetch(name, spec) -> Path | None:
    if spec.get("path"):
        return spec["path"] if Path(spec["path"]).exists() else None
    path = FOLDER / f"{name}.csv"
    if not path.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(spec["url"], timeout=60) as r:
                path.write_bytes(r.read())
        except OSError as exc:
            print(f"  {name}: could not download ({exc})")
            return None
    return path


def run(names) -> int:
    from analyst.report import report, untraced
    passed = total = 0
    for name in names:
        spec = EXAM[name]
        path = fetch(name, spec)
        if path is None:
            print(f"{name}: skipped (no file)")
            continue
        start = time.time()
        rep = report(path, answers={**spec["answers"], "pii": "keep"})
        R = rep.records
        bad = untraced(rep)
        print(f"{name} ({time.time() - start:.0f}s)")
        for said, check in spec["facts"] + [("every number in the report comes from a record", lambda R: not bad)]:
            try:
                ok = bool(check(R))
            except (KeyError, TypeError, IndexError, StopIteration) as exc:
                ok, said = False, f"{said} [missing: {type(exc).__name__}]"
            passed, total = passed + ok, total + 1
            print(f"  {'pass' if ok else 'FAIL'}  {said}")
    print(f"\n{passed} of {total} facts right")
    return 0 if passed == total else 1


if __name__ == "__main__":
    asked = sys.argv[1:] or list(EXAM)
    sys.exit(run([n for n in asked if n in EXAM]))
