"""Part 7 (report): every number traced to a part's record, no cause words outside a randomised experiment,
every caution in the first section, a report without an outcome, and one offline HTML file."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from analyst import report as rp

ROOT = Path(__file__).parents[1]
CLAIMS = ("finding", "model", "drivers", "held")


def _key(folder, name):
    return json.loads((ROOT / "testdata" / folder / "expected" / f"{name}.json").read_text(encoding="utf-8"))


def _report(folder, name):
    k = _key(folder, name)
    return rp.report(ROOT / "testdata" / folder / "files" / k["file"], answers=k["answers"])


@pytest.fixture(scope="module")
def weak():
    return _report("review", "r05_weak_group")


@pytest.fixture(scope="module")
def noise():
    return _report("review", "r03_noise")


def _items(rep, title=None):
    return [it for s in rep.sections if title in (None, s["title"]) for it in s["items"]]


def test_every_number_comes_from_a_record(weak, noise):
    assert rp.untraced(weak) == [] and rp.untraced(noise) == []


def test_a_number_that_is_not_in_the_record_is_caught(weak):
    item = next(it for it in _items(weak, "Can it be predicted") if it["sources"])
    src = item["sources"][-1]
    src["shown"] = src["shown"] + "0"                              # as if the report had misquoted the record
    assert rp.untraced(weak)
    src["shown"] = src["shown"][:-1]
    item["text"] = item["text"] + " Also 42 more."                 # a number with no source at all
    assert any("no source" in b for b in rp.untraced(weak))
    item["text"] = item["text"][: -len(" Also 42 more.")]
    assert rp.untraced(weak) == []


def test_every_caution_about_the_model_is_in_its_section(weak, noise):
    """The analysis leads; when a model was made (the command line), its checks sit in 'Can you trust it'."""
    for rep in (weak, noise):
        flagged = [c["title"] for c in rep.records["review"]["checks"] if c["level"] in ("caution", "problem")]
        trust = " ".join(it["text"] for it in _items(rep, "Can you trust it"))
        assert flagged and all(t in trust for t in flagged)
        assert rep.sections[0]["title"] == "Summary" and rep.verdict is None


def test_no_cause_words_in_claims_outside_an_experiment(weak, noise):
    for rep in (weak, noise):
        assert not rep.records["exploration"]["goal"]["randomised"]
        claims = [it["text"] for it in _items(rep) if it["kind"] in CLAIMS]
        assert claims and not [t for t in claims if rp.CAUSE.search(t)]


def test_a_randomised_experiment_may_say_caused():
    k = _key("explore", "d06_experiment")
    rep = rp.report(ROOT / "testdata" / "explore" / "files" / k["file"], answers=k["answers"])
    assert rep.records["exploration"]["goal"]["randomised"] and rp.untraced(rep) == []
    assert any("caused" in it["text"] for it in _items(rep, "Other links in the data"))


def test_without_an_outcome_the_report_says_so():
    rep = rp.report(ROOT / "testdata" / "clean" / "files" / "c04_categories.csv", answers={})
    titles = [s["title"] for s in rep.sections]
    assert "Can you trust it" not in titles and "Can it be predicted" not in titles and rep.verdict is None
    assert titles[0] == "The answer" and rp.untraced(rep) == []


def test_one_offline_html_file_and_markdown(weak, tmp_path):
    html_path, md_path = rp.save_report(weak, tmp_path)
    page = html_path.read_text(encoding="utf-8")
    assert not re.search(r'(src|href)\s*=\s*"(https?:)?//', page) and "<script" not in page
    for s in weak.sections:
        assert s["title"] in page and f"## {s['title']}" in md_path.read_text(encoding="utf-8")
    assert "Kochi" in page


def test_the_report_command_writes_both_files(tmp_path, capsys):
    from analyst.__main__ import main
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"}))
    code = main(["report", str(ROOT / "testdata" / "review" / "files" / "r09_few_rows.csv"), "--answers", str(answers),
                 "--out", str(tmp_path / "out")])
    said = capsys.readouterr().out
    assert code == 0 and "Your question: Predict y" in said
    assert len(list((tmp_path / "out").rglob("report.html"))) == 1 and len(list((tmp_path / "out").rglob("report.md"))) == 1


def test_rupee_signs_never_crash_a_command_into_a_pipe():
    """The property report printed 'Rs' amounts with the rupee sign into a pipe whose encoding was cp1252: crash."""
    import os
    import subprocess
    import sys
    code = "from analyst.__main__ import _safe_output; _safe_output(); print('\u20b9 30.64 L')"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    before = subprocess.run([sys.executable, "-c", "print('\u20b9 30.64 L')"], capture_output=True, env=env, cwd=ROOT)
    assert before.returncode != 0                                     # the crash, as it was
    after = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, cwd=ROOT)
    assert after.returncode == 0 and after.stdout.decode("utf-8").strip() == "₹ 30.64 L"


def test_a_column_that_gives_the_answer_away_is_not_the_answer(tmp_path):
    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(3)
    area = rng.uniform(500, 3000, 600)
    per_sqft = rng.uniform(4000, 9000, 600)
    pd.DataFrame({"area": area.round(0), "rooms": rng.integers(1, 5, 600), "price_per_sqft": per_sqft.round(0),
                  "amount": (area * per_sqft).round(-3)}).to_csv(tmp_path / "flats.csv", index=False)
    rep = rp.report(tmp_path / "flats.csv", answers={"goal": "Predict amount", "target": "amount",
                                                     "analysis_type": "predictive", "pii": "keep"})
    leaks = rp._leaks(rep.records)                       # Part 4 leaves out one of the pair that multiplies to it
    assert leaks and leaks <= {"area", "price_per_sqft"}
    answer = [it for it in _items(rep, "Summary") if it["kind"] in ("finding", "summary")]
    assert not [it for it in answer for col in leaks if col.replace("_", " ") in it["text"].lower()]
    assert rp.untraced(rep) == []
    said = " ".join(it["text"] for it in _items(rep, "What to do"))           # said once, where the reader acts
    assert "give the answer away" in said


def test_removed_repeats_and_money_in_lakh():
    rep = rp.report(ROOT / "testdata" / "clean" / "files" / "c08_duplicates_whitespace.csv", answers={"duplicates": "yes"})
    assert any("4 repeated rows were removed" in it["text"] for it in _items(rep, "What was done to it"))
    assert rp.untraced(rep) == []
    assert rp.money(3064000) == "₹30.64 L" and rp.money(18937468) == "₹1.89 Cr"
    from analyst.explore import num
    assert num(51500000, "INR") == "₹5.15 Cr" and num(2580000, "INR") == "₹25.80 L" and num(950, "INR") == "₹950"
