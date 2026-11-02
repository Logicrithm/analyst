"""Analyst Studio: the local page's server. Answers reach Parts 1 and 2, results are plain JSON grouped
for the page and named as the page shows them, it refuses requests without the start-up token, serves
downloads only from output/, and listens only on this computer."""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT))

import server  # noqa: E402

FILES = ROOT / "testdata" / "clean" / "files"


@pytest.fixture(autouse=True)
def private_logs(tmp_path, monkeypatch):
    """Tests never write into the owner's real checked-files log or feedback, and start with no cached results."""
    monkeypatch.setattr(server, "CHECKED", tmp_path / "checked")
    monkeypatch.setattr(server, "FEEDBACK", tmp_path / "feedback" / "feedback.jsonl")
    server.CACHE.clear()


def test_switching_steps_does_not_redo_the_work(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DISK", tmp_path)                # no saved copy: the first open does the work
    path = str(ROOT / "testdata" / "explore" / "files" / "d11_confounded.csv")
    answers = {"goal": "Do ice cream sales go with drownings?", "pii": "keep"}
    import time
    t = time.time(); server.analyze(path, None, answers); first = time.time() - t
    t = time.time(); d = server.analyze(path, None, answers, explore=True); explore = time.time() - t
    t = time.time(); again = server.analyze(path, None, answers, explore=True); cached = time.time() - t
    assert again["explore"] == d["explore"] and explore < 0.5 * first and cached < 0.2 * first   # Parts 1-2 not redone


def test_the_review_step_and_its_saved_record():
    path = str(ROOT / "testdata" / "review" / "files" / "r09_few_rows.csv")
    answers = {"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"}
    d = server.analyze(path, None, answers, reviewing=True)
    json.dumps(d, allow_nan=False)
    assert d["review"]["verdict"] == "use with care" and d["review"]["checks"][0]["title"] == "Few rows"
    assert "model" in d                                                 # the review needs the model: made too
    saved = server.analyze(path, None, answers, save=True)
    assert {"review.json", "report.html", "report.md"} <= {f["name"] for f in saved["saved"]["files"]}
    rep = server.analyze(path, None, answers, reporting=True)["report"]
    assert rep["sections"][0]["title"] == "Summary"            # the analysis report: no model verdict on top
    none = server.analyze(str(FILES / "c04_categories.csv"), None, {}, reviewing=True)
    assert "error" in none["review"]                                    # no outcome chosen: said, not crashed


def test_overview_trend_is_the_typical_value_per_month(tmp_path):
    """The overview's chart: the chosen outcome (or the main amount) per month, as the median of that month's rows."""
    import pandas as pd
    days = pd.date_range("2024-01-01", periods=120, freq="D")
    spend = [100 + d.month * 10 for d in days]                    # Jan 110, Feb 120, Mar 130, Apr 140
    path = tmp_path / "daily.csv"
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "price": [5.0] * 120, "spend_rs": spend}).to_csv(path, index=False)
    tr = server.analyze(str(path), None, {"target": "spend_rs"})["trend"]
    assert tr["column"] == "spend_rs" and tr["labels"] == ["2024-01", "2024-02", "2024-03", "2024-04"]
    assert tr["values"] == [110.0, 120.0, 130.0, 140.0] and tr["rows"] == [31, 29, 31, 29]
    assert server.analyze(str(FILES / "c04_categories.csv"), None, {})["trend"] is None      # no dates: no chart


def test_analyze_gives_plain_json_and_obeys_answers():
    u = server.analyze(str(ROOT / "testdata" / "files" / "12_ambiguous_dates.csv"), None,
                       {"date_order:txn_date": "month first"})
    json.dumps(u, allow_nan=False)
    assert any(q["id"] == "date_order:txn_date" and q["answer"] == "month first" for q in u["questions"])
    assert any(w["flag"] == "ambiguous_date_format" and w["where"] == "column:txn_date" for w in u["warnings"])
    c = server.analyze(str(FILES / "c04_categories.csv"), None, {"typo:city:Bangaluru": "yes"})
    json.dumps(c, allow_nan=False)
    assert c["proposals"] == {"total": 1, "applied": 1} and c["decisions"][0]["confirmed"]
    assert c["preview"]["rows"][23][1] == "Bengaluru"
    no = server.analyze(str(FILES / "c04_categories.csv"), None, {})
    assert no["proposals"]["applied"] == 0 and no["decisions"][0]["answer"] == "no"


def test_page_data_is_grouped_and_uses_page_names():
    d = server.analyze(str(FILES / "c01_money_formats.csv"), None, {})
    amount = next(g for g in d["fixes"]["groups"] if g["column"] == "amount")
    assert amount["count"] == 64 and amount["examples"][0]["before"].startswith("₹")
    assert d["health"]["personal"] == ["customer"] and d["table"]["key"] == ["invoice_id"]
    assert any(w["where"] == "column:customer" for w in d["warnings"])
    col = next(c for c in d["columns"] if c["name"] == "amount")
    assert col["unit"] == "INR" and col["chart"]["kind"] == "range"
    assert col["chart"]["outside"] == 0 and sum(col["chart"]["counts"]) == 80      # nothing far out: nothing left off


def test_saving_writes_the_files_and_links_to_them():
    d = server.analyze(str(FILES / "c04_categories.csv"), None, {}, save=True)
    names = [f["name"] for f in d["saved"]["files"]]
    assert names == ["table.csv", "table.parquet", "changes.csv", "cleaning.json", "intake.json", "exploration.json",
                     "report.html", "report.md"]          # no outcome chosen: nothing to feature, no model
    assert all((Path(d["saved"]["folder"]) / n).exists() for n in names)


def test_files_checked_are_logged_and_outside_files_copied_once(tmp_path):
    outside = tmp_path / "mine.csv"
    outside.write_bytes((FILES / "c04_categories.csv").read_bytes())
    d1 = server.analyze(str(outside), None, {})
    d2 = server.analyze(str(outside), None, {})                     # the same again: served from the cache
    d3 = server.analyze(str(outside), None, {"goal": "Why?"})       # a new goal: the cleaning is reused
    d4 = server.analyze(str(outside), None, {"pii": "keep"})        # a cleaning answer: cleaned again
    copies = list((tmp_path / "checked" / "files").iterdir())
    assert len(copies) == 1 and copies[0].read_bytes() == outside.read_bytes()
    assert d1["checked"]["copy"] == d2["checked"]["copy"] == d3["checked"]["copy"] == d4["checked"]["copy"] == str(copies[0])
    assert d3["person"]["goal"] == "Why?" and d3["progress"]["reused_cleaning"]
    log = (tmp_path / "checked" / "log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log) == 2 and json.loads(log[0])["sha256"] == d1["file"]["sha256"]   # one line per real cleaning
    inside = server.analyze(str(FILES / "c01_money_formats.csv"), None, {})       # inside the project: no copy
    assert inside["checked"] == {"copy": None, "kept_in_project": True}


def test_feedback_is_saved_listed_and_deleted():
    with pytest.raises(ValueError):
        server.save_feedback({"verdict": "maybe"})
    a = server.save_feedback({"file": {"name": "x.csv", "path": "C:/x.csv", "sha256": "abc"}, "view": "columns",
                              "about": {"kind": "column", "id": "amount", "label": "the column “amount”"},
                              "verdict": "wrong", "text": "42 Lac should be 4200000", "context": {"summary": "text"}})
    server.save_feedback({"file": {"sha256": "other"}, "verdict": "idea", "text": "show charts"})
    assert [e["id"] for e in server.list_feedback("abc")] == [a["id"]]
    assert len(server.list_feedback(None)) == 2
    assert server.delete_feedback(a["id"]) and server.list_feedback("abc") == []
    assert not server.delete_feedback("nope")


READ = ROOT / "testdata" / "files"
LATER = {"goal", "analysis_type", "target", "grain", "population", "last_period", "leakage", "gaps", "after", "outcome_means", "codebook", "cant_change", "after_cols"}


def test_every_question_has_a_deliberate_effect():
    """A new question in ask.py must be placed on purpose, not fall into 'later' by default."""
    import re
    src = (ROOT / "analyst" / "ask.py").read_text(encoding="utf-8")
    asked = set(re.findall(r'(?:Question|_order_question)\(\s*f?"([a-z_]+)', src))
    assert asked == set(server.EFFECTS) | LATER


def _table(d):
    return [d["preview"], d["table"]["rows"], [c["name"] for c in d["columns"]], d["fixes"]["total"]]


def _understood(d):
    return [(c["name"], c["meaning"], c["profile"]["type"]) for c in d["columns"]]


@pytest.mark.parametrize("path, qid, other, effect", [
    (READ / "12_ambiguous_dates.csv", "date_order:txn_date", "month first", "cleaning"),
    (READ / "32_duplicate_rows.csv", "duplicates", "no", "cleaning"),
    (READ / "17_pii_customers.csv", "pii", "leave out", "cleaning"),
    (READ / "10_numeric_codes.csv", None, "counts or amounts", "columns"),
    (READ / "07_report_with_title_rows.csv", "totals", "no", "noted"),
    (READ / "01_clean_customers.csv", "goal", "Why do customers leave?", "later"),
    (READ / "01_clean_customers.csv", "population", "sample", "later"),
])
def test_each_answer_changes_what_the_page_says_it_changes(path, qid, other, effect):
    base = server.analyze(str(path), None, {})
    q = next(x for x in base["questions"] if (x["id"] == qid if qid else x["id"].startswith("codes:")))
    assert q["effect"] == effect and q["answer"] != other
    d = server.analyze(str(path), None, {q["id"]: other})
    assert (_table(d) != _table(base)) == (effect == "cleaning")
    if effect == "columns":
        assert _understood(d) != _understood(base) and _table(d)[0] == _table(base)[0]
    if effect in ("noted", "later"):
        assert _understood(d) == _understood(base)


def test_where_the_changes_are_adds_up():
    late = server.analyze(str(FILES / "h1_combined_late.csv"), None, {})
    for g in late["fixes"]["groups"]:
        assert sum(g["bins"]) == g["count"] and len(g["bins"]) == server.BINS
        assert sum(g["bins"][: server.BINS * 2 // 3 - 1]) == 0        # this file is clean for its first 1,000 rows
    money = server.analyze(str(FILES / "c01_money_formats.csv"), None, {})
    discount = next(g for g in money["fixes"]["groups"] if g["column"] == "discount")
    assert discount.get("mapping") and sum(discount["bins"]) == discount["count"]
    assert money["changed"]["0"]["discount"][:2] == ["0%", "0.0"]                # a mapped column shows per cell too


def test_before_and_after_for_decisions_and_removed_rows():
    d = server.analyze(str(FILES / "c06_impossible_values.csv"), None, {})
    age = next(x for x in d["decisions"] if x["column"] == "age")
    assert age["count"] == 2 and age["examples"] == [{"row": 10, "before": "-4", "after": ""},
                                                     {"row": 31, "before": "207", "after": ""}]
    typo = server.analyze(str(FILES / "c04_categories.csv"), None, {})["decisions"][0]
    assert (typo["examples"][0]["before"], typo["examples"][0]["after"]) == ("Bangaluru", "Bengaluru")
    dup = next(s for s in server.analyze(str(FILES / "c08_duplicates_whitespace.csv"), None, {})["steps"]
               if s["step"] == "duplicates")
    assert dup["removed"] == 4 and len(dup["examples"]) == 4 and all(e["row"] > 1 and e["values"] for e in dup["examples"])


def test_findings_for_the_page_and_the_saved_record():
    path = str(ROOT / "testdata" / "explore" / "files" / "d11_confounded.csv")
    answers = {"goal": "Do ice cream sales go with drownings?", "pii": "keep"}
    assert "explore" not in server.analyze(path, None, answers)          # only when asked: it takes time
    d = server.analyze(path, None, answers, explore=True)
    json.dumps(d, allow_nan=False)
    x = d["explore"]
    assert x["tests"] == 3 and x["reported"] == 2
    held = next(f for f in x["findings"] if not f["reported"])
    assert held["columns"] == ["ice_cream_sales", "drownings"] and "temperature_c" in held["why_not"]
    assert all(f["chart"]["type"] == "scatter" and len(f["chart"]["x"]) == 365 for f in x["findings"])
    saved = server.analyze(path, None, answers, save=True)
    assert "exploration.json" in [f["name"] for f in saved["saved"]["files"]]
    rec = json.loads((Path(saved["saved"]["folder"]) / "exploration.json").read_text(encoding="utf-8"))
    assert rec["tests"] == 3 and len(rec["findings"]) == 3


def test_file_list_shows_what_test_files_hide():
    groups = {g["title"]: g["files"] for g in server.list_files()}
    item = next(f for f in groups["Practice: messy data to clean"] if f["name"] == "c04_categories.csv")
    assert "typo" in item["hint"]


@pytest.fixture()
def running():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _get(url, token=None):
    req = urllib.request.Request(url, headers={"X-Token": token} if token else {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_token_downloads_and_the_page(running):
    status, page = _get(running + "/")
    assert status == 200 and server.TOKEN.encode() in page
    assert _get(running + "/api/files")[0] == 403                      # no token: refused
    assert _get(running + "/api/files", server.TOKEN)[0] == 200
    outside = f"{running}/api/download?file=..%5C..%5CDONE.md&token={server.TOKEN}"
    assert _get(outside)[0] == 404                                     # only files under output/
    req = urllib.request.Request(running + "/api/analyze", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403


def test_it_listens_only_on_this_computer():
    assert '("127.0.0.1", port)' in (ROOT / "app" / "server.py").read_text(encoding="utf-8")


def test_the_background_job_makes_every_step_once_and_says_how_far_it_got():
    import time
    path = str(ROOT / "testdata" / "review" / "files" / "r09_few_rows.csv")
    answers = {"goal": "Predict y", "target": "y", "analysis_type": "predictive", "pii": "keep"}
    old = server.BACKGROUND_WAIT
    server.BACKGROUND_WAIT = 0
    try:
        d = server.analyze(path, None, answers, background=True)       # returns at once, before any analysis
        assert "report" not in d and [s["step"] for s in d["progress"]["steps"]] == server.STEPS
        for _ in range(600):
            p = server.progress(path, None, answers)
            if p["finished"]:
                break
            time.sleep(0.2)
        assert p["known"] and p["finished"] and not p["errors"]
        assert all(s["state"] in ("done", "skipped") for s in p["steps"])
        state = server.CACHE[server._key(path, None, answers)]
        made = {k: id(state[k]) for k in ("insights_page", "explored", "featured", "report")}
        d = server.analyze(path, None, answers, reporting=True)       # a click after: nothing made again
        assert {k: id(state[k]) for k in made} == made
        assert d["report"]["html"] and d["explore"] and d["insights"] and "model" not in d   # no model unless asked
    finally:
        server.BACKGROUND_WAIT = old


def test_a_new_outcome_reuses_the_cleaning_but_not_the_analysis():
    path = str(ROOT / "testdata" / "review" / "files" / "r09_few_rows.csv")
    a = server.analyze(path, None, {"goal": "Predict y", "target": "y", "pii": "keep"}, features=True)
    b = server.analyze(path, None, {"goal": "Predict y", "target": "none", "pii": "keep"}, features=True)
    assert b["progress"]["reused_cleaning"] and b["features"]["target"] is None and a["features"]["target"] == "y"
    assert server.progress(path, None, {"goal": "never asked"}) == {"known": False}
