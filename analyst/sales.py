"""Sales data, analysed the way a sales analyst would: what sold, when, to whom, at what price, and what to do.

    review = sales_review(cleaned)      # None when the table is not sales lines (no date, or no amount)

A table of sales lines (an invoice line, an order line, a bill line) has a date, an amount (or a quantity and a
price), and usually an order number, a product, a customer and a place. The columns are found by their role:
their name in plain words and what their values look like. Then, before anything is counted:
  cancellations and returns  an order number starting with a letter C, or a negative quantity or amount: kept
                             aside and reported on their own, never counted as sales
  non-product lines          postage, carriage, fees, bank charges, discounts, manual adjustments, test items,
                             vouchers: not things sold
  zero or negative price     damages and write-offs
  orders cancelled in full   a sale line that a cancellation undoes exactly (same customer, product, quantity):
                             a mistyped order of 80,995 items is not a sale
Then two periods are compared: the last twelve full months against the twelve before when there are two years,
otherwise the later half of the full months against the earlier half. A month the data only partly covers is
shown but left out of comparisons.

Every finding is a sentence built from the numbers here, in plain words, and every number is in the record.
"""
from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd
from .numfmt import indian

ROLE_WORDS = {
    "date": {"date", "time", "timestamp", "day", "created", "invoicedate", "orderdate", "billdate", "when", "dt"},
    "quantity": {"qty", "quantity", "units", "unit", "pieces", "pcs", "nos", "sold", "volume"},
    "price": {"price", "rate", "mrp", "unitprice", "cost"},
    "amount": {"amount", "sales", "sale", "revenue", "total", "value", "turnover", "net", "gross", "billamount", "amt"},
    "order": {"invoice", "inv", "order", "bill", "receipt", "transaction", "txn", "voucher", "ticket"},
    "product": {"product", "item", "stock", "sku", "description", "article", "material", "stockcode", "goods", "name"},
    "customer": {"customer", "client", "buyer", "party", "account", "member", "shopper", "user"},
    "region": {"country", "city", "state", "region", "store", "branch", "location", "zone", "area", "market", "outlet"},
}
SERVICE_WORDS = {"postage", "post", "carriage", "delivery", "shipping", "freight", "courier", "fee", "fees", "charge",
                 "charges", "commission", "discount", "adjustment", "adjust", "manual", "test", "voucher", "dotcom",
                 "amazonfee", "packing", "handling", "cruk", "samples", "sample", "bad", "debt"}
SERVICE_ALWAYS = {"postage", "adjustment", "adjust", "voucher", "dotcom", "dotcomgiftshop", "amazonfee", "commission",
                  "fee", "fees"}             # never in a product's name: 'Post Binders' and 'Carriage Clock' are products
SERVICE_CODES = {"POST", "DOT", "M", "D", "S", "C2", "B", "CRUK", "ADJUST", "AMAZONFEE", "BANK CHARGES", "PADS"}
CURRENCY_BY_COUNTRY = {"united kingdom": "£", "uk": "£", "england": "£", "india": "₹", "united states": "$", "usa": "$",
                       "us": "$", "germany": "€", "france": "€", "netherlands": "€", "spain": "€", "italy": "€",
                       "ireland": "€", "eire": "€", "belgium": "€", "portugal": "€", "austria": "€", "finland": "€"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MIN_ROWS = 50


def _words(name) -> set[str]:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    w = {x.lower() for x in re.split(r"[^0-9A-Za-z]+", s) if x}
    return w | {re.sub(r"[^a-z]", "", str(name).lower())}


def _num(s):
    return pd.to_numeric(s, errors="coerce").astype(float)


def _dates(s):
    if pd.api.types.is_datetime64_any_dtype(s):
        return s
    return pd.to_datetime(s, errors="coerce", dayfirst=True, format="mixed") if s.dtype == object else \
        pd.Series(pd.NaT, index=s.index)


def find_roles(frame: pd.DataFrame, means: dict, units: dict) -> dict:
    """Column -> role, from the column's name and what its values look like. A role is left out when no column
    fits it well enough."""
    n = len(frame)
    roles = {}
    scored = {r: [] for r in ROLE_WORDS}
    for c in frame.columns:
        w = _words(c)
        s = frame[c]
        numeric = pd.api.types.is_numeric_dtype(s) or str(s.dtype) in ("Int64", "Float64")
        for role, words in ROLE_WORDS.items():
            hit = len(w & words)
            if role == "date":
                d = _dates(s) if not numeric else pd.Series(pd.NaT, index=s.index)
                ok = d.notna().mean() if len(d) else 0
                if ok >= 0.8 or means.get(c) in ("date", "datetime"):
                    scored[role].append((2 + hit, c))
            elif role in ("quantity", "price", "amount"):
                if numeric and means.get(c) not in ("id",):
                    money_like = means.get(c) == "currency" or units.get(c) == "INR"
                    # an amount must be named as one (Sales, Total, Amount): a price per item is not a line's value
                    if role == "amount" and (not hit or _words(c) & ROLE_WORDS["price"]):
                        continue
                    bonus = 1 if role != "quantity" and money_like else 0
                    if hit or (bonus and role == "price"):
                        scored[role].append((hit + bonus, c))
            elif role == "region":
                levels = s.nunique(dropna=True)
                if (hit or means.get(c) == "geo") and not numeric and levels >= 2:
                    # one country for every line says nothing about where sales come from; a few dozen places
                    # (states, countries) say the most, thousands of towns too little each
                    fit = 1 if 3 <= levels <= 60 else 0.5 if levels <= 300 else 0
                    scored[role].append((hit + (means.get(c) == "geo") + fit + min(levels, 60) / 1000, c))
            elif hit:
                distinct = s.nunique(dropna=True)
                if role == "order" and distinct >= 0.95 * n:
                    hit -= 0.5                         # one line per order: still an order number, but say so
                scored[role].append((hit, c))
    # Columns that name a person or a place are never the product, even when their name has 'name' in it.
    others = ROLE_WORDS["customer"] | ROLE_WORDS["region"]
    scored["product"] = [x for x in scored["product"] if not _words(x[1]) & others]
    used = set()
    for role in ["date", "amount", "quantity", "price", "order", "customer", "region", "product"]:
        options = sorted([x for x in scored[role] if x[1] not in used], key=lambda x: -x[0])
        if options and options[0][0] > 0:
            roles[role] = options[0][1]
            used.add(options[0][1])
    # a product can have a code and a name: the name to show, the code to count by. Only columns about the
    # product: 'Customer Name' is a name, not the product's.
    if "product" in roles:
        family = [x[1] for x in scored["product"]]
        code_words = {"id", "code", "sku", "stockcode", "no", "number", "productid", "itemid", "itemcode"}
        name_words = {"description", "name", "title", "productname", "itemname"}
        codes = [c for c in family if _words(c) & code_words]
        names = [c for c in family if _words(c) & name_words and not _words(c) & code_words] + \
            [c for c in frame.columns if c not in used and c not in family and frame[c].dtype == object
             and _words(c) & {"description"} and not _words(c) & others]
        if codes and roles["product"] not in codes:
            used.discard(roles["product"])
            roles["product"] = codes[0]
            used.add(codes[0])
        name = next((c for c in names if c != roles["product"]), None)
        roles["product_name"] = name or roles["product"]
    return roles


def _service_name(t: str) -> bool:
    """'POSTAGE', 'Bank Charges', 'Adjust bad debt': a fee or an adjustment, not a product. At least half the
    words must be such words: 'Trimflex Flexible Post Binders' is a binder."""
    w = re.findall(r"[a-z]+", t)
    if not w:
        return False
    if (set(w) & SERVICE_ALWAYS and len(w) <= 5) or t.startswith("next day carriage"):
        return True
    return len(w) <= 4 and sum(x in SERVICE_WORDS for x in w) * 2 >= len(w)


def _money(v, cur):
    a = abs(v)
    sign = "−" if v < 0 else ""
    if cur == "₹":
        s = f"{a / 1e7:,.2f} Cr" if a >= 1e7 else f"{a / 1e5:,.2f} L" if a >= 1e5 else f"{indian(a)}"
        return f"{sign}₹{s}"
    s = f"{a / 1e6:,.2f}M" if a >= 1e6 else f"{indian(a / 1e3)}k" if a >= 1e4 else f"{indian(a)}" if a >= 100 else f"{a:,.2f}"
    return f"{sign}{cur or ''}{s}"


def _pct(v, d=0):
    return f"{v * 100:.{d}f}%"


def _signed(v, d=1):
    return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v) * 100:.{d}f}%"


def _month_name(p):
    return p.strftime("%b %Y")


def _span(months):
    a, b = months[0], months[-1]
    return _month_name(a) if a == b else f"{_month_name(a)} – {_month_name(b)}"


def sales_review(cleaned) -> dict | None:
    from .explore import meanings
    frame = cleaned.frame.reset_index(drop=True)
    if len(frame) < MIN_ROWS:
        return None
    means = meanings(cleaned)
    units = cleaned.units or {}
    roles = find_roles(frame, means, units)
    if "date" not in roles or not ("amount" in roles or ("quantity" in roles and "price" in roles)):
        return None
    # Sales lines name what was sold, to whom or on which order: a taxi trip's fare has a date and an amount but
    # is not a sales ledger.
    if sum(r in roles for r in ("order", "product", "customer", "quantity")) < 2:
        return None
    R = {"roles": roles}
    df = pd.DataFrame({"date": _dates(frame[roles["date"]])})
    if "quantity" in roles:
        df["qty"] = _num(frame[roles["quantity"]])
    if "price" in roles:
        df["price"] = _num(frame[roles["price"]])
    df["value"] = _num(frame[roles["amount"]]) if "amount" in roles else df.qty * df.price
    for r in ("order", "customer", "region", "product", "product_name"):
        if r in roles:
            df[r] = frame[roles[r]].astype(object).map(lambda v: None if pd.isna(v) else str(v).strip())
    df = df[df.date.notna() & df.value.notna()].copy()
    if len(df) < MIN_ROWS:
        return None

    # the currency: what cleaning read, or the main country's, said as an assumption
    cur, cur_why = None, None
    money_col = roles.get("amount") or roles.get("price")
    if units.get(money_col) == "INR":
        cur = "₹"
    else:
        # the main country, from whichever column names countries ('Country' even when 'State' is the region)
        for c in [roles.get("region")] + [c for c in frame.columns if _words(c) & ROLE_WORDS["region"]]:
            if c is None or frame[c].dtype != object:
                continue
            top = frame.loc[df.index, c].astype(str).str.strip().value_counts(normalize=True)
            if len(top) and top.index[0].lower() in CURRENCY_BY_COUNTRY and top.iloc[0] >= 0.5:
                cur = CURRENCY_BY_COUNTRY[top.index[0].lower()]
                cur_why = f"assumed {cur}: most sales are in {top.index[0]}"
                break
    R["currency"], R["currency_note"] = cur, cur_why
    money = lambda v: _money(v, cur)

    # --- what is a sale
    cancel = df.value < 0
    if "qty" in df:
        cancel |= df.qty < 0
    if "order" in df:
        cancel |= df.order.fillna("").str.match(r"^[Cc]\d")
    name = df.get("product_name", pd.Series("", index=df.index)).fillna("").str.lower()
    code = df.get("product", pd.Series("", index=df.index)).fillna("").str.upper()
    service = code.isin(SERVICE_CODES) | code.str.startswith(("TEST", "GIFT_")) | \
        name.map(_service_name)
    if "order" in df:
        service |= df.order.fillna("").str.match(r"^[Aa]\d")            # adjustments (bad debt)
    funnel = [("rows", len(df))]
    returns = df[cancel & ~service].copy()
    rest = df[~cancel]
    funnel.append(("cancellations and returns", len(rest)))
    rest = rest[~service[~cancel]]
    funnel.append(("postage, fees, adjustments and other non-product lines", len(rest)))
    ok = (rest.value > 0) & ((rest.qty > 0) if "qty" in rest else True) & ((rest.price > 0) if "price" in rest else True)
    rest = rest[ok]
    funnel.append(("zero or negative price or quantity", len(rest)))
    mistakes = []
    if {"customer", "product", "qty"} <= set(df.columns) and len(returns):
        rc = returns.dropna(subset=["customer"])
        need = rc.groupby(["customer", "product", -rc.qty]).size()
        rank = rest.groupby(["customer", "product", "qty"]).cumcount()
        key = pd.MultiIndex.from_arrays([rest.customer, rest["product"], rest.qty])
        undone = rank.to_numpy() < need.reindex(key).fillna(0).to_numpy()
        gone = rest[undone]
        rest = rest[~undone]
        if len(gone):
            typical = rest.value.median()
            big = gone[gone.value >= 500 * typical].nlargest(3, "value")
            mistakes = [{"name": str(r.get("product_name") or r.get("product")).strip().title(), "units": int(r.qty),
                         "value": float(r.value), "date": str(r.date.date())} for _, r in big.iterrows()]
    funnel.append(("orders cancelled in full (the sale line too)", len(rest)))
    sales = rest.copy()
    R["funnel"] = [{"step": a, "rows": int(b)} for a, b in funnel]
    R["mistakes"] = mistakes
    if len(sales) < MIN_ROWS:
        return None

    # --- months, full and partial
    sales["month"] = sales.date.dt.to_period("M")
    first, last = sales.date.min(), sales.date.max()
    m = sales.groupby("month").agg(sales=("value", "sum"), lines=("value", "size"))
    if "order" in sales:
        m["orders"] = sales.groupby("month").order.nunique()
    if "customer" in sales:
        m["customers"] = sales.groupby("month").customer.nunique()
    if "qty" in sales:
        m["units"] = sales.groupby("month").qty.sum()
    partial = set()
    if first.day > 3:
        partial.add(first.to_period("M"))
    if last.day < last.days_in_month - 3:
        partial.add(last.to_period("M"))
    R["period"] = {"first": f"{first.day} {first.strftime('%b %Y')}", "last": f"{last.day} {last.strftime('%b %Y')}",
                   "months": int(len(m)),
                   "partial": [_month_name(p) for p in sorted(partial)]}
    R["monthly"] = [{"month": str(k), "label": _month_name(k), "partial": k in partial, "sales_text": money(float(r["sales"])),
                     **{c: float(v) for c, v in r.items()}} for k, r in m.iterrows()]
    full = [p for p in m.index if p not in partial]

    # --- two periods to compare
    if len(full) >= 24:
        b_months, a_months = full[-12:], full[-24:-12]
        R["compare"] = {"kind": "year", "a": _span(a_months), "b": _span(b_months)}
    elif len(full) >= 2:
        h = len(full) // 2
        a_months, b_months = full[:h], full[-h:]
        R["compare"] = {"kind": "half", "a": _span(a_months), "b": _span(b_months)}
    else:
        a_months = b_months = []
        R["compare"] = None
    A = sales[sales.month.isin(a_months)]
    B = sales[sales.month.isin(b_months)]

    def stats(x):
        out = {"sales": float(x.value.sum()), "lines": int(len(x))}
        if "order" in x:
            out["orders"] = int(x.order.nunique())
            out["order_value"] = out["sales"] / max(out["orders"], 1)
        if "customer" in x:
            out["customers"] = int(x.customer.nunique())
        if "qty" in x:
            out["units"] = float(x.qty.sum())
            out["unit_price"] = out["sales"] / max(out["units"], 1)
        return out
    if R["compare"]:
        R["a"], R["b"] = stats(A), stats(B)
        R["change"] = {k: R["b"][k] / R["a"][k] - 1 for k in R["a"] if k in R["b"] and R["a"][k]}

    # --- the season
    if len(full) >= 12:
        # each calendar month's average over the full months there are: with four years, four Novembers
        fm = m.loc[full, "sales"]
        bym = fm.groupby([p.month for p in fm.index]).mean().reindex(range(1, 13), fill_value=0)
        top = sorted(int(k) for k in bym.nlargest(3).index)
        top = [11, 12, 1] if top == [1, 11, 12] else [12, 1, 2] if top == [1, 2, 12] else top   # across new year
        best3 = bym[top].sum()
        R["season"] = {"top3_share": float(best3 / bym.sum()), "years": round(len(full) / 12, 1),
                       "together": all((b - a) % 12 == 1 for a, b in zip(top, top[1:])),
                       "top3": [pd.Timestamp(2000, int(k), 1).strftime("%B") for k in top],
                       "peak": pd.Timestamp(2000, int(bym.idxmax()), 1).strftime("%B"), "peak_value": float(bym.max()),
                       "low": pd.Timestamp(2000, int(bym.idxmin()), 1).strftime("%B"), "low_value": float(bym.min())}
        R["season"]["peak_vs_low"] = float(bym.max() / bym.min()) if bym.min() else None

    # --- the price: the same product's price, then what people bought
    if {"price", "product"} <= set(sales.columns) and R["compare"]:
        pa = A.groupby("product").price.median()
        pb = B.groupby("product").price.median()
        wb = B.groupby("product").value.sum()
        both = pa.index.intersection(pb.index)
        if len(both) >= 20:
            ch = pb[both] / pa[both] - 1
            w = wb.reindex(both).fillna(0)
            R["price"] = {"products": int(len(both)), "same": float((ch.abs() <= 0.005).mean()),
                          "up": float((ch > 0.005).mean()), "down": float((ch < -0.005).mean()),
                          "weighted": float((ch * w).sum() / w.sum()) if w.sum() else 0.0}
            if "qty" in sales:
                edges = np.unique(np.quantile(sales.price, [0, .25, .5, .75, .95, 1]))
                nice = [_nice(e) for e in edges]
                nice = sorted(set(nice))
                if len(nice) >= 3:
                    bands = list(zip(nice[:-1], nice[1:]))
                    lab = [f"{money(lo)}–{money(hi)}" if i < len(bands) - 1 else f"over {money(lo)}"
                           for i, (lo, hi) in enumerate(bands)]
                    lab[0] = f"under {money(bands[0][1])}"

                    def share(x):
                        cut = pd.cut(x.price, [-np.inf] + [b[1] for b in bands[:-1]] + [np.inf], labels=lab)
                        u = x.groupby(cut, observed=False).qty.sum()
                        return (u / u.sum()).reindex(lab).fillna(0)
                    sa, sb = share(A), share(B)
                    R["price"]["mix"] = [{"band": l, "a": float(sa[l]), "b": float(sb[l])} for l in lab]
                big_q = _nice(float(sales.qty.quantile(0.9)))
                R["price"]["bulk_at"] = big_q
                R["price"]["bulk_a"] = float(A.qty[A.qty >= big_q].sum() / A.qty.sum())
                R["price"]["bulk_b"] = float(B.qty[B.qty >= big_q].sum() / B.qty.sum())
                base = sales.groupby("product").price.median()
                rel = sales.price / sales["product"].map(base)
                R["price"]["bulk_discount"] = float(1 - rel[sales.qty >= big_q].median())

    # --- products, customers, places, returns, weekdays
    if "product" in sales:
        pv = sales.groupby("product").value.sum().sort_values(ascending=False)
        names = sales.groupby("product")["product_name"].agg(lambda s: s.dropna().mode().iloc[0] if s.notna().any() else "") \
            if "product_name" in sales else pd.Series(pv.index, index=pv.index)
        units_p = sales.groupby("product").qty.sum() if "qty" in sales else None
        cum = pv.cumsum() / pv.sum()
        R["products"] = {"n": int(len(pv)), "for_80": int((cum < 0.8).sum() + 1), "curve": _curve(cum),
                         "top": [{"name": str(names.get(k) or k).strip().title(), "sales": float(v),
                                  **({"units": int(units_p[k])} if units_p is not None else {})} for k, v in pv.head(10).items()]}
    if "customer" in sales:
        cs = sales.dropna(subset=["customer"])
        cv = cs.groupby("customer").value.sum().sort_values(ascending=False)
        R["customers"] = {"n": int(len(cv)), "top10_share": float(cv.head(max(1, len(cv) // 10)).sum() / cv.sum()),
                          "curve": _curve(cv.cumsum() / cv.sum()),
                          "top": [{"name": _id_text(k), "sales": float(v)} for k, v in cv.head(10).items()],
                          "no_id_share": float(sales.customer.isna().mean())}
        if "order" in cs:
            orders = cs.groupby("customer").order.nunique()
            R["customers"]["one_order"] = float((orders == 1).mean())
        if R["compare"]:
            ca, cb = set(A.customer.dropna()), set(B.customer.dropna())
            if ca:
                kept = ca & cb
                R["customers"]["kept"] = float(len(kept) / len(ca))
                R["customers"]["kept_sales_share"] = float(B[B.customer.isin(kept)].value.sum() / max(B.value.sum(), 1))
                R["customers"]["new"] = int(len(cb - ca))
    if "region" in sales:
        rv = sales.groupby("region").value.sum().sort_values(ascending=False)
        R["regions"] = {"n": int(len(rv)), "column": roles["region"],
                        "top": [{"name": k, "share": float(v / rv.sum()), "sales": float(v)} for k, v in rv.head(12).items()]}
    # --- the other ways the sales split: category, segment, channel (a handful of kinds each)
    groups = []
    taken = set(roles.values())
    first = {"category", "subcategory", "segment", "department", "brand", "channel", "type", "class", "family", "line"}
    for c in sorted(frame.columns, key=lambda c: (not _words(c) & first, "category" not in _words(c),
                                                  bool(_words(c) & ROLE_WORDS["region"]))):
        if c in taken or means.get(c) in ("id", "date", "datetime", "personal") or len(groups) >= 5:
            continue
        col = frame.loc[sales.index, c]
        if pd.api.types.is_numeric_dtype(col) and means.get(c) not in ("nominal", "ordinal", "boolean"):
            continue
        k = col.nunique(dropna=True)
        if not 2 <= k <= 20 or col.isna().mean() > 0.2:
            continue
        g = sales.value.groupby(col.astype(str)).sum().sort_values(ascending=False)
        rows = [{"name": str(name), "sales": float(v), "share": float(v / g.sum())} for name, v in g.items()]
        if R["compare"]:
            ga = A.value.groupby(frame.loc[A.index, c].astype(str)).sum()
            gb = B.value.groupby(frame.loc[B.index, c].astype(str)).sum()
            for r in rows:
                a_, b_ = ga.get(r["name"], 0.0), gb.get(r["name"], 0.0)
                r["change"] = float(b_ / a_ - 1) if a_ > 0 else None
        groups.append({"column": str(c), "rows": rows})
    if groups:
        R["groups"] = groups
    if len(returns):
        rv_ = -returns.value if (returns.value < 0).all() else returns.value.abs()
        R["returns"] = {"value": float(rv_.sum()), "share": float(rv_.sum() / sales.value.sum()), "lines": int(len(returns))}
        if "order" in returns:
            R["returns"]["orders"] = int(returns.order.nunique())
    wd = sales.groupby(sales.date.dt.dayofweek).value.sum().reindex(range(7), fill_value=0)
    if sales.date.dt.hour.nunique() > 1 or True:
        R["weekdays"] = [{"day": WEEKDAYS[i], "share": float(wd[i] / wd.sum())} for i in range(7)]
        R["closed"] = [WEEKDAYS[i] for i in range(7) if wd[i] / wd.sum() < 0.005]
        R["best_day"] = WEEKDAYS[int(wd.idxmax())]
    if sales.date.dt.hour.nunique() > 3:                 # times of day are in the file
        hv = sales.groupby(sales.date.dt.hour).value.sum()
        R["hours"] = [{"hour": int(h), "share": float(v / hv.sum())} for h, v in hv.items()]
    R["totals"] = {"sales": float(sales.value.sum()), "lines": int(len(sales)),
                   **({"orders": int(sales.order.nunique())} if "order" in sales else {}),
                   **({"customers": int(sales.customer.nunique())} if "customer" in sales else {}),
                   **({"products": int(sales["product"].nunique())} if "product" in sales else {}),
                   **({"units": float(sales.qty.sum())} if "qty" in sales else {})}

    reading = ((getattr(cleaned, "intake", None) or {}).get("reading") or {})
    sheets, used_sheet = reading.get("sheets") or [], ((getattr(cleaned, "intake", None) or {}).get("file") or {}).get("sheet")
    if len(sheets) > 1 and used_sheet:
        R["other_sheets"] = [x for x in sheets if x != used_sheet]
    R["findings"], R["actions"] = _words_for(R, money)
    if R.get("other_sheets") and R.get("compare", {}) and R["compare"]["kind"] == "half":
        R["findings"][0]["text"] += (f" This file has another sheet ({', '.join(R['other_sheets'])}): if it holds the same "
                                     "kind of lines for other dates, analysing both sheets together would give that comparison.")
    R["answer"] = _answer(R, money, getattr(cleaned, "intake", {}) or {})
    return R


def _curve(cum, points=40) -> list:
    """Cumulative share against the share of items, at a few points: enough to draw the curve."""
    n = len(cum)
    if not n:
        return []
    at = sorted({max(1, round(n * (i / points) ** 2)) for i in range(1, points + 1)} | {n})   # dense at the top
    return [[round(i / n, 4), round(float(cum.iloc[i - 1]), 4)] for i in at]


def _id_text(k) -> str:
    try:
        f = float(k)
        return str(int(f)) if f.is_integer() else str(k)
    except (TypeError, ValueError):
        return str(k)


def _nice(v):
    """A round number near v (0.5, 1, 2, 5, 10, 25...), for bands people can read."""
    if v <= 0:
        return 0.0
    mag = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 2.5, 5, 10):
        if m * mag >= v * 0.85:
            return float(m * mag)
    return float(10 * mag)


def _words_for(R, money):
    """The findings and the actions, as sentences: what a client reads first."""
    F, Act = [], []
    cmp_, ch = R.get("compare"), R.get("change", {})
    if cmp_ and cmp_["kind"] == "half":
        # one year or less: the halves differ by season as much as by anything else, so no growth is claimed
        d = ch.get("sales", 0)
        F.append({"topic": "sales", "title": "Only one year of data: growth can't be judged yet",
                  "text": f"{cmp_['b']} sold {money(R['b']['sales'])} and {cmp_['a']} sold {money(R['a']['sales'])} "
                          f"({_signed(d)}), but halves of one year differ by season as much as by growth. A second year of "
                          "data would let each month be compared with the same month a year before."})
    elif cmp_:
        what = "the last 12 months against the 12 before" if cmp_["kind"] == "year" else f"{cmp_['b']} against {cmp_['a']}"
        d = ch.get("sales", 0)
        verb = "grew" if d > 0.02 else "fell" if d < -0.02 else "held steady"
        s = f"{money(R['a']['sales'])} → {money(R['b']['sales'])}, comparing {what}."
        if "orders" in ch and "order_value" in ch:
            s += (f" There were {abs(ch['orders']) * 100:.1f}% {'more' if ch['orders'] > 0 else 'fewer'} orders, and the "
                  f"average order {'rose' if ch['order_value'] > 0 else 'fell'} from {money(R['a']['order_value'])} to "
                  f"{money(R['b']['order_value'])}.")
        F.append({"topic": "sales", "title": f"Sales {verb} ({_signed(d)})", "text": s})
    p = R.get("price")
    if p:
        flat = p["same"] >= 0.5 and abs(p["weighted"]) < 0.02
        s = (f"The same product sold at the same price in both periods for {_pct(p['same'])} of products; "
             f"{_pct(p['down'])} got cheaper and {_pct(p['up'])} dearer (overall {_signed(p['weighted'])}, weighted by sales).")
        if "unit_price" in ch and abs(ch["unit_price"]) >= 0.02:
            up = ch["unit_price"] > 0
            s += (f" The average price per item {'rose' if up else 'fell'} {abs(ch['unit_price']) * 100:.1f}% "
                  f"({money(R['a']['unit_price'])} → {money(R['b']['unit_price'])})")
            if flat:
                s += ", from what people bought rather than from price changes"
                bulk_moved = "bulk_a" in p and abs(p["bulk_b"] - p["bulk_a"]) >= 0.02 and p.get("bulk_discount", 0) >= 0.03
                if bulk_moved and (p["bulk_b"] < p["bulk_a"]) == up:
                    s += (f": {'fewer' if up else 'more'} items were bought in bulk lots of {indian(p['bulk_at'])} or more "
                          f"({_pct(p['bulk_a'])} → {_pct(p['bulk_b'])} of items), and bulk lots sell about "
                          f"{_pct(p['bulk_discount'])} cheaper")
            s += "."
        F.append({"topic": "price", "title": "Prices stayed the same" if flat else
                  f"Prices {'rose' if p['weighted'] > 0 else 'fell'} {_signed(p['weighted'])}", "text": s})
        if flat and cmp_["kind"] == "year" and ch.get("order_value", 0) > 0:
            Act.append({"title": "Test a small price rise on the best sellers.",
                        "text": "Prices have not moved while orders grew bigger. A small rise on a few top products, watched "
                                "for a month, shows whether customers notice. This is a test to run, not a proven gain."})
    se = R.get("season")
    if se:
        t3 = se["top3"]
        span = f"{t3[0]} to {t3[2]}" if se.get("together", True) else f"{t3[0]}, {t3[1]} and {t3[2]}"
        typical = f"in a typical year ({se['years']:g} years of data)" if se.get("years", 1) >= 1.9 else "in this year"
        F.append({"topic": "season", "title": f"{span} bring {_pct(se['top3_share'])} of the year",
                  "text": f"The three busiest months {typical} are {', '.join(t3[:2])} and {t3[2]}: together "
                          f"{_pct(se['top3_share'])} of a year's sales. {se['peak']} is the peak ({money(se['peak_value'])} in an "
                          "average year)" + (f", about {se['peak_vs_low']:.1f}× {se['low']}, the quietest month." if se.get("peak_vs_low") else ".")})
        if se["top3_share"] >= 0.32:
            Act.append({"title": f"Plan stock and staff for {span.replace(' to ', '–')}.",
                        "text": f"{_pct(se['top3_share'])} of the year's sales arrive in those three months."})
    c = R.get("customers")
    if c:
        s = f"Out of {indian(c['n'])} customers, a small group carries the business."
        if "kept" in c:
            s = (f"Of the customers who bought in the earlier 12 months, {_pct(c['kept'])} bought again in the last 12, "
                 f"and they brought {_pct(c['kept_sales_share'])} of the last 12 months' sales ({indian(c['n'])} "
                 "customers in the file in all).")
        if c.get("no_id_share", 0) > 0.05:
            s += f" ({_pct(c['no_id_share'])} of sales lines have no customer, so they are not in these numbers.)"
        F.append({"topic": "customers", "title": f"The top 10% of customers bring {_pct(c['top10_share'])} of sales", "text": s})
        if c["top10_share"] >= 0.5:
            Act.append({"title": "Look after the biggest customers by name.",
                        "text": f"10% of customers bring {_pct(c['top10_share'])} of sales. A short list of key accounts, and "
                                "a call when one goes quiet, protects most of the revenue."
                                + (f" {_pct(1 - c['kept'])} of the earlier period's customers did not come back." if "kept" in c else "")})
    pr = R.get("products")
    if pr:
        top = pr["top"][0]
        F.append({"topic": "products", "title": f"{indian(pr['for_80'])} of {indian(pr['n'])} products make 80% of sales",
                  "text": f"Those {indian(pr['for_80'])} products are {_pct(pr['for_80'] / pr['n'])} of all products sold. "
                          f"The best seller is {top['name']} "
                          f"({money(top['sales'])})."})
    rg = R.get("regions")
    if rg and rg["n"] > 1:
        t = rg["top"]
        rest_ = ", ".join(f"{x['name']} ({_pct(x['share'], 1)})" for x in t[1:4])
        F.append({"topic": "places", "title": f"{t[0]['name']} is {_pct(t[0]['share'])} of sales",
                  "text": f"Sales came from {rg['n']} places. After {t[0]['name']}, the biggest are {rest_}."})
    gs = R.get("groups")
    if gs:
        g0 = gs[0]
        parts = ", ".join(f"{r['name']} {_pct(r['share'])}" for r in g0["rows"][:4])
        s = f"By {g0['column'].replace('_', ' ')}: {parts}."
        for g in gs[1:]:
            s += f" By {g['column'].replace('_', ' ')}, {g['rows'][0]['name']} is biggest ({_pct(g['rows'][0]['share'])})."
        moving = [(r["change"], g["column"], r["name"]) for g in gs for r in g["rows"]
                  if r.get("change") is not None and r["share"] >= 0.05]
        title = f"{g0['rows'][0]['name']} is the biggest {g0['column'].replace('_', ' ')} ({_pct(g0['rows'][0]['share'])})"
        if moving and cmp_ and cmp_["kind"] == "year":
            hi, lo = max(moving), min(moving)
            if hi[0] - lo[0] >= 0.1:
                s += (f" Comparing the last 12 months with the 12 before, {hi[2]} ({hi[1].replace('_', ' ')}) grew fastest "
                      f"({_signed(hi[0])}) and {lo[2]} ({lo[1].replace('_', ' ')}) {'grew least' if lo[0] > 0 else 'fell most'} "
                      f"({_signed(lo[0])}).")
            if lo[0] < -0.05 and ch.get("sales", 0) > 0:
                Act.append({"title": f"Find out why {lo[2]} fell while sales grew.",
                            "text": f"Sales of {lo[2]} ({lo[1].replace('_', ' ')}) changed by {_signed(lo[0])} against the 12 months before, while total "
                                    f"sales grew {_signed(ch['sales'])}. Check its prices, stock and the customers who stopped buying it."})
        F.append({"topic": "groups", "title": title, "text": s})
    rt = R.get("returns")
    if rt:
        s = f"Cancelled and returned items were worth {money(rt['value'])}, {_pct(rt['share'], 1)} of sales."
        if R.get("mistakes"):
            mk = R["mistakes"]
            s += (" The biggest were orders placed and cancelled in full, most likely typing errors: "
                  + "; ".join(f"{x['name']} ({indian(x['units'])} items, {money(x['value'])})" for x in mk[:2]) + ".")
            Act.append({"title": "Add a check for unusually large orders.",
                        "text": f"{len(mk)} mistyped bulk order{'s' if len(mk) > 1 else ''} worth "
                                f"{money(sum(x['value'] for x in mk))} were placed and cancelled. A warning on very large "
                                "quantities would catch them."})
        F.append({"topic": "returns", "title": f"Returns are {_pct(rt['share'], 1)} of sales", "text": s})
    if R.get("closed"):
        F.append({"topic": "days", "title": f"Almost no sales on {' or '.join(R['closed'])}",
                  "text": f"{R['best_day']} is the busiest day. Almost nothing sells on {' or '.join(R['closed'])}: the "
                          "business is probably closed then, worth confirming."})
    return F, Act


def _answer(R, money, intake):
    """The one-sentence answer to the person's own question, when the findings hold it."""
    asked = str(((intake or {}).get("person") or {}).get("goal") or "").strip()
    goal = asked.lower()
    order = [("price", ("price", "cost", "rate", "expensive", "cheap")), ("season", ("season", "month", "when", "time")),
             ("customers", ("customer", "client", "buyer")), ("products", ("product", "item", "best", "sell")),
             ("places", ("country", "city", "region", "where", "store", "state")),
             ("groups", ("category", "segment", "type", "channel", "mode", "kind")), ("returns", ("return", "cancel")),
             ("sales", ("sales", "revenue", "grow", "change", "trend"))]
    topics = {f["topic"]: f for f in R["findings"]}
    for topic, words in order:
        if any(w in goal for w in words) and topic in topics:
            return {"topic": topic, "question": asked, **topics[topic]}
    return {"topic": R["findings"][0]["topic"], "question": asked, **R["findings"][0]} if R["findings"] else None


def for_goal(R, intake):
    """The same review with the answer picked for another question: the review itself doesn't depend on it."""
    return None if not R else {**R, "answer": _answer(R, None, intake)}
