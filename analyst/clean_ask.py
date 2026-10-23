"""Part 2, Step 5: ask the person about the proposed fixes.

One question per pattern, not per cell: each misspelling ('Bangaluru' -> 'Bengaluru'), or all the
misspellings of a column when there are many; all rows where one column disagrees with another
(600 states that don't match their zip); all impossible values of a column. Each question shows
how many rows, examples and the evidence. The default is always "no": nothing changes without a
yes. Conflicts where the table can't say which cell is wrong are listed, not asked as a fix.

    cleaned = clean_with_person(path, ask_in_terminal)          # Part 1's questions, then these
    cleaned = clean_with_person(path, from_answers({...}))      # from a saved answers file
"""
from __future__ import annotations

from .ask import Question, _match_option
from .clean_suspicious import apply_proposals

MAX_SEPARATE = 5          # a column with more misspellings than this gets one question for all of them


def _show(v) -> str:
    if v is None:
        return "empty"
    return v.isoformat() if hasattr(v, "isoformat") else repr(v)


def _plain(v) -> str:
    return "empty" if v is None else v.date().isoformat() if hasattr(v, "date") and hasattr(v, "hour") and not (v.hour or v.minute) \
        else v.isoformat() if hasattr(v, "isoformat") else str(v)


def _examples(ps, k=3) -> str:
    return "; ".join(f"row {p['origin'] + 1} has {_plain(p['value'])}, the others {_plain(p['proposed'])}" for p in ps[:k])


def cleaning_questions(out) -> tuple[list[Question], list[dict]]:
    """The questions to ask, and the unclear conflicts to list (not asked: no value to propose)."""
    families = {}
    for p in out.proposals:
        if not p["applied"]:
            families.setdefault(p["family"], []).append(p)
    questions, unclear = [], []
    for family, ps in families.items():
        kind, col = ps[0]["kind"], ps[0]["column"]
        if kind == "entity_conflict":
            fixable = [p for p in ps if p["proposed"] is not None]
            unclear += [p for p in ps if p["proposed"] is None]
            if fixable:
                a, b = family.split(":", 1)[1].split("->")
                questions.append(Question(
                    family, f"{len(fixable)} row{'s' if len(fixable) > 1 else ''} {'have' if len(fixable) > 1 else 'has'} a different "
                            f"{b.replace('_', ' ')} from the rest of their {a.replace('_', ' ')} ({_examples(fixable)}). "
                            "Use the value the other rows have?",
                    fixable[0]["evidence"], ["yes", "no"], "no", "cleaning", col))
        elif kind == "typo":
            groups = {}
            for p in ps:
                groups.setdefault(p["group"], []).append(p)
            if len(groups) <= MAX_SEPARATE:
                for group, gs in groups.items():
                    questions.append(Question(
                        group, f"In '{col}', '{gs[0]['value']}' looks like a misspelling of '{gs[0]['proposed']}' "
                               f"({len(gs)} row{'s' if len(gs) > 1 else ''}). Change it?",
                        gs[0]["evidence"], ["yes", "no"], "no", "cleaning", col))
            else:
                shown = ", ".join(f"'{gs[0]['value']}' to '{gs[0]['proposed']}'" for gs in list(groups.values())[:4])
                questions.append(Question(
                    family, f"'{col}' has {len(groups)} rare spellings that look like slips of common ones "
                            f"({shown}, ...). Fix them all?",
                    "each is 1-2 letters away from a value at least 5 times as common", ["yes", "no"], "no",
                    "cleaning", col))
        elif kind == "short_form":
            groups = {}
            for p in ps:
                groups.setdefault(p["group"], []).append(p)
            for group, gs in groups.items():
                questions.append(Question(
                    group, f"In '{col}', is '{gs[0]['value']}' short for '{gs[0]['proposed']}'? Make them one "
                           f"({len(gs)} row{'s' if len(gs) > 1 else ''})?",
                    gs[0]["evidence"], ["yes", "no"], "no", "cleaning", col))
        elif kind == "impossible":
            questions.append(Question(
                family, f"In '{col}', {len(ps)} value{'s' if len(ps) > 1 else ''} can't be right ("
                       + "; ".join(f"row {p['origin'] + 1}: {_plain(p['value'])}" for p in ps[:3]) + "). Leave them empty?",
                ps[0]["evidence"], ["yes", "no"], "no", "cleaning", col))
    return questions, unclear


def ask_cleaning(out, ask) -> list[dict]:
    """Ask every cleaning question, apply the yeses, and return what was asked and answered."""
    questions, unclear = cleaning_questions(out)
    asked, answers = [], {}
    for q in questions:
        raw = ask(q)
        given = None if raw is None or str(raw).strip() == "" else str(raw).strip()
        answer = q.default if given is None else (_match_option(given, q.options) or q.default)
        confirmed = given is not None and _match_option(given, q.options) is not None
        answers[q.id] = answer
        asked.append({"id": q.id, "question": q.text, "why": q.why, "options": q.options, "answer": answer,
                      "confirmed": confirmed, "reply": given})
    apply_proposals(out, answers)
    if unclear:
        out.steps.append({"step": "unclear_conflicts", "done": False, "rows": [p["origin"] for p in unclear],
                          "why": f"{len(unclear)} cells disagree with another column and the table can't say "
                                 "which one is wrong; left as they are, listed for you"})
    return asked


def clean_with_person(path, ask, sheet: str | None = None):
    """Part 1 (with its questions), cleaning, then the cleaning questions, all with the same `ask`."""
    from .clean import clean_record
    from .intake import build_record_and_table
    record, res = build_record_and_table(path, sheet=sheet, ask=ask)
    out = clean_record(record, res=res)
    out.intake = record
    out.asked = ask_cleaning(out, ask)
    return out
