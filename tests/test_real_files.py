"""The practical recheck: the whole pipeline on real files, the way the owner would use it.
Each assert is a problem the recheck found and fixed. Skipped when a download is missing."""
from __future__ import annotations

import sys
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from analyst.columns import profile_columns  # noqa: E402
from analyst.meaning import label_columns  # noqa: E402
from analyst.read import read_file  # noqa: E402
from analyst.table import describe_table  # noqa: E402

EXT = ROOT / "external"
RBI = next(iter(sorted((EXT / "manual").glob("ATMAUGUST*.XLSX"))), None)
HOSPITAL = EXT / "raha" / "datasets" / "hospital" / "dirty.csv"
FLIGHTS = EXT / "raha" / "datasets" / "flights" / "dirty.csv"
MYNETA = EXT / "datameet_elections" / "affidavits" / "myneta.2014.csv"
PAYMENTS = EXT / "dabstep" / "data" / "context" / "payments.csv"


@cache
def understand(path: Path):
    res = read_file(path)
    cols = profile_columns(res)
    label_columns(res, cols)
    return {c.name: c for c in cols}, describe_table(res, cols)


def need(path):
    return pytest.mark.skipif(path is None or not Path(path).exists(), reason=f"{path} not downloaded")


@need(RBI)
def test_rbi_numbers_beside_section_rows_are_measures_and_rows_are_banks():
    cols, info = understand(RBI)
    numeric = [c for name, c in cols.items() if c.storage in ("integer", "float")]
    assert numeric and all("could not be labelled" not in (c.semantic_evidence or "") for c in numeric)
    assert info.kind == "cross_sectional"          # columns about transactions don't make rows transactions
    assert info.grain == "one row per bank"


@need(HOSPITAL)
def test_hospital_names_are_not_people_and_phones_with_typos_are_phones():
    cols, _ = understand(HOSPITAL)
    assert cols["name"].semantic != "pii_name"
    assert cols["phone"].semantic == "pii_phone"


@need(FLIGHTS)
def test_flight_times_of_day():
    cols, _ = understand(FLIGHTS)
    assert cols["sched_dep_time"].semantic == "time" and cols["act_dep_time"].semantic == "time"


@need(MYNETA)
def test_election_candidates_parties_and_counts():
    cols, info = understand(MYNETA)
    assert cols["Candidate"].semantic == "pii_name"
    assert cols["Party"].semantic == "nominal"
    assert cols["Criminal Cases"].semantic == "count"
    assert info.grain == "one row per candidate"


@need(PAYMENTS)
def test_payments_reference_is_the_key_and_rows_are_transactions():
    cols, info = understand(PAYMENTS)
    assert cols["psp_reference"].semantic == "id"
    assert info.key == ["psp_reference"] and info.kind == "transactional"
