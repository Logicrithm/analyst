"""Download the public benchmarks into external/ (git-ignored).

    python tools/fetch_benchmarks.py

1. Pollock (HPI, MIT license): 2,290 CSV files made by damaging one real file in
   systematic ways, each with researcher-written loading parameters.
   https://github.com/HPI-Information-Systems/Pollock
2. CSV_Wrangling (Alan Turing Institute, MIT license): real CSV files from GitHub
   and UK government sites whose dialects were labelled by hand for the CleverCSV
   paper (van den Burg et al., 2019). The repo holds links, not files, so we
   download a fixed random sample and keep a file only if its MD5 matches the
   file that was labelled. Dead links and changed files are skipped.
   https://github.com/alan-turing-institute/CSV_Wrangling

Not fetched: RBI's Handbook tables (real Indian Excel files) sit behind a bot
check that returns an HTML page instead of the file. Download those in a
browser and put them in external/manual/.
"""
from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "external"
POLLOCK = EXTERNAL / "pollock"
WRANGLING = EXTERNAL / "csv_wrangling"
SAMPLE_PER_SOURCE = 400
MAX_BYTES = 20 * 1024 * 1024
SEED = 20260925


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True)


def fetch_pollock():
    if not POLLOCK.exists():
        git("clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse",
            "https://github.com/HPI-Information-Systems/Pollock.git", str(POLLOCK))
        git("sparse-checkout", "set", "polluted_files", cwd=POLLOCK)
    print("pollock:", len(list((POLLOCK / "polluted_files" / "csv").glob("*.csv"))), "files")


def _download(md5: str, urls: list[str], out: Path) -> str:
    target = out / f"{md5}.csv"
    if target.exists():
        return "cached"
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "analyst-benchmark-fetch"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read(MAX_BYTES + 1)
        except Exception:
            continue
        if len(data) > MAX_BYTES:
            return "too_big"
        if hashlib.md5(data).hexdigest() != md5:
            return "changed"
        target.write_bytes(data)
        return "ok"
    return "dead"


def fetch_wrangling():
    if not WRANGLING.exists():
        git("clone", "-q", "--depth", "1", "https://github.com/alan-turing-institute/CSV_Wrangling.git", str(WRANGLING))
    rng = random.Random(SEED)
    for source in ("github", "ukdata"):
        labelled = {Path(json.loads(line)["filename"]).stem
                    for line in (WRANGLING / f"results/test/detection/out_human_{source}.json").read_text().splitlines()
                    if json.loads(line)["status"] == "OK"}
        urls = {}
        for line in (WRANGLING / f"urls_{source}.json").read_text().splitlines():
            rec = json.loads(line)
            if rec["md5"] in labelled:
                urls[rec["md5"]] = rec["urls"]
        sample = rng.sample(sorted(urls), min(SAMPLE_PER_SOURCE, len(urls)))
        out = WRANGLING / "data" / source
        out.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda m: _download(m, urls[m], out), sample))
        counts = {k: results.count(k) for k in sorted(set(results))}
        print(f"csv_wrangling/{source}: sampled {len(sample)} of {len(urls)} labelled files -> {counts}")


if __name__ == "__main__":
    what = sys.argv[1:] or ["pollock", "wrangling"]
    if "pollock" in what:
        fetch_pollock()
    if "wrangling" in what:
        fetch_wrangling()
