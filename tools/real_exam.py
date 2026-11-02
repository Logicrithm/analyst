"""The real-data exam: does a whole report get the answer an expert would give, on data it was not built on?

    python tools/real_exam.py              # downloads what is missing into external/real_exam/, runs every file
    python tools/real_exam.py diamonds     # just one

Each file has a few facts that any analyst who has worked with it agrees on, checked against the report's own
records (the same numbers the report prints). They test judgement, not plumbing: a raw comparison that misleads
(colour J diamonds look dearer, but at the same carat they are cheaper), a gap that comes from another column
(Japanese cars look 14 mpg better, far less at the same weight), the right thing named first.

Our own test files are written by the same hands that write the code, so they can share its blind spots. These
files were not: add one whenever a new kind of data shows a mistake, with the fact the report got wrong.
"""
from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FOLDER = ROOT / "external" / "real_exam"
SEABORN = "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/{}.csv"


def _effect(D, column, level):
    return next((e for e in D["effects"] if e.get("column") == column and e.get("level") == level), None)


def _group(D, name):
    return next((r for r in (D.get("groups") or {}).get("rows", []) if r["group"] == name), None)


def _top(D, n=2):
    return [e["column"] for e in D["explained"][:n]]

TIDY = "https://raw.githubusercontent.com/rfordatascience/tidytuesday/master/data/{}"


def _real(R, column):
    """The real-or-side-effect verdict for a column (outcome.py), or None."""
    return next((r["verdict"] for r in R["outcome"].get("real") or [] if r["column"] == column), None)


def _og(R, column):
    """An outcome group (outcome.py) by column."""
    return next((g for g in R["outcome"]["groups"] if g["column"] == column), None)


def _ov(R, column, group):
    g = _og(R, column)
    return next((r["value"] for r in g["rows"] if r["group"] == group), None) if g else None


def _ts(R, column):
    return next((x for x in R["time"]["series"] if x["column"] == column), None)


def _found(R, key, words):
    return any(all(w.lower() in (f["title"] + " " + f["text"]).lower() for w in words) for f in R[key]["findings"])


def _cleaned_change(R, rule):
    return any(rule in str(g.get("rule", "")) for g in (R["cleaning"].get("changes_summary") or R["cleaning"].get("rules") or []))



EXAM = {
    "diamonds": {
        "url": SEABORN.format("diamonds"), "model": True, "answers": {"goal": "What drives the price of a diamond?", "target": "price"},
        "facts": [
            ("carat (or its dimensions) explains price best", lambda R: _top(R["drivers"], 1)[0] in ("carat", "x", "y", "z")),
            ("colour J looks dearer than G in a raw comparison", lambda R: _effect(R["drivers"], "color", "J")["raw"] > 0),
            ("but at the same size colour J is cheaper than G", lambda R: _effect(R["drivers"], "color", "J")["fair"] < -15),
            ("and the report flags that raw gap as misleading", lambda R: _effect(R["drivers"], "color", "J")["misleading"]),
            ("at the same size the best colour D is dearer than G", lambda R: _effect(R["drivers"], "color", "D")["fair"] > 5),
            ("at the same size the best cut beats Fair", lambda R: (_effect(R["drivers"], "cut", "Fair") or {"fair": 0})["fair"] < -5),
            ("the model clearly beats the best simple rule", lambda R: R["model"]["test"]["pct"]["value"] < R["model"]["rule"]["test"]["pct"]),
        ]},
    "titanic": {
        "url": SEABORN.format("titanic"), "answers": {"goal": "Who survived the Titanic?", "target": "survived"},
        "facts": [
            ("being a woman or a man is what matters most", lambda R: _top(R["drivers"], 1)[0] in ("who", "sex", "adult_male")),
            ("women survived far more than men, other columns held equal", lambda R: (_group(R["drivers"], "woman") or {"fair": 0})["fair"] > 30),
            ("first class beats third class among the same kind of passenger", lambda R: _effect(R["drivers"], "class", "First")["clear"]
             and _effect(R["drivers"], "class", "First")["fair"] > 0),
            ("'alive' (the outcome written again) is not used", lambda R: "alive" not in [e["column"] for e in R["drivers"]["explained"]]),
            ("repeated columns are noticed (embark_town / embarked)", lambda R: any({r["column"], r["said_by"]} == {"embark_town", "embarked"}
                                                                             for r in R["drivers"]["redundant"])),
        ]},
    "mpg": {
        "url": SEABORN.format("mpg"), "answers": {"goal": "What goes with fuel economy (mpg)?", "target": "mpg"},
        "facts": [
            ("weight or engine size is named first", lambda R: _top(R["drivers"], 1)[0] in ("weight", "displacement", "horsepower", "cylinders")),
            ("Japanese cars look about 14 mpg better in a raw comparison, far less at the same weight and engine",
             lambda R: 0 < (_group(R["drivers"], "japan") or {"fair": 99})["fair"] < 7),
        ]},
    "penguins": {
        "url": SEABORN.format("penguins"), "answers": {"goal": "What goes with a penguin's body mass?", "target": "body_mass_g"},
        "facts": [
            ("species or flipper length is named first", lambda R: _top(R["drivers"], 1)[0] in ("species", "flipper_length_mm")),
            ("males are heavier than females of the same species", lambda R: _effect(R["drivers"], "sex", "MALE")["fair"] > 200),
            ("the island gap is the species gap: not clear on its own", lambda R: not _effect(R["drivers"], "island", "Dream")["clear"]),
        ]},
    "tips": {
        "url": SEABORN.format("tips"), "model": True, "answers": {"goal": "What goes with the size of the tip?", "target": "tip"},
        "facts": [
            ("the bill is named first", lambda R: _top(R["drivers"], 1)[0] == "total_bill"),
            ("with so few rows the report does not oversell the model",
             lambda R: R["review"]["verdict"] != "ready to use" or R["model"]["rule"] is not None),
        ]},
    "house_prices": {
        "url": None, "path": ROOT / "output" / "uploads" / "house_prices.csv", "model": True,
        "answers": {"goal": "What drives the price of a flat?", "target": "Amount(in rupees)"},
        "facts": [
            ("size and location are what matter", lambda R: R["drivers"]["main"] == "location"
             and "area" in R["drivers"]["size"]),
            ("Mumbai is the dearest city per sqft", lambda R: R["drivers"]["groups"]["highest"] == "mumbai"),
            # phase 8a: a price report answers first, with evidence in its own units
            ("the report opens with a summary of the typical price and the biggest gaps",
             lambda R: len(R["outcome"].get("summary") or []) >= 3 and "Typical amount" in R["outcome"]["summary"][0]),
            ("location holds like for like: Mumbai against the reference, several times as much",
             lambda R: any(r["column"] == "location" and r["verdict"] == "real" for r in R["outcome"].get("real") or [])),
            ("size has its evidence: doubling the area goes with more than 1.5 times the price",
             lambda R: "doubling" in ((next((g for g in R["outcome"]["groups"] if "area" in g["column"]), {})
                                       .get("evidence") or {}).get("text", ""))),
            ("broken rows (₹1,400 Cr flats, billion-sqft areas) are left out", lambda R: R["screen"]["left_out"] > 20),
            ("carpet and super area are noticed as two definitions", lambda R: R["screen"]["pairs"] != []),
            ("new flats look ~18% dearer, but not at the same city and size",
             lambda R: _effect(R["drivers"], "transaction", "New Property")["misleading"]),
            ("the price-per-sqft column is held out as a leak", lambda R: "price_in_rupees" in __import__("analyst.report",
                                                                    fromlist=["x"])._leaks(R)),
            ("the model explains most of the price on unseen rows (R squared over 0.6)",
             lambda R: R["model"]["test"]["r2"]["value"] > 0.6),
        ]},
    # ---- batch 1 (Oct 2026): sales, churn, people, bookings, surveys, weather, time series, messy text
    "telco_churn": {
        "url": "https://raw.githubusercontent.com/IBM/telco-customer-churn-on-icp4d/master/data/Telco-Customer-Churn.csv",
        "answers": {"goal": "Why do customers leave?", "target": "Churn"},
        "facts": [
            ("the churn rate is 26.5%", lambda R: R["pick"] == "outcome" and abs(R["outcome"]["overall"] - 0.265) < 0.002),
            ("month-to-month contracts churn about 43%, two-year about 3%",
             lambda R: abs(_ov(R, "contract", "Month-to-month") - 0.427) < 0.01 and _ov(R, "contract", "Two year") < 0.04),
            ("new customers (first months) churn most", lambda R: _og(R, "tenure")["rows"][0]["value"] > 0.45),
            ("the first thing to look at is month-to-month customers",
             lambda R: "Month-to-month" in R["outcome"]["actions"][0]["title"]),
            ("the 11 blank total charges are read as empty, not text", lambda R: R["outcome"]["known"] == 7043),
            # step 2, from a professional analyst's report on the same file (numbers checked by hand)
            ("1,655 of the 1,869 who left (89%) were on month-to-month",
             lambda R: ((_og(R, "contract") or {}).get("impact") or {}).get("yes") == 1655),
            ("those who left had monthly charges of 1,39,131 (31% of all)",
             lambda R: (R["outcome"].get("value") or {}).get("column") == "monthlycharges"
             and round(R["outcome"]["value"]["yes"]) == 139131),
            ("the worst combination is month-to-month with fibre: 2,128 customers, 55% left",
             lambda R: (R["outcome"].get("segment") or {}).get("rows") == 2128
             and {R["outcome"]["segment"]["a_group"], R["outcome"]["segment"]["b_group"]} == {"Month-to-month", "Fiber optic"}),
            # step 3a: real or side effect, as the professional found (e-check 29 -> 7 points; contract real but smaller)
            ("paying by e-check is mostly a side effect", lambda R: _real(R, "paymentmethod") == "side"),
            ("tech support is mostly a side effect", lambda R: _real(R, "techsupport") == "side"),
            ("contract is real, but smaller than it looks", lambda R: _real(R, "contract") in ("real", "partly")),
            # step 4: what if 1 in 5 monthly customers moved to a one-year plan (hand-checked: 2,220 still here;
            # 41 to 140 fewer leavers; a professional's estimate, 93 then halved, falls inside)
            ("the contract what-if reaches the 2,220 monthly customers still here, 41 to 140 fewer leavers",
             lambda R: any(w["column"] == "contract" and w["reach"] == 2220 and round(w["low"]) == 41
                           and round(w["high"]) == 140 for w in R["outcome"].get("whatif") or [])),
            ("moving fibre customers to DSL is shown to lose money: their bills fall more than churn saves",
             lambda R: any(w["column"] == "internetservice" and w.get("value_moved", 0) + w.get("value_high", 0) < 0
                           for w in R["outcome"].get("whatif") or [])),
            ("no action is offered on a side effect (tech support, payment method)",
             lambda R: not {w["column"] for w in R["outcome"].get("whatif") or []} & {"techsupport", "paymentmethod"}),
        ]},
    "telco_said": {                       # step 3b: the same file, with the person's own words about it
        "url": None, "path": ROOT / "external" / "real_exam" / "telco_churn.csv",
        "answers": {"goal": "Why do customers leave?", "target": "Churn", "outcome_means": "the customer left",
                    "codebook": "tenure: Number of months the customer has stayed with the company\n"
                                "MonthlyCharges: The amount charged to the customer monthly, in dollars"},
        "facts": [
            # phase 7: the scenario's money up front, how to test it, what the file can't say, and a gap inside a group
            ("the summary gives the scenario's money: $2,581 to $8,726",
             lambda R: any("$2,581 to $8,726" in s for s in R["outcome"].get("summary") or [])),
            ("the contract test plan says a test on 2,220 may be too small to see the low end",
             lambda R: any(w["column"] == "contract" and "too small" in w["plan"]["verdict"] for w in R["outcome"]["whatif"])),
            ("it says the file can't tell why customers left",
             lambda R: any(u.startswith("Why customers left") for u in R["outcome"].get("unknown") or [])),
            ("among monthly customers, tech support still goes with about 20 points less leaving",
             lambda R: any(r["column"] == "techsupport" and (r.get("inside") or {}).get("group") == "Month-to-month"
                           and -25 < r["inside"]["gap"] < -15 for r in R["outcome"]["real"])),
                        ("a row is a customer, and churn = yes is 'left'",
             lambda R: R["outcome"].get("noun") == "customers" and R["outcome"].get("did") == "left"),
            ("tenure is in months", lambda R: (_og(R, "tenure") or {}).get("name") == "Tenure (months)"),
            ("the monthly charges are in dollars", lambda R: (R["outcome"].get("value") or {}).get("unit") == "USD"),
            ("the 11 blank total charges are all tenure 0",
             lambda R: any(b["column"] == "totalcharges" and b["other"] == "tenure" and b["value"] == "0" and b["rows"] == 11
                           for b in R.get("blanks") or [])),
        ]},
    "hr_attrition": {
        "url": "https://raw.githubusercontent.com/IBM/employee-attrition-aif360/master/data/emp_attrition.csv",
        "answers": {"goal": "Why do employees leave?", "target": "Attrition"},
        "facts": [
            ("16.1% of employees left", lambda R: abs(R["outcome"]["overall"] - 0.161) < 0.002),
            ("overtime: about 31% left against 10%", lambda R: abs(_ov(R, "overtime", "yes") - 0.305) < 0.01),
            ("overtime is offered as something to change; age and gender never are",
             lambda R: "overtime" in {w["column"] for w in R["outcome"].get("whatif") or []}
             and not {w["column"] for w in R["outcome"].get("whatif") or []} & {"age", "gender", "maritalstatus"}),
            ("a numeric job level is never written as 'yes'",
             lambda R: all((g.get("mostly") or {}).get("level") not in ("yes", "no") or g["mostly"]["column"] != "joblevel"
                           for g in R["outcome"]["groups"])),
            ("columns with one value (EmployeeCount, Over18, StandardHours) are noticed as saying nothing",
             lambda R: {"employeecount", "over18", "standardhours"} <= {r["column"] for r in R["drivers"]["redundant"] if r.get("constant")}),
            ("no column is wrongly 'said by' another just because it barely varies",
             lambda R: not any(r.get("said_by") == "percentsalaryhike" and r["column"] in ("over18", "employeecount")
                               for r in R["drivers"]["redundant"])),
        ]},
    "hotels": {
        "url": TIDY.format("2020/2020-02-11/hotels.csv"),
        "answers": {"goal": "What drives booking cancellations?", "target": "is_canceled"},
        "facts": [
            ("37% of bookings were cancelled", lambda R: abs(R["outcome"]["overall"] - 0.370) < 0.005),
            ("reservation_status is left out: it records the cancellation itself",
             lambda R: "reservation_status" in {x["column"] for x in R["outcome"]["leaks"]}),
            ("non-refundable deposits are almost all cancelled (a known quirk worth checking)",
             lambda R: (_ov(R, "deposit_type", "Non Refund") or 0) > 0.95),
        ]},
    "salary_survey": {
        "url": TIDY.format("2021/2021-05-18/survey.csv"),
        "answers": {"goal": "What decides salary?", "target": "annual_salary"},
        "facts": [
            ("salaries in several currencies are not mixed: only USD is compared",
             lambda R: R["outcome"]["currency"]["kept"] == "USD" and R["outcome"]["unit"] == "USD"),
            ("the typical US salary is about $79k", lambda R: abs(R["outcome"]["overall"] - 79000) < 2500),
            ("'US', 'USA' and 'United States' are one country", lambda R: not any(
                r["group"] in ("US", "USA", "U.S.") for g in R["outcome"]["groups"] if g["column"] == "country" for r in g["rows"])),
        ]},
    "coffee_survey": {
        "url": TIDY.format("2024/2024-05-14/coffee_survey.csv"),
        "answers": {"goal": "What coffee do people like most?", "target": "none"},
        "facts": [
            ("a survey with nothing chosen is described", lambda R: R["pick"] == "describe"),
            ("of the four tasted coffees, D is liked most on average", lambda R: _found(R, "describe", ["preference", "D scores highest"])),
            ("pourover is the most common favourite drink", lambda R: _found(R, "describe", ["Favorite", "Pourover"])),
            ("'NA' answers are read as empty, not as an answer", lambda R: not _found(R, "describe", ["NA with NA"])),
        ]},
    "chocolate": {
        "url": TIDY.format("2022/2022-01-18/chocolate.csv"),
        "answers": {"goal": "What makes a chocolate bar rated higher?", "target": "rating"},
        "facts": [
            ("cocoa written as '76%' is read as a number", lambda R: _og(R, "cocoa_percent") is not None),
            ("very dark bars (80%+) are rated lower", lambda R: _og(R, "cocoa_percent")["low"]["group"].startswith("80")),
            ("ratings on 0.25 steps are compared by their average", lambda R: R["outcome"]["stat"] == "average"),
        ]},
    "seattle_weather": {
        "url": "https://raw.githubusercontent.com/vega/vega-datasets/main/data/seattle-weather.csv",
        "answers": {"goal": "How does the weather change through the year?", "target": "none"},
        "facts": [
            ("daily rows are read as a time series", lambda R: R["pick"] == "time" and R["time"]["grain"] == "day"),
            ("July and August are the warmest months", lambda R: {"July", "August"} <= set(_ts(R, "temp_max")["season"]["top"])),
            ("rain falls mostly in the winter months", lambda R: _ts(R, "precipitation")["season"]["high"] in ("November", "December", "March", "January")),
            ("four years are too few to call a rainfall trend", lambda R: _found(R, "time", ["precipitation", "no clear direction"])),
        ]},
    "flights": {
        "url": SEABORN.format("flights"),
        "answers": {"goal": "How have passenger numbers grown?", "target": "passengers"},
        "facts": [
            ("year and month in two columns are read as one date", lambda R: R["pick"] == "time" and R["time"]["grain"] == "month"),
            ("passengers grew about 3.8 times from 1949 to 1960", lambda R: abs(_ts(R, "passengers")["growth"]["times"] - 3.76) < 0.02),
            ("July and August are the busiest months", lambda R: {"July", "August"} <= set(_ts(R, "passengers")["season"]["top"])),
        ]},
    "taxis": {
        "url": SEABORN.format("taxis"),
        "answers": {"goal": "What decides how much people tip?", "target": "tip"},
        "facts": [
            ("a taxi trip list is not taken for a sales ledger", lambda R: R["pick"] == "outcome"),
            ("the total is left out: it contains the tip", lambda R: "total" in {x["column"] for x in R["outcome"]["leaks"]}),
            ("cash tips read 0 because they are not recorded, and that is said",
             lambda R: _og(R, "payment") is not None and _og(R, "payment").get("not_recorded") == "cash"),
        ]},
    "iowa_electricity": {
        "url": "https://raw.githubusercontent.com/vega/vega-datasets/main/data/iowa-electricity.csv",
        "answers": {"goal": "How has the mix of electricity sources changed?", "target": "net_generation"},
        "facts": [
            ("renewables went from 3.5% to 38.8% of generation", lambda R: any(
                r["kind"] == "Renewables" and abs(r["first"] - 0.035) < 0.002 and abs(r["last"] - 0.388) < 0.002
                for r in _ts(R, "net_generation")["mix"]["rows"])),
        ]},
    "online_retail": {
        "url": None, "path": ROOT / "output" / "uploads" / "online_retail_II.xlsx",
        "answers": {"goal": "How have prices changed over time?", "target": "none"},
        "facts": [
            ("cancellation invoices (C536379) are kept, not emptied", lambda R: R["sales"]["returns"]["lines"] > 9000),
            ("prices of the same product did not change for most products", lambda R: R["sales"]["price"]["same"] > 0.6),
            ("September to November are the busiest months", lambda R: R["sales"]["season"]["top3"] == ["September", "October", "November"]),
            ("the United Kingdom is about 85% of sales", lambda R: abs(R["sales"]["regions"]["top"][0]["share"] - 0.85) < 0.01),
            ("the mistyped 80,995-item order is caught", lambda R: R["sales"]["mistakes"][0]["units"] == 80995),
            ("with one year, growth is not claimed", lambda R: R["sales"]["compare"]["kind"] == "half"
             and R["sales"]["findings"][0]["title"].startswith("Only one year")),
        ]},
    "superstore": {
        "url": None, "path": ROOT / "output" / "uploads" / "superstore_train.csv",
        "answers": {"goal": "How are sales doing?", "target": "none"},
        "facts": [
            ("total sales are $2.26M", lambda R: abs(R["sales"]["totals"]["sales"] - 2261536.78) < 1),
            ("2018 grew 20.3% on 2017", lambda R: abs(R["sales"]["change"]["sales"] - 0.203) < 0.002),
            ("the busiest months are September, November and December", lambda R: R["sales"]["season"]["top3"] == ["September", "November", "December"]),
            ("the best seller is a product, never a customer's name", lambda R: R["sales"]["products"]["top"][0]["name"].startswith("Canon")),
            ("places are compared by state (country is one value)", lambda R: R["sales"]["regions"]["column"] == "state"),
        ]},
    # ---- batch 2: messier files (free text, running totals, panels, totals inside the data, several answers)
    "wine": {
        "url": TIDY.format("2019/2019-05-28/winemag-data-130k-v2.csv"),
        "answers": {"goal": "What makes a wine score higher?", "target": "points"},
        "facts": [
            ("dearer wines score higher: 92 at $50 and over, 86 under $16",
             lambda R: _og(R, "price")["high"]["value"] >= 91 and _og(R, "price")["low"]["value"] <= 87),
            ("tasting notes: 'simple' goes with lower points",
             lambda R: any(w["word"] == "simple" for x in R["outcome"]["words"] if x["column"] == "description" for w in x["down"])),
            ("about 10,000 copied rows are not counted twice", lambda R: 119_000 < R["outcome"]["known"] < 120_500),
        ]},
    "himalaya": {
        "url": TIDY.format("2020/2020-09-22/members.csv"),
        "answers": {"goal": "What goes with reaching the summit?", "target": "success"},
        "facts": [
            ("38.2% of climbers reached the top", lambda R: abs(R["outcome"]["overall"] - 0.382) < 0.002),
            ("with oxygen 78%, without 26%",
             lambda R: _ov(R, "oxygen_used", "yes") > 0.7 and _ov(R, "oxygen_used", "no") < 0.3),
            ("no advice to act on a past year", lambda R: not any("year" in a["title"].lower() for a in R["outcome"]["actions"])),
        ]},
    "plastics": {
        "url": TIDY.format("2021/2021-01-26/plastics.csv"),
        "answers": {"goal": "Which companies make the most plastic waste?", "target": "none"},
        "facts": [
            ("'Grand Total' rows are taken out, not counted as a company",
             lambda R: not _found(R, "describe", ["grand total,"]) and _found(R, "describe", ["Coca-Cola"])),
            ("'Unbranded' is said not to be one company", lambda R: _found(R, "describe", ["Unbranded is not one"])),
            ("'other' plastic (o) is the biggest type", lambda R: _found(R, "describe", ["made of: o "])),
        ]},
    "sf_rent": {
        "url": TIDY.format("2022/2022-07-05/rent.csv"),
        "answers": {"goal": "How has rent changed and where is it highest?", "target": "price"},
        "facts": [
            ("rent rose: about 1,450 before 2005, 2,600 from 2015",
             lambda R: _ov(R, "year", "before 2005") <= 1500 and _ov(R, "year", "2015 and later") >= 2500),
            ("square feet is read as a number though two thirds are empty", lambda R: _og(R, "sqft")["kind"] == "number"),
            ("San Francisco is far dearer than Oakland (2,195 against 1,275)",
             lambda R: _ov(R, "city", "san francisco") > 1.5 * _ov(R, "city", "oakland")),
        ]},
    "india_covid": {
        "url": "https://raw.githubusercontent.com/imdevskp/covid-19-india-data/master/complete.csv",
        "answers": {"goal": "How did cases grow across states?", "target": "none"},
        "facts": [
            ("a running total: 1,964,536 cases by 6 August 2020, not the sum of the rows",
             lambda R: R["time"]["series"][0]["running"] and round(R["time"]["series"][0]["total"]) == 1_964_536),
            ("Maharashtra has the most", lambda R: R["time"]["series"][0]["leaders"][0]["entity"] == "Maharashtra"),
            ("July 2020 had the most new cases", lambda R: _found(R, "time", ["Busiest month: Jul 2020"])),
        ]},
    "mobile": {
        "url": TIDY.format("2020/2020-11-10/mobile.csv"),
        "answers": {"goal": "How did mobile phone use grow?", "target": "mobile_subs"},
        "facts": [
            ("the middle country went from 0 to about 114 per 100 people (1990 to 2017)",
             lambda R: R["time"]["series"][0]["by_period"][0]["value"] < 1
             and abs(R["time"]["series"][0]["by_period"][-1]["value"] - 113.9) < 1),
            ("Hong Kong is highest in 2017", lambda R: R["time"]["series"][0]["leaders"][0]["entity"] == "Hong Kong"),
        ]},
    "food": {
        "url": TIDY.format("2020/2020-02-18/food_consumption.csv"),
        "answers": {"goal": "Which foods cause the most CO2?", "target": "co2_emmission"},
        "facts": [
            ("beef causes the most, soybeans the least",
             lambda R: _og(R, "food_category")["high"]["group"] == "Beef" and _og(R, "food_category")["low"]["group"] == "Soybeans"),
        ]},
    "penguins_species": {
        "url": SEABORN.format("penguins"), "answers": {"goal": "What tells the species apart?", "target": "species"},
        "facts": [
            ("three species, shares shown", lambda R: R["outcome"]["kind"] == "classes" and len(R["outcome"]["classes"]) == 3),
            ("every penguin on Torgersen is an Adelie",
             lambda R: next(r for r in _og(R, "island")["rows"] if r["group"] == "Torgersen")["mix"].get("Adelie") == 1.0),
        ]},
}


def fetch(name, spec) -> Path | None:
    if spec.get("path"):
        return spec["path"] if Path(spec["path"]).exists() else None
    path = FOLDER / f"{name}.csv"
    if not path.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(spec["url"], timeout=60) as r:
                path.write_bytes(r.read())
        except OSError as exc:
            print(f"  {name}: could not download ({exc})")
            return None
    return path


def analysis(path, answers):
    """What the Studio shows: the analysis and its report, no model."""
    from analyst.clean import clean
    from analyst.explore import explore_cleaned
    from analyst.features import features_cleaned
    from analyst.report import build_report, records_of
    cleaned = clean(path, answers=answers)
    explored = explore_cleaned(cleaned)
    target = answers.get("target")
    featured = features_cleaned(cleaned) if target and target != "none" else None
    return build_report(records_of(cleaned, explored, featured))


def run(names) -> int:
    from analyst.report import report, to_html, untraced
    passed = total = 0
    for name in names:
        spec = EXAM[name]
        path = fetch(name, spec)
        if path is None:
            print(f"{name}: skipped (no file)")
            continue
        start = time.time()
        rep = report(path, answers={**spec["answers"], "pii": "keep"}) if spec.get("model") else \
            analysis(path, {**spec["answers"], "pii": "keep"})
        R = rep.records
        bad = untraced(rep)
        try:
            to_html(rep)                                   # the page the Studio shows must build too
            page = None
        except Exception as exc:
            page = f"{type(exc).__name__}: {exc}"
        print(f"{name} ({time.time() - start:.0f}s)")
        for said, check in spec["facts"] + [("every number in the report comes from a record", lambda R: not bad),
                                            ("the report page builds" + (f" [{page}]" if page else ""), lambda R: not page)]:
            try:
                ok = bool(check(R))
            except (KeyError, TypeError, IndexError, StopIteration) as exc:
                ok, said = False, f"{said} [missing: {type(exc).__name__}]"
            passed, total = passed + ok, total + 1
            print(f"  {'pass' if ok else 'FAIL'}  {said}")
    print(f"\n{passed} of {total} facts right")
    return 0 if passed == total else 1


if __name__ == "__main__":
    asked = sys.argv[1:] or list(EXAM)
    sys.exit(run([n for n in asked if n in EXAM]))
