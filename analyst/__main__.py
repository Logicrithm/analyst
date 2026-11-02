"""Command line.

    python -m analyst intake <file>                    Part 1 end to end; asks in the terminal, saves the record
    python -m analyst intake <file> --answers a.json   answers from a saved file (missing ones keep the suggestion)
    python -m analyst intake <file> --defaults         ask nothing, keep every suggestion (all "not confirmed")
    python -m analyst ask <file> [--answers a.json] [--save out.json]   Step 5 alone
    python -m analyst clean <file>                     Parts 1 and 2: asks, cleans, writes output/clean/<file>/
    python -m analyst clean <file> --defaults          ask nothing: Part 1's suggestions, no judgement fixes
    python -m analyst model <file>                     Parts 1, 2, 4 and 5: asks, cleans, makes features, picks and
                                                       tests a model; writes model.joblib, model.json, predictions.csv
    python -m analyst features <file>                  Parts 1, 2 and 4: asks, cleans, makes features; writes
                                                       features.parquet, recipe.json and features.json
    python -m analyst explore <file>                   Parts 1-3: asks, cleans, explores; prints the findings and
                                                       writes exploration.json next to the cleaned files
    python -m analyst review <file>                    Parts 1-6: everything above, then checks the model before
                                                       anyone trusts it; prints the verdict, writes review.json
    python -m analyst report <file>                    Parts 1-7: everything, then one report: report.html (offline,
                                                       prints well) and report.md, next to the cleaned files

Records go to output/intake/ (cleanings to output/clean/) inside the project folder unless --out says otherwise.
Nothing leaves this computer.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ask import ask_in_terminal, from_answers, interview
from .intake import IntakeError, build_record, save_record


def _asker(args):
    if args.answers:
        return from_answers(json.loads(Path(args.answers).read_text(encoding="utf-8")))
    if getattr(args, "defaults", False):
        return from_answers({})
    print("A few questions the data cannot answer. Press Enter to keep the suggestion in [brackets].")
    return ask_in_terminal


def _intake(args) -> int:
    try:
        record = build_record(args.file, sheet=args.sheet, ask=_asker(args))
    except IntakeError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    out = save_record(record, args.out)
    d, p = record["dataset"], record["person"]
    print(f"\n{record['file']['name']}: {d['n_rows']:,} rows x {d['n_columns']} columns; {d['grain']}; {d['kind']}")
    print(f"Question type: {p['analysis_type']}" + (f"; target: {p['target']}" if p["target"] else ""))
    if p["causal_warning"]:
        print("Note: " + p["causal_warning"])
    print(f"Warnings: {len(record['warnings'])}; kept without your confirmation: {len(record['open_questions'])}")
    print(f"Saved {out}")
    return 0


def _ask(args) -> int:
    from .intake import _understand
    try:
        res, cols, info = _understand(Path(args.file), args.sheet)
    except IntakeError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    answers = interview(res, cols, info, _asker(args))
    print(f"\nQuestion type: {answers.analysis_type}" + (f"; target: {answers.target}" if answers.target else ""))
    if answers.causal_warning:
        print("Note: " + answers.causal_warning)
    if answers.not_confirmed:
        print("Kept the suggestion (not confirmed by you): " + ", ".join(answers.not_confirmed))
    if args.save:
        Path(args.save).write_text(json.dumps(answers.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved to {args.save}")
    return 0


def _clean(args) -> int:
    from .clean_ask import clean_with_person
    from .clean_output import save_cleaning
    try:
        cleaned = clean_with_person(args.file, _asker(args), sheet=args.sheet)
    except (IntakeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    folder = save_cleaning(cleaned, args.out)
    applied = sum(p["applied"] for p in cleaned.proposals)
    unasked = sum(not a["confirmed"] for a in cleaned.asked)
    print()
    print(f"{cleaned.intake['file']['name']}: {len(cleaned.frame):,} rows x {len(cleaned.frame.columns)} columns "
          f"after cleaning; {len(cleaned.changes):,} cells changed (each in changes.csv)")
    print(f"Fixes proposed: {len(cleaned.proposals)}, applied with your yes: {applied}"
          + (f"; {unasked} question(s) left at 'no' without your answer" if unasked else ""))
    outliers = sum(f["flag"] == "outlier" for f in cleaned.flags)
    if outliers:
        print(f"Unusual values flagged (not changed): {outliers}")
    print(f"Saved in {folder}")
    return 0


def _explore(args) -> int:
    from .clean_ask import clean_with_person
    from .clean_output import save_cleaning
    from .explore import explore_cleaned
    from .explore_output import save_exploration
    try:
        cleaned = clean_with_person(args.file, _asker(args), sheet=args.sheet)
    except (IntakeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    explored = explore_cleaned(cleaned)
    folder = save_cleaning(cleaned, args.out)
    path = save_exploration(explored, folder)
    g = explored.goal
    reported = [f for f in explored.findings if f["reported"]]
    print()
    print(f"Goal: {g['text'] or '(none given)'} ({g['type']}" + (f", target {g['target']}" if g["target"] else "") + ")")
    if explored.split:
        s = explored.split
        print(f"Explored {s['explored_rows']:,} rows; {s['held_out_rows']:,} kept unseen for testing a model ({s['method']}).")
    if g.get("not_randomised"):
        print("Note: " + g["not_randomised"])
    print(f"{explored.tests} comparisons run; {len(reported)} clear enough to report (false discovery rate 5%).")
    print()
    for f in reported:
        print(" *", f["summary"])
        for n in f["notes"]:
            print("     note:", n)
    held = [f for f in explored.findings if not f["reported"] and f["about_goal"]]
    if held:
        print()
        print("About your goal, but not reported:")
        for f in held:
            print(" -", f["summary"])
            print("     why not:", f["why_not"])
    print()
    print(f"Saved {path}")
    return 0


def _features(args) -> int:
    from .clean_ask import clean_with_person
    from .clean_output import save_cleaning
    from .features import features_cleaned
    from .features_output import save_features
    try:
        cleaned = clean_with_person(args.file, _asker(args), sheet=args.sheet)
    except (IntakeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    f = features_cleaned(cleaned)
    folder = save_cleaning(cleaned, args.out)
    save_features(f, folder)
    print()
    print(f"{len(f.table):,} rows -> {f.table.shape[1]} features" + (f"; target {f.target_name}" if f.target_name else ""))
    if f.split:
        print(f"Fitted on {len(f.train):,} training rows; {len(f.test):,} kept unseen ({f.split['method']}).")
    for item in f.plan:
        mark = {"feature": "+", "target": "=", "left out": "-"}[item["use"]]
        print(f" {mark} {item['column']}: {item['why']}")
    for n in f.notes:
        print("Note: " + n)
    print(f"Saved in {folder}")
    return 0


def _model(args) -> int:
    from .clean_ask import clean_with_person
    from .clean_output import save_cleaning
    from .features import features_cleaned
    from .features_output import save_features
    from .model import model_featured, save_model
    try:
        cleaned = clean_with_person(args.file, _asker(args), sheet=args.sheet)
        f = features_cleaned(cleaned)
        m = model_featured(f)
    except (IntakeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    folder = save_cleaning(cleaned, args.out)
    save_features(f, folder)
    save_model(m, folder)
    print()
    print(m.headline)
    print("Compared on training rows only (cross-validation); the held-out rows were scored once, at the end:")
    for c in m.candidates:
        mark = "*" if c["name"] == m.chosen else " "
        print(f" {mark} {c['name']}: {c['score']:.4g}")
    if m.importance:
        print("What drives it: " + ", ".join(f"{i['column']} {i['share']:.0%}" for i in m.importance if i["clear"]))
    for n in m.notes:
        print("Note: " + n)
    print(f"Saved in {folder}")
    return 0


def _review(args) -> int:
    from .clean_ask import clean_with_person
    from .clean_output import save_cleaning
    from .explore import explore_cleaned
    from .explore_output import save_exploration
    from .features import features_cleaned
    from .features_output import save_features
    from .model import model_featured, save_model
    from .review import review_modelled, save_review
    try:
        cleaned = clean_with_person(args.file, _asker(args), sheet=args.sheet)
        explored = explore_cleaned(cleaned)
        f = features_cleaned(cleaned)
        m = model_featured(f)
    except (IntakeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    r = review_modelled(m, explored)
    folder = save_cleaning(cleaned, args.out)
    save_exploration(explored, folder)
    save_features(f, folder)
    save_model(m, folder)
    path = save_review(r, folder)
    print()
    print(m.headline)
    print()
    print(f"Review: {r.verdict.upper()}. {r.headline}")
    mark = {"problem": "!!", "caution": " !", "note": " i", "pass": " +"}
    for c in r.checks:
        print(f" {mark[c['level']]} {c['title']}: {c['says']}")
    print(f"Saved {path}")
    return 0


def _report(args) -> int:
    from .clean_ask import clean_with_person
    from .clean_output import save_cleaning
    from .explore import explore_cleaned
    from .features import features_cleaned
    from .model import model_featured
    from .report import build_report, records_of, save_report
    from .review import review_modelled
    try:
        cleaned = clean_with_person(args.file, _asker(args), sheet=args.sheet)
    except (IntakeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    explored, featured = explore_cleaned(cleaned), features_cleaned(cleaned)
    modelled = reviewed = missing = None
    if featured.target is not None:
        try:
            modelled = model_featured(featured)
            reviewed = review_modelled(modelled, explored)
        except ValueError as exc:
            missing = f"No model: {exc}"
    rep = build_report(records_of(cleaned, explored, featured, modelled, reviewed, missing))
    folder = save_cleaning(cleaned, args.out)
    paths = save_report(rep, folder)
    print()
    goal = rep.records["intake"]["person"].get("goal")
    if goal and not any(it["text"].startswith("Your question") for it in rep.sections[0]["items"]):
        print(f" - Your question: {goal}")
    for item in rep.sections[0]["items"]:
        print(" - " + item["text"][:1].upper() + item["text"][1:])
    print()
    print(f"Saved {paths[0]} and {paths[1].name}")
    return 0


def _safe_output():
    """Rupee signs and Hindi must never crash a command: into a pipe or a file, write UTF-8; on an old console code
    page, show a '?' rather than fail."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):       # not a normal text stream (a test's capture): leave it
            pass


def main(argv=None) -> int:
    _safe_output()
    parser = argparse.ArgumentParser(prog="python -m analyst")
    sub = parser.add_subparsers(dest="command", required=True)
    p_in = sub.add_parser("intake", help="Part 1 end to end: one intake record for a file")
    p_in.add_argument("file")
    p_in.add_argument("--sheet")
    how = p_in.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}")
    how.add_argument("--defaults", action="store_true", help="ask nothing; keep every suggestion")
    p_in.add_argument("--out", help="where to write the record (default: output/intake/)")
    p_ask = sub.add_parser("ask", help="Step 5 alone: ask the person what the data cannot show")
    p_ask.add_argument("file")
    p_ask.add_argument("--sheet")
    p_ask.add_argument("--answers", help="JSON file of {question id: answer}")
    p_ask.add_argument("--save", help="write the questions and answers here as JSON")
    p_cl = sub.add_parser("clean", help="Parts 1 and 2: intake, cleaning, questions, and the cleaned files")
    p_cl.add_argument("file")
    p_cl.add_argument("--sheet")
    how = p_cl.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}, for Part 1 and cleaning questions")
    how.add_argument("--defaults", action="store_true", help="ask nothing; no judgement fix is applied")
    p_cl.add_argument("--out", help="folder to write into (default: output/clean/)")
    p_ex = sub.add_parser("explore", help="Parts 1-3: intake, cleaning and exploration, with the findings")
    p_ex.add_argument("file")
    p_ex.add_argument("--sheet")
    how = p_ex.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}")
    how.add_argument("--defaults", action="store_true", help="ask nothing; no judgement fix is applied")
    p_ex.add_argument("--out", help="folder to write into (default: output/clean/)")
    p_ft = sub.add_parser("features", help="Parts 1, 2 and 4: intake, cleaning and features, with the recipe")
    p_ft.add_argument("file")
    p_ft.add_argument("--sheet")
    how = p_ft.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}")
    how.add_argument("--defaults", action="store_true", help="ask nothing; no judgement fix is applied")
    p_ft.add_argument("--out", help="folder to write into (default: output/clean/)")
    p_md = sub.add_parser("model", help="Parts 1, 2, 4 and 5: intake, cleaning, features and a tested model")
    p_md.add_argument("file")
    p_md.add_argument("--sheet")
    how = p_md.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}")
    how.add_argument("--defaults", action="store_true", help="ask nothing; no judgement fix is applied")
    p_md.add_argument("--out", help="folder to write into (default: output/clean/)")
    p_rv = sub.add_parser("review", help="Parts 1-6: everything, then a review of the model with a verdict")
    p_rv.add_argument("file")
    p_rv.add_argument("--sheet")
    how = p_rv.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}")
    how.add_argument("--defaults", action="store_true", help="ask nothing; no judgement fix is applied")
    p_rv.add_argument("--out", help="folder to write into (default: output/clean/)")
    p_rp = sub.add_parser("report", help="Parts 1-7: everything, then one report (report.html and report.md)")
    p_rp.add_argument("file")
    p_rp.add_argument("--sheet")
    how = p_rp.add_mutually_exclusive_group()
    how.add_argument("--answers", help="JSON file of {question id: answer}")
    how.add_argument("--defaults", action="store_true", help="ask nothing; no judgement fix is applied")
    p_rp.add_argument("--out", help="folder to write into (default: output/clean/)")
    args = parser.parse_args(argv)
    return {"intake": _intake, "ask": _ask, "clean": _clean, "explore": _explore, "features": _features,
            "model": _model, "review": _review, "report": _report}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
