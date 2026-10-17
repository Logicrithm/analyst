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
    item = _items(weak, "The model")[1]
    src = item["sources"][-1]
    src["shown"] = src["shown"] + "0"                              # as if the report had misquoted the record
    assert rp.untraced(weak)
    src["shown"] = src["shown"][:-1]
    item["text"] = item["text"] + " Also 42 more."                 # a number with no source at all
    assert any("no source" in b for b in rp.untraced(weak))
    item["text"] = item["text"][: -len(" Also 42 more.")]
    assert rp.untraced(weak) == []


def test_every_caution_is_in_the_answer(weak, noise):
    for rep in (weak, noise):
        flagged = [c["title"] for c in rep.records["review"]["checks"] if c["level"] in ("caution", "problem")]
        first = " ".join(it["text"] for it in _items(rep, "The answer"))
        assert flagged and all(t in first for t in flagged)
    assert "not clearly better than guessing" in " ".join(it["text"] for it in _items(noise, "The answer"))


def test_no_cause_words_in_claims_outside_an_experiment(weak, noise):
    for rep in (weak, noise):
        assert not rep.records["exploration"]["goal"]["randomised"]
        claims = [it["text"] for it in _items(rep) if it["kind"] in CLAIMS]
        assert claims and not [t for t in claims if rp.CAUSE.search(t)]


def test_a_randomised_experiment_may_say_caused():
    k = _key("explore", "d06_experiment")
    rep = rp.report(ROOT / "testdata" / "explore" / "files" / k["file"], answers=k["answers"])
    assert rep.records["exploration"]["goal"]["randomised"] and rp.untraced(rep) == []
    assert any("caused" in it["text"] for it in _items(rep, "What goes with what"))


def test_without_an_outcome_the_report_says_so():
    rep = rp.report(ROOT / "testdata" / "clean" / "files" / "c04_categories.csv", answers={})
    titles = [s["title"] for s in rep.sections]
    assert "Can you trust it" not in titles and rep.verdict is None
    assert "No outcome was chosen" in _items(rep, "The model")[0]["text"] and rp.untraced(rep) == []


def test_one_offline_html_file_and_markdown(weak, tmp_path):
    html_path, md_path = rp.save_report(weak, tmp_path)
    page = html_path.read_text(encoding="utf-8")
    assert not re.search(r'(src|href)\s*=\s*"(https?:)?//', page) and "<script" not in page
    for s in weak.sections:
        assert s["title"] in page and f"## {s['title']}" in md_path.read_text(encoding="utf-8")
    assert "Use with care" in page and "Kochi" in page


def test_the_report_command_writes_both_files(tmp_path, capsys):
    from analyst.__main__ import main
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"}))
    code = main(["report", str(ROOT / "testdata" / "review" / "files" / "r09_few_rows.csv"), "--answers", str(answers),
                 "--out", str(tmp_path / "out")])
    said = capsys.readouterr().out
    assert code == 0 and "Can you trust it: use with care" in said
    assert len(list((tmp_path / "out").rglob("report.html"))) == 1 and len(list((tmp_path / "out").rglob("report.md"))) == 1
