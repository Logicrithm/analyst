"""One thing written several ways, in one column: made one, with every change logged.

    mapping = merge_plan(values, column_name, meaning)    # {written: becomes, ...} with a reason for each

Two kinds of merge happen without asking, because neither changes what a value means:
  writing   the same letters once capitals, accents, spaces, dots, dashes and '&'/'and' are set aside:
            'U.S.A.' and 'USA', 'São Paulo' and 'Sao Paulo', 'Sales & Marketing' and 'Sales and marketing'.
            Values with numbers inside ('1.2.3' and '123', '10-20') are never merged this way.
  names     names a reference list says are the same thing, chosen by what the column holds (countries for a
            country column, states, months, weekdays, yes/no, gender): 'UK' and 'United Kingdom', 'Bombay' and
            'Mumbai', 'Jan' and 'January', 'M' and 'Male'. A short code that means two things in the lists used
            ('UK' is also Uttarakhand's code) is left alone.
In both, the spelling the column uses most is kept: the file's own way of writing, not the list's.
Merges that could change the meaning (a short form like 'HR' for 'Human Resources', a typo) are not made here:
they are proposed with examples and wait for the person's yes (clean_suspicious.py).

Also here: text whose letters were damaged by being read in the wrong encoding ('ÐœÐµÐ»Ð¾Ñ‡Ð¸' for 'Мелочи'),
put back when reading it the right way gives clean letters.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache

DIGIT_PUNCT = re.compile(r"\d[^\w\s]+\d")
MOJIBAKE = re.compile(r"[ÃÂÐÑØÙ][\x80-\xbf]|â€|Ã©|Ã¨|Ã¶|Ã¼")


def writing_key(v: str) -> str:
    """The value with only its letters and digits, lower case, accents off: how it is written set aside."""
    s = unicodedata.normalize("NFKD", str(v))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()
    s = s.replace("&", " and ")
    s = re.sub(r"^\s*the\s+", "", s)
    if DIGIT_PUNCT.search(s):                     # '1.2.3', '10-20', '3.5': the marks between digits matter
        return re.sub(r"\s+", " ", s).strip()
    return re.sub(r"[^0-9a-z?\u00c0-\uffff]+", "", s)       # '?' kept: 'India?' is a doubt, not India


def kinds_for(column: str, meaning: str | None) -> list[str]:
    name = str(column).lower()
    kinds = []
    if re.search(r"countr|nation|citizen", name):
        kinds += ["country"]
    if re.search(r"state|province|region|city|town|place|location|district|ut\b", name) or meaning == "geo":
        kinds += ["india", "us_state"] + ([] if "country" in kinds else ["country"])
    if re.search(r"month", name):
        kinds.append("month")
    if re.search(r"weekday|day.?of.?week|^day$|_day$", name):
        kinds.append("weekday")
    if re.search(r"gender|\bsex\b|^sex", name):
        kinds.append("gender")
    if meaning == "boolean":
        kinds.append("yesno")
    return kinds


@lru_cache(maxsize=32)
def _alias_index(kinds: tuple) -> dict:
    """writing key -> group id, for the lists of these kinds. Groups of one kind that share a name are one group
    ('Telangana' with its code TS, and with 'Telengana'); a key found in two kinds (UK: a country, and
    Uttarakhand's code) is dropped as ambiguous."""
    from .aliases_data import GROUPS
    index, bad = {}, set()
    for kind in kinds:
        parent = {}

        def find(g):
            while parent.setdefault(g, g) != g:
                g = parent[g]
            return g
        local = {}
        for i, group in enumerate(GROUPS.get(kind, [])):
            for name in group:
                k = writing_key(name)
                if k in local:
                    parent[find((kind, i))] = find(local[k])
                else:
                    local[k] = (kind, i)
        for k, g in local.items():
            g = find(g)
            if k in index and index[k][0] != kind:
                bad.add(k)
            index.setdefault(k, g)
    return {k: g for k, g in index.items() if k not in bad}


def repair_encoding(v: str) -> str | None:
    """'ÐœÐµÐ»Ð¾Ñ‡Ð¸' -> 'Мелочи' when the text was UTF-8 read as Latin-1; None when nothing to repair."""
    if not isinstance(v, str) or not MOJIBAKE.search(v):
        return None
    for enc in ("cp1252", "latin-1"):
        try:
            fixed = v.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if fixed != v and not MOJIBAKE.search(fixed):
            return fixed
    return None


def merge_plan(values, column: str, meaning: str | None) -> dict:
    """{written: (becomes, rule, why)} for the values of one column (None and '' skipped)."""
    counts = Counter(v for v in values if isinstance(v, str) and v.strip())
    if len(counts) < 2:
        return {}
    plan = {}
    # 1. the same letters, written differently
    by_key = {}
    for v in counts:
        by_key.setdefault(writing_key(v), []).append(v)
    canon = {}
    shouting = lambda v: len(v) > 3 and v.isupper()            # 'ECUADOR': kept only if far more common
    for k, vs in by_key.items():
        if not k.strip("?"):                                   # only marks ('-', '..'): not one value
            for v in vs:
                canon[v] = v
            continue
        best = max(vs, key=lambda v: (counts[v] / (4 if shouting(v) else 1), -vs.index(v)))
        for v in vs:
            canon[v] = best
            if v != best:
                plan[v] = (best, "same value, written differently",
                           f"{v!r} and {best!r} are the same once capitals, spaces and marks are set aside; "
                           f"{best!r} is how this column usually writes it")
    # 2. names the reference lists say are the same thing
    kinds = tuple(kinds_for(column, meaning))
    if kinds:
        index = _alias_index(kinds)
        total = Counter()
        for v, n in counts.items():
            total[canon[v]] += n
        groups = {}
        for v in total:
            g = index.get(writing_key(v))
            if g is not None:
                groups.setdefault(g, []).append(v)
        for g, vs in groups.items():
            if len(vs) < 2:
                continue
            from .aliases_data import AVOID
            avoid = {writing_key(a) for a in AVOID}
            keep = [v for v in vs if writing_key(v) not in avoid] or vs        # a known misspelling is never kept
            best = max(keep, key=lambda v: total[v] / (4 if len(v) > 3 and v.isupper() else 1))
            for v in vs:
                if v == best:
                    continue
                for written in [w for w in counts if canon[w] == v]:
                    plan[written] = (best, "same name, another form",
                                     f"{written!r} and {best!r} name the same {g[0].replace('_', ' ').replace('india', 'place')}; "
                                     f"{best!r} is how this column usually writes it")
    return plan
