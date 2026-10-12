"""Analyst Studio: the local page's server. Answers reach Parts 1 and 2, results are plain JSON, it
refuses requests without the start-up token, serves downloads only from output/, and listens only on
this computer."""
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


def test_understand_and_clean_give_plain_json_and_obey_answers():
    u = server.understand(str(ROOT / "testdata" / "files" / "12_ambiguous_dates.csv"), None,
                          {"date_order:txn_date": "month first"}, False)
    json.dumps(u, allow_nan=False)
    assert any(q["id"] == "date_order:txn_date" and q["answer"] == "month first" for q in u["questions"])
    c = server.clean_file(str(FILES / "c04_categories.csv"), None, {"typo:city:Bangaluru": "yes"}, False)
    json.dumps(c, allow_nan=False)
    assert c["proposals"] == {"total": 1, "applied": 1} and c["questions"][0]["confirmed"]
    assert "Bengaluru" in [row[1] for row in c["preview"]["rows"]][23:24]
    no = server.clean_file(str(FILES / "c04_categories.csv"), None, {}, False)
    assert no["proposals"]["applied"] == 0 and no["questions"][0]["answer"] == "no"


def test_file_list_shows_what_test_files_hide():
    groups = {g["title"]: g["files"] for g in server.list_files()}
    item = next(f for f in groups["Part 2 test files"] if f["name"] == "c04_categories.csv")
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
    req = urllib.request.Request(running + "/api/clean", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403


def test_it_listens_only_on_this_computer():
    assert '("127.0.0.1", port)' in (ROOT / "app" / "server.py").read_text(encoding="utf-8")
