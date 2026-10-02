"""Command line.

    python -m analyst ask <file>                       ask the questions in the terminal
    python -m analyst ask <file> --answers a.json      take answers from a saved file (missing ones keep the default)
    python -m analyst ask <file> --save out.json       also write every question and answer to a file
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ask import ask_in_terminal, from_answers, interview
from .columns import profile_columns
from .meaning import label_columns
from .read import read_file
from .table import describe_table


def _understand(path: str, sheet=None):
    res = read_file(path, sheet=sheet)
    if res.error:
        sys.exit(f"Could not read {path}: {res.error}")
    cols = profile_columns(res)
    label_columns(res, cols)
    return res, cols, describe_table(res, cols)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m analyst")
    sub = parser.add_subparsers(dest="command", required=True)
    p_ask = sub.add_parser("ask", help="Step 5: ask the person what the data cannot show")
    p_ask.add_argument("file")
    p_ask.add_argument("--sheet")
    p_ask.add_argument("--answers", help="JSON file of {question id: answer}")
    p_ask.add_argument("--save", help="write the questions and answers here as JSON")
    args = parser.parse_args(argv)

    res, cols, info = _understand(args.file, args.sheet)
    if args.answers:
        ask = from_answers(json.loads(Path(args.answers).read_text(encoding="utf-8")))
    else:
        print(f"{Path(args.file).name}: {info.n_rows} rows, {len(cols)} columns, looks like {info.kind}.")
        print("A few questions the data cannot answer. Press Enter to keep the suggestion in [brackets].")
        ask = ask_in_terminal
    answers = interview(res, cols, info, ask)

    print(f"\nQuestion type: {answers.analysis_type}" + (f"; target: {answers.target}" if answers.target else ""))
    if answers.causal_warning:
        print("Note: " + answers.causal_warning)
    if answers.not_confirmed:
        print("Kept the suggestion (not confirmed by you): " + ", ".join(answers.not_confirmed))
    if args.save:
        Path(args.save).write_text(json.dumps(answers.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved to {args.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
