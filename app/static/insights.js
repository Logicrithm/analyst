// Insights: the main screen. For sales data it reads like an analyst's briefing you can click through: the answer
// to your question first, then every finding with its own chart, the months, what to do, and what was counted.
// For other data it shows what moves the column you chose. Everything is drawn here as SVG: no internet needed.

const TOPIC = {
  sales: ["Sales over time", "trend"], groups: ["What sells", "layers"], season: ["Busy months", "calendar"], price: ["Prices", "tag"],
  customers: ["Customers", "people"], products: ["Products", "box"], places: ["Places", "pin"],
  returns: ["Returns & mistakes", "undo"], days: ["Days & hours", "clock"],
};
const INS_ICONS = {
  tag: "M3 12V4h8l9 9-8 8-9-9zM7.5 7.5h.01", people: "M9 11a4 4 0 100-8 4 4 0 000 8zM2 21v-1a6 6 0 0112 0v1M16 3.5a4 4 0 010 7.5M22 21v-1a6 6 0 00-4-5.6",
  box: "M21 8l-9-5-9 5v8l9 5 9-5V8zM3 8l9 5 9-5M12 13v8", pin: "M12 21s-7-6.2-7-11.5a7 7 0 0114 0C19 14.8 12 21 12 21zM12 12a2.5 2.5 0 100-5 2.5 2.5 0 000 5z",
  undo: "M9 14L4 9l5-5M4 9h11a5 5 0 010 10h-3", clock: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2",
  layers: "M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5", target: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 16a4 4 0 100-8 4 4 0 000 8zM12 12h.01", scale: "M12 3v18M5 7h14M5 7l-3 7a3 3 0 006 0L5 7zM19 7l-3 7a3 3 0 006 0l-3-7z",
};
function insIcon(name, size = 16) {
  if (!INS_ICONS[name]) return icon(name, size);
  return el("svg", { viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" },
    el("path", { _svg: true, d: INS_ICONS[name], fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" }));
}

// Money in the file's currency, short: £9.87M, £765k, ₹4.2 Cr.
function money(v, cur) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  if (cur === "₹") return fmtNum(v, "INR");
  const a = Math.abs(v), sign = v < 0 ? "−" : "";
  const s = a >= 1e9 ? (a / 1e9).toFixed(2) + "B" : a >= 1e6 ? (a / 1e6).toFixed(2) + "M" : a >= 1e4 ? Math.round(a / 1e3) + "k"
    : a >= 100 ? Math.round(a).toLocaleString("en-GB") : a.toFixed(2);
  return sign + (cur || "") + s;
}
const signed = (x, d = 1) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(d)}%`;

function insState() {
  if (!S.ins) S.ins = { topic: null, metric: "sales", month: null, halves: false, col: null, groupBy: null };
  return S.ins;
}

function insightsPage() {
  const d = S.data, I = d.insights;
  if (!I) {
    const w = waiting("insights", "Reading the numbers for you…");
    if (w) return el("div", { class: "stack" }, pageHead("Insights", "What the data says, in plain words"), w);
    loadPart("insights");
    return el("div", { class: "stack" }, pageHead("Insights", "What the data says, in plain words"),
      el("div", { class: "card empty-note bg-wait" }, el("p", { text: "Reading the numbers for you… this takes a few seconds on a big file." }),
        el("p", { class: "muted small", text: "You can look at other pages meanwhile: this one fills in by itself." })));
  }
  if (I.kind === "sales") return salesInsights(I.sales);
  if (I.kind === "drivers") return driverInsights(I.drivers);
  if (["outcome", "time", "describe"].includes(I.kind)) return reviewInsights(I);
  return el("div", { class: "stack" }, pageHead("Insights", "What the data says, in plain words"),
    el("div", { class: "card ins-empty" },
      el("span", { class: "ins-empty-ic" }, insIcon("target", 26)),
      el("h3", { text: "Tell me which column matters, and this page explains it" }),
      el("p", { class: "muted", text: I.why }),
      el("button", { class: "btn", onclick: () => { S.editStart = true; go("overview"); } }, "Choose it on the Overview", icon("chevron", 14))),
    d.explore ? el("div", { class: "card pad" }, el("p", { text: "Meanwhile, the Findings page (under Advanced) lists what goes with what in the file." }),
      el("button", { class: "link", text: "Open Findings", onclick: () => go("findings") })) : null);
}

// ================================================================ sales

function salesInsights(R) {
  const st = insState(), cur = R.currency || "";
  const topics = R.findings.map((f) => f.topic);
  if (!st.topic || !topics.includes(st.topic)) st.topic = (R.answer && R.answer.topic) || topics[0];
  const T = R.totals || {};
  const goal = R.answer && R.answer.question;

  const stage = el("div", { class: "ins-stage", "aria-live": "polite" });
  const rail = el("div", { class: "ins-rail", role: "tablist", "aria-label": "Findings" });
  const drawStage = () => {
    const f = R.findings.find((x) => x.topic === st.topic) || R.findings[0];
    rail.querySelectorAll(".ins-pick").forEach((b) => { const on = b.dataset.topic === f.topic; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    fill(stage,
      el("div", { class: "ins-kicker" }, insIcon(TOPIC[f.topic] ? TOPIC[f.topic][1] : "bulb", 15), TOPIC[f.topic] ? TOPIC[f.topic][0] : cap(f.topic),
        goal && R.answer.topic === f.topic ? el("span", { class: "ins-asked", text: "answers your question" }) : null),
      el("h3", { class: "ins-title", text: f.title }),
      el("p", { class: "ins-text", text: f.text }),
      el("div", { class: "ins-visual" }, topicVisual(f.topic, R, cur)));
  };
  R.findings.forEach((f) => {
    const b = el("button", { class: "ins-pick", role: "tab", "data-topic": f.topic, onclick: () => { st.topic = f.topic; drawStage(); } },
      el("span", { class: "ins-pick-ic" }, insIcon(TOPIC[f.topic] ? TOPIC[f.topic][1] : "bulb", 16)),
      el("span", { class: "ins-pick-tx" }, el("small", { text: TOPIC[f.topic] ? TOPIC[f.topic][0] : cap(f.topic) }), el("span", { text: f.title })));
    rail.append(b);
  });
  rail.addEventListener("keydown", (e) => {
    if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    const i = topics.indexOf(st.topic), j = (i + (e.key === "ArrowDown" ? 1 : -1) + topics.length) % topics.length;
    st.topic = topics[j]; drawStage(); rail.querySelectorAll(".ins-pick")[j].focus();
  });
  drawStage();

  const strip = [["Sales", money(T.sales, cur)], ["Orders", T.orders != null ? n(T.orders) : null], ["Customers", T.customers != null ? n(T.customers) : null],
    ["Products", T.products != null ? n(T.products) : null], ["Average order", T.orders ? money(T.sales / T.orders, cur) : null]].filter((x) => x[1]);

  return el("div", { class: "stack ins" },
    pageHead("What your sales say", `${R.period.first} to ${R.period.last}${R.currency_note ? " · " + R.currency_note : ""}`,
      el("button", { class: "btn secondary", onclick: () => go("report") }, insIcon("file", 15), "Full report")),
    goal ? el("div", { class: "ins-question" }, el("span", { class: "muted", text: "You asked" }), el("b", { text: `“${goal}”` }),
      el("button", { class: "link", text: "Change", onclick: () => { S.editStart = true; go("overview"); } })) : null,
    el("div", { class: "ins-strip" }, strip.map(([k, v]) => el("div", { class: "ins-fig" }, el("b", { text: v }), el("span", { text: k })))),
    el("div", { class: "card ins-explorer" }, rail, stage),
    monthsCard(R, cur),
    R.actions && R.actions.length ? el("div", { class: "card" },
      el("div", { class: "card-head" }, el("div", {}, el("h3", { text: "What to do about it" }),
        el("span", { class: "muted small", text: "Each one comes from a finding above; tick them off as you go (remembered on this computer)." }))),
      el("ul", { class: "ins-actions" }, R.actions.map((a) => actionItem(a)))) : null,
    countedCard(R, cur));
}

function actionItem(a) {
  const key = "act:" + (S.file ? S.file.path : "") + ":" + a.title;
  let done = false;
  try { done = localStorage.getItem(key) === "1"; } catch (e) { /* storage off: still works, just not remembered */ }
  const li = el("li", { class: done ? "done" : "" });
  const box = el("input", { type: "checkbox", checked: done, "aria-label": "Done", onchange: (e) => {
    li.classList.toggle("done", e.target.checked);
    try { localStorage.setItem(key, e.target.checked ? "1" : "0"); } catch (err) { /* ignore */ }
  } });
  // an action on something the person can't change (age, region) is no action: one click takes it out
  const cant = a.lever ? el("button", { class: "btn secondary small", style: "margin-left:36px", text: "We can't change this", onclick: () => {
    const q = ((S.data && S.data.questions) || []).find((x) => x.id === "cant_change");
    const now = ("cant_change" in S.answers ? S.answers.cant_change : (q ? q.answer : "")) || "";
    setAnswer("cant_change", now ? `${now}, ${a.lever}` : a.lever);
    applyAnswers(["cant_change"]);
  } }) : null;
  fill(li, el("label", { class: "ins-act" }, box, el("span", {}, el("b", { text: a.title }), el("span", { class: "muted", text: " " + a.text }))), cant);
  return li;
}

// ---- the chart for each finding
function topicVisual(topic, R, cur) {
  try {
    if (topic === "sales") return periodsVisual(R, cur);
    if (topic === "season") return seasonVisual(R, cur);
    if (topic === "price") return priceVisual(R, cur);
    if (topic === "customers") return customersVisual(R, cur);
    if (topic === "products") return productsVisual(R, cur);
    if (topic === "places") return placesVisual(R);
    if (topic === "returns") return returnsVisual(R, cur);
    if (topic === "days") return daysVisual(R);
    if (topic === "groups") return groupsVisual(R, cur);
  } catch (e) { console.error(e); }
  return null;
}

// Two periods side by side, then how each measure changed between them.
function periodsVisual(R, cur) {
  if (!R.compare || !R.a || !R.b) return null;
  const rows = [["sales", "Sales", (v) => money(v, cur)], ["orders", "Orders", n], ["customers", "Customers", n],
    ["order_value", "Average order", (v) => money(v, cur)], ["units", "Items sold", (v) => n(Math.round(v))], ["unit_price", "Price per item", (v) => money(v, cur)]]
    .filter(([k]) => R.a[k] != null && R.b[k] != null && R.change && R.change[k] != null);
  const max = Math.max(...rows.map(([k]) => Math.abs(R.change[k])), 0.05);
  const word = R.compare.kind === "year" ? "year" : "half";
  return el("div", {},
    el("div", { class: "ins-vs" },
      [["a", R.compare.a], ["b", R.compare.b]].map(([k, label]) => el("div", { class: "ins-vs-side " + k },
        el("span", { class: "muted small", text: `${k === "a" ? "Earlier" : "Later"} ${word}` }), el("b", { text: money(R[k].sales, cur) }), el("span", { class: "small", text: label })))),
    el("div", { class: "ins-change" }, rows.map(([k, label, f]) => {
      const c = R.change[k], w = 50 * Math.abs(c) / max;
      const row = el("div", { class: "ic-row" }, el("span", { class: "ic-lab", text: label }),
        el("span", { class: "ic-track" }, el("span", { class: "ic-mid" }),
          el("span", { class: "ic-bar " + (c >= 0 ? "up" : "down"), style: c >= 0 ? `left:50%;width:${w}%` : `left:${50 - w}%;width:${w}%` })),
        el("span", { class: "ic-val " + (c >= 0 ? "up" : "down"), text: signed(c) }));
      return hover(row, () => [label, [[f(R.a[k]), R.compare.a], [f(R.b[k]), R.compare.b], [signed(c), "change"]]]);
    })),
    R.compare.kind === "half" ? el("p", { class: "muted small", text: "Two halves of one year: part of any difference is the season, not growth." }) : null);
}

// Calendar months, the busiest three in the accent colour.
function seasonVisual(R, cur) {
  const by = {};
  R.monthly.filter((m) => !m.partial).forEach((m) => { const k = Number(m.month.slice(5, 7)) - 1; (by[k] = by[k] || []).push(m.sales); });
  const vals = MONTHS_LONG.map((_, i) => by[i] ? by[i].reduce((a, b) => a + b, 0) / by[i].length : 0);
  const top = (R.season && R.season.top3) || [];
  const W = 600, H = 190, Bm = 22, max = Math.max(...vals) || 1, bw = W / 12, total = vals.reduce((a, b) => a + b, 0) || 1;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  vals.forEach((v, i) => {
    const h = (H - Bm - 14) * v / max, x = i * bw + bw * 0.16, w = bw * 0.68, hot = top.includes(MONTHS_LONG[i]);
    const g = el("g", { _svg: true, class: "mark" },
      el("rect", { _svg: true, x: i * bw, y: 0, width: bw, height: H, fill: "transparent" }),
      el("path", { _svg: true, d: colPath(x, H - Bm - h, w, h), class: hot ? "col" : "col mid" }),
      el("text", { _svg: true, x: i * bw + bw / 2, y: H - 6, class: "tick" + (hot ? " strong" : ""), "text-anchor": "middle", text: MONTHS_SHORT[i] }));
    svg.append(hover(g, () => [MONTHS_LONG[i], [[money(v, cur), by[i] && by[i].length > 1 ? "a typical month" : "sales"], [pct(v / total), "of the year"],
      ...(hot ? [["busiest", "one of the top three"]] : [])]]));
  });
  svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: H - Bm, y2: H - Bm, class: "axis-line" }));
  return el("div", { class: "chart-wrap" }, grow(svg),
    el("div", { class: "legend" }, el("span", { class: "lg" }, el("span", { class: "sw", style: "background:var(--s1)" }), "busiest three months"),
      el("span", { class: "lg" }, el("span", { class: "sw", style: "background:var(--s1-soft)" }), "other months")));
}

function priceVisual(R, cur) {
  const p = R.price;
  if (!p) return null;
  const parts = [{ key: "same", label: "Same price", value: Math.round(p.same * p.products), color: "var(--bar)", unit: "products" },
    { key: "down", label: "Cheaper", value: Math.round(p.down * p.products), color: "var(--good)", unit: "products" },
    { key: "up", label: "Dearer", value: Math.round(p.up * p.products), color: "var(--warn)", unit: "products" }];
  const bands = p.mix || [];
  const max = Math.max(...bands.flatMap((b) => [b.a, b.b]), 0.01);
  return el("div", { class: "stack-sm" },
    el("div", { class: "muted small", text: `${n(p.products)} products sold in both periods: did the same product cost more later?` }),
    stackBar(parts),
    bands.length ? el("div", {},
      el("div", { class: "muted small", style: "margin:14px 0 6px", text: "What people bought, by price of the item (share of items sold)" }),
      el("div", { class: "ins-pairs" }, bands.map((b) => hover(el("div", { class: "ip-row" },
        el("span", { class: "ip-lab", text: b.band }),
        el("span", { class: "ip-bars" },
          el("span", { class: "ip-bar a", style: `width:${(100 * b.a / max).toFixed(1)}%` }),
          el("span", { class: "ip-bar b", style: `width:${(100 * b.b / max).toFixed(1)}%` }))),
        () => [b.band, [[pct(b.a), R.compare.a, "var(--bar-2)"], [pct(b.b), R.compare.b, "var(--accent)"]]]))),
      el("div", { class: "legend" }, el("span", { class: "lg" }, el("span", { class: "sw", style: "background:var(--bar-2)" }), R.compare.a),
        el("span", { class: "lg" }, el("span", { class: "sw", style: "background:var(--accent)" }), R.compare.b))) : null);
}

// "The top x% bring y%": a curve you can run the pointer along.
function shareCurve(points, what, note) {
  const W = 600, H = 210, L = 40, Bm = 26, T = 10, Rt = 12;
  const X = (v) => L + (W - L - Rt) * v, Y = (v) => T + (H - T - Bm) * (1 - v);
  const pts = [[0, 0], ...points];
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  [0.25, 0.5, 0.8, 1].forEach((t) => svg.append(el("line", { _svg: true, x1: L, x2: W - Rt, y1: Y(t), y2: Y(t), class: "grid" }),
    el("text", { _svg: true, x: L - 6, y: Y(t) + 4, class: "tick", "text-anchor": "end", text: pct(t) })));
  [0, 0.25, 0.5, 0.75, 1].forEach((t) => svg.append(el("text", { _svg: true, x: X(t), y: H - 8, class: "tick", "text-anchor": t === 0 ? "start" : t === 1 ? "end" : "middle", text: pct(t) })));
  const line = pts.map(([x, y]) => `${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join(" ");
  svg.append(el("polygon", { _svg: true, points: `${X(0)},${Y(0)} ${line} ${X(1)},${Y(0)}`, class: "curve-area" }),
    el("line", { _svg: true, x1: X(0), y1: Y(0), x2: X(1), y2: Y(1), class: "line even" }),
    el("polyline", { _svg: true, points: line, class: "line" }));
  const at80 = pts.find(([, y]) => y >= 0.8);
  if (at80) svg.append(el("line", { _svg: true, x1: X(at80[0]), x2: X(at80[0]), y1: Y(0.8), y2: Y(0), class: "marker" }),
    el("circle", { _svg: true, cx: X(at80[0]), cy: Y(0.8), r: 4, class: "dot" }));
  const cross = el("line", { _svg: true, y1: T, y2: H - Bm, class: "crosshair", visibility: "hidden" });
  const dot = el("circle", { _svg: true, r: 5, class: "dot-hot", visibility: "hidden" });
  svg.append(cross, dot);
  const layer = el("rect", { _svg: true, x: L, y: T, width: W - L - Rt, height: H - T - Bm, fill: "transparent", class: "hit" });
  const at = (fx) => { for (let i = 1; i < pts.length; i++) if (pts[i][0] >= fx) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; return y0 + (y1 - y0) * (fx - x0) / ((x1 - x0) || 1); } return 1; };
  layer.addEventListener("pointermove", (e) => {
    const b = svg.getBoundingClientRect(), fx = Math.max(0.001, Math.min(1, ((e.clientX - b.left) * W / b.width - L) / (W - L - Rt))), fy = at(fx);
    cross.setAttribute("x1", X(fx)); cross.setAttribute("x2", X(fx)); cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", X(fx)); dot.setAttribute("cy", Y(fy)); dot.setAttribute("visibility", "visible");
    showTip(e.clientX, e.clientY, `The top ${pct(fx)} of ${what}`, [[pct(fy), "of sales"]]);
  });
  layer.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); hideTip(); });
  svg.append(layer);
  return el("div", { class: "chart-wrap" }, svg,
    el("div", { class: "axis-names" }, el("span", { text: "↑ share of sales" }), el("span", { text: `${what}, biggest first →` })),
    el("div", { class: "muted small", text: note }));
}

function customersVisual(R, cur) {
  const c = R.customers;
  if (!c) return null;
  const facts = [[pct(c.top10_share), "of sales from the top 10% of customers"],
    c.kept != null ? [pct(c.kept), "of earlier customers bought again"] : null,
    c.one_order != null ? [pct(c.one_order), "ordered only once"] : null,
    c.new != null ? [n(c.new), "new customers in the later period"] : null].filter(Boolean);
  return el("div", { class: "stack-sm" },
    el("div", { class: "ins-facts" }, facts.map(([v, t]) => el("div", {}, el("b", { text: v }), el("span", { text: t })))),
    c.curve && c.curve.length ? shareCurve(c.curve, "customers", "Run the pointer along the line. The dashed diagonal is what it would look like if every customer spent the same.") : null,
    c.top && c.top.length ? el("details", { class: "ins-more" }, el("summary", { text: "The 10 biggest customers" }),
      hbars(c.top.map((x) => ({ label: `Customer ${x.name}`, value: x.sales, valueLabel: "sales" })), { limit: 10, format: (v) => money(v, cur) })) : null);
}

function productsVisual(R, cur) {
  const p = R.products;
  if (!p) return null;
  return el("div", { class: "stack-sm" },
    el("div", { class: "ins-facts" }, el("div", {}, el("b", { text: n(p.for_80) }), el("span", { text: `products make 80% of sales, out of ${n(p.n)}` }))),
    p.curve && p.curve.length ? shareCurve(p.curve, "products", "The dot marks where 80% of sales is reached.") : null,
    p.top && p.top.length ? el("div", {},
      el("div", { class: "muted small", style: "margin:12px 0 6px", text: "Best sellers (point at a bar for the items sold)" }),
      hbars(p.top.map((x) => ({ label: x.name, value: x.sales, extra: x.units != null ? [[n(x.units), "items sold"]] : [] })), { limit: 10, format: (v) => money(v, cur) })) : null);
}

// Each way the sales split (category, segment, ...): switch between them; growth beside each bar.
function groupsVisual(R, cur) {
  const gs = R.groups || [];
  if (!gs.length) return null;
  const st = insState();
  if (!gs.some((g) => g.column === st.group)) st.group = gs[0].column;
  const seg = el("div", { class: "seg" }), box = el("div", {});
  const yearly = R.compare && R.compare.kind === "year";
  const draw = () => {
    seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.k === st.group));
    const g = gs.find((x) => x.column === st.group);
    fill(box, hbars(g.rows.map((r) => ({ label: r.name, value: r.share * 100, extra: [[money(r.sales, cur), "sales"],
      ...(r.change != null ? [[signed(r.change), yearly ? "last 12 months vs the 12 before" : `${R.compare.b} vs ${R.compare.a}`]] : [])] })),
      { limit: 20, sort: false, format: (v) => `${v.toFixed(1)}%` }),
      g.rows.some((r) => r.change != null) ? el("div", { class: "ins-growth" }, el("span", { class: "muted small", text: yearly ? "Change, last 12 months vs the 12 before:" : "Change between the two halves (part of it is the season):" }),
        g.rows.filter((r) => r.change != null).map((r) => el("span", { class: "gchip " + (r.change >= 0 ? "up" : "down") }, `${r.name} `, el("b", { text: signed(r.change, 0) })))) : null);
  };
  gs.forEach((g) => seg.append(el("button", { "data-k": g.column, text: cap(words(g.column)), onclick: () => { st.group = g.column; draw(); } })));
  draw();
  return el("div", {}, el("div", { class: "muted small", style: "margin-bottom:8px", text: "Share of sales. Point at a bar for the amount and its change." }), seg, box);
}

function placesVisual(R) {
  const g = R.regions;
  if (!g) return null;
  const shown = g.top.reduce((a, b) => a + b.share, 0);
  const items = g.top.map((x) => ({ label: x.name, value: Math.round(x.share * 1000) / 10 }));
  if (g.n > g.top.length && shown < 0.999) items.push({ label: `${g.n - g.top.length} other places`, value: Math.round((1 - shown) * 1000) / 10 });
  return el("div", {}, el("div", { class: "muted small", style: "margin-bottom:8px", text: `Share of sales, from ${g.n} places in “${words(g.column)}”` }),
    hbars(items, { unit: "%", sort: false, limit: 13 }));
}

function returnsVisual(R, cur) {
  const r = R.returns, m = R.mistakes || [];
  if (!r && !m.length) return null;
  return el("div", { class: "stack-sm" },
    r ? el("div", { class: "ins-facts" },
      el("div", {}, el("b", { text: money(r.value, cur) }), el("span", { text: "cancelled or returned" })),
      el("div", {}, el("b", { text: pct(r.share) }), el("span", { text: "of sales" })),
      r.orders != null ? el("div", {}, el("b", { text: n(r.orders) }), el("span", { text: "orders had a return" })) : null) : null,
    m.length ? el("div", {},
      el("div", { class: "muted small", style: "margin:4px 0 6px", text: "Orders far bigger than usual that were cancelled in full: most likely typing mistakes" }),
      el("div", { class: "tablewrap" }, el("table", { class: "tbl" },
        el("thead", {}, el("tr", {}, el("th", { text: "Product" }), el("th", { class: "num", text: "Items" }), el("th", { class: "num", text: "Worth" }), el("th", { text: "Date" }))),
        el("tbody", {}, m.map((x) => el("tr", {}, el("td", { text: x.name }), el("td", { class: "num", text: n(x.units) }),
          el("td", { class: "num", text: money(x.value, cur) }), el("td", { text: niceDay(x.date) }))))))) : null);
}
const niceDay = (s) => { const d = new Date(String(s).slice(0, 10) + "T00:00:00"); return isNaN(d) ? String(s) : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); };

function daysVisual(R) {
  const wd = R.weekdays || [];
  const out = el("div", { class: "stack-sm" });
  if (wd.length) {
    const W = 600, H = 170, Bm = 22, max = Math.max(...wd.map((x) => x.share)) || 1, bw = W / 7;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
    wd.forEach((x, i) => {
      const h = (H - Bm - 12) * x.share / max, closed = (R.closed || []).includes(x.day), best = x.day === R.best_day;
      const g = el("g", { _svg: true, class: "mark" }, el("rect", { _svg: true, x: i * bw, y: 0, width: bw, height: H, fill: "transparent" }),
        h > 0 ? el("path", { _svg: true, d: colPath(i * bw + bw * 0.2, H - Bm - h, bw * 0.6, h), class: best ? "col" : "col mid" }) : null,
        closed ? el("text", { _svg: true, x: i * bw + bw / 2, y: H - Bm - 8, class: "tick", "text-anchor": "middle", text: "closed?" }) : null,
        el("text", { _svg: true, x: i * bw + bw / 2, y: H - 6, class: "tick" + (best ? " strong" : ""), "text-anchor": "middle", text: x.day.slice(0, 3) }));
      svg.append(hover(g, () => [x.day, [[pct(x.share), "of the week's sales"]]]));
    });
    svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: H - Bm, y2: H - Bm, class: "axis-line" }));
    out.append(el("div", { class: "muted small", text: "Share of sales by day of the week" }), el("div", { class: "chart-wrap" }, grow(svg)));
  }
  const hrs = R.hours || [];
  if (hrs.length) {
    const W = 600, H = 120, Bm = 20, max = Math.max(...hrs.map((x) => x.share)) || 1, bw = W / 24;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
    const byHour = Object.fromEntries(hrs.map((x) => [x.hour, x.share]));
    for (let h = 0; h < 24; h++) {
      const v = byHour[h] || 0, bh = (H - Bm - 6) * v / max;
      const g = el("g", { _svg: true, class: "mark" }, el("rect", { _svg: true, x: h * bw, y: 0, width: bw, height: H, fill: "transparent" }),
        bh > 0 ? el("path", { _svg: true, d: colPath(h * bw + 2, H - Bm - bh, bw - 4, bh), class: "col mid" }) : null,
        h % 3 === 0 ? el("text", { _svg: true, x: h * bw + bw / 2, y: H - 5, class: "tick", "text-anchor": "middle", text: `${h}:00` }) : null);
      svg.append(hover(g, () => [`${h}:00 – ${h + 1}:00`, [[pct(v), "of sales"]]]));
    }
    svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: H - Bm, y2: H - Bm, class: "axis-line" }));
    out.append(el("div", { class: "muted small", style: "margin-top:10px", text: "And by hour of the day" }), el("div", { class: "chart-wrap" }, grow(svg)));
  }
  return out;
}

// ---- month by month: switch the measure, point for numbers, click a month for its detail
const METRICS = [["sales", "Sales"], ["orders", "Orders"], ["customers", "Customers"], ["order_value", "Average order"], ["units", "Items sold"]];
function monthsCard(R, cur) {
  const st = insState(), M = R.monthly || [];
  if (!M.length) return null;
  M.forEach((m) => { if (m.orders) m.order_value = m.sales / m.orders; });
  const have = METRICS.filter(([k]) => M.some((m) => m[k] != null));
  if (!have.some(([k]) => k === st.metric)) st.metric = "sales";
  const fmtM = (k, v) => ["sales", "order_value"].includes(k) ? money(v, cur) : n(Math.round(v));
  const seg = el("div", { class: "seg", role: "tablist" });
  const chartBox = el("div", {}), detail = el("div", { class: "ins-month", "aria-live": "polite" });
  const halvesBtn = R.compare ? el("label", { class: "ins-toggle" }, el("input", { type: "checkbox", checked: st.halves, onchange: (e) => { st.halves = e.target.checked; draw(); } }),
    R.compare.kind === "year" ? "Show the two years" : "Show the two halves") : null;
  const top = (R.season && R.season.top3) || [];

  const draw = () => {
    seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.k === st.metric));
    const k = st.metric, vals = M.map((m) => m[k] || 0), full = M.filter((m) => !m.partial).map((m) => m[k] || 0);
    const avg = full.length ? full.reduce((a, b) => a + b, 0) / full.length : 0;
    const W = 760, H = 250, L = 56, Bm = 30, T = 14, Rt = 8, max = Math.max(...vals, avg) * 1.08 || 1, bw = (W - L - Rt) / M.length;
    const Y = (v) => T + (H - T - Bm) * (1 - v / max);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart ins-months" });
    svg.append(el("defs", { _svg: true }, el("pattern", { _svg: true, id: "partHatch", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      el("rect", { _svg: true, width: 6, height: 6, class: "hatch-bg" }), el("line", { _svg: true, x1: 0, y1: 0, x2: 0, y2: 6, class: "hatch-line" }))));
    if (st.halves && R.compare) {
      const idx = (label) => M.findIndex((m) => m.label === label);
      [["a", R.compare.a], ["b", R.compare.b]].forEach(([side, span]) => {
        const [s, e] = span.split(" – "), i0 = idx(s), i1 = idx(e || s);
        if (i0 < 0 || i1 < 0) return;
        svg.append(el("rect", { _svg: true, x: L + i0 * bw, y: T - 10, width: (i1 - i0 + 1) * bw, height: H - Bm - T + 10, class: "band " + side }),
          el("text", { _svg: true, x: L + (i0 + (i1 - i0 + 1) / 2) * bw, y: T, class: "tick strong", "text-anchor": "middle",
            text: `${side === "a" ? "Earlier" : "Later"}: ${fmtM(k === "order_value" ? "order_value" : k, k === "order_value" ? R[side].order_value : R[side][k] ?? 0)}` }));
      });
    }
    niceTicks(0, max, 4).forEach((t) => svg.append(el("line", { _svg: true, x1: L, x2: W - Rt, y1: Y(t), y2: Y(t), class: "grid" }),
      el("text", { _svg: true, x: L - 8, y: Y(t) + 4, class: "tick", "text-anchor": "end", text: fmtM(k, t) })));
    M.forEach((m, i) => {
      const v = m[k] || 0, h = Math.max(1, Y(0) - Y(v)), x = L + i * bw + bw * 0.14, w = bw * 0.72;
      const busy = top.includes(MONTHS_LONG[Number(m.month.slice(5, 7)) - 1]);
      const cls = m.partial ? "col part" : busy ? "col" : "col mid";
      const g = el("g", { _svg: true, class: "mark" + (st.month === m.month ? " picked" : "") },
        el("rect", { _svg: true, x: L + i * bw, y: T, width: bw, height: H - T - Bm, fill: "transparent" }),
        el("path", { _svg: true, d: colPath(x, Y(v), w, h), class: cls }),
        M.length <= 18 ? el("text", { _svg: true, x: L + i * bw + bw / 2, y: H - 10, class: "tick", "text-anchor": "middle",
          text: M.length > 13 ? m.label.replace(/ (\d\d)(\d\d)$/, " ’$2") : m.label.split(" ")[0] })
          : (m.month.endsWith("-01") || i === 0) ? el("text", { _svg: true, x: L + i * bw + 1, y: H - 10, class: "tick strong", "text-anchor": "start",
            text: m.month.endsWith("-01") ? m.month.slice(0, 4) : m.label }) : null);
      svg.append(hover(g, () => [m.label + (m.partial ? " (part of the month)" : ""), [[fmtM(k, v), METRICS.find((x) => x[0] === k)[1].toLowerCase()],
        ...(avg && !m.partial ? [[signed(v / avg - 1, 0), "against a usual month"]] : []), ["Click", "for the month's detail"]]],
        () => { st.month = st.month === m.month ? null : m.month; draw(); }));
    });
    if (M.length > 18) M.forEach((m, i) => { if (i && m.month.endsWith("-01")) svg.append(el("line", { _svg: true, x1: L + i * bw, x2: L + i * bw, y1: T, y2: H - Bm + 6, class: "grid" })); });
    if (avg) svg.append(el("line", { _svg: true, x1: L, x2: W - Rt, y1: Y(avg), y2: Y(avg), class: "avg-line" }),
      el("text", { _svg: true, x: L + 4, y: Y(avg) - 6, class: "tick strong", text: `usual month ${fmtM(k, avg)}` }));
    svg.append(el("line", { _svg: true, x1: L, x2: W - Rt, y1: Y(0), y2: Y(0), class: "axis-line" }));
    fill(chartBox, el("div", { class: "chart-wrap" }, svg));
    const i = M.findIndex((m) => m.month === st.month);
    if (i < 0) { fill(detail, el("span", { class: "muted small", text: "Click a month to see its numbers next to the month before." })); return; }
    const m = M[i], prev = M[i - 1];
    fill(detail, el("div", { class: "im-head" }, el("b", { text: m.label }), m.partial ? el("span", { class: "badge warn", text: "part of the month only" }) : null,
      el("button", { class: "link", text: "Close", onclick: () => { st.month = null; draw(); } })),
      el("div", { class: "im-grid" }, have.map(([key, label]) => el("div", {},
        el("span", { class: "muted small", text: label }), el("b", { text: fmtM(key, m[key] || 0) }),
        prev && prev[key] ? el("span", { class: "small " + ((m[key] || 0) >= prev[key] ? "up" : "down"), text: `${signed((m[key] || 0) / prev[key] - 1, 0)} on ${prev.label.split(" ")[0]}` }) : null))));
  };
  have.forEach(([k, label]) => seg.append(el("button", { "data-k": k, text: label, onclick: () => { st.metric = k; draw(); } })));
  draw();
  return el("div", { class: "card" },
    el("div", { class: "card-head" }, el("div", {}, el("h3", { text: "Month by month" }),
      el("span", { class: "muted small", text: `Strong colour: the busiest months of the year. Striped: ${R.period.partial && R.period.partial.length ? R.period.partial.join(", ") + " is only part of a month, so it looks low." : "part of a month."}` })),
      halvesBtn),
    el("div", { class: "pad" }, seg, chartBox, detail));
}

// ---- what was counted: every line in the file, and where the ones not counted went
function countedCard(R, cur) {
  const F = R.funnel || [];
  if (F.length < 2) return null;
  const total = F[0].rows, kept = F[F.length - 1].rows;
  const steps = F.slice(1).map((s, i) => ({ label: s.step, gone: F[i].rows - s.rows })).filter((s) => s.gone > 0);
  const max = Math.max(...steps.map((s) => s.gone), 1);
  return el("details", { class: "card ins-counted" },
    el("summary", {}, el("span", {}, el("b", { text: "What was counted" }),
      el("span", { class: "muted", text: ` · ${n(kept)} of ${n(total)} lines are real sales (${pct(kept / total)}). Open to see the rest.` }))),
    el("div", { class: "pad" },
      el("div", { class: "ins-flow" }, el("div", { class: "if-total" }, el("b", { text: n(total) }), el("span", { text: "lines in the file" })),
        steps.map((s) => hover(el("div", { class: "if-row" }, el("span", { class: "if-lab", text: cap(s.label) }),
          el("span", { class: "if-track" }, el("span", { class: "if-bar", style: `width:${Math.max(1.5, 100 * s.gone / max).toFixed(1)}%` })),
          el("span", { class: "if-val", text: "−" + n(s.gone) })), () => [cap(s.label), [[n(s.gone), "lines set aside"], [pct(s.gone / total), "of the file"]]])),
        el("div", { class: "if-total kept" }, el("b", { text: n(kept) }), el("span", { text: "lines counted as sales" }))),
      el("p", { class: "muted small", style: "margin-top:10px", text: "Lines set aside are not deleted: returns are counted in “Returns & mistakes”, and the cleaned table on the Cleaning page still has every line." })));
}

// ================================================================ any other data: what moves the chosen column

function driverInsights(D) {
  const st = insState(), target = words(D.target);
  const unitOf = (v) => D.unit ? fmtNum(v, D.unit) : fmt(v);
  const ex = (D.explained || []).filter((x) => x.share > 0.005);
  if (!st.col || !ex.some((x) => x.column === st.col)) st.col = ex.length ? ex[0].column : null;
  const max = Math.max(...ex.map((x) => x.share), 0.01);
  const stage = el("div", { class: "ins-stage", "aria-live": "polite" });
  const rail = el("div", { class: "ins-rail", role: "tablist", "aria-label": "Columns" });
  const draw = () => {
    rail.querySelectorAll(".ins-pick").forEach((b) => { const on = b.dataset.topic === st.col; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    const x = ex.find((e) => e.column === st.col);
    fill(stage, x ? columnStory(D, x, unitOf) : el("p", { class: "muted", text: "No column explains it on its own." }));
  };
  ex.forEach((x) => rail.append(el("button", { class: "ins-pick", role: "tab", "data-topic": x.column, onclick: () => { st.col = x.column; draw(); } },
    el("span", { class: "ins-pick-tx" }, el("small", { text: `${pct(x.share)} on its own` }), el("span", { text: cap(words(x.column)) }),
      el("span", { class: "ins-meter" }, el("span", { style: `width:${(100 * x.share / max).toFixed(1)}%` }))))));
  draw();
  const top = ex[0];
  const headline = top ? `${cap(words(top.column))} matters most for ${target}` : `Nothing stands out for ${target}`;
  const sub = top ? `On its own it predicts ${pct(top.share)} of the differences in ${target}. All the columns together predict ${pct(D.all_together)}. Tested on rows the check had not seen.`
    : "None of the columns predicts it on its own.";
  return el("div", { class: "stack ins" },
    pageHead(`What moves ${target}`, `${n(D.rows)} rows${D.unit ? " · in " + D.unit : ""}`,
      el("button", { class: "btn secondary", onclick: () => go("report") }, icon("file", 15), "Full report")),
    el("div", { class: "card ins-hero" }, el("h3", { class: "ins-title", text: headline }), el("p", { class: "ins-text", text: sub }),
      D.redundant && D.redundant.length ? el("p", { class: "muted small", text: `Left out because another column already says it: ${D.redundant.map((r) => r.constant ? `${words(r.column)} (the same in every row)` : `${words(r.column)} (follows ${words(r.said_by)})`).join(", ")}.` }) : null),
    el("div", { class: "card ins-explorer" }, rail, stage),
    D.groups ? groupsCard(D, unitOf) : null,
    fairCard(D));
}

// The detail for one column: what changing it does, like for like.
function columnStory(D, x, unitOf) {
  const target = words(D.target), col = words(x.column);
  const effs = (D.effects || []).filter((e) => e.column === x.column);
  const head = el("div", {}, el("div", { class: "ins-kicker" }, insIcon("scale", 15), `${pct(x.share)} of ${target} explained by this column alone`));
  if (x.column === D.size) {
    const e = effs.find((v) => v.kind === "size");
    return el("div", {}, head, el("h3", { class: "ins-title", text: e ? `Twice the ${col} → ${e.double.toFixed(2)}× the ${target}` : `Bigger ${col}, higher ${target}` }),
      el("p", { class: "ins-text", text: e ? `Comparing like with like (same ${words(D.main || "group")}, same other features), doubling ${col} multiplies ${target} by ${e.low.toFixed(2)} to ${e.high.toFixed(2)}. ${e.double < 1.9 ? `Less than double: big ones cost less per unit.` : ""}` : "" }),
      sizeDial(e));
  }
  if (x.column === D.main && D.groups) {
    const g = D.groups;
    return el("div", {}, head, el("h3", { class: "ins-title", text: `${cap(words(g.highest))} is highest, ${cap(words(g.lowest))} lowest` }),
      el("p", { class: "ins-text", text: g.by === "rate" ? `Per unit of ${words(g.rate_basis || g.size)}, ${words(g.highest)} is about ${g.ratio ? g.ratio.toFixed(1) + "×" : "far above"} ${words(g.lowest)}. The chart below compares every ${col}.`
        : `Compared fairly (same size and features), against ${words(g.reference)}. The chart below shows each one.` }),
      hbars(g.rows.map((r) => ({ label: cap(r.group), value: g.by === "rate" ? r.rate : r.fair, n: r.rows })), { limit: 8, unit: g.by === "rate" ? "" : "%" }),
      el("button", { class: "link", text: `See all ${g.rows.length} and switch the view ↓`, onclick: () => document.getElementById("groupsCard")?.scrollIntoView({ behavior: calm() ? "auto" : "smooth" }) }));
  }
  const num = effs.find((e) => e.kind === "number");
  if (num) {
    const u = D.scale === "log" ? "%" : D.scale === "yes/no" ? " points" : "";
    return el("div", {}, head, el("h3", { class: "ins-title", text: `From ${fmt(num.from)} to ${fmt(num.to)} ${col}: ${num.fair > 0 ? "+" : ""}${fmt(num.fair)}${u} ${target}` }),
      el("p", { class: "ins-text", text: `Like for like, going from a typical low (${fmt(num.from)}) to a typical high (${fmt(num.to)}) ${col} changes ${target} by ${fmt(num.low)}${u} to ${fmt(num.high)}${u}.${num.clear ? "" : " The range crosses zero, so the direction isn't certain."}` }));
  }
  const cats = effs.filter((e) => e.kind === "category");
  if (cats.length) {
    return el("div", {}, head, el("h3", { class: "ins-title", text: `${cap(col)}: compared with ${cats[0].reference}` }),
      el("p", { class: "ins-text", text: "Like for like: each row is the difference against the most common kind, with everything else held the same." }),
      effectPlot(cats, D));
  }
  return el("div", {}, head, el("h3", { class: "ins-title", text: cap(col) }),
    el("p", { class: "ins-text", text: `It predicts ${pct(x.share)} of ${target} on its own. Much of that overlaps with the columns above it (for example, each ${col} sits in one place and has its own sizes), so it is not broken down separately here.` }));
}

function sizeDial(e) {
  if (!e) return null;
  const W = 600, H = 90, X = (v) => 30 + (W - 60) * (v - 1) / 1.5;   // 1× to 2.5×
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  svg.append(el("line", { _svg: true, x1: X(1), x2: X(2.5), y1: 40, y2: 40, class: "axis-line" }));
  [1, 1.5, 2, 2.5].forEach((t) => svg.append(el("line", { _svg: true, x1: X(t), x2: X(t), y1: 34, y2: 46, class: "axis-line" }),
    el("text", { _svg: true, x: X(t), y: 66, class: "tick", "text-anchor": "middle", text: `${t}×` + (t === 2 ? " (double)" : "") })));
  svg.append(el("rect", { _svg: true, x: X(e.low), y: 30, width: Math.max(2, X(e.high) - X(e.low)), height: 20, rx: 6, class: "range" }),
    hover(el("circle", { _svg: true, cx: X(e.double), cy: 40, r: 8, class: "dot big" }), () => ["Twice the size", [[`${e.double.toFixed(2)}×`, "the value"], [`${e.low.toFixed(2)}–${e.high.toFixed(2)}×`, "likely range"]]]));
  return el("div", { class: "chart-wrap" }, svg);
}

// Fair differences with their likely range; a hollow ring where the plain (unfair) gap sits, when it misleads.
function effectPlot(rows, D, withColumn = false) {
  const u = D.scale === "log" ? "%" : D.scale === "yes/no" ? " pts" : "";
  rows = rows.slice().sort((a, b) => b.fair - a.fair).slice(0, 14);
  const vals = rows.flatMap((r) => [r.low, r.high, r.raw ?? r.fair, 0]);
  const lo = Math.min(...vals), hi = Math.max(...vals), W = 760, L = withColumn ? 230 : 170, Rt = 20, rowH = 30, T = 8, H = T + rows.length * rowH + 24;
  const X = (v) => L + (W - L - Rt) * (v - lo) / ((hi - lo) || 1);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  niceTicks(lo, hi, 4).forEach((t) => svg.append(el("line", { _svg: true, x1: X(t), x2: X(t), y1: T, y2: H - 22, class: t === 0 ? "axis-line" : "grid" }),
    el("text", { _svg: true, x: X(t), y: H - 6, class: "tick", "text-anchor": "middle", text: `${t > 0 ? "+" : ""}${fmt(t)}${u}` })));
  rows.forEach((r, i) => {
    const y = T + i * rowH + rowH / 2;
    const g = el("g", { _svg: true, class: "mark" },
      el("rect", { _svg: true, x: 0, y: y - rowH / 2, width: W, height: rowH, fill: "transparent" }),
      el("text", { _svg: true, x: L - 10, y: y + 4, class: "tick lab", "text-anchor": "end", text: (withColumn ? `${words(r.column)}: ${r.level}` : String(r.level)).slice(0, 26) }),
      el("line", { _svg: true, x1: X(r.low), x2: X(r.high), y1: y, y2: y, class: "range-line" + (r.clear ? "" : " unsure") }),
      r.misleading && r.raw != null ? el("circle", { _svg: true, cx: X(r.raw), cy: y, r: 5, class: "dot raw" }) : null,
      el("circle", { _svg: true, cx: X(r.fair), cy: y, r: 5.5, class: "dot" + (r.clear ? "" : " unsure") }));
    svg.append(hover(g, () => [`${words(r.column)}: ${r.level} vs ${r.reference}`, [[`${r.fair > 0 ? "+" : ""}${fmt(r.fair)}${u}`, "like for like"],
      [`${fmt(r.low)} to ${fmt(r.high)}${u}`, "likely range"], ...(r.raw != null ? [[`${r.raw > 0 ? "+" : ""}${fmt(r.raw)}${u}`, "plain gap (not like for like)"]] : []),
      [n(r.rows), "rows"], ...(r.misleading ? [["Careful", "the plain gap misleads"]] : [])]]));
  });
  const anyRaw = rows.some((r) => r.misleading && r.raw != null);
  return el("div", { class: "chart-wrap effect-plot" }, svg,
    el("div", { class: "legend" }, el("span", { class: "lg" }, el("span", { class: "sw dot-sw" }), "like-for-like difference"),
      el("span", { class: "lg" }, el("span", { class: "sw line-sw" }), "likely range"),
      anyRaw ? el("span", { class: "lg" }, el("span", { class: "sw ring-sw" }), "plain gap, where it misleads") : null,
      el("span", { class: "lg muted" }, "pale: not sure of the direction")));
}

function groupsCard(D, unitOf) {
  const g = D.groups, st = insState(), col = words(g.column), target = words(D.target);
  const modes = g.by === "rate" ? [["rate", `${cap(target)} per ${words(g.rate_basis || g.size)}`], ["typical", `Typical ${target}`]]
    : [["fair", "Fair comparison"], ["typical", `Typical ${target}`]];
  if (!modes.some(([k]) => k === st.groupBy)) st.groupBy = modes[0][0];
  const seg = el("div", { class: "seg" }), box = el("div", {}), note = el("p", { class: "muted small" });
  const draw = () => {
    seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.k === st.groupBy));
    const k = st.groupBy;
    const items = g.rows.map((r) => ({ label: r.group, value: k === "rate" ? r.rate : k === "fair" ? r.fair : r.typical, n: r.rows,
      extra: [...(r.typical_size != null ? [[fmt(r.typical_size), `typical ${words(g.rate_basis || g.size)}`]] : []),
        ...(k !== "typical" ? [[unitOf(r.typical), `typical ${target}`]] : []),
        ...(r.low != null && k === "fair" ? [[`${fmt(r.low)} to ${fmt(r.high)}%`, "likely range"]] : [])] }));
    const unit = k === "fair" ? (D.scale === "log" ? "%" : "") : "";
    fill(box, hbars(items.map((x) => k === "fair" ? x : { ...x, label: x.label }), { unit, limit: 15, sort: true }));
    note.textContent = k === "rate" ? `Fair across sizes: a big home in a cheap place can cost more than a small one in a dear place, so per ${words(g.rate_basis || g.size)} is the honest comparison.`
      : k === "fair" ? `Each against ${g.reference}, with size and other features held the same.` : `The middle ${target} in each ${col}: mixes in differences in size and type.`;
  };
  modes.forEach(([k, label]) => seg.append(el("button", { "data-k": k, text: label, onclick: () => { st.groupBy = k; draw(); } })));
  draw();
  return el("div", { class: "card", id: "groupsCard" },
    el("div", { class: "card-head" }, el("div", {}, el("h3", { text: `Every ${col}, compared` }),
      el("span", { class: "muted small", text: `Point at a bar for rows and sizes${g.small_groups_left_out ? `; ${g.small_groups_left_out} small groups left out` : ""}` }))),
    el("div", { class: "pad" }, seg, box, note));
}

function fairCard(D) {
  const cats = (D.effects || []).filter((e) => e.kind === "category" && e.misleading);
  if (!cats.length) return null;
  return el("div", { class: "card" },
    el("div", { class: "card-head" }, el("div", {}, el("h3", { text: "Where the plain numbers mislead" }),
      el("span", { class: "muted small", text: "The plain gap between two kinds is mostly size or place, not the kind itself" }))),
    el("div", { class: "pad" }, el("p", { class: "muted small", style: "margin-bottom:8px", text: "The ring is the plain gap you'd see in the raw data; the dot is the fair gap once size and place are the same. Far apart means the plain number misleads." }),
      effectPlot(cats, D, true)));
}


// ================================================================ any other file: one review, the same layout
// outcome (a chosen column: who differs), time (rows are periods: growth, season, mix), describe (a survey or
// a list: who is in it, what most said). Every finding carries its own chart, drawn by drawChart.

const REVIEW_TOPIC_ICON = { overall: "target", also: "layers", who: "people", link: "trend", kinds: "calendar" };
function topicIcon(topic) {
  const t = String(topic || "");
  if (REVIEW_TOPIC_ICON[t]) return REVIEW_TOPIC_ICON[t];
  if (t.startsWith("trend:") || t.startsWith("latest:")) return "trend";
  if (t.startsWith("season:")) return "calendar";
  if (t.startsWith("mix:") || t.startsWith("family:")) return "layers";
  if (t.startsWith("answer:") || t.startsWith("choices:")) return "people";
  return "scale";
}

function reviewInsights(I) {
  const st = insState(), R = I[I.kind], F = R.findings || [];
  const topics = F.map((f) => f.topic);
  if (!st.topic || !topics.includes(st.topic)) st.topic = topics[0];
  const goal = (S.data.person || {}).goal;
  const stage = el("div", { class: "ins-stage", "aria-live": "polite" });
  const rail = el("div", { class: "ins-rail", role: "tablist", "aria-label": "Findings" });
  const kicker = { outcome: "What goes with it", time: "Over time", describe: "What is in the file" }[I.kind];
  const drawStage = () => {
    const f = F.find((x) => x.topic === st.topic) || F[0];
    rail.querySelectorAll(".ins-pick").forEach((b) => { const on = b.dataset.topic === f.topic; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    fill(stage,
      el("div", { class: "ins-kicker" }, insIcon(topicIcon(f.topic), 15), kicker),
      el("h3", { class: "ins-title", text: f.title }),
      f.meaning ? el("div", { class: "ins-meaning" },
        el("div", { class: "ins-meaning-h", text: "What this means" }),
        el("p", { text: f.meaning })) : null,
      el("div", { class: "ins-visual" }, f.chart ? drawChart(f.chart) : null),
      el("p", { class: "ins-text" + (f.meaning ? " small-print" : ""), text: (f.meaning ? "The numbers: " : "") + f.text }),
      // a column filled in only after the outcome gives the answer away; the data can't always tell, the person can
      I.kind === "outcome" && (I.outcome.groups || []).some((g) => g.column === f.topic) ?
        el("button", { class: "btn secondary small", text: "This is known only after the outcome", onclick: () => {
          const q = ((S.data && S.data.questions) || []).find((x) => x.id === "after_cols");
          const now = ("after_cols" in S.answers ? S.answers.after_cols : (q ? q.answer : "")) || "";
          setAnswer("after_cols", now ? `${now}, ${f.topic}` : f.topic);
          applyAnswers(["after_cols"]);
        } }) : null);
  };
  F.forEach((f) => rail.append(el("button", { class: "ins-pick", role: "tab", "data-topic": f.topic, onclick: () => { st.topic = f.topic; drawStage(); } },
    el("span", { class: "ins-pick-ic" }, insIcon(topicIcon(f.topic), 16)),
    el("span", { class: "ins-pick-tx" }, el("span", { text: f.title })))));
  rail.addEventListener("keydown", (e) => {
    if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    const i = topics.indexOf(st.topic), j = (i + (e.key === "ArrowDown" ? 1 : -1) + topics.length) % topics.length;
    st.topic = topics[j]; drawStage(); rail.querySelectorAll(".ins-pick")[j].focus();
  });
  if (F.length) drawStage();

  let title, sub, figs = [];
  if (I.kind === "outcome") {
    title = `What goes with ${R.target_name.toLowerCase()}`;
    sub = `${n(R.known)} rows${R.currency ? ` · only ${R.currency.kept} amounts (${pct(R.currency.share)} of rows)` : ""}`;
    figs = R.kind === "classes" && !R.classes.length ? [[n(R.known), "rows"]]
      : R.kind === "classes" ? [[R.classes[0].kind, `most common (${pct(R.classes[0].share)})`],
        [String(R.classes.length), `kinds of ${R.target_name.toLowerCase()}`], [n(R.known), "rows"]]
      : R.kind === "rate" ? [[pct(R.overall), `${R.target_name} rate`], [n(R.count), `with ${R.target_name.toLowerCase()} = ${R.yes}`], [n(R.known), "rows"]]
      : [[fmtNum(R.overall, R.unit), `${R.stat === "average" ? "Average" : "Typical"} ${R.target_name.toLowerCase()}`],
         [`${fmtNum(R.q25, R.unit)} – ${fmtNum(R.q75, R.unit)}`, "the middle half"], [n(R.known), "rows"]];
  } else if (I.kind === "time") {
    const names = R.series.map((x) => x.name.toLowerCase());
    title = `How ${names.slice(0, 2).join(" and ")}${names.length > 2 ? " and more" : ""} changed`;
    if (R.panel) {
      // one row per place per period: the places, the main number, the span
      const one = { countries: "country", states: "state" }[R.things] || R.entity_name.toLowerCase();
      const s0 = R.series[0] || {}, last = (s0.by_period || []).slice(-1)[0];
      const base = (s0.name || "").replace(/^(total|cumulative)\s+/i, "").toLowerCase();
      sub = `${niceDay(R.first)} to ${niceDay(R.last)} · one row per ${one} per ${R.grain}`;
      figs = [[n(R.entities), R.things],
        ...(s0.running ? [[n(Math.round(s0.total)), `${base} by ${niceDay(R.last)}`]]
          : last ? [[fmtNum(last.value, s0.unit), `${s0.agg === "median" ? "middle " + one : "total"}, ${last.period}`]] : []),
        [n(S.data.table.rows), "rows"]];
    } else {
      sub = `${niceDay(R.first)} to ${niceDay(R.last)} · one row per ${R.grain}${R.note ? " · " + R.note : ""}`;
      const g = (R.series[0] || {}).growth;
      figs = [...(R.full_years.length ? [[String(R.full_years.length), "full years"]] : []),
        ...(g && g.times ? [[`${g.times.toFixed(2)}×`, `${R.series[0].name.toLowerCase()}, ${g.from_year} to ${g.to_year}`]] : []),
        [n(S.data.table.rows), "rows"]];
    }
  } else {
    title = goal ? "What the file says about your question" : "What is in this file";
    sub = goal ? `${n(R.rows)} rows · answered from the whole file (no single column to explain was chosen)`
      : `${n(R.rows)} rows · nothing chosen to explain, so the file is described`;
    figs = [[n(R.rows), "rows"], [n(S.data.table.columns), "columns"]];
  }
  const leaks = (R.leaks || []);
  return el("div", { class: "stack ins" },
    pageHead(title, sub, el("button", { class: "btn secondary", onclick: () => go("report") }, insIcon("file", 15), "Full report")),
    goal ? el("div", { class: "ins-question" }, el("span", { class: "muted", text: "You asked" }), el("b", { text: `“${goal}”` }),
      el("button", { class: "link", text: "Change", onclick: () => { S.editStart = true; go("overview"); } })) : null,
    el("div", { class: "ins-strip" }, figs.map(([v, k]) => el("div", { class: "ins-fig" }, el("b", { text: v }), el("span", { text: k })))),
    F.length ? el("div", { class: "card ins-explorer" }, rail, stage) : null,
    leaks.length ? el("div", { class: "alert warn" }, el("b", { text: "Left out because they give the answer away: " }),
      leaks.map((x) => x.name).join(", "), ". ", el("span", { class: "muted", text: (leaks[0].plain || leaks[0].why.replace(/^likely leak: /, "")) + "." })) : null,
    R.actions && R.actions.length ? el("div", { class: "card" },
      el("div", { class: "card-head" }, el("div", {}, el("h3", { text: "What to look at first" }),
        el("span", { class: "muted small", text: "Taken from the findings above; tick them off as you go (remembered on this computer)." }))),
      el("ul", { class: "ins-actions" }, R.actions.map((a) => actionItem(a)))) : null,
    I.kind === "describe" ? el("div", { class: "card pad" }, el("p", { text: "Want a column explained (what goes with a price, a rating, a yes/no)? Choose it on the Overview, and this page compares every group for it." }),
      el("button", { class: "link", text: "Choose a column", onclick: () => { S.editStart = true; go("overview"); } })) : null);
}

// One chart from a finding's spec. bars: across, sorted; columns: up, in order (years, months); pairs: two
// periods side by side for each kind.
function drawChart(c) {
  if (!c || !c.rows || !c.rows.length) return null;
  const head = c.title ? el("div", { class: "muted small", style: "margin-bottom:8px", text: c.title }) : null;
  if (c.type === "bars") {
    const rows = c.sort ? c.rows.slice().sort((a, b) => b.value - a.value) : c.rows;
    const shown = Object.fromEntries(rows.map((r) => [r.label, r.shown]));
    const top = Math.max(...rows.map((r) => r.value));
    const box = hbars(rows.map((r) => ({ label: r.label, value: r.value, n: r.n, extra: c.ref != null ? [[c.ref_shown, c.ref_label || "overall"]] : [] })),
      { sort: false, limit: 15, highlight: (x) => x.value === top, format: (v) => (rows.find((r) => r.value === v) || {}).shown || fmt(v) });
    return el("div", {}, head, box, c.ref != null ? el("div", { class: "muted small", style: "margin-top:6px", text: `Overall: ${c.ref_shown}` }) : null);
  }
  if (c.type === "columns") {
    const W = 640, H = 190, Bm = 24, rows = c.rows, max = Math.max(...rows.map((r) => r.value), 0) || 1, bw = W / rows.length;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
    rows.forEach((r, i) => {
      const h = Math.max(1, (H - Bm - 12) * Math.max(0, r.value) / max), x = i * bw + bw * 0.16, w = bw * 0.68;
      const g = el("g", { _svg: true, class: "mark" },
        el("rect", { _svg: true, x: i * bw, y: 0, width: bw, height: H, fill: "transparent" }),
        el("path", { _svg: true, d: colPath(x, H - Bm - h, w, h), class: r.faint ? "col part" : r.strong ? "col" : "col mid" }),
        (rows.length <= 16 || i % Math.ceil(rows.length / 12) === 0) ? el("text", { _svg: true, x: i * bw + bw / 2, y: H - 6, class: "tick" + (r.strong ? " strong" : ""), "text-anchor": "middle", text: r.label }) : null);
      svg.append(hover(g, () => [r.label, [[r.shown, r.note || ""]]]));
    });
    svg.append(el("defs", { _svg: true }, el("pattern", { _svg: true, id: "partHatch", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      el("rect", { _svg: true, width: 6, height: 6, class: "hatch-bg" }), el("line", { _svg: true, x1: 0, y1: 0, x2: 0, y2: 6, class: "hatch-line" }))));
    svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: H - Bm, y2: H - Bm, class: "axis-line" }));
    return el("div", {}, head, el("div", { class: "chart-wrap" }, grow(svg)));
  }
  if (c.type === "pairs") {
    const max = Math.max(...c.rows.flatMap((r) => [r.a, r.b]), 0.01);
    return el("div", {}, head, el("div", { class: "ins-pairs" }, c.rows.map((r) => hover(el("div", { class: "ip-row" },
      el("span", { class: "ip-lab", text: r.label }),
      el("span", { class: "ip-bars" }, el("span", { class: "ip-bar a", style: `width:${(100 * r.a / max).toFixed(1)}%` }),
        el("span", { class: "ip-bar b", style: `width:${(100 * r.b / max).toFixed(1)}%` }))),
      () => [r.label, [[r.a_shown, c.a, "var(--bar-2)"], [r.b_shown, c.b, "var(--accent)"]]]))),
      el("div", { class: "legend" }, el("span", { class: "lg" }, el("span", { class: "sw", style: "background:var(--bar-2)" }), c.a),
        el("span", { class: "lg" }, el("span", { class: "sw", style: "background:var(--accent)" }), c.b)));
  }
  return null;
}
