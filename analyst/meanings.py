"""What each column and code means, in words a stranger understands. Asked once per file, never per finding.

    m = meanings(cleaned, goal, codebook_text=None, model=None)
    m["columns"]["sibsp"] -> {"name": "siblings or spouses aboard", "unit": "", "by": "guess"}
    m["codes"]["pclass"]["1"] -> {"meaning": "first class", "by": "codebook"}

Where a meaning comes from, most trusted first:
  codebook   the dataset's own data dictionary, given by the person ("sibsp: number of siblings / spouses aboard")
  you        typed or confirmed by the person in the Studio
  built-in   read from the header itself: 'bill_length_mm' -> bill length, in millimetres; 'qty' -> quantity
  guess      the local model's reading of the header and a few values: shown to the person to confirm, and
             never used in the report until confirmed (a guess that reads 'fare' as 'age' must not reach a page)
"""
from __future__ import annotations

import csv
import io
import json
import re
import urllib.request

OLLAMA = "http://localhost:11434/api/generate"
TRUSTED = ("codebook", "you", "built-in")

UNITS = {"mm": "millimetres", "cm": "centimetres", "km": "kilometres", "kg": "kilograms", "g": "grams",
         "lbs": "pounds", "lb": "pounds", "usd": "US dollars", "inr": "rupees", "rs": "rupees", "eur": "euros",
         "pct": "percent", "perc": "percent", "yrs": "years", "years": "years", "months": "months", "mths": "months",
         "days": "days", "hrs": "hours", "hours": "hours", "mins": "minutes", "secs": "seconds", "sec": "seconds",
         "kwh": "kilowatt hours", "mph": "miles per hour", "kmph": "kilometres per hour", "sqft": "square feet",
         "sqm": "square metres", "sqkm": "square kilometres", "ml": "millilitres"}
WORDS = {"qty": "quantity", "amt": "amount", "dob": "date of birth", "num": "number", "avg": "average",
         "cnt": "count", "yr": "year", "dept": "department", "emp": "employee", "cust": "customer",
         "addr": "address", "desc": "description", "temp": "temperature", "pct": "percent", "tot": "total",
         "prev": "previous", "mgr": "manager", "acct": "account", "txn": "transaction", "dt": "date",
         "pop": "population", "hh": "household", "edu": "education", "occ": "occupation", "exp": "experience"}


def _tokens(header: str) -> list[str]:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(header))
    return [t for t in re.split(r"[^0-9A-Za-z]+", s) if t]


def built_in(header: str) -> dict | None:
    """The header read as words: abbreviations spelled out, a unit at the end taken off as the unit."""
    toks = _tokens(header)
    if not toks:
        return None
    unit = ""
    if len(toks) > 1 and toks[-1].lower() in UNITS:
        unit = UNITS[toks.pop().lower()]
    words = [WORDS.get(t.lower(), t.lower()) for t in toks]
    name = " ".join(words)
    if not unit and name == " ".join(t.lower() for t in toks):
        return None                                        # nothing learned beyond the header itself
    return {"name": name, "unit": unit, "by": "built-in"}


def _match(label: str, columns: dict) -> str | None:
    """columns: clean name -> the file's header. A label matches either, ignoring case and punctuation."""
    key = re.sub(r"[^0-9a-z]+", "", label.lower())
    for clean, src in columns.items():
        for s in ([src] if isinstance(src, str) else list(src or [])) + [clean]:
            if re.sub(r"[^0-9a-z]+", "", str(s).lower()) == key:
                return clean
    return None


PAIR = re.compile(r"(?<![\w.])([0-9A-Za-z][\w.+-]{0,15})\s*=\s*([^,;=]+?)(?=\s*(?:[,;]|$|\s[0-9A-Za-z][\w.+-]{0,15}\s*=))")


def read_codebook(text: str, columns: dict) -> dict:
    """A data dictionary in any simple shape: 'col: meaning' lines, 'col - meaning', a two-column CSV or a
    markdown table. Codes written inside a meaning ('1 = 1st, 2 = 2nd') become code meanings."""
    out = {"columns": {}, "codes": {}}
    lines = [l for l in (text or "").splitlines() if l.strip() and not re.fullmatch(r"[\s|:-]+", l)]
    for line in lines:
        cells = None
        if line.count("|") >= 2:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
        elif "\t" in line:
            cells = [c.strip() for c in line.split("\t")]
        else:
            m = re.match(r"^\s*[-*]?\s*`?([^:=`]{1,60}?)`?\s*(?::|\s-\s|\s–\s)\s*(.+)$", line)
            if m:
                cells = [m.group(1), m.group(2)]
            elif "," in line:
                cells = next(csv.reader(io.StringIO(line)))
        if not cells or len(cells) < 2:
            continue
        col = _match(cells[0], columns)
        if col is None:
            continue
        meaning = re.sub(r"#\s*of\b", "number of", " ".join(c for c in cells[1:] if c)).strip()
        codes = dict(PAIR.findall(meaning))
        name = PAIR.sub("", meaning).strip(" ,;:()-") if codes else meaning
        if name:
            out["columns"][col] = {"name": name[:80].rstrip("."), "unit": "", "by": "codebook"}
        for k, v in codes.items():
            out["codes"].setdefault(col, {})[k.strip()] = {"meaning": v.strip()[:40], "by": "codebook"}
    return out


def _samples(series, n: int = 6) -> tuple[list[str], int]:
    s = series.dropna().astype(str).str.strip()
    s = s[s != ""]
    return [v[:30] for v in s.value_counts().index[:n]], int(s.nunique())


GUESS = """You help someone who has never seen this data table understand its columns.
The person's question: {goal}
For each column below you see its header, how many different values it has, and its most common values.

{cols}

For each column, say in plain everyday words what it most likely holds, and its unit if the values have one.
For columns with few different values that look like codes or short forms (M/F, 1/2/3, S/C/Q, H-A Worker),
say what each code means.
Only write what the header and values really suggest. If you are not sure, set "sure" to false.
Do not explain columns whose header is already plain words with an obvious meaning; leave them out.

Answer with JSON only, in this shape:
{{"columns": [{{"column": "<header exactly as given>", "name": "<plain words, at most 8>",
 "unit": "<unit or empty>", "sure": true, "codes": {{"<value exactly as given>": "<meaning, at most 6 words>"}}}}]}}"""


def model_ready(timeout: float = 2.0) -> bool:
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=timeout)
        return True
    except OSError:
        return False


def warm_up(model: str) -> float:
    """Load the model into memory once (10 s to a few minutes). Returns seconds."""
    import time
    t = time.time()
    body = json.dumps({"model": model, "prompt": "Say OK.", "stream": False, "keep_alive": "30m"}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=900).read()
    return time.time() - t


def _ask_json(model: str, prompt: str, timeout: float = 600) -> dict:
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json", "keep_alive": "30m",
                       "options": {"temperature": 0, "num_predict": 1500}}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(json.loads(r.read())["response"])


def guess_prompt(cleaned, goal: str | None) -> tuple[str, dict]:
    frame, names = cleaned.frame, cleaned.names or {}
    header = {}
    rows = []
    for c in frame.columns:
        src = names.get(c, c)
        src = src[0] if isinstance(src, list) else src
        header[str(src)] = c
        vals, k = _samples(frame[c])
        rows.append(f"- {src} ({k} different): " + ", ".join(vals))
    return GUESS.format(goal=goal or "(none given)", cols="\n".join(rows)), header


def check_guess(raw: dict, cleaned) -> dict:
    """Keep only what fits the table: real columns, codes that are real values of a column with few values,
    short names that say more than the header. Everything kept is marked a guess."""
    out = {"columns": {}, "codes": {}}
    _, header = guess_prompt(cleaned, None)
    for item in (raw or {}).get("columns", []) if isinstance(raw, dict) else []:
        if not isinstance(item, dict):
            continue
        col = header.get(str(item.get("column", ""))) or _match(str(item.get("column", "")), cleaned.names or {})
        if col is None:
            continue
        name = re.sub(r"\s+", " ", str(item.get("name") or "")).strip().rstrip(".")
        unit = re.sub(r"\s+", " ", str(item.get("unit") or "")).strip().rstrip(".")
        if unit.lower() in ("none", "n/a", "na", "-", "count", "number"):
            unit = ""
        same = re.sub(r"[^a-z]", "", name.lower()) == re.sub(r"[^a-z]", "", str(col).lower())
        if name and not same and len(name.split()) <= 8:
            out["columns"][col] = {"name": name.lower() if not re.search(r"[A-Z]{2,}", name) else name,
                                   "unit": unit if len(unit.split()) <= 3 else "", "by": "guess",
                                   "sure": item.get("sure") is not False}
        vals, k = _samples(cleaned.frame[col], 25)
        real = {v.lower(): v for v in vals}
        if k <= 20 and isinstance(item.get("codes"), dict):
            for key, meaning in item["codes"].items():
                v = real.get(str(key).strip().lower())
                meaning = str(meaning or "").strip().rstrip(".")
                if v is None or not meaning or meaning.lower() == v.lower() or len(meaning.split()) > 6:
                    continue
                out["codes"].setdefault(col, {})[v] = {"meaning": meaning, "by": "guess"}
    return out


def meanings(cleaned, goal: str | None = None, codebook_text: str | None = None, model: str | None = None,
             yours: dict | None = None) -> dict:
    """Every source together; a more trusted source wins. yours: the person's own answers, same shape."""
    out = {"columns": {}, "codes": {}}
    layers = []
    if model:
        try:
            prompt, _ = guess_prompt(cleaned, goal)
            layers.append(check_guess(_ask_json(model, prompt), cleaned))
        except (OSError, ValueError, KeyError):
            pass                                            # no model, or no JSON: the other sources still count
    for c, src in (cleaned.names or {}).items():
        b = built_in(src[0] if isinstance(src, list) else src)
        if b:
            layers.append({"columns": {c: b}, "codes": {}})
    if codebook_text:
        layers.append(read_codebook(codebook_text, cleaned.names or {}))
    if yours:
        layers.append(yours)
    for layer in layers:                                    # later layers are more trusted
        for c, v in layer.get("columns", {}).items():
            out["columns"][c] = dict(v)                    # whole entry: a trusted name never carries a guessed unit
        for c, codes in layer.get("codes", {}).items():
            out["codes"].setdefault(c, {}).update(codes)
    return out


def trusted(m: dict) -> dict:
    """Only what the report may use: from the codebook, the person, or the header itself."""
    return {"columns": {c: v for c, v in m.get("columns", {}).items() if v.get("by") in TRUSTED},
            "codes": {c: {k: v for k, v in codes.items() if v.get("by") in TRUSTED}
                      for c, codes in m.get("codes", {}).items()}}


# ---------------------------------------------------------------- what the person said, for the report

UNIT_WORDS = [(r"\bmonths?\b", "months"), (r"\byears?\b", "years"), (r"\bweeks?\b", "weeks"), (r"\bdays?\b", "days"),
              (r"\bhours?\b", "hours"), (r"\bminutes?\b", "minutes"), (r"\bkilograms?\b|\bkg\b", "kg"),
              (r"\bkilomet(?:er|re)s?\b|\bkm\b", "km"), (r"\bpercent\b|%", "%")]
CURRENCY_WORDS = [(r"\$|\bdollars?\b|\busd\b", "USD"), (r"₹|\brupees?\b|\binr\b|\brs\.?\b", "INR"),
                  (r"€|\beuros?\b|\beur\b", "EUR"), (r"£|\bgbp\b|\bsterling\b", "GBP")]


def said(cleaned, text: str | None) -> dict:
    """The person's own words about the columns (a pasted data dictionary, or 'tenure: months; charges: in dollars')
    as units, currencies and code meanings by clean column name. Only what they wrote; nothing guessed."""
    out = {"units": {}, "currency": {}, "codes": {}, "names": {}}
    if not text or not str(text).strip():
        return out
    lines = "\n".join(re.split(r"\s*;\s*(?=[^;=]{1,40}:)", str(text)))      # 'a: x; b: y' -> one per line
    book = read_codebook(lines, cleaned.names or {})
    for col, v in book["columns"].items():
        words = v["name"]
        out["names"][col] = words
        for pat, code in CURRENCY_WORDS:
            if re.search(pat, words, re.I):
                out["currency"][col] = code
                break
        else:
            for pat, unit in UNIT_WORDS:
                if re.search(pat, words, re.I):
                    out["units"][col] = unit
                    break
    for col, codes in book["codes"].items():
        out["codes"][col] = {k: v["meaning"] for k, v in codes.items()}
    return out


def noun_of(grain: str | None) -> str | None:
    """'one row per customer' -> 'customers'; None when a row is not one thing."""
    m = re.fullmatch(r"one row per ([a-z]+)", str(grain or "").strip().lower())
    if not m or m.group(1) in ("row", "event", "id"):
        return None
    w = m.group(1)
    return w[:-1] + "ies" if w.endswith("y") and w[-2:-1] not in "aeiou" else w + ("es" if w.endswith(("s", "x", "ch", "sh")) else "s")


SUBJECTS = {"they", "it", "he", "she", "customer", "customers", "employee", "employees", "person", "people", "passenger",
            "passengers", "member", "members", "user", "users", "client", "clients", "booking", "bookings", "patient",
            "patients", "student", "students", "climber", "climbers", "account", "accounts", "order", "orders"}


def did_of(text: str | None, noun: str | None = None) -> str | None:
    """'the customer left' -> 'left': the words after the subject, to write 'customers who left'. None when the
    sentence can't be cut cleanly (then the report keeps the column's own name)."""
    words = re.findall(r"[\w'-]+", str(text or "").lower())
    if not words:
        return None
    if words[0] in ("the", "a", "an"):
        words = words[1:]
    subjects = SUBJECTS | ({noun, noun.rstrip("s")} if noun else set())
    if words and words[0] in subjects:
        words = words[1:]
    if words and words[0] in ("has", "have", "had", "was", "were", "is", "are", "did") and len(words) > 1:
        pass
    return " ".join(words) if words else None
