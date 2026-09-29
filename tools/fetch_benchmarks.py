"""Download public benchmarks and real datasets into external/ (git-ignored).

    python tools/fetch_benchmarks.py            # everything (~1.3 GB, safe to re-run)
    python tools/fetch_benchmarks.py sotab raha # just some

Each source has answer keys written by other people, which matters: our own
test cases were written by the same hands that write the code.

Reading files (Part 1, Step 2)
  pollock    HPI, MIT. 2,290 CSVs made by damaging one real file; loading parameters per file.
  wrangling  Alan Turing Institute, MIT. Real CSVs from GitHub and UK government sites with
             hand-labelled dialects (CleverCSV paper). Only links are published, so a file is
             kept only if its MD5 matches the file that was labelled.
  strudel    HPI, Apache-2.0. Real "verbose" CSVs (SAUS, CIUS, DeEx, Troy) with every line
             labelled: metadata, header, group header, data, derived (totals), notes.
  deco       TU Dresden. 1,165 real Enron Excel files; cells labelled Header/Data/Notes/...,
             tables outlined.
Column meaning and targets (Steps 3-4)
  sotab      Uni Mannheim (WDC SOTAB V2). Web tables with columns labelled by schema.org
             type (telephone, price, date, ...). Test + validation sets only.
  openml     OpenML-CC18 (72 classification) + OpenML-CTR23 (35 regression) datasets as
             parquet, plus each dataset's target and per-column kind (numeric/nominal/row id).
Cleaning (Part 2)
  raha       BigDaMa, Apache-2.0. Dirty/clean pairs: hospital, flights, beers, rayyan, tax, movies.
Whole-system questions (Parts 3-7)
  dabench    InfiAgent-DABench, Apache-2.0. 257 analysis questions on 52 CSVs, with answers.
  dabstep    Adyen DABstep, CC-BY-4.0. 450 hard multi-step questions over payments data;
             answers public for the 10 dev tasks only (the rest are a hidden leaderboard).
Real Indian data
  datameet   DataMeet India election data (Lok Sabha / assembly results). No answer keys;
             real names, spellings and layouts.
Reference data (used by the analyst itself, not a benchmark)
  geonames   GeoNames cities15000, CC-BY 4.0: ~26,000 cities of 15,000+ people, so Step 3b
             can recognise a column of place names it has never seen.

Not fetched: RBI's Handbook tables sit behind a bot check that returns an HTML
page instead of the file. Download those in a browser into external/manual/.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "external"
MAX_BYTES = 20 * 1024 * 1024  # skip single CSVs above this in the link-based corpus
UA = {"User-Agent": "analyst-benchmark-fetch (research use)"}


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True)


def sparse_clone(url: str, dest: Path, paths: list[str] | None = None):
    if dest.exists():
        return
    if paths:
        git("clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", url, str(dest))
        git("sparse-checkout", "set", *paths, cwd=dest)
    else:
        git("clone", "-q", "--depth", "1", url, str(dest))


def download(url: str, target: Path, timeout: int = 120) -> Path:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            data = r.read()
        if data[:15].lower().startswith((b"<!doctype html", b"<html")):
            raise RuntimeError(f"{url} returned a web page, not a file")
        target.write_bytes(data)
    return target


def get_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def unzip_once(archive: Path, dest: Path):
    if not dest.exists():
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)


# ---------- reading files ----------

def fetch_pollock():
    dest = EXTERNAL / "pollock"
    sparse_clone("https://github.com/HPI-Information-Systems/Pollock.git", dest, ["polluted_files"])
    print("pollock:", len(list((dest / "polluted_files" / "csv").glob("*.csv"))), "files")


def _wrangling_file(md5: str, urls: list[str], out: Path) -> str:
    target = out / f"{md5}.csv"
    if target.exists():
        return "cached"
    for url in urls:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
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
    dest = EXTERNAL / "csv_wrangling"
    sparse_clone("https://github.com/alan-turing-institute/CSV_Wrangling.git", dest)
    for source in ("github", "ukdata"):
        labelled = {Path(json.loads(line)["filename"]).stem
                    for line in (dest / f"results/test/detection/out_human_{source}.json").read_text().splitlines()
                    if json.loads(line)["status"] == "OK"}
        urls = {}
        for line in (dest / f"urls_{source}.json").read_text().splitlines():
            rec = json.loads(line)
            if rec["md5"] in labelled:
                urls[rec["md5"]] = rec["urls"]
        out = dest / "data" / source
        out.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(lambda m: _wrangling_file(m, urls[m], out), sorted(urls)))
        counts = {k: results.count(k) for k in sorted(set(results))}
        print(f"csv_wrangling/{source}: {len(urls)} labelled files -> {counts}")


def fetch_strudel():
    dest = EXTERNAL / "strudel"
    sparse_clone("https://github.com/lanchiang/strudel.git", dest, ["data"])
    print("strudel:", sorted(p.name for p in (dest / "data").glob("*.jl.gz")))


def fetch_deco():
    dest = EXTERNAL / "deco"
    sparse_clone("https://github.com/ddenron/deco_dataset.git", dest)
    unzip_once(dest / "annotated_files" / "annotated.zip", dest / "files")
    print("deco:", sum(1 for _ in (dest / "files").rglob("*.xls*")), "spreadsheets")


# ---------- column meaning and targets ----------

def fetch_sotab():
    dest = EXTERNAL / "sotab"
    base = "https://data.dws.informatik.uni-mannheim.de/structureddata/sotab/v2/"
    for name in ("CTA_validation_schemaorg.zip", "CTA_test_schemaorg.zip"):
        unzip_once(download(base + name, dest / name, timeout=600), dest / name.removesuffix(".zip"))
    print("sotab:", sum(1 for _ in dest.rglob("*.json.gz")), "tables")


OPENML_SUITES = {"cc18": 99, "ctr23": 353}  # classification, regression


def _openml_one(did: int, out: Path) -> str:
    folder = out / str(did)
    if (folder / "features.json").exists() and any(folder.glob("*.pq")):
        return "cached"
    try:
        desc = get_json(f"https://www.openml.org/api/v1/json/data/{did}")["data_set_description"]
        feats = get_json(f"https://www.openml.org/api/v1/json/data/features/{did}")["data_features"]["feature"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "description.json").write_text(json.dumps(desc, indent=1))
        (folder / "features.json").write_text(json.dumps(feats, indent=1))
        download(desc["parquet_url"], folder / f"dataset_{did}.pq", timeout=600)
        return "ok"
    except Exception as exc:
        return f"failed: {type(exc).__name__}"


def fetch_openml():
    for suite, study in OPENML_SUITES.items():
        out = EXTERNAL / "openml" / suite
        ids = [int(i) for i in get_json(f"https://www.openml.org/api/v1/json/study/{study}")["study"]["data"]["data_id"]]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda d: _openml_one(d, out), ids))
        counts = {k: results.count(k) for k in sorted(set(results))}
        print(f"openml/{suite}: {len(ids)} datasets -> {counts}")


# ---------- cleaning ----------

def fetch_raha():
    dest = EXTERNAL / "raha"
    sparse_clone("https://github.com/BigDaMa/raha.git", dest, ["datasets"])
    print("raha:", sorted(p.name for p in (dest / "datasets").iterdir() if p.is_dir()))


# ---------- whole-system questions ----------

def fetch_dabench():
    dest = EXTERNAL / "dabench"
    sparse_clone("https://github.com/InfiAgent/InfiAgent.git", dest, ["examples/DA-Agent/data"])
    data = dest / "examples" / "DA-Agent" / "data"
    print("dabench:", sum(1 for _ in open(data / "da-dev-questions.jsonl", encoding="utf-8")), "questions,",
          sum(1 for _ in (data / "da-dev-tables").glob("*.csv")), "tables")


def fetch_dabstep():
    dest = EXTERNAL / "dabstep"
    base = "https://huggingface.co/datasets/adyen/DABstep/resolve/main/"
    for folder in ("data/context", "data/tasks"):
        for item in get_json(f"https://huggingface.co/api/datasets/adyen/DABstep/tree/main/{folder}"):
            if item["type"] == "file":
                download(base + item["path"], dest / item["path"], timeout=600)
    print("dabstep:", sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()))


# ---------- real Indian data ----------

def fetch_datameet():
    dest = EXTERNAL / "datameet_elections"
    sparse_clone("https://github.com/datameet/india-election-data.git", dest)
    print("datameet:", sum(1 for _ in dest.rglob("*.csv")), "CSV files")


def fetch_geonames():
    dest = EXTERNAL / "reference"
    archive = download("https://download.geonames.org/export/dump/cities15000.zip", dest / "cities15000.zip")
    unzip_once(archive, dest / "cities15000")
    with open(dest / "cities15000" / "cities15000.txt", encoding="utf-8") as fh:
        rows = sum(1 for _ in fh)
    # Country names and ISO codes; states and provinces worldwide (US ones by postal code).
    download("https://download.geonames.org/export/dump/countryInfo.txt", dest / "countryInfo.txt")
    download("https://download.geonames.org/export/dump/admin1CodesASCII.txt", dest / "admin1CodesASCII.txt")
    print("geonames:", rows, "cities, plus country codes and states/provinces")


SOURCES = {
    "pollock": fetch_pollock, "wrangling": fetch_wrangling, "strudel": fetch_strudel, "deco": fetch_deco,
    "sotab": fetch_sotab, "openml": fetch_openml, "raha": fetch_raha,
    "dabench": fetch_dabench, "dabstep": fetch_dabstep, "datameet": fetch_datameet, "geonames": fetch_geonames,
}

if __name__ == "__main__":
    wanted = sys.argv[1:] or list(SOURCES)
    for name in wanted:
        try:
            SOURCES[name]()
        except Exception as exc:  # one broken source shouldn't stop the others
            print(f"{name}: FAILED - {type(exc).__name__}: {exc}")
