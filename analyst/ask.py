"""Part 1, Step 5: ask the person what the data can't show.

    answers = interview(res, cols, info, ask_fn)        # ask_fn(question) -> str, or None to keep the default
    answers = interview(res, cols, info, from_answers({"goal": "..."}))   # from a saved answers file

Research (docs/research/notes/human_analyst_practice.md):
- "The most frequent failure in data analysis is mistaking the type of question being
  considered" (Leek & Peng, 2015). So the goal comes first, in the person's own words,
  and the type of question is proposed from it and confirmed.
- Data-science agents quietly pick a plausible but wrong target; one clarifying question
  recovers much of it, but agents can't tell when to ask (Ambig-DS, 2026). So the first
  questions are fixed, not left to judgement, and the rest are asked only for what the
  earlier steps flagged as uncertain.
- The person's decision stands: nothing leaves this computer, so that is never asked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

TYPES = ["descriptive", "diagnostic", "predictive", "prescriptive", "causal"]
EXPLAIN = {
    "descriptive": "what happened: summaries, totals, trends, distributions",
    "diagnostic": "why it happened: comparisons, relationships, what goes together",
    "predictive": "what will happen: a model that predicts a column",
    "prescriptive": "what to do: comparing options to recommend an action",
    "causal": "whether one thing causes another",
}
CAUSAL_WARNING = ("Finding what *causes* something needs an experiment (like an A/B test) or strong "
                  "assumptions. From observed data alone the analysis can show what goes together, not "
                  "what causes what.")

# (pattern, weight). Words are matched at the start of a word, so 'predict' finds
# 'prediction' and 'correlat' finds 'correlation'. English and common Hinglish.
_CUES = {
    "causal": [("cause", 2), ("caused", 2), ("causes", 2), ("causal", 3), ("effect of", 3), ("impact of", 3),
               ("affect", 2), ("influence", 2), ("lead to", 2), ("leads to", 2), ("would happen if", 3),
               ("ki wajah se", 3), ("asar", 2), ("prabhav", 2)],
    "prescriptive": [("should we", 3), ("should i", 3), ("what should", 3), ("recommend", 3), ("optimi", 3),
                     ("best way to", 3), ("how can we", 2), ("how to increase", 3), ("how to reduce", 3),
                     ("how to improve", 3), ("which option", 2), ("karna chahiye", 3), ("kaise badha", 3),
                     ("kaise kam", 3), ("sujhav", 3)],
    "predictive": [("predict", 3), ("forecast", 3), ("estimate", 2), ("future", 2), ("next month", 3),
                   ("next year", 3), ("next quarter", 3), ("next week", 3), ("likely to", 2), ("probability", 2),
                   ("classif", 3), ("machine learning", 3), ("train a", 2), ("model", 1), ("will ", 1),
                   ("agle", 3), ("aage", 2), ("hoga", 2), ("hogi", 2)],
    "diagnostic": [("why", 3), ("goes with", 3), ("go with", 3), ("what decides", 3), ("what makes", 3),
                   ("what affects", 3), ("linked", 2), ("reason", 2), ("explain", 2), ("driver", 3), ("factor", 3), ("correlat", 3),
                   ("relationship", 3), ("relation", 2), ("compare", 2), ("comparison", 2), ("difference between", 3),
                   ("associated", 2), ("depend", 2), ("kyun", 3), ("kyon", 3), ("kis wajah", 3), ("karan", 3),
                   ("farak", 2), ("tulna", 2)],
    "descriptive": [("how many", 2), ("how much", 2), ("what is the", 1), ("average", 2), ("mean", 2),
                    ("median", 2), ("total", 2), ("sum of", 2), ("count", 2), ("distribution", 3), ("trend", 2),
                    ("summar", 3), ("overview", 3), ("top ", 2), ("most ", 1), ("percentage", 2),
                    ("proportion", 2), ("outlier", 2), ("standard deviation", 2), ("variance", 2),
                    ("kitne", 2), ("kitna", 2), ("sabse", 2), ("ausat", 2), ("kul ", 2)],
}
_PRECEDENCE = ["causal", "prescriptive", "predictive", "diagnostic", "descriptive"]


def classify_goal(goal: str) -> tuple[str, float, list[str]]:
    """The type of question a goal asks: (type, confidence 0-1, the words that decided it)."""
    text = " " + re.sub(r"\s+", " ", goal.lower()) + " "
    scores, hits = {}, {}
    for kind, cues in _CUES.items():
        for cue, weight in cues:
            if re.search(r"(?<![a-z])" + re.escape(cue), text):
                scores[kind] = scores.get(kind, 0) + weight
                hits.setdefault(kind, []).append(cue.strip())
    if not scores:
        return "descriptive", 0.3, []  # a plain description is the safe default; it gets confirmed
    # The weighted sum of cues decides. (Tried: letting the single strongest cue decide fixed
    # one multi-part question but broke two more on DABench's build half, 96.0% -> 95.2%.)
    best = max(scores.values())
    kind = next(k for k in _PRECEDENCE if scores.get(k) == best)
    confidence = best / (sum(scores.values()) or 1)
    return kind, round(confidence, 2), hits[kind]


@dataclass
class Question:
    id: str
    text: str
    why: str
    options: list[str] | None = None   # None: free text
    default: str | None = None
    kind: str = "fixed"                # fixed or follow-up
    column: str | None = None
    check: object = None               # free text: a function saying whether a reply is usable


@dataclass
class Answers:
    goal: str = ""
    analysis_type: str = "descriptive"
    analysis_type_evidence: list[str] = field(default_factory=list)
    causal_warning: str | None = None
    target: str | None = None
    grain_confirmed: str = "yes"
    population: str = "not sure"
    pii: dict = field(default_factory=dict)
    last_period_complete: str | None = None
    followups: dict = field(default_factory=dict)
    columns: dict = field(default_factory=dict)         # what the person said a column is: {name: {meaning, levels, said}}
    asked: list[dict] = field(default_factory=list)     # every question, its answer, and whether confirmed
    not_confirmed: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _match_option(reply: str, options: list[str]) -> str | None:
    """The option a reply means: exact, then ignoring case, then a unique prefix. None if unclear."""
    if not options or reply in options:
        return reply
    same = [o for o in options if o.lower() == reply.lower()]
    if same:
        return same[0]
    starts = [o for o in options if o.lower().startswith(reply.lower())]
    return starts[0] if len(starts) == 1 else None


def ask_in_terminal(q: Question):
    """Ask one question in the terminal. Enter keeps the default; an unclear reply is asked again."""
    print(f"\n{q.text}")
    print(f"  (why: {q.why})")
    if q.options:
        shown = q.options if len(q.options) <= 12 else q.options[:12] + ["..."]
        print("  choose: " + " / ".join(shown))
    if q.default:
        print(f"  [Enter = {q.default}]")
    while True:
        try:
            reply = input("> ").strip()
        except EOFError:
            return None
        if not reply or (_match_option(reply, q.options) is not None and (q.check is None or q.check(reply))):
            return reply or None
        print("  Sorry, I can't use that. " + ("Type one of the choices, or press Enter." if q.options else
                                               "Please follow the format above, or press Enter."))


def missing_codes_id(codes) -> str:
    """The id of the one question asked for a missing code many columns share."""
    return "missing_codes:" + "|".join(sorted(codes))


def from_answers(saved: dict):
    """An ask function that reads a saved answers file; missing answers return None (keep the default)."""
    def ask(q: Question):
        return saved.get(q.id)
    return ask


OPTIONAL = {"outcome_means", "codebook", "after_cols"}     # questions that are fine to leave empty
FIXED = re.compile(r"gender|\bsex\b|^sex|age\b|^age|senior|dependents|partner|married|marital|race|ethnic|citizen|"
                   r"nationality|country|geograph|location|birth|year|season|date|month|weekday|region|state|city|island|species|"
                   r"tenure|years?_?at|years?_?in|experience|education|who|adult", re.I)


def interview(res, cols, info, ask) -> Answers:
    out = Answers()
    flags = set(res.flags) | info.flags | set().union(*(c.flags for c in cols)) if cols else set(res.flags)

    def put(q: Question):
        raw = ask(q)
        given = None if raw is None or str(raw).strip() == "" else str(raw).strip()
        answer = q.default if given is None else _match_option(given, q.options)
        if answer is not None and given is not None and q.check is not None and not q.check(given):
            answer = None
        confirmed = given is not None and answer is not None
        if answer is None:              # a reply that fits none of the options is kept, not trusted
            answer = q.default
        out.asked.append({"id": q.id, "question": q.text, "why": q.why, "options": q.options,
                          "answer": answer, "confirmed": confirmed, "reply": given})
        if not confirmed and q.id not in OPTIONAL:      # left empty on purpose: nothing open about it
            out.not_confirmed.append(q.id)
        return answer

    # 1. The goal, in the person's own words.
    out.goal = put(Question("goal", "In a sentence or two: what do you want to find out, and what decision "
                                    "will it help you make?",
                            "the type of question decides everything after this; the data can't tell it",
                            default="")) or ""

    # 2. The type of question, proposed from the goal and confirmed.
    proposed, confidence, cues = classify_goal(out.goal)
    effect_words = r"(?<![a-z])(effect|impact|better|work|increase|decrease|reduce|improve|raise|lower|lift|help|change)"
    if info.kind == "experiment" and proposed in ("diagnostic", "descriptive") and re.search(effect_words, out.goal.lower()):
        proposed = "causal"  # an experiment is exactly what makes a causal question answerable
    out.analysis_type = put(Question(
        "analysis_type",
        f"That sounds like a {proposed} question ({EXPLAIN[proposed]}). Is that the kind of answer you want?",
        f"proposed from the words {cues} in your goal" if cues else "no clear words in the goal; please choose",
        options=TYPES, default=proposed))
    out.analysis_type_evidence = cues
    if out.analysis_type == "causal" and info.kind != "experiment":
        out.causal_warning = CAUSAL_WARNING

    # 3. The column to predict, when the goal needs one or the table strongly suggests one.
    suggestions = [d["column"] for d in info.target_candidates] + [d["column"] for d in info.target_guesses]
    # Always asked: which outcome matters is the first thing an analyst settles, whatever the goal's wording
    # ('what goes with the price' needs the price as much as 'predict the price' does). 'none' stays an answer.
    if True:
        reasons = {d["column"]: ("strong", d["reasons"][0]) for d in info.target_candidates}
        reasons.update({d["column"]: ("weak", d["reasons"][0]) for d in info.target_guesses})
        listed = "; ".join(f"{c} ({reasons[c][0]}: {reasons[c][1]})" for c in suggestions) or "no suggestions"
        options = suggestions + [c.name for c in cols if c.name not in suggestions] + ["none"]
        out.target = put(Question(
            "target", f"Which column should be predicted or explained? Suggestions: {listed}.",
            "no tool picks the target reliably; two strong candidates were found" if "ambiguous_target" in flags
            else "no tool picks the target reliably; please confirm",
            # Only a goal that asks for a prediction picks a column by itself: a header that merely sounds like
            # an outcome ('employment_status' in a coffee survey) is a suggestion to show, not an answer.
            options=options, default=suggestions[0] if suggestions and out.analysis_type in
            ("predictive", "prescriptive") else "none"))
        if out.target == "none":
            out.target = None

    # 3b. Once the outcome is known: columns that look filled in after it, said by name so the person can
    # keep them if they were in fact known before (the analysis leaves them out otherwise).
    if out.target and res.frame is not None:
        from .after import after_outcome
        found = after_outcome(res.frame, out.target)
        if found:
            listed = "; ".join(f"{c} ({why})" for c, why in found[:8]) + (f"; and {len(found) - 8} more" if len(found) > 8 else "")
            out.followups["after"] = put(Question(
                "after", f"These columns look filled in only after '{out.target}' was known, so they are left out of "
                         f"what explains it: {listed}. Leave them out?",
                "a column filled in after the outcome gives the answer away and hides what really matters",
                options=["yes", "no"], default="yes"))

    # 3c. What the outcome means in words ('the customer left'), and what the columns mean: both optional, both
    # only from the person. The report then says 'customers who left' instead of 'cases marked churn'.
    if out.target:
        out.followups["outcome_means"] = put(Question(
            "outcome_means", f"In plain words, what does it mean when '{out.target}' is yes (or its main answer)? "
                             "For example: the customer left. Leave it empty to skip.",
            "the report can then say what happened, in your words, instead of naming a column", default=""))
    if out.target:
        fixed = [c.name for c in cols if c.name != out.target and FIXED.search(c.name)]
        out.followups["cant_change"] = put(Question(
            "cant_change", "Which columns describe things you can't change (who people are, where, when)? The report "
                     "suggests actions only for the others. Separate them with commas.",
            "an action on gender or age is no action; this is a first guess from the column names",
            default=", ".join(fixed)))
    if out.target:
        out.followups["after_cols"] = put(Question(
            "after_cols", f"Any columns filled in only after '{out.target}' was known (like the length of a call that "
                          "already happened)? They are left out of what explains it. Separate them with commas.",
            "such a column gives the answer away; the data can't always tell, the person can", default=""))
    out.followups["codebook"] = put(Question(
        "codebook", "Optional: paste the data dictionary, or write what columns mean and their units, one per line "
                    "(for example: tenure: months the customer stayed; MonthlyCharges: in dollars).",
        "units, currencies and codes are taken only from you or from the headers themselves, never guessed",
        default=""))

    # 4. What one row is.
    out.grain_confirmed = put(Question(
        "grain", f"Each row seems to be: {info.grain}. Is that right?",
        f"worked out from the key: {info.key_evidence}", options=["yes", "no"], default="yes"))

    # 5. All of it, or a sample?
    out.population = put(Question(
        "population", "Is this all the data there is (every customer, bank, order...), or a sample of it?",
        "a sample needs care before results are applied to everyone; the data can't say which",
        options=["all", "sample", "not sure"], default="not sure"))

    # 6. Personal data: everything stays on this computer, but should the analysis use it?
    pii_cols = [c.name for c in cols if c.semantic and c.semantic.startswith("pii_")]
    if pii_cols:
        handling = put(Question(
            "pii", f"These columns hold personal data: {pii_cols}. Nothing leaves this computer. Should the "
                   "analysis keep them, mask them (replace with codes), or leave them out?",
            "personal data found (" + ", ".join(sorted({c.semantic for c in cols if c.name in pii_cols})) + ")",
            options=["keep", "mask", "leave out"], default="mask"))
        out.pii = {"columns": pii_cols, "handling": handling}

    # 7. Time data: is the last period complete?
    if info.kind in ("time_series", "panel", "event_log") and (info.time_column or info.frequency):
        out.last_period_complete = put(Question(
            "last_period", "Is the most recent period in the data complete (not a month still in progress)?",
            "a part-finished last period looks like a sudden drop", options=["yes", "no", "not sure"],
            default="not sure"))

    # 8. Follow-ups, only for what the earlier steps flagged. Answers about a column are kept
    # in out.columns so the record can show what the person said the column is.
    by_name = {c.name: c for c in cols}
    for q in _followups(res, cols, info, flags):
        out.followups[q.id] = answer = put(q)
        if not out.asked[-1]["confirmed"] or q.column not in by_name:
            continue
        col = by_name[q.column]
        if q.id.startswith("codes:"):
            meaning = {"categories": "nominal", "ordered categories": "ordinal",
                       "counts or amounts": "count" if col.storage == "integer" else "measure"}[answer]
            levels = (col.levels or _numeric_order(_values(res, col))) if meaning == "ordinal" else None
            out.columns[col.name] = {"meaning": meaning, "levels": levels, "said": answer}
        elif q.id.startswith("order:") and col.levels and answer == "yes":
            out.columns[col.name] = {"meaning": "ordinal", "levels": col.levels, "said": "the order is right"}
        elif q.id.startswith("order:") and (answer == "no" or not col.levels):
            reply = answer
            if answer == "no":       # wrong order: ask for the right one rather than stopping at "no"
                reply = put(_order_question(f"order_fix:{col.name}", col, _values(res, col),
                                            f"What is the right order for {col.name!r}?"))
                out.followups[f"order_fix:{col.name}"] = reply
                if not out.asked[-1]["confirmed"]:
                    continue
            if reply.strip().lower() == "none":
                out.columns[col.name] = {"meaning": "nominal", "levels": None, "said": "the values have no order"}
            else:
                out.columns[col.name] = {"meaning": "ordinal", "levels": _parse_order(reply, _values(res, col)),
                                         "said": reply}
    return out


def _values(res, col) -> list[str]:
    """The distinct non-missing values of a column, as written in the file."""
    if res.frame is None or col.name not in res.frame.columns:
        return []
    skip = set(col.missing_tokens) | {""}
    return sorted({v for v in res.frame[col.name].astype("string").str.strip().dropna().tolist() if v not in skip})


def _numeric_order(values: list[str]) -> list:
    try:
        return sorted({int(float(v)) for v in values})
    except ValueError:
        return sorted(values)


def _parse_order(reply: str, values: list[str]) -> list[str] | None:
    """'low < medium < high' -> the column's own spellings in that order; None unless it names
    every value exactly once."""
    parts = [p.strip().lower() for p in re.split(r"[<,]", reply) if p.strip()]
    spelled = {v.lower(): v for v in values}
    if len(parts) != len(values) or set(parts) != set(spelled):
        return None
    return [spelled[p] for p in parts]


def _order_question(qid, col, values, lead) -> Question:
    shown = ", ".join(values)
    return Question(qid, f"{lead} Type all of its values lowest first, separated by '<' "
                         f"(they are: {shown}), or type 'none' if they have no order.",
                    col.semantic_evidence or "the order can't be read from the data", None, None, "follow-up",
                    col.name, check=lambda r: r.strip().lower() == "none" or _parse_order(r, values) is not None)


def _followups(res, cols, info, flags):
    qs = []
    by_flag = {f: [c for c in cols if f in c.flags] for f in flags}
    for c in by_flag.get("ambiguous_date_format", []):
        qs.append(Question(f"date_order:{c.name}",
                           f"In {c.name!r}, is a date like 03-04-2025 the 3rd of April (day first) or March 4th "
                           "(month first)?", "every date in the column reads both ways",
                           ["day first", "month first"], "day first", "follow-up", c.name))
    for c in by_flag.get("confirm_ordinal_order", []):
        if c.levels:
            qs.append(Question(f"order:{c.name}", f"Is this the right order for {c.name!r}, lowest first: "
                               f"{' < '.join(map(str, c.levels))}?", "the order came from a known scale",
                               ["yes", "no"], "yes", "follow-up", c.name))
        else:                    # the header says ordered, but no known scale gives the order
            qs.append(_order_question(f"order:{c.name}", c, _values(res, c),
                                      f"{c.name!r} looks ordered, but the data can't say in which order."))
    same = {}                        # the same missing code in many columns: one question for all of them
    for c in by_flag.get("missing_sentinel", []):
        same.setdefault(tuple(t for t in c.missing_tokens if t != ""), []).append(c)
    for codes, group in same.items():
        if len(group) >= 3:
            names = [c.name for c in group]
            shown = ", ".join(repr(n) for n in names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
            qs.append(Question(f"missing_codes:{'|'.join(sorted(codes))}", f"In {len(names)} columns ({shown}), do these values mean "
                               f"'missing': {list(codes)}?", f"the same code appears in {len(names)} columns",
                               ["yes", "no"], "yes", "follow-up", None))
            continue
        for c in group:
            qs.append(Question(f"missing:{c.name}", f"In {c.name!r}, do these values mean 'missing': {list(codes)}?",
                               (c.evidence or [""])[0], ["yes", "no"], "yes", "follow-up", c.name))
    for c in by_flag.get("numeric_coded_category", []):
        ordered = c.semantic == "ordinal"
        qs.append(Question(f"codes:{c.name}", f"{c.name!r} holds a few whole numbers that look like codes. Are "
                           "they categories, ordered categories (in number order), or real counts/amounts?",
                           c.semantic_evidence or "", ["categories", "ordered categories", "counts or amounts"],
                           "ordered categories" if ordered else "categories", "follow-up", c.name))
    for c in by_flag.get("mixed_formats", []):
        qs.append(Question(f"formats:{c.name}", f"{c.name!r} writes the same thing in several ways. "
                           "Standardise it during cleaning?", (c.evidence or [""])[0], ["yes", "no"], "yes",
                           "follow-up", c.name))
    for c in by_flag.get("numbers_as_text", []):
        qs.append(Question(f"text_numbers:{c.name}", f"{c.name!r} holds numbers stored as text. Treat them as "
                           "numbers?", "every cell is a text cell holding a number", ["yes", "no"], "yes",
                           "follow-up", c.name))
    if info.leakage_columns:
        target = info.target_candidates[0]["column"] if info.target_candidates else "the target"
        qs.append(Question("leakage", f"{info.leakage_columns} predict {target!r} perfectly on their own; they "
                           "were probably recorded after the outcome. Leave them out of any prediction?",
                           "a perfect single predictor is the classic sign of leakage", ["yes", "no"], "yes",
                           "follow-up"))
    if info.reshape:
        qs.append(Question("reshape", f"Each {info.reshape['variable_name']} has its own column. Reshape to one "
                           f"row per {', '.join(info.reshape['id_columns'])} per {info.reshape['variable_name']}?",
                           info.reshape["why"], ["yes", "no"], "yes", "follow-up"))
    if info.duplicate_rows:
        # With an ID, a repeated row (ID and all) is a copy. Without one, identical rows are usually different
        # records that happen to match (two customers of the same age and plan): removing them deletes data.
        index = next((c.name for c in cols if "leftover_index" in c.flags), None)
        texty = [c.name for c in cols if c.semantic == "text" and "leftover_index" not in c.flags]
        if index and (info.key or texty):
            qs.append(Question("duplicates", f"{info.duplicate_rows} rows are the same as another row in every column "
                               f"except the row number {index!r}{', including the text in ' + repr(texty[0]) if texty else ''}: "
                               "most likely the same record listed again. Remove the repeats?",
                               "identical apart from the row number", ["yes", "no"], "yes", "follow-up"))
        elif info.key:
            qs.append(Question("duplicates", f"{info.duplicate_rows} rows are exact copies of other rows, ID and all. "
                               "Remove the copies?", f"identical in every column, including the ID {info.key}",
                               ["yes", "no"], "yes", "follow-up"))
        elif texty:
            qs.append(Question("duplicates", f"{info.duplicate_rows} rows are identical to another row, text in "
                               f"{texty[0]!r} and all: most likely the same record listed again. Remove the repeats?",
                               "identical even in free text, which two different records rarely share", ["yes", "no"],
                               "yes", "follow-up"))
        else:
            qs.append(Question("duplicates", f"{info.duplicate_rows} rows are identical to another row. There is no ID "
                               "column, so they may be different records that happen to match. Remove them?",
                               "no column tells the rows apart, so identical rows are expected", ["yes", "no"], "no",
                               "follow-up"))
    if info.missing_periods:
        qs.append(Question("gaps", f"{len(info.missing_periods)} periods are missing (e.g. "
                           f"{info.missing_periods[:3]}). Was there nothing to record then, or was data lost?",
                           f"the series steps every {info.frequency}", ["nothing happened", "data lost", "not sure"],
                           "not sure", "follow-up"))
    if "totals_row" in flags:
        qs.append(Question("totals", "A total row was found at the bottom and kept out of the data. Right?",
                           "its first cell says Total / Summe", ["yes", "no"], "yes", "follow-up"))
    if "multiple_tables" in flags:
        qs.append(Question("tables", f"This file holds {1 + len(res.other_tables)} tables; the largest was used. "
                           "Right?", "blocks with their own headers were found", ["yes", "no"], "yes", "follow-up"))
    if "multiple_sheets" in flags and res.table.get("sheet"):
        sheets = res.table.get("sheets") or [res.table["sheet"]]
        qs.append(Question("sheet", f"The sheet {res.table['sheet']!r} was used. Which sheet holds the data?",
                           "it has the most filled cells of the visible sheets; another choice re-reads the file",
                           sheets, res.table["sheet"], "follow-up"))
    if "section_rows" in flags:
        qs.append(Question("sections", "Some rows (like 'Public Sector Banks') name a group for the rows under "
                           "them. Turn them into a group column during cleaning?", "text only in the first columns",
                           ["yes", "no"], "yes", "follow-up"))
    if "multirow_header" in flags:
        example = next((c.name for c in cols if " / " in str(c.name)), None)
        qs.append(Question("headers", f"Headings on several rows were joined into names like {example!r}. "
                           "Right?", "the header spans several rows", ["yes", "no"], "yes", "follow-up"))
    return qs
