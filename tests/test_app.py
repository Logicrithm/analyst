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
    """Tests never write into the owner's real checked-files log or feedback."""
    monkeypatch.setattr(server, "CHECKED", tmp_path / "checked")
    monkeypatch.setattr(server, "FEEDBACK", tmp_path / "feedback" / "feedback.jsonl")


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
    assert names == ["table.csv", "table.parquet", "changes.csv", "cleaning.json", "intake.json"]
    assert all((Path(d["saved"]["folder"]) / n).exists() for n in names)


def test_files_checked_are_logged_and_outside_files_copied_once(tmp_path):
    outside = tmp_path / "mine.csv"
    outside.write_bytes((FILES / "c04_categories.csv").read_bytes())
    d1 = server.analyze(str(outside), None, {})
    d2 = server.analyze(str(outside), None, {})
    copies = list((tmp_path / "checked" / "files").iterdir())
    assert len(copies) == 1 and copies[0].read_bytes() == outside.read_bytes()
    assert d1["checked"]["copy"] == d2["checked"]["copy"] == str(copies[0])
    log = (tmp_path / "checked" / "log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log) == 2 and json.loads(log[0])["sha256"] == d1["file"]["sha256"]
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
