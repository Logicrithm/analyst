"""The wording trial: can a local language model write the findings in plainer English, without changing a
single number? Run it on your own computer, with Ollama running (https://ollama.com):

    ollama pull qwen2.5:7b                       # once (about 4.7 GB); any instruct model works
    python tools/wording_trial.py                # every exam file; the page opens in output/wording_trial.html
    python tools/wording_trial.py --model llama3.1:8b titanic telco_churn

Nothing is blocked yet. Every rewrite is shown next to the original, with what the number check would say:
  numbers kept     every number in the original is still there
  new number       the rewrite has a number the original doesn't (a made-up or changed number)
  number lost      a number of the original is missing
  longer           the rewrite is much longer than the original
From what goes wrong here, the gate is designed in the next step. Everything stays on this computer.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

OLLAMA = "http://localhost:11434/api/generate"
PROMPT = """You rewrite one finding from a data analysis report so a busy manager with no statistics training
understands it at first reading.

Rules:
- Keep every number exactly as written (same digits, same commas, same %, same units). Do not add any number.
- Do not add facts, causes, advice or opinions that are not in the finding.
- One or two short sentences, plain everyday English, active voice. No jargon.
- If the finding says something is "a link, not proof of cause" or "not a clear difference", keep that meaning.

The question the person asked: {goal}
The finding:
{finding}

Write only the rewritten finding."""

NUM = re.compile(r"[−-]?\d[\d,]*(?:\.\d+)?")


def numbers(text: str) -> list[str]:
    return [n.replace("−", "-").rstrip(".,") for n in NUM.findall(text)]


def rewrite(model: str, goal: str, finding: str) -> str:
    body = json.dumps({"model": model, "prompt": PROMPT.format(goal=goal or "(none given)", finding=finding),
                       "stream": False, "options": {"temperature": 0.2}}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())["response"].strip()


def check(before: str, after: str) -> list[str]:
    a, b = numbers(before), numbers(after)
    out = []
    new = [n for n in b if n not in a]
    lost = [n for n in a if n not in b]
    if new:
        out.append("new number: " + ", ".join(new[:4]))
    if lost:
        out.append("number lost: " + ", ".join(lost[:4]))
    if len(after) > 1.6 * len(before) + 40:
        out.append("longer")
    return out


def main() -> int:
    import copy
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)      # a constant column's correlation: harmless
    import real_exam as E
    from analyst.explain import explain_with_model, gate, model_ready, warm_up
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--model", default="qwen2.5:7b")
    args = ap.parse_args()
    if not model_ready(5):
        print("Ollama is not running. Start it (open the Ollama app, or run 'ollama serve') and try again.")
        return 1
    print(f"Loading {args.model} into memory (first time can take a minute or more)...", flush=True)
    try:
        print(f"  ready in {warm_up(args.model):.0f}s", flush=True)
    except OSError as e:
        print(f"The model did not answer: {e}. Check 'ollama list' shows {args.model}.")
        return 1
    names = args.names or list(E.EXAM)
    rows, start = [], time.time()
    cache = ROOT / "output" / "explain_cache.json"
    for name in names:
        spec = E.EXAM[name]
        path = E.fetch(name, spec)
        if path is None:
            continue
        print(f"\n{name}: analysing the file...", flush=True)
        rep = E.analysis(path, {**spec["answers"], "pii": "keep"})
        R = rep.records
        kind = R.get("pick")
        if not R.get(kind):
            continue
        pick = {"kind": kind, kind: copy.deepcopy(R[kind])}
        built = [f.get("meaning") for f in pick[kind].get("findings", [])]
        t = time.time()
        def show(i, n, title, took):
            print(f"  {i}/{n} {title[:60]}  " + (f"{took:.0f}s" if took is not None else "(saved earlier)"), flush=True)
        done = explain_with_model(pick, spec["answers"].get("goal"), args.model, cache, progress=show)
        refused = {r["finding"]: r for r in done["refused"]}
        for f, b in zip(pick[kind].get("findings", []), built):
            r = refused.get(f["title"])
            rows.append({"file": name, "fact": f"{f['title']}. {f['text']}", "built_in": b or "",
                         "model": r["answer"] if r else (f.get("meaning") if f.get("meaning_by") else ""),
                         "flags": [r["why"]] if r else []})
        print(f"  {name}: {done['kept']} kept, {len(done['refused'])} stopped by the gate ({time.time() - t:.0f}s)")
    ok = sum(1 for r in rows if r["model"] and not r["flags"])
    out = ROOT / "output" / "wording_trial.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_page(rows, args.model, ok, time.time() - start), encoding="utf-8")
    (ROOT / "output" / "wording_trial.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\n{ok} of {len(rows)} explanations passed the gate. Page: {out}")
    return 0


def _page(rows, model, ok, secs) -> str:
    e = html.escape
    items = "".join(
        f'<tr class="{"bad" if r["flags"] else "ok"}"><td class="f">{e(r["file"])}</td><td>{e(r["fact"])}</td>'
        f'<td>{e(r["built_in"])}</td><td>{e(r["model"])}</td>'
        f'<td class="c">{e("; ".join(r["flags"]) or ("passed" if r["model"] else "-"))}</td></tr>' for r in rows)
    return f"""<!doctype html><meta charset="utf-8"><title>Explanation trial</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;margin:24px;color:#1d2433}}table{{border-collapse:collapse;width:100%}}
td,th{{border-top:1px solid #e6e8ec;padding:10px;vertical-align:top;text-align:left}}th{{font-size:13px;color:#667}}
td.f{{color:#667;white-space:nowrap}}tr.bad td.c{{color:#b25e09;font-weight:600}}tr.ok td.c{{color:#067a3c}}
td:nth-child(2),td:nth-child(3),td:nth-child(4){{width:28%}}</style>
<h1>Explanation trial</h1><p>Model: {e(model)} · {ok} of {len(rows)} explanations passed the gate ·
{secs / 60:.0f} minutes. The gate stops a sentence with a number the facts don't have, a claim of cause, or too many
words; the page shows every answer, stopped or not, so the gate can be judged too.</p>
<table><tr><th>File</th><th>The fact</th><th>Built-in meaning</th><th>Model's meaning</th><th>Gate</th></tr>{items}</table>"""


if __name__ == "__main__":
    sys.exit(main())
