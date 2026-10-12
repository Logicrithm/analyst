"""Analyst Studio: a local page for trying Parts 1 and 2 by hand.

    .venv/Scripts/python app/server.py            then open http://127.0.0.1:8765

Runs only on this computer: it listens on 127.0.0.1 (no other machine can reach it), loads nothing from
the internet, and writes only inside the project folder (uploads in output/uploads/, results in
output/intake/ and output/clean/). Every request from the page carries a token made at start-up, so
another web page in the same browser can't drive it.
"""
from __future__ import annotations

import json
import mimetypes
import secrets
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyst.ask import from_answers  # noqa: E402
from analyst.clean import clean_record  # noqa: E402
from analyst.clean_ask import cleaning_questions  # noqa: E402
from analyst.clean_output import save_cleaning  # noqa: E402
from analyst.clean_suspicious import apply_proposals  # noqa: E402
from analyst.intake import _plain, build_record_and_table, save_record  # noqa: E402

STATIC = Path(__file__).parent / "static"
OUTPUT = ROOT / "output"
UPLOADS = OUTPUT / "uploads"
TOKEN = secrets.token_urlsafe(18)
WORK = threading.Lock()                 # one analysis at a time: they are CPU-heavy
PREVIEW_ROWS = 100
MAX_CHANGES = 2000
DATA_SUFFIXES = {".csv", ".txt", ".tsv", ".xlsx", ".xls", ".json", ".jsonl", ".parquet", ".gz"}

GROUPS = [
    ("Your uploads", UPLOADS, None),
    ("Part 1 test files", ROOT / "testdata" / "files", ROOT / "testdata" / "expected"),
    ("Part 2 test files", ROOT / "testdata" / "clean" / "files", ROOT / "testdata" / "clean" / "expected"),
    ("Your RBI files", ROOT / "external" / "manual", None),
    ("Real data", ROOT / "external" / "real", None),
]


# ---------------------------------------------------------------- what the page asks for

def list_files() -> list[dict]:
    groups = []
    for title, folder, keys in GROUPS:
        if not folder.exists():
            continue
        items = []
        for p in sorted(folder.iterdir()):
            if not p.is_file() or not any(str(p.name).lower().endswith(s) for s in DATA_SUFFIXES):
                continue
            hint = None
            if keys is not None and (keys / f"{p.name}.json").exists():
                hint = json.loads((keys / f"{p.name}.json").read_text(encoding="utf-8")).get("trap")
            items.append({"name": p.name, "path": str(p), "size": p.stat().st_size, "hint": hint})
        groups.append({"title": title, "files": items})
    return groups


def _str(v) -> str:
    v = _plain(v)
    return "" if v is None else str(v)


def _preview(frame, rows=PREVIEW_ROWS) -> dict:
    head = frame.head(rows)
    return {"columns": [str(c) for c in head.columns],
            "rows": [[_str(v) for v in r] for r in head.itertuples(index=False, name=None)],
            "total": int(len(frame))}


def understand(path: str, sheet: str | None, answers: dict, save: bool) -> dict:
    record, res = build_record_and_table(path, sheet=sheet or None, ask=from_answers(answers))
    out = {
        "file": record["file"], "reading": record["reading"],
        "columns": record["columns"], "dataset": record["dataset"], "warnings": record["warnings"],
        "person": {k: record["person"][k] for k in ("goal", "analysis_type", "causal_warning", "target",
                                                     "grain_confirmed", "population", "pii", "columns")},
        "questions": record["person"]["asked"],
        "preview": _preview(res.frame),
    }
    if save:
        out["saved"] = str(save_record(record))
    return _plain(out)


def clean_file(path: str, sheet: str | None, answers: dict, save: bool) -> dict:
    record, res = build_record_and_table(path, sheet=sheet or None, ask=from_answers(answers))
    cleaned = clean_record(record, res=res)              # nothing judged is applied yet
    questions, unclear = cleaning_questions(cleaned)
    asked = []
    for q in questions:
        given = answers.get(q.id)
        answer = given if given in (q.options or []) else q.default
        asked.append({"id": q.id, "question": q.text, "why": q.why, "options": q.options, "answer": answer,
                      "confirmed": given in (q.options or []), "reply": given})
    apply_proposals(cleaned, {a["id"]: a["answer"] for a in asked})
    cleaned.asked = asked
    frame = cleaned.frame
    changed = {}
    for x in cleaned.changes:
        if x["row"] < PREVIEW_ROWS:
            changed.setdefault(str(x["row"]), {})[x["column"]] = f"{_str(x['before'])}  ->  {_str(x['after'])} ({x['rule']})"
    types = next((s for s in cleaned.steps if s["step"] == "types" and s.get("done")), {"columns": {}})["columns"]
    steps = []
    for s in cleaned.steps:
        if s["step"] == "types" and s.get("done"):
            continue
        brief = {k: v for k, v in s.items() if k not in ("removed_rows",)}
        if "removed_rows" in s:
            brief["removed"] = len(s["removed_rows"])
            brief["removed_examples"] = [[_str(v) for v in r["values"]] for r in s["removed_rows"][:5]]
        steps.append(brief)
    out = {
        "file": record["file"],
        "before": {"rows": int(record["reading"]["n_rows"]), "columns": len(record["columns"])},
        "after": {"rows": int(len(frame)), "columns": int(len(frame.columns))},
        "columns": [{"name": c, "from": cleaned.names.get(c), "type": types.get(c, {}).get("type"),
                     "unit": cleaned.units.get(c), "missing": int(frame[c].isna().sum()),
                     "mapping": types.get(c, {}).get("mapping")} for c in frame.columns],
        "steps": steps,
        "changes": {"total": len(cleaned.changes), "shown": cleaned.changes[:MAX_CHANGES]},
        "questions": asked,
        "unclear": [{"row": p["origin"] + 1, "column": p["column"], "value": p["value"], "evidence": p["evidence"]}
                    for p in unclear],
        "flags": cleaned.flags[:500],
        "proposals": {"total": len(cleaned.proposals), "applied": sum(p["applied"] for p in cleaned.proposals)},
        "part1_questions": record["person"]["asked"],
        "preview": _preview(frame), "changed": changed,
    }
    if save:
        folder = save_cleaning(cleaned)
        out["saved"] = {"folder": str(folder),
                        "files": [{"name": n, "url": f"/api/download?file={quote(str((folder / n).relative_to(OUTPUT)))}"}
                                  for n in ("table.csv", "changes.csv", "cleaning.json", "table.parquet", "intake.json")]}
    return _plain(out)


# ---------------------------------------------------------------- the server

class Handler(BaseHTTPRequestHandler):
    server_version = "AnalystStudio/1"

    def log_message(self, fmt, *args):                  # quiet: no request log in the terminal
        pass

    def _send(self, code, body: bytes, kind="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, data):
        self._send(code, json.dumps(data, ensure_ascii=False, allow_nan=False, default=str).encode("utf-8"))

    def _token_ok(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            page = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", TOKEN)
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        if url.path.startswith("/static/"):
            p = (STATIC / url.path[len("/static/"):]).resolve()
            if STATIC.resolve() in p.parents and p.is_file():
                kind = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                return self._send(200, p.read_bytes(), kind)
            return self._send(404, b"not found", "text/plain")
        if url.path == "/api/files":
            if not self._token_ok():
                return self._json(403, {"error": "missing token"})
            return self._json(200, {"groups": list_files()})
        if url.path == "/api/download":
            q = parse_qs(url.query)
            if q.get("token", [""])[0] != TOKEN:
                return self._send(403, b"missing token", "text/plain")
            p = (OUTPUT / unquote(q.get("file", [""])[0])).resolve()
            if OUTPUT.resolve() not in p.parents or not p.is_file():     # only files this app wrote
                return self._send(404, b"not found", "text/plain")
            return self._send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                              {"Content-Disposition": f'attachment; filename="{p.name}"'})
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        url = urlparse(self.path)
        if not self._token_ok():
            return self._json(403, {"error": "missing token"})
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        try:
            if url.path == "/api/upload":
                name = Path(unquote(self.headers.get("X-File-Name", "upload.csv"))).name
                if not any(name.lower().endswith(s) for s in DATA_SUFFIXES):
                    return self._json(400, {"error": f"{name}: not a table file this analyst reads"})
                UPLOADS.mkdir(parents=True, exist_ok=True)
                target = UPLOADS / name
                target.write_bytes(body)
                return self._json(200, {"path": str(target), "name": name})
            data = json.loads(body or b"{}")
            path = data.get("path", "")
            if not path or not Path(path).is_file():
                return self._json(400, {"error": f"no such file: {path}"})
            with WORK:
                if url.path == "/api/understand":
                    return self._json(200, understand(path, data.get("sheet"), data.get("answers") or {},
                                                      bool(data.get("save"))))
                if url.path == "/api/clean":
                    return self._json(200, clean_file(path, data.get("sheet"), data.get("answers") or {},
                                                      bool(data.get("save"))))
            return self._json(404, {"error": "unknown request"})
        except Exception as exc:                          # show the problem on the page, keep running
            return self._json(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-2000:]})


def main(port: int = 8765) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Analyst Studio is running on this computer only: http://127.0.0.1:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
