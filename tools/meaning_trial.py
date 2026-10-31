"""Can the local model say what each column and code means? One question per file, about a minute each.

    python tools/meaning_trial.py titanic telco_churn himalaya coffee_survey penguins
    (page: output/meaning_trial.html)

Every guess is shown next to the column's real values, so you can mark which ones are right. Nothing here reaches a
report: in the Studio a guess is only used once you confirm it.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))


def main() -> int:
    warnings.filterwarnings("ignore")
    import real_exam as E
    from analyst.clean import clean
    from analyst.explain import model_ready, warm_up
    from analyst.meanings import _ask_json, _samples, built_in, check_guess, guess_prompt
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--model", default="qwen2.5:7b")
    a = ap.parse_args()
    if not model_ready(5):
        print("Ollama is not running. Open the Ollama app (or run 'ollama serve') and try again.")
        return 1
    print(f"Loading {a.model} (can take a minute)...", flush=True)
    print(f"  ready in {warm_up(a.model):.0f}s", flush=True)
    names = a.names or ["titanic", "telco_churn", "himalaya", "coffee_survey", "penguins"]
    rows, start = [], time.time()
    for name in names:
        spec = E.EXAM[name]
        path = E.fetch(name, spec)
        if path is None:
            continue
        c = clean(path, answers={**spec["answers"], "pii": "keep"})
        prompt, _ = guess_prompt(c, spec["answers"].get("goal"))
        print(f"{name}: asking about {len(c.frame.columns)} columns...", flush=True)
        t = time.time()
        try:
            raw = _ask_json(a.model, prompt)
        except (OSError, ValueError) as e:
            print(f"  no answer: {e}")
            continue
        g = check_guess(raw, c)
        print(f"  {len(g['columns'])} columns and {sum(map(len, g['codes'].values()))} codes explained "
              f"({time.time() - t:.0f}s)", flush=True)
        for col in c.frame.columns:
            src = c.names.get(col, col)
            src = src[0] if isinstance(src, list) else src
            vals, k = _samples(c.frame[col])
            b = built_in(src)
            gc = g["columns"].get(col)
            codes = g["codes"].get(col, {})
            rows.append({"file": name, "column": str(src), "values": f"{k} different: " + ", ".join(vals),
                         "built_in": (b["name"] + (f" ({b['unit']})" if b["unit"] else "")) if b else "",
                         "guess": (gc["name"] + (f" ({gc['unit']})" if gc.get("unit") else "")
                                   + ("" if gc.get("sure", True) else "  [not sure]")) if gc else "",
                         "codes": "; ".join(f"{k} = {v['meaning']}" for k, v in codes.items())})
    out = ROOT / "output" / "meaning_trial.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    (ROOT / "output" / "meaning_trial.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    e = html.escape
    body = "".join(f"<tr><td class=f>{e(r['file'])}</td><td><b>{e(r['column'])}</b></td><td class=v>{e(r['values'])}</td>"
                   f"<td>{e(r['built_in'])}</td><td>{e(r['guess'])}</td><td>{e(r['codes'])}</td></tr>" for r in rows)
    out.write_text(f"""<!doctype html><meta charset=utf-8><title>Column meaning trial</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;margin:24px;color:#1d2433}}table{{border-collapse:collapse;width:100%}}
td,th{{border-top:1px solid #e6e8ec;padding:8px;vertical-align:top;text-align:left}}th{{font-size:13px;color:#667}}
td.f,td.v{{color:#667;font-size:13px}}</style><h1>Column meaning trial</h1>
<p>Model: {e(a.model)} &middot; {(time.time() - start) / 60:.1f} minutes. Check the "Model's guess" and "Codes" columns
against the real values: which are right, which are wrong?</p>
<table><tr><th>File</th><th>Column</th><th>Its values</th><th>Read from the header</th><th>Model's guess</th>
<th>Codes</th></tr>{body}</table>""", encoding="utf-8")
    print(f"\nPage: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
