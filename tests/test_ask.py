"""Step 5: asking the person. Pins the order of fixed questions, follow-ups only for raised
flags, defaults kept and marked when unanswered, and the goal -> question-type mapping."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testdata"))

import json  # noqa: E402

from analyst.__main__ import main  # noqa: E402
from analyst.ask import CAUSAL_WARNING, Question, ask_in_terminal, classify_goal, from_answers, interview  # noqa: E402
from analyst.columns import profile_columns  # noqa: E402
from analyst.meaning import label_columns  # noqa: E402
from analyst.read import read_file  # noqa: E402
from analyst.table import describe_table  # noqa: E402
from truth import load_expected, path_of  # noqa: E402

DEV = [c for c in load_expected(include_real=False) if c["split"] == "dev"]
FOLLOWUP_FOR_FLAG = {
    "ambiguous_date_format": "date_order:", "confirm_ordinal_order": "order:", "missing_sentinel": "missing:",
    "numeric_coded_category": "codes:", "mixed_formats": "formats:", "numbers_as_text": "text_numbers:",
    "leakage_suspect": "leakage", "wide_layout": "reshape", "duplicate_rows": "duplicates",
    "irregular_time_gaps": "gaps", "totals_row": "totals", "multiple_tables": "tables",
    "multiple_sheets": "sheet", "section_rows": "sections", "multirow_header": "headers",
}


def _understand(path):
    res = read_file(path)
    cols = profile_columns(res)
    label_columns(res, cols)
    return res, cols, describe_table(res, cols)


@pytest.mark.parametrize("exp", DEV, ids=[c["name"] for c in DEV])
def test_fixed_questions_first_and_follow_ups_only_for_raised_flags(exp):
    res, cols, info = _understand(path_of(exp))
    answers = interview(res, cols, info, from_answers({"goal": "summarise the data"}))
    ids = [a["id"] for a in answers.asked]
    assert ids[:2] == ["goal", "analysis_type"] and "grain" in ids and "population" in ids
    flags = set(res.flags) | info.flags | set().union(*(c.flags for c in cols))
    followups = {i.split(":")[0] + (":" if ":" in i else "") for i in answers.followups
                 if i not in ("outcome_means", "codebook")}      # always asked (and optional), not raised by a flag
    assert followups == {FOLLOWUP_FOR_FLAG[f] for f in flags if f in FOLLOWUP_FOR_FLAG}
    assert ("pii" in ids) == any((c.semantic or "").startswith("pii_") for c in cols)


def test_unanswered_questions_keep_defaults_and_are_marked():
    exp = next(c for c in DEV if c["name"].startswith("12_"))   # ambiguous dates
    res, cols, info = _understand(path_of(exp))
    answers = interview(res, cols, info, from_answers({"goal": "how many transactions per merchant"}))
    assert answers.analysis_type == "descriptive"
    assert answers.followups["date_order:txn_date"] == "day first"
    assert "date_order:txn_date" in answers.not_confirmed and "goal" not in answers.not_confirmed


def test_answers_are_applied_and_short_answers_match_options():
    exp = next(c for c in DEV if c["name"].startswith("18_"))   # A/B experiment, two strong targets
    res, cols, info = _understand(path_of(exp))
    answers = interview(res, cols, info, from_answers(
        {"goal": "Does the treatment increase conversion?", "target": "revenue", "population": "s", "grain": "y"}))
    assert answers.analysis_type == "causal" and answers.causal_warning is None   # an experiment can answer it
    assert answers.target == "revenue" and answers.population == "sample" and answers.grain_confirmed == "yes"


def test_causal_question_without_an_experiment_gets_the_warning():
    exp = next(c for c in DEV if c["name"].startswith("01_"))
    res, cols, info = _understand(path_of(exp))
    answers = interview(res, cols, info, from_answers({"goal": "Does premium membership cause less churn?"}))
    assert answers.analysis_type == "causal" and answers.causal_warning == CAUSAL_WARNING


def test_predictive_goal_asks_for_the_target_with_the_suggestion_first():
    exp = next(c for c in DEV if c["name"].startswith("19_"))
    res, cols, info = _understand(path_of(exp))
    answers = interview(res, cols, info, from_answers({"goal": "predict which loans will default"}))
    q = next(a for a in answers.asked if a["id"] == "target")
    assert q["answer"] == "defaulted" and "leakage" in answers.followups


def test_a_reply_that_fits_no_option_keeps_the_default_and_is_not_confirmed():
    exp = next(c for c in DEV if c["name"].startswith("01_"))
    res, cols, info = _understand(path_of(exp))
    answers = interview(res, cols, info, from_answers({"goal": "summarise", "population": "banana"}))
    q = next(a for a in answers.asked if a["id"] == "population")
    assert q["answer"] == answers.population == "not sure"
    assert q["reply"] == "banana" and not q["confirmed"] and "population" in answers.not_confirmed


def test_terminal_asks_again_until_the_reply_is_clear(monkeypatch, capsys):
    replies = iter(["banana", "SAM"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))
    q = Question("population", "All of them or a sample?", "why", options=["all", "sample", "not sure"], default="not sure")
    assert ask_in_terminal(q) == "SAM"
    assert "can't use that" in capsys.readouterr().out
    replies = iter(["low < high", "low < medium < high"])          # free text is checked too
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))
    q = Question("order:x", "Order?", "why", check=lambda r: r.count("<") == 2)
    assert ask_in_terminal(q) == "low < medium < high"


def test_command_line_with_saved_answers(tmp_path):
    exp = next(c for c in DEV if c["name"].startswith("19_"))
    saved = tmp_path / "a.json"
    saved.write_text(json.dumps({"goal": "predict default", "target": "defaulted"}), encoding="utf-8")
    out = tmp_path / "out.json"
    assert main(["ask", str(path_of(exp)), "--answers", str(saved), "--save", str(out)]) == 0
    got = json.loads(out.read_text(encoding="utf-8"))
    assert got["analysis_type"] == "predictive" and got["target"] == "defaulted"


# Written by me, so it proves less than DABench (see DONE.md); it is the only test of the
# prescriptive and causal types and of Hinglish.
MY_GOALS = [
    ("What were total sales by region last year?", "descriptive"),
    ("Show me the distribution of loan amounts", "descriptive"),
    ("How many customers do we have in each city?", "descriptive"),
    ("kitne orders har mahine aate hain", "descriptive"),
    ("Why did returns go up in October?", "diagnostic"),
    ("Compare satisfaction between departments", "diagnostic"),
    ("Which factors are associated with late delivery?", "diagnostic"),
    ("sales kyun gir rahi hai", "diagnostic"),
    ("Predict which customers will churn next month", "predictive"),
    ("Forecast demand for the next quarter", "predictive"),
    ("Estimate the price of a house from its size", "predictive"),
    ("agle mahine kitni sales hogi", "predictive"),
    ("What should we do to reduce returns?", "prescriptive"),
    ("Recommend the best discount level", "prescriptive"),
    ("How can we increase repeat purchases?", "prescriptive"),
    ("returns kaise kam kare", "prescriptive"),
    ("Does the new checkout page cause more purchases?", "causal"),
    ("What is the effect of the training programme on productivity?", "causal"),
    ("Does advertising lead to more signups?", "causal"),
    ("discount ki wajah se sales badhi kya", "causal"),
]


@pytest.mark.parametrize("goal,want", MY_GOALS)
def test_my_goal_examples(goal, want):
    assert classify_goal(goal)[0] == want
