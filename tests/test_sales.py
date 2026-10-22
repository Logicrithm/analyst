"""The sales review on a made-up shop whose truths are known: busy months, a typing-error order that was
cancelled, cancellations written as C-invoices, prices that never changed, and a closed Saturday."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import server  # noqa: E402
from analyst.explore_relations import trend  # noqa: E402


@pytest.fixture(autouse=True)
def private_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "CHECKED", tmp_path / "checked")
    monkeypatch.setattr(server, "FEEDBACK", tmp_path / "feedback" / "feedback.jsonl")


def _shop(path):
    rng = np.random.default_rng(3)
    products = {f"P{i:03d}": (f"Item number {i}", round(float(rng.uniform(1, 9)), 2)) for i in range(60)}
    rows, inv = [], 100000
    for day in pd.date_range("2022-01-01", "2023-12-31"):
        if day.dayofweek == 5:
            continue                                         # closed on Saturdays
        busy = 3 if day.month in (10, 11, 12) else 1
        for _ in range(int(rng.integers(2, 5)) * busy):
            inv += 1
            cust = int(rng.integers(1, 200))
            for code in rng.choice(list(products), size=3, replace=False):
                name, price = products[code]
                rows.append([str(inv), code, name, int(rng.integers(1, 12)), day + pd.Timedelta(hours=10), price, cust, "UK"])
    rows.append(["C100005", "P001", products["P001"][0], -2, pd.Timestamp("2022-01-05 11:00"), products["P001"][1], 5, "UK"])
    rows.append(["200000", "P002", products["P002"][0], 90000, pd.Timestamp("2023-03-01 10:00"), products["P002"][1], 7, "UK"])
    rows.append(["C200001", "P002", products["P002"][0], -90000, pd.Timestamp("2023-03-01 10:05"), products["P002"][1], 7, "UK"])
    df = pd.DataFrame(rows, columns=["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"])
    df.to_csv(path, index=False)
    return path


def test_the_sales_review_finds_the_planted_facts(tmp_path):
    path = str(_shop(tmp_path / "shop.csv"))
    d = server.analyze(path, None, {"goal": "How have prices changed?", "target": "none", "pii": "keep"}, insights=True)
    I = d["insights"]
    assert I["kind"] == "sales"
    R = I["sales"]
    assert R["compare"]["kind"] == "year"                          # two full years: year on year
    assert R["price"]["same"] > 0.95                              # prices never changed
    assert R["season"]["top3"] == ["October", "November", "December"]
    assert "Saturday" in R["closed"]
    assert [m["units"] for m in R["mistakes"]] == [90000]         # the typing-error order, found
    assert R["answer"]["topic"] == "price" and R["answer"]["question"] == "How have prices changed?"
    assert R["totals"]["orders"] > 1000 and len(R["products"]["curve"]) > 10
    # the C-invoices were read as text, not emptied as numbers
    assert R["returns"]["lines"] >= 1


def test_another_question_picks_another_answer_without_a_new_review(tmp_path):
    path = str(_shop(tmp_path / "shop.csv"))
    a = server.analyze(path, None, {"goal": "Which customers matter?", "target": "none", "pii": "keep"}, insights=True)
    b = server.analyze(path, None, {"goal": "When are we busy?", "target": "none", "pii": "keep"}, insights=True)
    assert a["insights"]["sales"]["answer"]["topic"] == "customers"
    assert b["insights"]["sales"]["answer"]["topic"] == "season" and b["progress"]["reused_cleaning"]


def test_data_that_is_not_sales_explains_the_chosen_column():
    path = str(ROOT / "testdata" / "review" / "files" / "r09_few_rows.csv")
    d = server.analyze(path, None, {"goal": "Predict y", "target": "y", "pii": "keep"}, insights=True)
    assert d["insights"]["kind"] in ("outcome", "none")
    n = server.analyze(path, None, {"goal": "Describe it", "target": "none", "pii": "keep"}, insights=True)
    assert n["insights"]["kind"] in ("describe", "none")       # nothing chosen: the file is described


def test_a_trend_over_many_timestamps_does_not_need_gigabytes():
    t = pd.date_range("2020-01-01", periods=40000, freq="37min")
    frame = pd.DataFrame({"t": t, "y": np.arange(40000) * 0.5 + np.random.default_rng(1).normal(0, 5, 40000)})
    r = trend(frame, "t", "y", remove_season=False)                 # every pair would be 12 GB
    per_day = 0.5 * 24 * 60 / 37
    assert r["direction"] == "+" and abs(r["per_year"]["value"] / 365.25 - per_day) / per_day < 0.05


def test_roles_never_take_a_customers_name_for_the_product_and_skip_a_one_country_column():
    from analyst.sales import find_roles, _service_name
    n = 60
    frame = pd.DataFrame({"Order ID": [f"CA-{i}" for i in range(n)], "Order Date": ["01/02/2017"] * n,
                          "Customer ID": [f"C{i % 9}" for i in range(n)], "Customer Name": [f"Name {i % 9}" for i in range(n)],
                          "Country": ["United States"] * n, "State": [["Texas", "Ohio", "Utah", "Iowa"][i % 4] for i in range(n)],
                          "Product ID": [f"P{i % 7}" for i in range(n)], "Product Name": [f"Thing {i % 7}" for i in range(n)],
                          "Sales": np.arange(n, dtype=float) + 1})
    r = find_roles(frame, {}, {})
    assert (r["product"], r["product_name"], r["customer"], r["region"]) == ("Product ID", "Product Name", "Customer ID", "State")
    assert not _service_name("trimflex flexible post binders") and _service_name("postage") and _service_name("bank charges")
