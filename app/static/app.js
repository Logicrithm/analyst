// Analyst Studio. Talks only to the local server it came from. Every value from a data file is put on the
// page as text (textContent), never as HTML.
"use strict";

const S = { file: null, sheet: "", answers: {}, data: null, view: "overview", groups: [], sampleTab: null,
            colFilter: "all", colSearch: "", onlyChanged: false, pending: new Set(), lastChange: null };

// ================================================================ plain words

const KIND = {
  cross_sectional: ["A snapshot", "Each row describes one item, recorded once — not tracked over time."],
  transactional: ["A list of transactions", "Each row is one event, like a sale, order or payment."],
  time_series: ["Measurements over time", "Each row is one point in time."],
  panel: ["Several items tracked over time", "Each row is one item at one point in time."],
  event_log: ["A log of events", "Each row is something that happened, with when it happened."],
  survey: ["Survey responses", "Each row is one person's answers."],
  experiment: ["An experiment", "Rows are split into groups that are compared."],
};
const TYPE = {   // meaning -> [label, family]
  id: ["ID / code", "id"], measure: ["Number", "number"], count: ["Count", "number"], currency: ["Money", "number"],
  percentage: ["Percent", "number"], nominal: ["Category", "category"], ordinal: ["Ranked category", "category"],
  boolean: ["Yes / No", "category"], geo: ["Place", "category"], date: ["Date", "date"], datetime: ["Date & time", "date"],
  time: ["Time of day", "date"], text: ["Text", "text"], pii_name: ["Person's name", "personal"],
  pii_email: ["Email address", "personal"], pii_phone: ["Phone number", "personal"], pii_aadhaar: ["Aadhaar number", "personal"],
  pii_pan: ["PAN number", "personal"],
};
const FAMILIES = [["all", "All"], ["number", "Numbers"], ["category", "Categories"], ["date", "Dates & times"],
  ["text", "Text"], ["id", "IDs"], ["personal", "Personal info"]];
const GOAL_TYPES = {
  descriptive: ["Describe what happened", "Totals, averages, trends, how things are spread"],
  diagnostic: ["Understand why", "What differs between groups, what goes together"],
  predictive: ["Predict", "Estimate something before it happens"],
  prescriptive: ["Decide what to do", "Compare options to choose an action"],
  causal: ["Cause and effect", "Whether one thing changes another"],
};
const CURRENCY = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };
const STEP_FREQ = { D: "a day", W: "a week", MS: "a month", M: "a month", QS: "a quarter", YS: "a year", H: "an hour" };

function q(name) { return `“${name}”`; }

// What was noticed, as sentences. [importance, sentence]; importance: attn (needs a look), info, done.
function noticed(d) {
  const out = [], t = d.table, r = d.reading, f = d.file;
  const byFlag = {};
  for (const w of d.warnings) (byFlag[w.flag] ||= []).push(w.where.startsWith("column:") ? w.where.slice(7) : null);
  const cols = (flag) => (byFlag[flag] || []).filter(Boolean);
  const has = (flag) => flag in byFlag;
  const list = (flag) => cols(flag).map(q).join(", ");
  if (has("ambiguous_date_format")) out.push(["attn", `Dates in ${list("ambiguous_date_format")} could be read two ways (03-04-2025: 3 April or 4 March?). Tell me which in “Your answers”.`]);
  if (has("pii_present")) out.push(["attn", `Personal information in ${list("pii_present")}. In the cleaned file it is ${d.health.personal_handling === "keep" ? "kept as it is" : d.health.personal_handling === "leave out" ? "left out" : "replaced by codes"} — you can change this in “Your answers”.`]);
  if (t.duplicates) out.push(["attn", `${n(t.duplicates)} rows are exact copies of other rows.`]);
  if (has("leakage_suspect")) out.push(["attn", `Some columns (${t.leakage.map(q).join(", ")}) give away the outcome. They were probably recorded after it, so they shouldn't be used to predict it.`]);
  if (has("confirm_ordinal_order")) out.push(["attn", `${list("confirm_ordinal_order")} ${cols("confirm_ordinal_order").length > 1 ? "have" : "has"} an order (like Low < Medium < High). Please check it in “Your answers”.`]);
  if (has("ambiguous_target")) out.push(["attn", "More than one column could be the outcome you care about. Choose one in “Your answers”."]);
  if (t.missing_periods) out.push(["attn", `${n(t.missing_periods)} time periods have no data at all.`]);
  if (has("missing_sentinel")) out.push(["info", `Some missing values are written as codes (like -99, NA or 9999-12-31) in ${list("missing_sentinel")}. They're treated as missing.`]);
  if (has("metadata_lines")) out.push(["done", "There were title or note lines above the table. I skipped them."]);
  if (has("totals_row")) out.push(["done", "The last row was a Total. I left it out, so nothing gets counted twice."]);
  if (has("footer_notes")) out.push(["done", "There were notes below the table. I skipped them."]);
  if (has("multirow_header")) out.push(["done", "Column names were spread over more than one row. I joined them into one name each."]);
  if (has("section_rows")) out.push(["info", `${n(r.section_rows)} rows are group headings (like “North Zone”). In the cleaned file they become a column.`]);
  if (has("multiple_sheets")) out.push(["info", `The workbook has ${(f.sheets || []).length} sheets with data. I used ${q(f.sheet)}, the fullest — switch it above if that's wrong.`]);
  if (has("multiple_tables")) out.push(["info", "The file holds more than one table. I used the biggest one."]);
  if (has("wide_layout")) out.push(["info", "Time periods (like months) are spread across columns. The cleaned file has one row per period instead."]);
  if (has("indian_grouping")) out.push(["done", "Amounts use Indian grouping (12,50,000). I read them correctly."]);
  if (has("decimal_comma")) out.push(["done", "Numbers use a comma for decimals (1,5 = one and a half). I read them correctly."]);
  if (has("non_utf8_encoding") || has("bom")) out.push(["done", `The file uses an older text format (${f.encoding}). Letters like é and ₹ were read correctly.`]);
  if (has("compressed")) out.push(["done", "The file was compressed. I unpacked it."]);
  if (has("numbers_as_text")) out.push(["info", `Numbers were stored as text in ${list("numbers_as_text")}. They're turned back into numbers.`]);
  if (has("mixed_formats")) out.push(["info", `The same thing is written in different ways in ${list("mixed_formats")}. Cleaning makes it consistent.`]);
  if (has("leading_zeros")) out.push(["done", `Codes in ${list("leading_zeros")} start with 0, so I kept them as text (the 0 would be lost otherwise).`]);
  if (has("numeric_coded_category")) out.push(["info", `${list("numeric_coded_category")} ${cols("numeric_coded_category").length > 1 ? "hold" : "holds"} category codes written as numbers — not amounts to add up.`]);
  if (has("duplicate_headers")) out.push(["done", "Two columns had the same name. I numbered them."]);
  if (has("leftover_index")) out.push(["info", "One column is just a row number left over from another tool."]);
  if (has("late_type_break") || has("late_non_ascii")) out.push(["done", "Something unusual appears only deep in the file. I read every row, not just the top, so it was caught."]);
  return out;
}

const RULE = {   // a change rule -> a sentence
  "float written as text": (g) => `turned ${n(g.count)} values written as text into numbers`,
  "integer written as text": (g) => `turned ${n(g.count)} values written as text into whole numbers`,
  "date written as text": (g) => `read ${n(g.count)} dates written in other styles`,
  "datetime written as text": (g) => `read ${n(g.count)} dates and times written in other styles`,
  "time written as text": (g) => `read ${n(g.count)} times of day`,
  "boolean written as text": (g) => `turned ${n(g.count)} answers into Yes / No`,
  "missing-value code": (g) => `marked ${n(g.count)} codes as missing (they mean “no value”)`,
  "unreadable": (g) => `emptied ${n(g.count)} values that couldn't be read — they're flagged so you can check them`,
  "unit converted": (g) => `converted ${n(g.count)} values written in other units into the column's main unit`,
  "open-ended value": (g) => `kept ${n(g.count)} open-ended values like “> 10” as their bound — flagged, as the real number is unknown`,
  "spaces": (g) => `removed extra spaces in ${n(g.count)} values`,
  "same value, different case or spacing": (g) => `made ${n(g.count)} spellings consistent`,
  "same value, written differently": (g) => `${n(g.count)} values written another way made one (${g.examples && g.examples[0] ? `“${g.examples[0].before}” → “${g.examples[0].after}”` : "same letters"})`,
  "same name, another form": (g) => `${n(g.count)} names in another form made one (${g.examples && g.examples[0] ? `“${g.examples[0].before}” → “${g.examples[0].after}”` : "e.g. UK → United Kingdom"})`,
  "text encoding repaired": (g) => `${n(g.count)} texts with damaged letters repaired`,
  "doubled apostrophe": (g) => `fixed ${n(g.count)} doubled apostrophes`,
  "typo (confirmed)": (g) => `fixed ${n(g.count)} spelling mistakes you approved`,
  "entity_conflict (confirmed)": (g) => `corrected ${n(g.count)} values that disagreed with the rest of the table (you approved)`,
  "impossible (confirmed)": (g) => `emptied ${n(g.count)} impossible values you approved`,
};
const STEP = {
  sections: (s) => `Group headings became a column called “section” (${n(s.removed)} heading rows).`,
  empty_columns: (s) => `Removed ${plural(s.columns.length, "empty column", "empty columns")}: ${s.columns.map(q).join(", ")}.`,
  names: (s) => `Tidied ${plural(Object.keys(s.renamed).length, "column name", "column names")} (lowercase, no spaces). The original names are kept in the record.`,
  duplicates: (s) => s.done ? `Removed ${plural(s.removed, "row that was an exact copy", "rows that were exact copies")}.` : "Kept the duplicate rows, as you asked.",
  reshape: (s) => s.done ? `Turned the period columns into rows: ${s.why.split(";").pop().trim()}.` : "Kept the wide layout.",
  personal: (s) => `Personal information in ${s.columns.map(q).join(", ")}: ${s.why}.`,
  types: (s) => `${q(s.column)} was kept as text: ${s.why}.`,
  outliers: (s) => `${q(s.column)}: ${s.why}.`,
  unclear_conflicts: (s) => s.why,
};

// ================================================================ small helpers

const SVG = "http://www.w3.org/2000/svg";
function el(tag, attrs = {}, ...kids) {
  const svg = attrs._svg || tag === "svg";
  const node = svg ? document.createElementNS(SVG, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false || k === "_svg") continue;
    if (k === "class") node.setAttribute("class", v);
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "checked" || k === "selected" || k === "value") node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}
const $ = (id) => document.getElementById(id);
const fill = (node, ...kids) => node.replaceChildren(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
const n = (v) => Number(v).toLocaleString("en-IN");
const pct = (x) => `${Math.round(x * 1000) / 10}%`;
const plural = (k, one, many) => `${n(k)} ${k === 1 ? one : many}`;
const cap = (s) => s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
// A value shown in a before -> after pair: empty said in words, spaces at the ends made visible.
const shown = (v) => v === "" || v === null || v === undefined ? "(empty)"
  : String(v).replace(/^ +| +$/g, (m) => "␣".repeat(m.length)).replace(/  +/g, (m) => "␣".repeat(m.length));

function icon(name, size = 16) {
  const paths = {
    check: "M5 12l5 5L20 7", info: "M12 8h.01M11 12h1v5h1", alert: "M12 9v4m0 3h.01M10.3 3.9L2.5 18a2 2 0 001.7 3h15.6a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
    chevron: "M9 6l6 6-6 6", x: "M6 6l12 12M18 6L6 18", download: "M12 4v12m0 0l-4-4m4 4l4-4M4 20h16",
    file: "M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9l-6-6zm0 0v6h6", table: "M3 5h18v14H3zM3 10h18M9 5v14",
    list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    cols: "M4 4h4v16H4zM10 4h4v16h-4zM16 4h4v16h-4z", rows: "M4 5h16M4 10h16M4 15h16M4 20h16",
    calendar: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", trend: "M3 17l6-6 4 4 8-8M15 7h6v6",
    bulb: "M9 18h6M10 21h4M12 3a6 6 0 00-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0012 3z",
  };
  return el("svg", { viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" },
    el("path", { _svg: true, d: paths[name], fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" }));
}

async function api(path, body) {
  const opts = { headers: { "X-Token": window.TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    if (body instanceof File) { opts.body = body; opts.headers["X-File-Name"] = encodeURIComponent(body.name); }
    else { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({ error: `The local program answered ${r.status}.` }));
  if (!r.ok || data.error) throw data;
  return data;
}

// A clock in the busy box, so a long wait (a big file's model) visibly keeps going.
// Busy: the first read of a file covers the page (there is nothing to show yet). After that it is a small note
// in the corner and every page stays usable with the results it has, until the new ones arrive.
function busy(on, text) {
  $("busy").hidden = !on;
  $("busy").classList.toggle("toast", !!S.data);
  if (text) $("busyText").textContent = text;
  clearInterval(busy.timer);
  const clock = $("busyClock");
  if (!on) { clock.textContent = ""; return; }
  const start = Date.now();
  const tick = () => { const s = Math.round((Date.now() - start) / 1000);
    clock.textContent = s < 5 ? "" : `${s >= 60 ? `${Math.floor(s / 60)} min ` : ""}${s % 60} s so far`; };
  tick(); busy.timer = setInterval(tick, 1000);
}
function showError(err) {
  fill($("error"), el("b", { text: "Something went wrong. " }), err.error || String(err),
    err.trace ? el("details", { style: "margin-top:8px" }, el("summary", { text: "Technical details" }), el("pre", { text: err.trace })) : null);
  $("error").hidden = false;
}

function typeOf(c) {
  const m = c.meaning || (c.profile.type === "number" ? "measure" : c.profile.type === "date" ? "date" : "nominal");
  const [label, family] = TYPE[m] || ["Category", "category"];
  return { label, family, meaning: m };
}
function typeBadge(c) {
  const t = typeOf(c);
  return el("span", { class: "typebadge" }, el("span", { class: "dot", style: `background:var(--fam-${t.family})` }), t.label);
}
function fmtNum(v, unit) {
  if (v === null || v === undefined) return "–";
  const a = Math.abs(v);
  // Rupees read in lakh and crore (₹78 L, ₹4.2 Cr); other big numbers keep the crore shorthand only.
  const s = a >= 1e7 ? (v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " Cr"
    : unit === "INR" && a >= 1e5 ? (v / 1e5).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " L"
    : Number(v).toLocaleString("en-IN", { maximumFractionDigits: a < 10 ? 2 : 1 });
  if (unit && CURRENCY[unit]) return CURRENCY[unit] + s;
  if (unit === "%") return s + "%";
  return unit ? `${s} ${unit}` : s;
}
function statLine(c) {
  const p = c.profile, t = typeOf(c);
  if (p.n === 0) return "No values";
  if (t.family === "personal") return `${n(p.distinct)} different values${c.masked ? " (hidden as codes)" : ""}`;
  if (t.family === "id") return p.distinct === p.n ? `${n(p.n)} unique values — every row different` : `${n(p.distinct)} different of ${n(p.n)}`;
  if (p.type === "number" && p.note && p.most_common) return `${plural(p.distinct, "code", "codes")} · most common: ${p.most_common[0].value}`;
  if (p.type === "number") return `${fmtNum(p.min, c.unit)} to ${fmtNum(p.max, c.unit)} · typical ${fmtNum(p.median, c.unit)}`;
  if (p.type === "yes/no") return `${pct(p.true_share)} yes`;
  if (p.type === "date") return `${p.first} → ${p.last}`;
  if (t.family === "text") return `${n(p.distinct)} different texts`;
  const top = p.most_common && p.most_common[0];
  return `${plural(p.distinct, "kind", "kinds")} · most common ${q(String(top ? top.value : ""))}${top ? ` (${pct(top.share)})` : ""}`;
}

// ---------------------------------------------------------------- small charts (SVG)

function spark(c, w = 140, h = 30) {
  const ch = c.chart, p = c.profile;
  let counts = null;
  if (ch) counts = ch.counts;
  else if (p.most_common && p.most_common.length && !c.masked && typeOf(c).family !== "id") counts = p.most_common.map((x) => x.count);
  else if (p.type === "yes/no") counts = [p.true_share, 1 - p.true_share];
  if (!counts || !counts.length) return el("span", { class: "muted small", text: "–" });
  const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, width: w, height: h, "aria-hidden": "true" });
  const max = Math.max(...counts) || 1, gap = 2, bw = Math.max(2, (w - gap * (counts.length - 1)) / counts.length);
  counts.forEach((v, i) => {
    const bh = Math.max(1.5, (v / max) * (h - 2));
    svg.append(el("rect", { _svg: true, x: i * (bw + gap), y: h - bh, width: bw, height: bh, rx: 1.5,
      fill: !ch && i === 0 ? "var(--accent)" : "var(--bar)" }));
  });
  return svg;
}

// ================================================================ interactive charts
// One tooltip for the whole page. Every chart mark that carries a value gets hover AND keyboard focus;
// tooltips only repeat what is reachable elsewhere (labels, the table), they never hide anything.

const TIP = { node: null };
function tipNode() {
  if (!TIP.node) { TIP.node = el("div", { class: "tip", role: "tooltip" }); document.body.append(TIP.node); }
  return TIP.node;
}
// rows: [[value, label, colorVar?], ...]: the value leads, the label follows.
function showTip(x, y, title, rows) {
  const t = tipNode();
  fill(t, title ? el("div", { class: "tip-title", text: title }) : null,
    rows.map(([v, label, color]) => el("div", { class: "tip-row" },
      color ? el("span", { class: "tip-key", style: `background:${color}` }) : null,
      el("b", { text: v }), label ? el("span", { text: label }) : null)));
  t.hidden = false;
  const r = t.getBoundingClientRect(), pad = 14;
  let left = x + pad, top = y + pad;
  if (left + r.width > window.innerWidth - 8) left = x - r.width - pad;
  if (top + r.height > window.innerHeight - 8) top = y - r.height - pad;
  t.style.left = `${Math.max(8, left)}px`; t.style.top = `${Math.max(8, top)}px`;
}
function hideTip() { if (TIP.node) TIP.node.hidden = true; }
// Make a mark answer to the pointer and to the keyboard.
function hover(node, content, onClick) {
  const show = (e) => { const [title, rows] = content(e); node.classList.add("hot"); showTip(e.clientX, e.clientY, title, rows); };
  node.addEventListener("pointermove", show);
  node.addEventListener("pointerleave", () => { node.classList.remove("hot"); hideTip(); });
  node.setAttribute("tabindex", "0");
  node.addEventListener("focus", () => {
    const r = node.getBoundingClientRect(), [title, rows] = content(null);
    node.classList.add("hot"); showTip(r.left + r.width / 2, r.bottom, title, rows);
  });
  node.addEventListener("blur", () => { node.classList.remove("hot"); hideTip(); });
  if (onClick) {
    node.classList.add("clickable");
    node.addEventListener("click", onClick);
    node.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(e); } });
  }
  return node;
}
window.addEventListener("scroll", hideTip, { passive: true });

const yesNo = (v) => v === "True" ? "yes" : v === "False" ? "no" : String(v);
const fmt = (v) => v === null || v === undefined || Number.isNaN(v) ? "–"
  : Math.abs(v) >= 1e7 ? (v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " Cr"
  : Math.abs(v) >= 100 ? n(Math.round(v)) : Number(v).toLocaleString("en-IN", { maximumFractionDigits: Math.abs(v) < 10 ? 2 : 1 });
// Clean axis ticks: 0 / 50 / 100 rather than 0 / 47.3 / 94.6.
function niceTicks(lo, hi, count = 4) {
  if (lo === hi) return [lo];
  const raw = (hi - lo) / count, mag = 10 ** Math.floor(Math.log10(raw)), norm = raw / mag;
  const step = (norm >= 5 ? 10 : norm >= 2 ? 5 : norm >= 1 ? 2 : 1) * mag;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}
// Grow bars in after they are on the page (skipped when the reader asked for less motion).
const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
// Only when a page is first opened: clicking a filter shouldn't replay it.
function grow(node) {
  if (calm() || !ANIMATE.on) return node;
  node.classList.add("grow");
  const show = () => node.classList.add("in");
  requestAnimationFrame(() => requestAnimationFrame(show));
  setTimeout(show, 120);                                 // in case animation frames are paused (a hidden tab)
  return node;
}
const ANIMATE = { on: true, view: null };

// Horizontal bars: the label, a bar from one baseline, the value at its tip. items: {label, value, n, note}
function hbars(items, { unit = "", max = null, highlight = null, sort = true, limit = 10, onPick = null, format = null } = {}) {
  const show = format || ((v) => `${fmt(v)}${unit}`);
  const list = (sort ? items.slice().sort((a, b) => b.value - a.value) : items).slice(0, limit);
  const top = max ?? (Math.max(...list.map((x) => x.value), 0) || 1);
  const box = el("div", { class: "hb" }, list.map((x, i) => {
    const hot = highlight === null ? i === 0 : highlight(x);
    const row = el("div", { class: "hb-row" + (hot ? " lead" : "") + (x.n !== undefined && x.n < 30 ? " small" : "") },
      el("span", { class: "hb-lab", text: x.label, title: x.label }),
      el("span", { class: "hb-track" }, el("span", { class: "hb-bar", style: `--w:${Math.max(0.8, 100 * x.value / top).toFixed(2)}%` }),
        el("span", { class: "hb-val", text: show(x.value) })));
    return hover(row, () => [x.label, [[show(x.value), x.valueLabel || ""],
      ...(x.n !== undefined ? [[n(x.n), x.n === 1 ? "row" : "rows"]] : []), ...(x.n !== undefined && x.n < 30 ? [["small group", "numbers are rough"]] : []),
      ...(x.extra || [])]], onPick ? () => onPick(x) : null);
  }));
  if (items.length > list.length) box.append(el("div", { class: "muted small", text: `and ${n(items.length - list.length)} more` }));
  return grow(box);
}

// Columns of a distribution, with the middle (median) marked.
function histogram(ch, unit, median) {
  const W = 560, H = 150, B = 18, counts = ch.counts, max = Math.max(...counts) || 1, gap = 2;
  const bw = (W - gap * (counts.length - 1)) / counts.length, total = counts.reduce((a, b) => a + b, 0);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H + B}`, class: "chart" });
  [0.5, 1].forEach((f) => svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: H - f * (H - 6), y2: H - f * (H - 6), class: "grid" })));
  counts.forEach((v, i) => {
    const h = Math.max(v ? 2 : 0, (v / max) * (H - 6)), x = i * (bw + gap);
    const label = ch.kind === "range" ? `${fmtNum(ch.edges[i], unit)} – ${fmtNum(ch.edges[i + 1], unit)}` : ch.labels[i];
    const g = el("g", { _svg: true, class: "mark" },
      el("rect", { _svg: true, x, y: 0, width: bw, height: H, fill: "transparent" }),
      el("path", { _svg: true, d: colPath(x, H - h, bw, h), class: "col" }));
    svg.append(hover(g, () => [label, [[n(v), "rows"], [pct(total ? v / total : 0), "of the values"]]]));
  });
  svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: H, y2: H, class: "axis-line" }));
  if (median !== undefined && median !== null && ch.kind === "range") {
    const lo = ch.edges[0], hi = ch.edges[ch.edges.length - 1];
    if (median >= lo && median <= hi) {
      const x = W * (median - lo) / ((hi - lo) || 1);
      svg.append(el("line", { _svg: true, x1: x, x2: x, y1: 4, y2: H, class: "marker" }),
        el("text", { _svg: true, x: Math.min(W - 4, Math.max(4, x)), y: H + 14, class: "mark-label", "text-anchor": x > W - 60 ? "end" : x < 60 ? "start" : "middle", text: `middle ${fmtNum(median, unit)}` }));
    }
  }
  const left = ch.kind === "range" ? fmtNum(ch.edges[0], unit) : ch.labels[0];
  const right = ch.kind === "range" ? fmtNum(ch.edges[ch.edges.length - 1], unit) : ch.labels[ch.labels.length - 1];
  return el("div", { class: "chart-wrap" }, svg, el("div", { class: "axis" }, el("span", { text: left }), el("span", { text: right })),
    ch.outside ? el("div", { class: "muted small", text: `${n(ch.outside)} values far outside this range are left off the chart.` }) : null);
}
// A column with a rounded top and a square foot on the baseline.
function colPath(x, y, w, h) {
  if (h <= 0) return "";
  const r = Math.min(4, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

// Dots, with the nearest one answering the pointer (a 2.6px dot is too small to aim at).
function scatter(ch) {
  const W = 560, H = 230, L = 46, Bm = 26, T = 8, R = 10;
  const [x0, x1] = [Math.min(...ch.x), Math.max(...ch.x)], [y0, y1] = [Math.min(...ch.y), Math.max(...ch.y)];
  const X = (v) => L + (W - L - R) * (v - x0) / ((x1 - x0) || 1), Y = (v) => T + (H - T - Bm) * (1 - (v - y0) / ((y1 - y0) || 1));
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  niceTicks(y0, y1).forEach((t) => svg.append(el("line", { _svg: true, x1: L, x2: W - R, y1: Y(t), y2: Y(t), class: "grid" }),
    el("text", { _svg: true, x: L - 6, y: Y(t) + 4, class: "tick", "text-anchor": "end", text: fmt(t) })));
  niceTicks(x0, x1).forEach((t) => svg.append(el("text", { _svg: true, x: X(t), y: H - 8, class: "tick", "text-anchor": "middle", text: fmt(t) })));
  const pts = ch.x.map((v, i) => [X(v), Y(ch.y[i]), v, ch.y[i]]);
  pts.forEach(([x, y]) => svg.append(el("circle", { _svg: true, cx: x.toFixed(1), cy: y.toFixed(1), r: 3.2, class: "dot" })));
  const ring = el("circle", { _svg: true, r: 6, class: "dot-hot", visibility: "hidden" });
  svg.append(ring);
  const layer = el("rect", { _svg: true, x: L, y: T, width: W - L - R, height: H - T - Bm, fill: "transparent", class: "hit" });
  layer.addEventListener("pointermove", (e) => {
    const b = svg.getBoundingClientRect(), mx = (e.clientX - b.left) * W / b.width, my = (e.clientY - b.top) * H / b.height;
    let best = null, bd = Infinity;
    for (const p of pts) { const d = (p[0] - mx) ** 2 + (p[1] - my) ** 2; if (d < bd) { bd = d; best = p; } }
    if (!best || bd > 900) { ring.setAttribute("visibility", "hidden"); hideTip(); return; }
    ring.setAttribute("cx", best[0]); ring.setAttribute("cy", best[1]); ring.setAttribute("visibility", "visible");
    showTip(e.clientX, e.clientY, null, [[fmt(best[2]), ch.labels[0]], [fmt(best[3]), ch.labels[1]]]);
  });
  layer.addEventListener("pointerleave", () => { ring.setAttribute("visibility", "hidden"); hideTip(); });
  svg.append(layer);
  return el("div", { class: "chart-wrap" }, svg,
    el("div", { class: "axis-names" }, el("span", { text: `↑ ${ch.labels[1]}` }), el("span", { text: `${ch.labels[0]} →` })),
    ch.x.length >= 400 ? el("div", { class: "muted small", text: "A sample of 400 rows is drawn; the numbers use every row." }) : null);
}

// A line over time with the trend through it; a hairline follows the pointer to the nearest point.
function lineChart(ch) {
  const W = 560, H = 210, L = 46, Bm = 24, T = 8, R = 10, ys = ch.y.concat(ch.fit);
  const [y0, y1] = [Math.min(...ys), Math.max(...ys)], last = ch.y.length - 1;
  const X = (i) => L + (W - L - R) * i / Math.max(1, last), Y = (v) => T + (H - T - Bm) * (1 - (v - y0) / ((y1 - y0) || 1));
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  niceTicks(y0, y1).forEach((t) => svg.append(el("line", { _svg: true, x1: L, x2: W - R, y1: Y(t), y2: Y(t), class: "grid" }),
    el("text", { _svg: true, x: L - 6, y: Y(t) + 4, class: "tick", "text-anchor": "end", text: fmt(t) })));
  svg.append(el("polyline", { _svg: true, points: ch.y.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" "), class: "line soft" }));
  svg.append(el("line", { _svg: true, x1: X(0), y1: Y(ch.fit[0]), x2: X(last), y2: Y(ch.fit[1]), class: "line trend" }));
  [0, last].forEach((i) => svg.append(el("text", { _svg: true, x: X(i), y: H - 6, class: "tick", "text-anchor": i ? "end" : "start", text: ch.x[i] })));
  const cross = el("line", { _svg: true, y1: T, y2: H - Bm, class: "crosshair", visibility: "hidden" });
  const dot = el("circle", { _svg: true, r: 4.5, class: "dot-hot", visibility: "hidden" });
  svg.append(cross, dot);
  const layer = el("rect", { _svg: true, x: L, y: T, width: W - L - R, height: H - T - Bm, fill: "transparent", class: "hit" });
  layer.addEventListener("pointermove", (e) => {
    const b = svg.getBoundingClientRect(), mx = (e.clientX - b.left) * W / b.width;
    const i = Math.max(0, Math.min(last, Math.round((mx - L) / ((W - L - R) / Math.max(1, last)))));
    const trend = ch.fit[0] + (ch.fit[1] - ch.fit[0]) * i / Math.max(1, last);
    [cross].forEach((c) => { c.setAttribute("x1", X(i)); c.setAttribute("x2", X(i)); c.setAttribute("visibility", "visible"); });
    dot.setAttribute("cx", X(i)); dot.setAttribute("cy", Y(ch.y[i])); dot.setAttribute("visibility", "visible");
    showTip(e.clientX, e.clientY, ch.x[i], [[fmt(ch.y[i]), "value", "var(--s1-soft)"], [fmt(trend), "trend", "var(--s1)"]]);
  });
  layer.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); hideTip(); });
  svg.append(layer);
  return el("div", { class: "chart-wrap" }, svg,
    el("div", { class: "legend" }, el("span", { class: "lg" }, el("span", { class: "lk soft" }), "values"),
      el("span", { class: "lg" }, el("span", { class: "lk" }), "trend")));
}

// Twelve months against the year's usual level: above the line is a high month, below a low one.
function monthsChart(values, highs = [], lows = []) {
  const W = 560, H = 170, mid = 80, max = Math.max(...values.map(Math.abs)) || 1, bw = W / 12;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" });
  values.forEach((v, i) => {
    const h = 70 * Math.abs(v) / max, x = i * bw + bw * 0.22, w = bw * 0.56, name = MONTHS_LONG[i];
    const cls = highs.includes(name) ? "col" : lows.includes(name) ? "col low" : "col mid";
    const g = el("g", { _svg: true, class: "mark" },
      el("rect", { _svg: true, x: i * bw, y: 0, width: bw, height: H, fill: "transparent" }),
      el("path", { _svg: true, d: v >= 0 ? colPath(x, mid - h, w, h) : `M${x},${mid}V${mid + h - Math.min(4, h)}Q${x},${mid + h} ${x + Math.min(4, w / 2)},${mid + h}H${x + w - Math.min(4, w / 2)}Q${x + w},${mid + h} ${x + w},${mid + h - Math.min(4, h)}V${mid}Z`, class: cls }),
      el("text", { _svg: true, x: i * bw + bw / 2, y: H - 6, class: "tick", "text-anchor": "middle", text: MONTHS_SHORT[i] }));
    svg.append(hover(g, () => [name, [[`${v >= 0 ? "+" : "−"}${fmt(Math.abs(v))}`, v >= 0 ? "above the usual level" : "below the usual level"]]]));
  });
  svg.append(el("line", { _svg: true, x1: 0, x2: W, y1: mid, y2: mid, class: "axis-line" }));
  return el("div", { class: "chart-wrap" }, svg, el("div", { class: "muted small", text: "Each month against the year's usual level, once any long-run trend is taken out." }));
}
const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

// Counts of two groupings, shaded by how much of each row they are.
function heatTable(ch) {
  const tot = ch.counts.map((r) => r.reduce((a, b) => a + b, 0));
  return el("div", { class: "tablewrap heatwrap" }, el("table", { class: "heat" },
    el("thead", {}, el("tr", {}, el("th"), ch.columns.map((c) => el("th", { text: yesNo(c) })))),
    el("tbody", {}, ch.rows.map((r, i) => el("tr", {}, el("th", { text: yesNo(r) }), ch.counts[i].map((v, j) => {
      const share = tot[i] ? v / tot[i] : 0;
      const td = el("td", { class: "num", style: `--a:${(0.06 + 0.7 * share).toFixed(2)}`, text: n(v) });
      return hover(td, () => [`${yesNo(r)} · ${yesNo(ch.columns[j])}`, [[n(v), "rows"], [pct(share), `of ${yesNo(r)}`]]]);
    }))))));
}

// One bar split into parts (2px gaps between them), each part clickable; a legend under it.
function stackBar(parts, { onPick = null, selected = null } = {}) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  const bar = el("div", { class: "sbar" }, parts.filter((p) => p.value).map((p) => hover(
    el("span", { class: "sb-seg" + (selected && selected !== p.key ? " dim" : ""), style: `flex:${p.value} 1 0;background:${p.color}` }),
    () => [p.label, [[n(p.value), p.unit || ""], [pct(p.value / total), "of all"]]], onPick ? () => onPick(p) : null)));
  const legendNode = el("div", { class: "legend" }, parts.filter((p) => p.value).map((p) => {
    const lg = el("span", { class: "lg" + (onPick ? " pick" : "") + (selected === p.key ? " on" : "") },
      el("span", { class: "sw", style: `background:${p.color}` }), `${p.label} `, el("b", { text: n(p.value) }));
    if (onPick) { lg.setAttribute("tabindex", "0"); lg.addEventListener("click", () => onPick(p)); lg.addEventListener("keydown", (e) => { if (e.key === "Enter") onPick(p); }); }
    return lg;
  }));
  return el("div", { class: "stack-wrap" }, grow(bar), legendNode);
}

// ================================================================ landing

const sizeText = (b) => !b ? "" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : b > 1e3 ? Math.round(b / 1e3) + " KB" : b + " bytes";

function renderSamples() {
  const tabs = S.groups.filter((g) => g.files.length);
  if (!S.sampleTab || !tabs.some((g) => g.key === S.sampleTab)) S.sampleTab = (tabs[0] || {}).key;
  fill($("sampleTabs"), tabs.map((g) => el("button", { class: g.key === S.sampleTab ? "on" : "", role: "tab", text: `${g.title} · ${g.files.length}`,
    onclick: () => { S.sampleTab = g.key; renderSamples(); } })));
  const g = tabs.find((x) => x.key === S.sampleTab);
  fill($("sampleGrid"), g ? g.files.map((f) => el("button", { class: "sample", onclick: () => openFile(f) },
    el("div", { class: "t", text: f.name }),
    f.hint ? el("div", { class: "d", text: f.hint }) : null,
    el("div", { class: "m", text: sizeText(f.size) }))) : []);
}

async function loadFiles() {
  try { S.groups = (await api("/api/files")).groups; renderSamples(); }
  catch (err) { alert(err.error || String(err)); }
}

function goHome() {
  ANIMATE.view = null;
  S.file = null; S.data = null;
  $("workspace").hidden = true; $("landing").hidden = false; $("appbarFile").hidden = true;
  document.body.classList.remove("in-file");
  loadFiles();
}

// ================================================================ the file

// Answers given for a file are kept in this browser, so opening the file again starts where you left off.
function savedAnswers(f) {
  try { return JSON.parse(localStorage.getItem("answers:" + f.path) || "{}") || {}; } catch (e) { return {}; }
}
function keepAnswers() {
  try { if (S.file) localStorage.setItem("answers:" + S.file.path, JSON.stringify(S.answers)); } catch (e) { /* private window */ }
}

function openFile(f) {
  ANIMATE.view = null;
  Object.assign(S, { file: f, sheet: "", answers: savedAnswers(f), data: null, view: "overview", colFilter: "all", colSearch: "", onlyChanged: false,
                     pending: new Set(), lastChange: null, qIndex: 0, cleanTab: "table", kindFilter: null, tableMode: "diff",
                     showAllRows: false, findTab: null, findSel: null, progress: null, sent: null, ins: null, loading: {} });
  clearInterval(watchProgress.timer);
  $("landing").hidden = true; $("workspace").hidden = false; $("appbarFile").hidden = false;
  document.body.classList.add("in-file");
  $("barName").textContent = f.name; $("barName").title = f.path; $("barMeta").textContent = "Reading…";
  fill($("view"));
  analyze(false);
}

async function analyze(save, explore, feats, modelling, reviewing, reporting) {
  $("error").hidden = true;
  reporting = !!(reporting || S.view === "report");
  explore = !!(explore || save || reporting || S.view === "findings");
  reviewing = !!(reviewing || S.view === "review");
  modelling = !!(modelling || reviewing || S.view === "model");
  feats = !!(feats || save || modelling || S.view === "features");
  busy(true, save ? "Writing the files…" : reporting ? "Writing the report…" : reviewing ? "Checking the model…" : modelling ? "Training and testing models…" : feats ? "Turning the columns into features…" : explore ? "Looking for what goes with what…"
    : S.data ? "Updating with your answers… you can keep using the pages meanwhile" : `Reading ${S.file.name}…`);
  try {
    const sent = JSON.parse(JSON.stringify(S.answers));
    keepAnswers();
    S.data = await api("/api/analyze", { path: S.file.path, sheet: S.sheet, answers: sent, save, explore, features: feats, model: modelling, review: reviewing, report: reporting });
    if (!S.sheet && S.data.file.sheet) S.sheet = S.data.file.sheet;
    S.sent = sent;
    S.progress = S.data.progress || null;
    await loadFeedback();
    render();
    watchProgress();
  } catch (err) { showError(err); }
  finally { busy(false); }
}

// ---- The background job: after a file opens, the server makes findings, features, model, review and report in
// order. The page asks how far it got every two seconds and fills each page in as it is ready, so a click
// shows the result instead of starting a wait.
const VIEW_STEP = { insights: "insights", findings: "explored", features: "featured", model: "modelled", review: "reviewed", report: "report" };
const STEP_PART = { insights: "insights", explored: "explore", featured: "features", modelled: "model", reviewed: "review", report: "report" };

function watchProgress() {
  clearInterval(watchProgress.timer);
  if (!S.progress || S.progress.finished || !S.progress.background) return;
  const file = S.file.path, sent = S.sent;
  watchProgress.timer = setInterval(async () => {
    if (!S.file || S.file.path !== file || S.sent !== sent) { clearInterval(watchProgress.timer); return; }
    let p;
    try { p = await api("/api/progress", { path: file, sheet: S.sheet, answers: sent }); } catch (e) { return; }
    if (!p.known) { clearInterval(watchProgress.timer); return; }
    const before = S.progress;
    S.progress = p;
    const fresh = p.steps.some((x) => x.state === "done" && !(S.data && S.data[STEP_PART[x.step]]));
    if (fresh && before) {
      try {
        const d = await api("/api/analyze", { path: file, sheet: S.sheet, answers: sent });
        if (!S.file || S.file.path !== file || S.sent !== sent) return;
        const was = S.data;
        if (was && was.saved && !d.saved) d.saved = was.saved;
        S.data = d;
        S.progress = d.progress;
        const step = VIEW_STEP[S.view];
        if (step && !(was && was[STEP_PART[step]]) && d[STEP_PART[step]]) render();   // the page was waiting for it
        else refreshNav();
      } catch (e) { /* the next tick tries again */ }
    } else if (VIEW_STEP[S.view] && !(S.data && S.data[STEP_PART[VIEW_STEP[S.view]]])) render();   // its step list moves on
    else refreshNav();
    if (p.finished) clearInterval(watchProgress.timer);
  }, 2000);
}

// A page asked for its part when no background job is making it: fetch it without covering the screen, so
// the other pages stay usable meanwhile; the page fills in by itself when the answer comes.
const STEP_FLAGS = { insights: { insights: true }, explored: { explore: true }, featured: { features: true }, modelled: { features: true, model: true },
  reviewed: { explore: true, features: true, model: true, review: true }, report: { report: true } };

async function loadPart(step) {
  S.loading = S.loading || {};
  if (S.loading[step] || !S.file) return;
  S.loading[step] = true;
  const file = S.file.path, sent = S.sent;
  refreshNav();
  try {
    const d = await api("/api/analyze", { path: file, sheet: S.sheet, answers: sent || {}, ...STEP_FLAGS[step] });
    if (!S.file || S.file.path !== file || S.sent !== sent) return;      // another file or new answers since
    const was = S.data;
    if (was && was.saved && !d.saved) d.saved = was.saved;
    S.data = d;
    S.progress = d.progress || S.progress;
    const want = VIEW_STEP[S.view];
    if (want && d[STEP_PART[want]] && !(was && was[STEP_PART[want]])) render(); else refreshNav();
  } catch (err) { showError(err); }
  finally { S.loading[step] = false; refreshNav(); }
}

function stepState(step) {
  if (S.loading && S.loading[step]) return "running";
  const p = S.progress;
  const st = p && p.steps.find((x) => x.step === step);
  return st ? st.state : null;
}

// A page whose part the background job is still making: say so, with how far it got, instead of a new run.
function waiting(step, text) {
  if (!["waiting", "running"].includes(stepState(step))) return null;
  ANIMATE.view = null;
  return el("div", { class: "card empty-note bg-wait" }, el("p", { text }), progressList(step),
    el("p", { class: "muted small", text: "You can look at other pages meanwhile: this one fills in by itself when it is ready." }));
}

function progressList(focus) {
  const words = { done: "ready", running: "working on it…", waiting: "next", skipped: "not needed", stopped: "stopped", error: "failed", idle: "not started" };
  return el("ol", { class: "bg-steps" }, S.progress.steps.map((x) =>
    el("li", { class: `bg-${x.state}` + (x.step === focus ? " focus" : "") },
      el("span", { class: "bg-dot" }), el("span", { class: "bg-name", text: x.name }),
      el("span", { class: "muted small", text: words[x.state] + (x.state === "done" && x.seconds != null ? ` · ${x.seconds} s` : "") }))));
}

function setAnswer(id, value) {
  if (id === "__codes" && S.codeGroup) { S.codeGroup.forEach((g) => setAnswer(g, value)); return; }
  if (value === "" || value === null || value === undefined) delete S.answers[id]; else S.answers[id] = value;
  S.pending.add(id);
  const note = $("pendingNote"), btn = $("applyBtn");
  if (note) note.textContent = `${plural(S.pending.size, "answer", "answers")} not applied yet`;
  if (btn) btn.classList.add("pulse");
}

function render() {
  refreshNav();
  const views = { overview, insights: insightsPage, columns, questions, cleaning, findings, features, model: modelPage, review: reviewPage, report: reportPage, download, feedback };
  ANIMATE.on = ANIMATE.view !== S.view;
  ANIMATE.view = S.view;
  fill($("view"), views[S.view]());
  hideTip();
}

// The sidebar: what each step holds, and which ones the background job is still making.
function refreshNav() {
  const d = S.data;
  const mainQ = groupCodes(d.questions).filter((x) => !ADVANCED_Q.includes(x.id));   // the same count on every page
  const answered0 = mainQ.filter((x) => x.id in S.answers || x.confirmed).length;
  const done = { overview: true, columns: true, questions: answered0 === mainQ.length,
    cleaning: !d.decisions.some((x) => !(x.id in S.answers)), insights: !!(d.insights && d.insights.kind !== "none"), findings: !!d.explore, features: !!d.features,
    model: !!(d.model && !d.model.error), review: !!(d.review && !d.review.error), report: !!d.report, download: !!d.saved };
  document.querySelectorAll(".step").forEach((b) => {
    b.classList.toggle("on", b.dataset.view === S.view);
    b.classList.toggle("done", !!done[b.dataset.view]);
  });
  const simple = Object.keys(done).filter((k) => !["findings", "features", "model", "review"].includes(k));   // the steps you go through
  const total = simple.length, count = simple.filter((k) => done[k]).length;
  $("progText").textContent = `${count} of ${total}`;
  $("progBar").style.width = `${(100 * count / total).toFixed(1)}%`;
  $("barMeta").textContent = `${n(d.table.rows)} rows · ${d.columns.length} columns`;
  $("stepColumns").textContent = `${d.columns.length} columns explained`;
  $("stepQuestions").textContent = `${answered0} of ${mainQ.length} answered`;
  const pending = d.decisions.filter((x) => !(x.id in S.answers)).length;
  const tidied = d.steps.some((s) => STEP[s.step] && s.done !== false);
  $("stepCleaning").textContent = pending ? `${pending} need${pending === 1 ? "s" : ""} your decision`
    : d.fixes.total ? `${n(d.fixes.total)} values fixed` : tidied ? "Table tidied" : "Nothing to fix";
  $("stepFindings").textContent = d.explore ? `${plural(d.explore.reported, "clear finding", "clear findings")}` : "What goes with what";
  const put = (id, text) => { const e = $(id); if (e) e.textContent = text; };
  put("stepFeatures", d.features ? `${n(d.features.features)} features` : "Ready for a model");
  put("stepModel", d.model && !d.model.error ? (d.model.task === "regression" ? `miss ${fmtNum(d.model.test.mae.value, d.model.unit)}` : `${pct(d.model.test.balanced_accuracy.value)} right`) : "Learn to predict");
  put("stepReview", d.review && !d.review.error ? cap(d.review.verdict) : "Can you trust it?");
  $("stepReport").textContent = d.report ? "Ready to read" : "One document";
  const ins = d.insights;
  const insWord = ins && ins[ins.kind] && ins[ins.kind].findings ? `${plural(ins[ins.kind].findings.length, "finding", "findings")} to explore` : "Choose a column first";
  $("stepInsights").textContent = ins ? insWord : "The answer, in plain words";
  const adv = $("advanced");
  if (adv && ["findings"].includes(S.view)) adv.open = true;
  const ids = { insights: "stepInsights", explored: "stepFindings", featured: "stepFeatures", modelled: "stepModel", reviewed: "stepReview", report: "stepReport" };
  for (const [step, id] of Object.entries(ids)) {
    if (!$(id)) continue;
    const st = stepState(step), b = $(id).closest(".step");
    if (b) b.classList.toggle("working", st === "running");
    if (d[STEP_PART[step]]) continue;
    if (st === "running") $(id).textContent = "Working on it…";
    else if (st === "waiting") $(id).textContent = "In the queue";
  }
}

function go(view) { S.view = view; render(); window.scrollTo({ top: 0 }); }

// The steps in order: [view, group, the next step's button label]. The sidebar's icons are reused in page heads.
const ORDER = [["overview", "Your file", "See the insights"], ["insights", "Results", "Read the report"],
  ["columns", "Your file", "Answer questions"], ["questions", "Check the cleaning", "See the cleaning"], ["cleaning", "Check the cleaning", "See the insights"],
  ["findings", "More detail", "Read the report"], ["features", "Advanced", "Train a model"], ["model", "Advanced", "Review it"],
  ["review", "Advanced", "Read the report"], ["report", "Results", "Get the files"], ["download", "Share", null], ["feedback", "Share", null]];
const NEXT_VIEW = { overview: "insights", insights: "report", columns: "questions", questions: "cleaning", cleaning: "insights",
  findings: "report", features: "model", model: "review", review: "report", report: "download" };

// How to read each page, in plain words: what it is for, what to look at first, what to do on it.
const GUIDE = {
  overview: ["What your file holds: how many rows, what one row stands for, and how complete it is.",
    "“Needs your attention” lists what only you can decide. Everything else was handled and is listed under it.",
    "Start here: write what you want to find out and pick the column it is about (or none)."],
  insights: ["The answers, one finding per line on the left. Click one to see its chart and the numbers behind it.",
    "“Holds when compared like for like” means the gap stays when rows that are otherwise the same are compared.",
    "These are links in the data, not proof of cause: something not recorded may be behind them.",
    "Words like “points”, “95% range” and “like for like” are explained at the end of the report."],
  columns: ["Every column in plain words: what kind of thing it holds, its usual values, and how many are empty.",
    "Click a column to see everything about it. A wrong type here (a code read as a number) is worth telling us."],
  questions: ["Only what the data can't tell by itself. A suggestion is already picked; change it only if it's wrong.",
    "Your goal and the column you care about decide which analysis runs."],
  cleaning: ["What was changed and why. Your original file is never touched; the cleaned copy is saved separately.",
    "Anything that needs judgement (a likely typo, a short form) waits for your yes. Click a group to see the rows."],
  findings: ["Every pair of columns that clearly go together, checked so that chance and a few odd rows can't fake one.",
    "This is the detail behind the Insights page: read Insights first."],
  report: ["Everything in one document, in the order an analyst writes: the answer, the findings, then how far to trust it.",
    "Every number in it comes from the steps before; nothing is typed in by hand."],
  download: ["The cleaned table and a record of every change, saved on this computer."],
  feedback: ["What you noted as right, wrong or an idea, kept with the file it was about. It is how the analyst improves."],
};

function pageHead(title, sub, ...right) {
  const at = ORDER.findIndex(([v]) => v === S.view);
  const step = at >= 0 ? ORDER[at] : null;
  const btn = document.querySelector(`.step[data-view="${S.view}"] .ic svg`);
  const next = step && step[2] && NEXT_VIEW[S.view] ? el("button", { class: "btn btn-next", onclick: () => go(NEXT_VIEW[S.view]) },
    step[2], icon("chevron", 14)) : null;
  const side = right.length ? right : next ? [next] : [];
  return el("div", { class: "page-head" },
    el("div", { class: "ph-main" },
      btn ? el("span", { class: "ph-ic" }, btn.cloneNode(true)) : null,
      el("div", {}, step ? el("div", { class: "ph-eyebrow", text: step[1] }) : null,
        el("h2", { text: title }), sub ? el("p", { text: sub }) : null,
        GUIDE[S.view] ? el("details", { class: "ph-guide" }, el("summary", { text: "How to read this page" }),
          el("ul", {}, GUIDE[S.view].map((t) => el("li", { text: t })))) : null)),
    side.length ? el("div", { style: "display:flex;gap:10px;align-items:center" }, side) : null);
}

// Themes: Daylight and Ocean (light), Midnight and Forest (dark). A choice is remembered on this computer;
// with none, the system's light or dark decides (the page head script applies it before anything draws).
const THEMES = ["daylight", "ocean", "midnight", "forest"];
function setTheme(name, save) {
  const t = THEMES.includes(name) ? name : (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "midnight" : "daylight");
  document.documentElement.dataset.theme = t;
  document.documentElement.classList.toggle("dark", t === "midnight" || t === "forest");
  document.querySelectorAll("[data-theme-pick]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.themePick === t)));
  if (save) { try { localStorage.setItem("studio-theme", t); } catch (e) { /* private window: just this visit */ } }
}

// ================================================================ 1. overview

function formatName(f) {
  const sep = (f.dialect || {}).delimiter;
  if (f.format === "delimited") return sep === "," || sep === ";" ? "CSV file" : sep === "\t" ? "Tab-separated text file" : "Text file";
  return { xlsx: "Excel workbook", xls: "Excel workbook", json: "JSON file", jsonl: "JSON lines file", parquet: "Parquet file" }[f.format]
    || `${(f.format || "").toUpperCase()} file`;
}

// ---------------------------------------------------------------- the file described in plain words

const MEASURE_RANK = { currency: 0, measure: 1, count: 2, percentage: 3 };
const words = (name) => String(name).replace(/_/g, " ");
const listOf = (items) => items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
function niceDate(s) {
  const d = new Date(String(s).slice(0, 10) + "T00:00:00");
  return isNaN(d) ? String(s) : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}
function spanText(days) {
  if (days >= 700) return `about ${Math.round(days / 365)} years`;
  if (days >= 60) return `about ${Math.round(days / 30.4)} months`;
  if (days >= 14) return `about ${Math.round(days / 7)} weeks`;
  return plural(days + 1, "day", "days");
}

// The columns sorted into what they do: amounts and measures, groupings, dates, yes/no, ids, personal, text.
function roles(cols) {
  const r = { measures: [], groups: [], dates: [], flags: [], ids: [], personal: [], text: [] };
  for (const c of cols) {
    const t = typeOf(c), p = c.profile;
    if (!p.n) continue;
    if (t.family === "personal") r.personal.push(c);
    else if (t.family === "id") r.ids.push(c);
    else if (t.family === "date" && p.type === "date") r.dates.push(c);
    else if (p.type === "yes/no" || t.meaning === "boolean") r.flags.push(c);
    else if (p.type === "number" && !p.note && t.meaning in MEASURE_RANK) r.measures.push(c);
    else if (t.family === "category" && p.distinct >= 2 && p.distinct <= 50) r.groups.push(c);
    else if (t.family === "text" || t.family === "category") r.text.push(c);
  }
  r.measures.sort((a, b) => MEASURE_RANK[typeOf(a).meaning] - MEASURE_RANK[typeOf(b).meaning]);
  r.groups.sort((a, b) => a.profile.distinct - b.profile.distinct);
  return r;
}

function describe(d) {
  const cols = columnsWithMasks(), r = roles(cols), out = [], t = d.table;
  const time = cols.find((c) => c.name === t.time_column && c.profile.type === "date") || r.dates[0];
  if (time) {
    const a = niceDate(time.profile.first), b = niceDate(time.profile.last);
    out.push(a === b ? `All of it is from one day, ${a} (going by ${q(time.name)}).`
      : `It covers ${a} to ${b} (${spanText(time.profile.span_days)}), going by ${q(time.name)}.`);
  }
  if (r.measures.length) {
    const m = r.measures.slice(0, 3).map((c) => {
      const p = c.profile;
      return (p.zeros || 0) > p.n / 2 ? `${q(c.name)} (mostly 0, up to ${fmtNum(p.max, c.unit)})`
        : /^(year|yr)s?$/i.test(String(c.name)) ? `${q(c.name)} (from ${Math.round(p.min)} to ${Math.round(p.max)})`
        : `${q(c.name)} (usually around ${fmtNum(p.median, c.unit)}, from ${fmtNum(p.min, c.unit)} to ${fmtNum(p.max, c.unit)})`;
    });
    const more = r.measures.length > 3 ? ` and ${plural(r.measures.length - 3, "more number", "more numbers")}` : "";
    out.push(`The main numbers are ${listOf(m)}${more}.`);
  }
  if (r.groups.length) {
    const g = r.groups.slice(0, 3).map((c) => {
      const [top, next] = c.masked ? [] : c.profile.most_common || [];      // "mostly" only when one value leads
      return `${q(c.name)} (${plural(c.profile.distinct, "kind", "kinds")}${top && (!next || top.count > next.count) ? `, mostly ${q(String(top.value))}` : ""})`;
    });
    out.push(`Rows can be grouped by ${listOf(g)}${r.groups.length > 3 ? `, and ${plural(r.groups.length - 3, "more way", "more ways")}` : ""}.`);
  }
  if (r.flags.length) out.push(`${listOf(r.flags.slice(0, 3).map((c) => `${q(c.name)} is yes for ${pct(c.profile.true_share ?? c.profile.mean ?? 0)} of rows`))}.`);
  const also = [];
  if (r.personal.length) also.push(`personal details (${r.personal.map((c) => q(c.name)).join(", ")})`);
  if (r.ids.length) also.push(`${r.ids.length === 1 ? "an identifier" : "identifiers"} (${r.ids.slice(0, 3).map((c) => q(c.name)).join(", ")})`);
  if (r.text.length) also.push(`free text (${r.text.slice(0, 3).map((c) => q(c.name)).join(", ")}${r.text.length > 3 ? "…" : ""})`);
  if (also.length) out.push(`It also holds ${listOf(also)}.`);
  const emptiest = cols.filter((c) => c.profile.missing_share >= 0.2).sort((a, b) => b.profile.missing_share - a.profile.missing_share);
  if (emptiest.length) out.push(`Gaps to know about: ${listOf(emptiest.slice(0, 3).map((c) => `${q(c.name)} is ${pct(c.profile.missing_share)} empty`))}.`);
  else if (d.health.complete >= 0.99) out.push("Almost every cell is filled in.");
  const waiting = d.decisions.filter((x) => x.answer !== "yes").length;     // not fixed yet: still in the numbers
  if (waiting) out.push(`Some values look like mistakes: ${plural(waiting, "fix waits", "fixes wait")} for your decision in Cleaning, so the numbers above still include them.`);
  return out;
}

// Questions this table could answer, made from its own columns. Picking one fills in the goal.
function ideas(d) {
  const r = roles(columnsWithMasks()), out = [], t = d.table;
  const fixed = new Set(t.fixed || []);                    // latitude, a state's area: facts about a place, not results
  r.measures = r.measures.filter((c) => !fixed.has(c.name));
  const m = r.measures[0], m2 = r.measures[1], g = r.groups.find((c) => c.profile.distinct <= 30);
  const time = r.dates.find((c) => c.name === t.time_column) || r.dates[0];
  const target = t.targets.length ? columnsWithMasks().find((c) => c.name === t.targets[0]) : r.flags[0];
  if (m && time) out.push(`How has ${words(m.name)} changed over time?`);
  if (m && g) out.push(`How does ${words(m.name)} differ from one ${words(g.name)} to another?`);
  if (target && target !== m) out.push(target.profile.type === "yes/no" || typeOf(target).meaning === "boolean"
    ? `What makes “${words(target.name)}” more likely to be yes?` : `What drives ${words(target.name)}?`);
  if (m && m2 && out.length < 3) out.push(`Do ${words(m.name)} and ${words(m2.name)} go up and down together?`);
  if (!out.length && g) out.push(`How are rows spread across ${words(g.name)}?`);
  return out.slice(0, 3);
}

function useAsGoal(text) {
  setAnswer("goal", text);
  S.view = "questions";
  applyAnswers(["goal"]);
}

// The kinds of column, in a fixed colour order (the validated palette; ids stay grey: they carry no amounts).
const FAMILY_ORDER = [["number", "Numbers"], ["category", "Categories"], ["date", "Dates & times"], ["text", "Text"],
  ["personal", "Personal info"], ["id", "IDs & codes"]];
const famColor = (f) => `var(--fam-${f})`;

function miniHist(c) {
  const ch = c.chart;
  if (!ch) return null;
  const W = 240, H = 54, counts = ch.counts, max = Math.max(...counts) || 1, gap = 2;
  const bw = (W - gap * (counts.length - 1)) / counts.length, total = counts.reduce((a, b) => a + b, 0);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart mini" });
  counts.forEach((v, i) => {
    const h = Math.max(v ? 2 : 0, (v / max) * (H - 2)), x = i * (bw + gap);
    const label = ch.kind === "range" ? `${fmtNum(ch.edges[i], c.unit)} – ${fmtNum(ch.edges[i + 1], c.unit)}` : ch.labels[i];
    svg.append(hover(el("g", { _svg: true, class: "mark" },
      el("rect", { _svg: true, x, y: 0, width: bw, height: H, fill: "transparent" }),
      el("path", { _svg: true, d: colPath(x, H - h, bw, h), class: "col" })),
      () => [label, [[n(v), "rows"], [pct(total ? v / total : 0), "of the values"]]]));
  });
  return svg;
}

// A small card that shows one column the way its kind is best seen.
function keyCard(c) {
  const p = c.profile, t = typeOf(c);
  let big, sub, body = null;
  if (p.type === "date") {
    big = `${niceDate(p.first)} → ${niceDate(p.last)}`; sub = spanText(p.span_days);
    body = miniHist(c);
  } else if (p.type === "yes/no" || t.meaning === "boolean") {
    const share = p.true_share ?? p.mean ?? 0;
    big = `${pct(share)} yes`; sub = `${n(p.n)} answers`;
    body = el("div", { class: "meter big" }, el("span", { style: `width:${(100 * share).toFixed(1)}%` }));
  } else if (p.type === "number" && !p.note) {
    big = fmtNum(p.median, c.unit); sub = `typical · from ${fmtNum(p.min, c.unit)} to ${fmtNum(p.max, c.unit)}`;
    body = miniHist(c);
  } else {
    const top = (p.most_common || []).slice(0, 3);
    big = plural(p.distinct, "kind", "kinds"); sub = top.length ? `most often ${q(String(top[0].value))}` : "";
    body = c.masked ? el("div", { class: "muted small", text: "Hidden: replaced by codes" })
      : hbars(top.map((x) => ({ label: String(x.value), value: 100 * x.share, n: x.count })), { unit: "%", max: 100, limit: 3 });
  }
  const card = el("div", { class: "keycard", tabindex: 0, role: "button", title: "Open the column",
    onclick: () => openColumn(c), onkeydown: (e) => { if (e.key === "Enter") openColumn(c); } },
    el("div", { class: "kc-top" }, el("span", { class: "kc-name", text: titleOf(c), title: c.name }), typeBadge(c)),
    el("div", { class: "kc-big", text: big }), sub ? el("div", { class: "kc-sub", text: sub }) : null,
    body ? el("div", { class: "kc-body", onclick: (e) => e.stopPropagation() }, body) : null);
  return card;
}

const MONTHS3 = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthLabel = (ym, year = true) => { const [y, m] = String(ym).split("-"); return `${MONTHS3[+m - 1] || m}${year ? " " + y.slice(2) : ""}`; };
// 'Jan–Jun 2024' in one year, 'Jan 22 – Jun 24' across years: short enough for a tile.
function periodText(first, last) {
  const a = new Date(String(first).slice(0, 10) + "T00:00:00"), z = new Date(String(last).slice(0, 10) + "T00:00:00");
  if (isNaN(a) || isNaN(z)) return `${first} – ${last}`;
  if (a.getFullYear() === z.getFullYear()) return a.getMonth() === z.getMonth() ? `${MONTHS3[a.getMonth()]} ${a.getFullYear()}`
    : `${MONTHS3[a.getMonth()]}–${MONTHS3[z.getMonth()]} ${a.getFullYear()}`;
  return `${MONTHS3[a.getMonth()]} ${String(a.getFullYear()).slice(2)} – ${MONTHS3[z.getMonth()]} ${String(z.getFullYear()).slice(2)}`;
}
const monthYear = (d) => { const x = new Date(String(d).slice(0, 10) + "T00:00:00"); return isNaN(x) ? String(d) : `${MONTHS3[x.getMonth()]} ${x.getFullYear()}`; };

// One number tile: a label with its icon, the number, a bar showing how much of it is good, and a line under it.
function kpi(label, value, sub, ic, tone, share) {
  return el("div", { class: "card kpi", style: `--kpi:var(--${tone})` },
    el("div", { class: "kpi-top" }, el("span", { class: "kpi-label", text: label }), el("span", { class: "kpi-ic" }, icon(ic, 17))),
    el("div", { class: "kpi-val", text: value }),
    el("div", { class: "kpi-bar" }, el("span", { style: `width:${(100 * Math.max(0, Math.min(1, share))).toFixed(1)}%` })),
    sub ? el("div", { class: "kpi-sub", text: sub }) : null);
}

// How complete the file is, as a ring: the one health number we really measure.
function ring(share) {
  const r = 52, c = 2 * Math.PI * r, tone = share >= 0.95 ? "good" : share >= 0.8 ? "warn" : "bad";
  return el("div", { class: "ring" },
    el("svg", { viewBox: "0 0 128 128", width: 128, height: 128, "aria-hidden": "true" },
      el("circle", { _svg: true, cx: 64, cy: 64, r, class: "ring-track" }),
      el("circle", { _svg: true, cx: 64, cy: 64, r, class: `ring-fill ${tone}`, "stroke-dasharray": `${(c * share).toFixed(1)} ${c.toFixed(1)}`,
        transform: "rotate(-90 64 64)" })),
    el("div", { class: "ring-mid" }, el("b", { text: pct(share).replace(".0%", "%") }), el("span", { text: "filled in" })));
}

// The main amount's typical value each month (from the server), as an area with a point for each month.
function areaChart(tr) {
  const W = 600, H = 180, T = 10, B = 6, v = tr.values, nv = v.length;
  const lo = Math.min(...v), hi = Math.max(...v), pad = (hi - lo) * 0.12 || Math.abs(hi) * 0.1 || 1;
  const y0 = lo - pad, y1 = hi + pad;
  const X = (i) => (W * i) / Math.max(1, nv - 1), Y = (x) => T + (H - T - B) * (1 - (x - y0) / (y1 - y0));
  const line = v.map((x, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(x).toFixed(1)}`).join("");
  const id = "ag" + Math.random().toString(36).slice(2, 8);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", class: "area" },
    el("defs", { _svg: true }, el("linearGradient", { _svg: true, id, x1: 0, y1: 0, x2: 0, y2: 1 },
      el("stop", { _svg: true, offset: 0, class: "ag-top" }), el("stop", { _svg: true, offset: 1, class: "ag-bottom" }))),
    [0.25, 0.5, 0.75].map((f) => el("line", { _svg: true, x1: 0, x2: W, y1: T + (H - T - B) * f, y2: T + (H - T - B) * f, class: "grid" })),
    el("path", { _svg: true, d: `${line}L${W},${H}L0,${H}Z`, fill: `url(#${id})` }),
    el("path", { _svg: true, d: line, class: "area-line", "vector-effect": "non-scaling-stroke" }));
  const peak = v.indexOf(hi);
  const dots = el("div", { class: "area-dots" }, v.map((x, i) => hover(el("span", {
    class: "area-dot" + (i === peak ? " peak" : ""), tabindex: 0, style: `left:${(100 * i / Math.max(1, nv - 1)).toFixed(2)}%;top:${(100 * Y(x) / H).toFixed(2)}%` }),
    () => [monthLabel(tr.labels[i]), [[fmtNum(x, tr.unit), `typical ${words(tr.column)}`], [n(tr.rows[i]), "rows that month"]]])));
  const step = Math.ceil(nv / 12);
  return el("div", {}, el("div", { class: "area-wrap" }, svg, dots),
    el("div", { class: "area-x" }, tr.labels.map((l, i) => el("span", { text: i % step === 0 ? monthLabel(l, nv > 12) : "" }))));
}

// What still waits for the person: decisions in Cleaning, unanswered questions, and notes that need a look.
function attentionItems(d, attn) {
  const items = [];
  for (const x of d.decisions.filter((x) => !(x.id in S.answers))) {
    const [title, sub] = decisionTitle(x);
    items.push({ ic: "alert", tone: "warn", t: title, s: sub, btn: "Decide", go: () => go("cleaning") });
  }
  const open = groupCodes(d.questions).filter((x) => !ADVANCED_Q.includes(x.id) && !(x.id in S.answers) && !x.confirmed).length;
  if (open) items.push({ ic: "info", tone: "accent", t: plural(open, "question to answer", "questions to answer"),
    s: "Your goal and a few things the data can't tell me", btn: "Answer", go: () => go("questions") });
  for (const [, text] of attn) items.push({ ic: "alert", tone: "orange", t: text, s: "" });
  return items;
}

// Start here: the two answers that decide the whole analysis, asked first. Until they are given, everything
// after cleaning would be worked out for a guess and then thrown away.
function startCard(d) {
  const qGoal = d.questions.find((x) => x.id === "goal"), qTarget = d.questions.find((x) => x.id === "target");
  if (!qTarget) return null;
  const given = (x) => !x || x.confirmed || (x.id in S.answers && !S.pending.has(x.id));
  if (given(qGoal) && given(qTarget) && !S.editStart) return null;
  const goal = el("input", { type: "text", class: "big-input", id: "startGoal",
    value: S.answers.goal ?? (qGoal && qGoal.answer) ?? "", placeholder: "e.g. What decides the price of a flat?" });
  // Amounts first (prices, sales), then other numbers, then the rest: what people usually want explained.
  const meaningOf = {};
  d.columns.forEach((c) => { (Array.isArray(c.source) ? c.source : [c.source]).forEach((src) => { meaningOf[src] = c.meaning; }); });
  // Not answered yet: a money column is the usual thing to explain, over a label whose name only sounds like
  // an outcome ('Status' in a list of flats). The data's own suggestions stay listed under the box.
  // Nothing is picked for you: a guessed column (a 'Status' that only sounds like an outcome) leads the whole
  // analysis astray. The data's suggestions are one click away under the box.
  const current = S.answers.target ?? (qTarget.confirmed ? qTarget.answer : null) ?? "none";
  const rank = (o) => o === "none" ? 9 : meaningOf[o] === "currency" ? 0 : ["measure", "count"].includes(meaningOf[o]) ? 1 : 2;
  const opts = [...qTarget.options].sort((a, b) => rank(a) - rank(b));
  const target = el("select", { class: "big-input", id: "startTarget" },
    opts.map((o) => el("option", { value: o, selected: String(o) === String(current),
      text: o === "none" ? "None: just describe the file" : o + (meaningOf[o] === "currency" ? " (an amount of money)" : "") })));
  const suggested = (d.table.targets || []).join(", ");
  const ideasRow = ideas(d).slice(0, 3);
  return el("div", { class: "card start-card" },
    el("div", { class: "card-head" }, el("div", {},
      el("h3", { text: "Start here: two answers decide the analysis" }),
      el("span", { class: "muted small", text: "What you want to find out, and which column it is about. Everything after that runs by itself in the background, so the other pages are ready when you get to them." }))),
    el("div", { class: "start-body" },
    el("label", { class: "start-field" }, el("span", { text: "What do you want to find out?" }), goal),
    ideasRow.length ? el("div", { class: "quick" }, el("span", { class: "muted small", text: "Or pick one:" }),
      ideasRow.map((a) => el("button", { class: "chipbtn", text: a, onclick: () => { goal.value = a; } }))) : null,
    el("label", { class: "start-field" }, el("span", { text: "Which column matters most to you?" }), target),
    (d.table.targets || []).length ? el("div", { class: "quick" }, el("span", { class: "muted small", text: "Suggested by the data:" }),
      d.table.targets.slice(0, 4).map((t) => {
        const key = (v) => String(v).toLowerCase().replace(/[^a-z0-9]/g, "");
        const opt = qTarget.options.find((o) => key(o) === key(t)) || t;
        return el("button", { class: "chipbtn", text: opt, onclick: () => { target.value = opt; } });
      })) : null,
    el("div", { class: "start-actions" },
      el("button", { class: "btn", text: "Start the analysis", onclick: () => {
        S.editStart = false;
        setAnswer("goal", goal.value.trim());
        setAnswer("target", target.value);
        S.view = "insights";
        applyAnswers(["goal", "target"]);
      } }))));
}

function overview() {
  const d = S.data, t = d.table, f = d.file, h = d.health, cols = columnsWithMasks(), r = roles(cols);
  const grainShort = (t.grain || "").startsWith("one row per") ? t.grain.replace("one row per", "").trim() : null;
  const [kindTitle] = KIND[t.kind] || ["A table"];
  const notes = noticed(d), attn = notes.filter((x) => x[0] === "attn"), handled = notes.filter((x) => x[0] !== "attn");
  const fam = {};
  cols.forEach((c) => { const k = typeOf(c).family; fam[k] = (fam[k] || 0) + 1; });
  const time = cols.find((c) => c.name === t.time_column && c.profile.type === "date") || r.dates[0];
  const keys = [time, ...r.measures.slice(0, 3), ...r.groups.slice(0, 2), ...r.flags.slice(0, 1)].filter(Boolean).slice(0, 6);
  const asks = ideas(d);
  const gaps = cols.filter((c) => c.profile.missing_share > 0).sort((a, b) => b.profile.missing_share - a.profile.missing_share);
  const pending = d.decisions.filter((x) => !(x.id in S.answers)).length;
  const items = attentionItems(d, attn);
  const kinds = FAMILY_ORDER.filter(([k]) => fam[k]);
  const sheet = f.sheets && f.sheets.length > 1 ? el("label", { class: "sheet-pick" }, "Sheet",
    el("select", { onchange: (e) => { S.sheet = e.target.value; S.answers = {}; S.pending.clear(); S.lastChange = null; analyze(false); } },
      f.sheets.map((s) => el("option", { value: s, selected: s === f.sheet, text: s })))) : null;
  const next = el("button", { class: "btn btn-next", onclick: () => go("insights") }, "See the insights", icon("chevron", 14));
  const main = r.measures[0];
  const tr = d.trend;
  const peak = tr ? tr.values.indexOf(Math.max(...tr.values)) : -1;

  return el("div", { class: "stack" },
    pageHead("Overview", `${kindTitle} · ${formatName(f)}${f.size ? ", " + sizeText(f.size) : ""}${t.key && t.key.length ? " · told apart by " + t.key.join(" + ") : ""}`,
      ...[sheet, next].filter(Boolean)),
    startCard(d),
    S.progress && S.progress.background && !S.progress.finished && !startCard(d) ? el("div", { class: "card bg-wait" },
      el("p", { text: "Working in the background: the other pages fill in as each step is ready." }), progressList(null)) : null,

    el("div", { class: "kpi-grid" },
      kpi("Rows", n(t.rows), t.duplicates ? `${n(t.duplicates)} exact repeats` : "no repeated rows", "table", "accent",
        t.rows ? 1 - t.duplicates / (t.rows + t.duplicates) : 1),
      kpi("Columns", n(t.columns), h.personal.length ? `${plural(h.personal.length, "holds", "hold")} personal data` : plural(kinds.length, "kind of column", "kinds of column"),
        "cols", "orange", 1),
      kpi("Complete", pct(h.complete), gaps.length ? `gaps mostly in ${gaps[0].name}` : "nothing missing", "check", h.complete >= 0.95 ? "good" : "warnc", h.complete),
      time ? kpi("Period", periodText(time.profile.first, time.profile.last), spanText(time.profile.span_days), "calendar", "blue", 1)
        : kpi("One row is", grainShort ? `a ${grainShort}` : "not clear", grainShort ? kindTitle : "no column tells the rows apart", "rows", "blue", grainShort ? 1 : 0)),

    el("div", { class: "ov-row" + (tr || main ? "" : " solo") },
      el("div", { class: "card ov-health" },
        el("h3", { text: "Data health" }),
        el("div", { class: "health-body" }, ring(h.complete),
          el("div", { class: "health-legend" },
            [["good", "Fixed automatically", d.fixes.total], ["warnc", "Needs your OK", pending],
             ["pink", "Personal columns", h.personal.length], ["muted", "Empty cells", h.missing_cells]].map(([tone, label, v]) =>
              el("div", { class: "hl-row" }, el("i", { style: `background:var(--${tone})` }), el("span", { text: label }), el("b", { text: n(v) })))))),
      tr ? el("div", { class: "card ov-trend" },
        el("div", { class: "card-head" },
          el("div", {}, el("h3", { text: `${cap(words(tr.column))} by month` }),
            el("span", { class: "muted small", text: `Typical (middle) value each month${tr.unit ? " · " + tr.unit : ""}, by ${words(tr.by)}` })),
          el("span", { class: "chip-accent" }, icon("trend", 14), `Peak ${monthLabel(tr.labels[peak])} · ${fmtNum(tr.values[peak], tr.unit)}`)),
        el("div", { class: "pad" }, areaChart(tr)))
        : main && main.chart ? el("div", { class: "card ov-trend" },
          el("div", { class: "card-head" }, el("div", {}, el("h3", { text: `How ${words(main.name)} is spread` }),
            el("span", { class: "muted small", text: `Typical ${fmtNum(main.profile.median, main.unit)} · from ${fmtNum(main.profile.min, main.unit)} to ${fmtNum(main.profile.max, main.unit)}` }))),
          el("div", { class: "pad" }, histogram(main.chart, main.unit, main.profile.median))) : null),

    el("div", { class: "ov-row three" },
      el("div", { class: "card", id: "notesCard" },
        el("div", { class: "card-head" }, el("h3", { text: "Needs your attention" }),
          el("span", { class: `badge ${items.length ? "warn" : "good"}`, text: items.length ? String(items.length) : "All clear" })),
        items.length ? el("ul", { class: "attn" }, items.map((it) => el("li", {},
          el("span", { class: `attn-ic ${it.tone}` }, icon(it.ic, 16)),
          el("div", { class: "attn-tx" }, el("b", { text: it.t }), it.s ? el("span", { text: it.s }) : null),
          it.btn ? el("button", { class: "btn secondary small", text: it.btn, onclick: it.go }) : null)))
          : el("div", { class: "empty-note", text: "Nothing waits for you: the file reads cleanly." }),
        handled.length ? el("details", { class: "handled" }, el("summary", { text: `${plural(handled.length, "thing", "things")} handled automatically` }),
          el("ul", { class: "notes" }, handled.map(noteItem))) : null),
      el("div", { class: "stack" },
        el("div", { class: "card" },
          el("div", { class: "card-head" }, el("h3", { text: "Column types" }),
            el("button", { class: "link", text: "View all", onclick: () => go("columns") })),
          el("div", { class: "pad" }, stackBar(kinds.map(([k, label]) => ({ key: k, label, value: fam[k], unit: fam[k] === 1 ? "column" : "columns", color: famColor(k) })),
            { onPick: (p) => { S.colFilter = p.key; go("columns"); } }))),
        asks.length ? el("div", { class: "card ideas-card" },
          el("div", { class: "ideas-title" }, icon("bulb", 18), "Questions you could ask"),
          asks.map((a) => el("button", { class: "idea-btn", onclick: () => useAsGoal(a), title: "Use as my goal" }, el("span", { text: a }), icon("chevron", 14)))) : null)),

    keys.length ? el("div", {},
      el("div", { class: "section-head" }, el("h3", { text: "Key columns at a glance" }), el("span", { class: "muted small", text: "Point at a chart for numbers · click a card for everything" })),
      el("div", { class: "keygrid" }, keys.map(keyCard))) : null,

    columnList(cols),

    el("details", { class: "card prose-card" }, el("summary", { text: "Read it as a paragraph" }),
      el("div", { class: "pad" }, el("p", { class: "prose", text: describe(d).join(" ") }),
        el("div", { class: "muted small", style: "margin-top:8px", text: "Written from the columns themselves, on this computer: it says what the data holds, not what it's for." }))));
}

function noteItem([kind, text]) {
  return el("li", { class: `note ${kind}` },
    el("span", { class: "ic" }, icon(kind === "attn" ? "alert" : kind === "done" ? "check" : "info", 14)),
    el("span", { class: "tx", text }),
    flagBtn({ kind: "note", label: `the note “${text.slice(0, 80)}${text.length > 80 ? "…" : ""}”` }, { text }));
}

// ================================================================ 2. columns

// The file's name only when it really differs (not just capitals or spaces: 'Invoice ID' vs 'invoice_id').
const renamed = (c) => typeof c.source === "string" && c.source.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "_").replace(/^_|_$/g, "") !== c.name;

function columnsWithMasks() {
  const d = S.data;
  const masked = d.health.personal_handling !== "keep" ? new Set(d.health.personal) : new Set();
  return d.columns.map((c) => ({ ...c, masked: masked.has(c.name) }));
}

function columns() {
  const cols = columnsWithMasks();
  const counts = {};
  cols.forEach((c) => { const f = typeOf(c).family; counts[f] = (counts[f] || 0) + 1; });
  const list = el("div");
  function draw() {
    const qtext = S.colSearch.toLowerCase();
    const shown = cols.filter((c) => (S.colFilter === "all" || typeOf(c).family === S.colFilter)
      && (!qtext || c.name.toLowerCase().includes(qtext) || String(c.source || "").toLowerCase().includes(qtext)));
    fill(list,
      el("div", { class: "colhead" }, el("span", { text: "Column" }), el("span", { text: "Holds" }),
        el("span", { class: "h-spark", text: "Shape" }), el("span", { text: "In short" }), el("span", { class: "h-fill", text: "Filled" }), el("span", { class: "h-chev" })),
      shown.length ? shown.map((c) => {
        const filled = c.profile.n + c.profile.missing ? c.profile.n / (c.profile.n + c.profile.missing) : 1;
        const src = Array.isArray(c.source) ? `made from ${c.source.length} columns` : renamed(c) ? `in the file: ${c.source}` : c.source === null ? "added by cleaning" : null;
        return el("div", { class: "colrow", tabindex: 0, onclick: () => openColumn(c), onkeydown: (e) => { if (e.key === "Enter") openColumn(c); } },
          el("div", {}, el("div", { class: "nm", text: c.name }), src ? el("div", { class: "src", text: src }) : null),
          el("div", {}, typeBadge(c)),
          el("div", { class: "spark" }, spark(c)),
          el("div", { class: "stats", text: statLine(c) }),
          el("div", { class: "fill" }, el("div", { class: "meter" + (filled < 0.95 ? " warn" : "") }, el("span", { style: `width:${(filled * 100).toFixed(1)}%` })),
            el("span", { text: pct(filled) })),
          el("span", { class: "chev" }, icon("chevron", 16)));
      }) : el("div", { class: "empty-note", text: "No columns match." }));
  }
  const search = el("input", { type: "text", placeholder: "Find a column…", value: S.colSearch,
    oninput: (e) => { S.colSearch = e.target.value; draw(); } });
  const chips = el("div", { class: "chipset" }, FAMILIES.filter(([k]) => k === "all" || counts[k]).map(([k, label]) =>
    el("button", { class: "chipbtn" + (S.colFilter === k ? " on" : ""), onclick: (e) => {
      S.colFilter = k; chips.querySelectorAll(".chipbtn").forEach((b) => b.classList.remove("on")); e.currentTarget.classList.add("on"); draw();
    } }, label, el("span", { class: "c", text: k === "all" ? cols.length : counts[k] }))));
  draw();
  return el("div", {},
    pageHead("Columns", "Every column in plain words: what it holds, its typical values, and how complete it is. Click a column for details."),
    el("div", { class: "card" }, el("div", { class: "toolbar" }, search, chips), list));
}

function openColumn(c) {
  const p = c.profile, t = typeOf(c);
  const kv = [];
  if (p.type === "number" && !p.note) kv.push(["Smallest", fmtNum(p.min, c.unit)], ["Typical (middle value)", fmtNum(p.median, c.unit)],
    ["Largest", fmtNum(p.max, c.unit)], ["Average", fmtNum(p.mean, c.unit)], ["Middle half lies in", `${fmtNum(p.q25, c.unit)} – ${fmtNum(p.q75, c.unit)}`],
    ["Zeros", n(p.zeros || 0)]);
  if (p.type === "date") kv.push(["First", p.first], ["Last", p.last], ["Covers", plural(p.span_days, "day", "days")]);
  kv.push(["Values", n(p.n)], ["Empty", p.missing ? `${n(p.missing)} (${pct(p.missing_share)})` : "None"], ["Different values", n(p.distinct)]);
  const flagText = (c.flags || []).map((fl) => ({
    missing_sentinel: `Missing values are written as codes here (${(c.missing_tokens || []).map(q).join(", ") || "codes"}). They're treated as missing.`,
    leading_zeros: "Codes start with 0, so they're kept as text.", numeric_coded_category: "These numbers are category codes — don't add or average them.",
    confirm_ordinal_order: `The values have an order${c.levels ? `: ${c.levels.join(" < ")}` : ""}.`, ambiguous_date_format: "Dates here could be day-first or month-first.",
    mixed_formats: "The same thing is written in different ways here.", numbers_as_text: "Numbers were stored as text.",
    pii_present: c.masked ? "Personal information — replaced by codes in the cleaned file." : "Personal information.",
    late_type_break: "Something unusual appears only deep in the file.",
  })[fl]).filter(Boolean);
  const panel = $("drawerPanel");
  fill(panel,
    el("div", { class: "drawer-top" },
      el("div", {}, typeBadge(c), el("h3", { style: "margin-top:10px", text: c.name }),
        Array.isArray(c.source) || renamed(c) ? el("div", { class: "muted small", text: `Called “${Array.isArray(c.source) ? c.source.join(", ") : c.source}” in the file` }) : null),
      el("div", { style: "display:flex;gap:8px" },
        el("button", { class: "btn secondary small", onclick: () => openFeedback({ kind: "column", id: c.name, label: `the column “${c.name}”` },
          { meaning: c.meaning, shown_as: t.label, unit: c.unit, summary: statLine(c), source: c.source, why: c.why,
            profile: Object.fromEntries(Object.entries(p).filter(([k]) => k !== "most_common")), top: p.most_common }) }, "Feedback"),
        el("button", { class: "btn secondary small", onclick: closeDrawer }, icon("x", 14), "Close"))),
    el("div", { class: "kv" }, kv.map(([k, v]) => el("div", {}, el("div", { class: "k", text: k }), el("div", { class: "v", text: v })))),
    c.chart ? el("div", { class: "sect" }, el("h4", { text: c.chart.kind === "time" ? "Rows over time" : "How the values are spread" }),
      histogram(c.chart, c.unit, p.type === "number" ? p.median : null)) : null,
    p.most_common && p.most_common.length && t.family !== "id" && !c.masked ? el("div", { class: "sect" },
      el("h4", { text: p.distinct > 5 ? `Most common (top 5 of ${n(p.distinct)})` : "Values" }),
      hbars(p.most_common.map((x) => ({ label: String(x.value), value: 100 * x.share, n: x.count })), { unit: "%", max: 100 })) : null,
    p.note ? el("div", { class: "sect" }, el("h4", { text: "Good to know" }), el("p", { text: cap(p.note) + "." })) : null,
    flagText.length ? el("div", { class: "sect" }, el("h4", { text: "Notes" }), el("ul", { class: "notes", style: "padding:0" },
      flagText.map((tx) => el("li", { class: "note info", style: "padding:8px 0" }, el("span", { class: "ic" }, icon("info", 13)), el("span", { class: "tx", text: tx }))))) : null,
    c.why ? el("details", { class: "tech" }, el("summary", { text: `Why I think this is “${t.label}”` }), el("div", { class: "tx", text: cap(c.why) })) : null);
  $("drawer").hidden = false;
}
function closeDrawer() { $("drawer").hidden = true; }

// ================================================================ 3. questions

// What an answer changes (the server says, and a test proves it).
const EFFECT = [
  ["cleaning", "Changes the cleaned table", "Your answer changes the cleaned file."],
  ["columns", "Changes how a column is read", "Your answer changes what a column is taken to be."],
  ["noted", "Just confirming", "Written into the record; the table stays as it is."],
  ["later", "Steers the findings", "Decides what the findings look at — nothing in the table changes."],
];
const EFFECT_OF = Object.fromEntries(EFFECT.map(([k, t, s]) => [k, [t, s]]));

function orderedQuestions(qs) {
  // The goal first (everything else follows from it), then what changes the table, then the rest.
  const rank = { goal: 0, analysis_type: 1, target: 2 };
  const eff = { cleaning: 3, columns: 4, noted: 5, later: 6 };
  return qs.slice().sort((a, b) => (rank[a.id] ?? eff[a.effect || "later"]) - (rank[b.id] ?? eff[b.effect || "later"]));
}

const isAnswered = (x) => x.id in S.answers || x.confirmed;

// Many columns asking the same thing ('holds a few whole numbers: codes or amounts?') become one card that
// answers them all; each column's own question is still in the record.
function groupCodes(list) {
  const codes = list.filter((x) => x.id.startsWith("codes:"));
  if (codes.length < 3) { S.codeGroup = null; return list; }
  S.codeGroup = codes.map((x) => x.id);
  const vals = codes.map((x) => S.answers[x.id] ?? x.answer);
  const common = vals.sort((a, b) => vals.filter((v) => v === a).length - vals.filter((v) => v === b).length).pop();
  const names = codes.map((x) => words(x.id.slice(6)));
  const group = { id: "__codes", effect: codes[0].effect, options: codes[0].options, answer: common,
    confirmed: codes.every((x) => x.confirmed || x.id in S.answers), names,
    question: `${codes.length} columns hold a few whole numbers that look like codes: ${names.slice(0, 5).join(", ")}${names.length > 5 ? ` and ${names.length - 5} more` : ""}.`,
    why: codes[0].why };
  const at = list.indexOf(codes[0]);
  const rest = list.filter((x) => !x.id.startsWith("codes:"));
  rest.splice(Math.min(at, rest.length), 0, group);
  return rest;
}

function questions() {
  const d = S.data, all = groupCodes(orderedQuestions(d.questions)), qs = all.filter((x) => !ADVANCED_Q.includes(x.id));
  const more = all.filter((x) => ADVANCED_Q.includes(x.id));
  const answered = qs.filter(isAnswered).length, waiting = S.pending.size;
  if (S.qIndex === undefined || S.qIndex >= qs.length) S.qIndex = 0;
  const mode = S.qMode || "one";
  const seg = el("div", { class: "seg tight" }, [["one", "One at a time"], ["all", "All questions"]].map(([k, label]) =>
    el("button", { class: k === mode ? "on" : "", text: label, onclick: () => { S.qMode = k; render(); } })));
  const actions = el("div", { class: "sticky-actions" },
    el("span", { class: "muted small", id: "pendingNote", text: waiting ? `${plural(waiting, "answer", "answers")} not applied yet` : "Everything shown is up to date" }),
    el("button", { class: "btn secondary", text: "Save answers to a file", onclick: saveAnswersFile }),
    el("button", { class: "btn" + (waiting ? " pulse" : ""), id: "applyBtn", text: "Apply my answers", onclick: () => applyAnswers([...S.pending]) }));
  return el("div", {},
    pageHead("Questions", "Only what the data can't tell me. A suggestion is already picked: change what's wrong, then press Apply.", seg),
    S.lastChange && S.lastChange.view === "questions" ? changeCard(S.lastChange) : null,
    mode === "one" ? wizard(qs) : el("div", { class: "stack" }, qs.map((x) => el("div", { class: "card" }, questionBlock(x, true)))),
    more.length ? el("details", { class: "card prose-card", style: "margin-top:14px" },
      el("summary", { text: `${plural(more.length, "more question", "more questions")} for data people (the suggestions are usually right)` }),
      el("div", { class: "stack pad" }, more.map((x) => questionBlock(x, true)))) : null,
    el("div", { class: "qprogress muted small", text: `${answered} of ${qs.length} confirmed by you` }),
    actions);
}

function wizard(qs) {
  if (!qs.length) return el("div", { class: "card empty-note", text: "No questions for this file." });
  const i = S.qIndex, x = qs[i];
  const dots = el("div", { class: "qdots" }, qs.map((y, j) => {
    const dot = el("button", { class: "qdot" + (j === i ? " on" : "") + (isAnswered(y) || y.id in S.answers ? " done" : ""),
      "aria-label": `Question ${j + 1}`, onclick: () => { S.qIndex = j; render(); } });
    return hover(dot, () => [`Question ${j + 1}`, [[isAnswered(y) ? "answered" : "suggestion kept", plainQuestion(y).slice(0, 70)]]]);
  }));
  const last = i === qs.length - 1;
  return el("div", { class: "card wizard" },
    el("div", { class: "wz-top" }, el("span", { class: "muted small", text: `Question ${i + 1} of ${qs.length}` }), dots),
    questionBlock(x, false),
    el("div", { class: "wz-nav" },
      el("button", { class: "btn secondary", text: "← Back", disabled: i === 0, onclick: () => { S.qIndex = i - 1; render(); } }),
      last ? el("button", { class: "btn", text: "Apply my answers", onclick: () => applyAnswers([...S.pending]) })
        : el("button", { class: "btn", text: "Next →", onclick: () => { S.qIndex = i + 1; render(); } })));
}

const OPTION_WORDS = { yes: "Yes", no: "No", "not sure": "Not sure", all: "All of it", sample: "A sample of it", keep: "Keep as is",
  mask: "Replace with codes", "leave out": "Leave out", none: "None of these", "day first": "Day first", "month first": "Month first",
  categories: "Categories", "ordered categories": "Ordered categories", "counts or amounts": "Real counts or amounts",
  "nothing happened": "Nothing happened then", "data lost": "Data was lost" };
const OPTION_HELP = { "day first": "03-04 = 3 April", "month first": "03-04 = 4 March", mask: "Codes like customer_0001",
  "leave out": "The columns are dropped", keep: "Kept as they are", categories: "Labels, no order",
  "ordered categories": "Labels with an order", "counts or amounts": "Numbers you can add up", sample: "Results need care",
  all: "Every case is here" };
const prettyOption = (o) => OPTION_WORDS[o] || String(o);

function questionBlock(x, compact) {
  const current = S.answers[x.id] ?? x.answer ?? "";
  const [effTitle] = EFFECT_OF[x.effect || "later"];
  const mark = x.id in S.answers ? el("span", { class: "badge accent", text: "changed" })
    : x.confirmed ? el("span", { class: "badge good", text: "answered" }) : el("span", { class: "badge", text: "suggested" });
  let control;
  const pick = (value, node) => {
    setAnswer(x.id, value);
    node.parentNode.querySelectorAll(".choice").forEach((b) => b.classList.remove("on"));
    node.classList.add("on");
  };
  const orderVals = /^order(_fix)?:/.test(x.id) ? ((x.question || "").match(/\(they are: (.*?)\)/) || [])[1] : null;
  if (orderVals && (!x.options || !x.options.length)) {
    // click the values from lowest to highest; the answer is written for you as 'a < b < c'
    const vals = orderVals.split(", ");
    const chosen = String(current || "").split(" < ").filter((v) => vals.includes(v));
    const seq = el("div", { class: "order-seq" });
    const pool = el("div", { class: "quick" });
    const draw = () => {
      fill(seq, chosen.length ? chosen.map((v, i) => el("span", { class: "chip on", text: `${i + 1}. ${v}` })) : el("span", { class: "muted small", text: "Nothing picked yet" }));
      fill(pool, vals.filter((v) => !chosen.includes(v)).map((v) => el("button", { class: "chipbtn", text: v, onclick: () => {
        chosen.push(v); if (chosen.length === vals.length) setAnswer(x.id, chosen.join(" < ")); draw(); } })));
    };
    draw();
    control = el("div", {}, el("div", { class: "muted small", text: "Lowest first:" }), seq, pool,
      el("div", { class: "quick" },
        el("button", { class: "btn secondary small", text: "Start again", onclick: () => { chosen.length = 0; draw(); } }),
        el("button", { class: "btn secondary small", text: "They have no order", onclick: () => { chosen.length = 0; setAnswer(x.id, "none"); draw(); } })));
  } else if (x.id === "codebook") {
    control = el("textarea", { class: "big-input", rows: 5, value: current,
      placeholder: "tenure: months the customer stayed\nMonthlyCharges: in dollars\npclass: ticket class, 1 = first, 2 = second, 3 = third",
      onchange: (e) => setAnswer(x.id, e.target.value.trim()) });
    control.value = current || "";
  } else if (!x.options || !x.options.length) {
    const input = el("input", { type: "text", class: "big-input", value: current,
      placeholder: x.id === "goal" ? "e.g. Why did sales drop in the South last quarter?" : "Type your answer",
      onchange: (e) => setAnswer(x.id, e.target.value.trim()) });
    const asks = x.id === "goal" ? ideas(S.data) : [];
    control = el("div", {}, input, asks.length ? el("div", { class: "quick" }, el("span", { class: "muted small", text: "Or pick one:" }),
      asks.map((a) => el("button", { class: "chipbtn", text: a, onclick: () => { input.value = a; setAnswer(x.id, a); } }))) : null);
  } else if (x.options.length <= 7) {
    control = el("div", { class: "choices" + (compact ? "" : " tiles") }, x.options.map((o) => {
      const label = x.id === "analysis_type" && GOAL_TYPES[o] ? GOAL_TYPES[o] : null;
      const help = label ? label[1] : OPTION_HELP[o];
      return el("button", { class: "choice" + (String(o) === String(current) ? " on" : ""), onclick: (e) => pick(o, e.currentTarget) },
        el("span", { text: label ? label[0] : prettyOption(o) }), help ? el("small", { text: help }) : null);
    }));
  } else {
    control = el("select", { class: "big-input", onchange: (e) => setAnswer(x.id, e.target.value) },
      x.options.map((o) => el("option", { value: o, selected: String(o) === String(current), text: prettyOption(o) })));
  }
  return el("div", { class: "q" + (compact ? "" : " q-big") },
    el("div", { class: "q-meta" }, el("span", { class: `effect-tag e-${x.effect || "later"}`, text: effTitle }),
      el("span", { style: "display:flex;gap:6px;align-items:center" }, mark,
        flagBtn({ kind: "question", id: x.id, label: `the question “${plainQuestion(x)}”` }, { question: x.question, suggested: x.answer, answer: S.answers[x.id] ?? null }))),
    el("div", { class: "qt", text: plainQuestion(x) }),
    el("div", { class: "qw", text: plainWhy(x) }),
    questionExamples(x),
    control);
}

// Re-run with the answers, and say what they changed: compare what the page showed before and after.
async function applyAnswers(ids) {
  const before = S.data;
  await analyze(false);
  if (S.data === before) return;                       // it failed; the error is on the page
  S.lastChange = { view: S.view, ids, items: compare(before, S.data), effects: [...new Set(ids.map((id) => (S.data.questions.concat(before.questions).find((x) => x.id === id) || {}).effect || "later"))] };
  S.pending.clear();
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });      // the result card is at the top
}

function compare(a, b) {
  const out = [];   // [kind, sentence, examples?]
  if (a.file.sheet !== b.file.sheet) out.push(["big", `Now reading the sheet ${q(b.file.sheet)} instead of ${q(a.file.sheet)} — everything was worked out again.`]);
  if (a.table.rows !== b.table.rows) out.push(["table", `The cleaned table now has ${n(b.table.rows)} rows (it had ${n(a.table.rows)}).`]);
  const an = a.columns.map((c) => c.name), bn = b.columns.map((c) => c.name);
  const added = bn.filter((x) => !an.includes(x)), gone = an.filter((x) => !bn.includes(x));
  if (added.length) out.push(["table", `New ${added.length === 1 ? "column" : "columns"}: ${added.map(q).join(", ")}.`]);
  if (gone.length) out.push(["table", `${gone.length === 1 ? "Column" : "Columns"} no longer in the table: ${gone.map(q).join(", ")}.`]);
  if (a.health.personal_handling !== b.health.personal_handling && b.health.personal.length) {
    const how = { keep: "kept as they are", mask: "replaced by codes", "leave out": "left out" }[b.health.personal_handling] || b.health.personal_handling;
    out.push(["table", `Personal details (${b.health.personal.map(q).join(", ")}) are now ${how}.`]);
  }
  const bc = Object.fromEntries(b.columns.map((c) => [c.name, c]));
  for (const c of a.columns) {
    const c2 = bc[c.name];
    if (c2 && typeOf(c).label !== typeOf(c2).label) out.push(["columns", `${q(c.name)} is now understood as “${typeOf(c2).label}” (it was “${typeOf(c).label}”).`]);
    else if (c2 && JSON.stringify(c.levels) !== JSON.stringify(c2.levels) && c2.levels) out.push(["columns", `${q(c.name)} now runs in the order ${c2.levels.join(" < ")}.`]);
  }
  // Cell by cell, when the rows still line up.
  if (a.table.rows === b.table.rows && a.file.sheet === b.file.sheet) {
    const per = {};
    const pa = a.preview, pb = b.preview;
    pb.columns.forEach((col, j) => {
      const i0 = pa.columns.indexOf(col);
      if (i0 < 0) return;
      pb.rows.forEach((row, i) => {
        if (!pa.rows[i] || pa.rows[i][i0] === row[j]) return;
        const p = (per[col] ||= { count: 0, ex: [] });
        p.count++;
        if (p.ex.length < 3) p.ex.push({ row: i + 1, before: pa.rows[i][i0], after: row[j] });
      });
    });
    for (const [col, p] of Object.entries(per)) {
      out.push(["table", `${plural(p.count, "value", "values")} in ${q(col)} changed${pb.rows.length < pb.total ? ` among the first ${n(pb.rows.length)} rows` : ""}:`, p.ex]);
    }
  }
  const aq = new Set(a.questions.map((x) => x.id));
  for (const x of b.questions.filter((x) => !aq.has(x.id))) out.push(["asks", `A new question appeared: ${plainQuestion(x)}`]);
  const at = a.questions.find((x) => x.id === "analysis_type"), bt = b.questions.find((x) => x.id === "analysis_type");
  if (b.person.goal && a.person.goal !== b.person.goal) {
    out.push(["goal", `Your goal is saved: “${b.person.goal}”. The analysis will start from it.`]);
    if (bt) out.push(["asks", `I read it as a “${(GOAL_TYPES[bt.answer] || [bt.answer])[0]}” question — change that below if it's wrong.`]);
  } else if (at && bt && at.answer !== bt.answer && !("analysis_type" in S.answers)) {
    out.push(["asks", `From your goal, the suggested kind of answer is now “${(GOAL_TYPES[bt.answer] || [bt.answer])[0]}”.`]);
  }
  return out;
}

function changeCard(ch) {
  const items = ch.items, onlyLater = ch.effects.every((e) => e === "later" || e === "noted");
  const icons = { big: "alert", table: "table", columns: "list", asks: "info", goal: "check" };
  return el("div", { class: "card changes" },
    el("div", { class: "card-head" }, el("h3", { text: "What your answers changed" }),
      el("button", { class: "link small", text: "Hide", onclick: () => { S.lastChange = null; render(); } })),
    items.length ? el("ul", { class: "notes" }, items.map(([kind, text, ex]) => el("li", { class: "note done" },
      el("span", { class: "ic" }, icon(icons[kind] || "check", 14)),
      el("div", { class: "tx" }, el("div", { text }),
        ex ? el("div", { class: "mini-ex" }, ex.map((e) => el("div", { class: "ex" },
          el("span", { class: "b", text: e.before || "(empty)" }), el("span", { class: "arrow", text: "→" }),
          el("span", { class: "a", text: e.after || "(empty)" }), el("span", { class: "r", text: `row ${n(e.row)}` })))) : null))))
      : el("div", { class: "empty-note", text: !ch.ids.length ? "Nothing was changed, so nothing new to show."
        : onlyLater ? "Nothing in the table changed — that's expected: these answers are for the analysis that comes next. They're saved with the file."
        : "Nothing changed: your answers matched what was already done." }));
}

// Questions in everyday words. The engine's wording stays in the saved record; this is only what the page shows.
function plainQuestion(x) {
  const m = String(x.question || "");
  if (x.id === "analysis_type") return "What kind of answer are you looking for?";
  if (x.id === "goal") return "What do you want to find out?";
  if (x.id === "target") return "Which column matters most to you?";
  if (x.id === "outcome_means") {
    const t = m.match(/when '([^']+)'/);
    return `In your own words, what does it mean when “${t ? words(t[1]) : "the outcome"}” is yes? (optional)`;
  }
  if (x.id === "codebook") return "Do you have a description of the columns? (optional)";
  if (x.id === "cant_change") return "Which columns are things you can't change (who people are, where, when)?";
  if (x.id === "after_cols") return "Are any columns filled in only after the result was known? (optional)";
  if (x.id === "population") return "Is this every record there is, or only part of them?";
  if (x.id === "sheet") return "Which sheet should be analysed?";
  if (x.id === "grain") {
    const g = (m.match(/seems to be: (.*?)\. Is that right\?/) || [])[1] || "";
    return /^not clear/.test(g) ? "No column tells the rows apart, so each row is taken as one record. Is that right?"
      : g ? `Is each row ${g.replace(/^one row per /, "one ").replace(/_/g, " ")}?` : "What does one row stand for?";
  }
  if (x.id === "duplicates") {
    const k = m.match(/^(\d+) rows/);
    const but = m.match(/except (?:the row number )?'([^']+)'/);
    return !k ? m : but ? `${n(+k[1])} rows repeat another row exactly, apart from “${but[1]}”. Remove the repeats?`
      : `${n(+k[1])} rows are exact copies of another row. Remove the copies?`;
  }
  if (/^order(_fix)?:/.test(x.id)) return `Do the values of “${words(x.id.split(":")[1])}” have an order? Click them from lowest to highest.`;
  if (x.id === "__codes") return `${x.question} Are they categories (each number a group) or amounts to add up?`;
  if (x.id === "after") {
    const t = m.match(/after '([^']+)'/), list = m.split(": ").slice(1).join(": ").replace(/\. Leave them out\?$/, "");
    const cols = list.split("; ").map((c) => words(c.replace(/\s*\(.*$/, ""))).filter((c) => !/^and \d+ more$/.test(c));
    const extra = (list.match(/and (\d+) more/) || [])[1];
    const shown = cols.slice(0, 4).join(", ") + (cols.length > 4 || extra ? ` and ${(cols.length - 4 > 0 ? cols.length - 4 : 0) + (+extra || 0)} more` : "");
    return `These columns seem to be filled in only after “${words(t ? t[1] : "the outcome")}” was known: ${shown}. Leave them out of what explains it?`;
  }
  if (x.id.startsWith("missing_codes:")) {
    const codes = x.id.slice(14).split(",").map((c) => `“${c}”`).join(" or ");
    const cols = (m.match(/\(([^)]*)\)/) || [])[1] || "";
    return `In ${cols.replace(/'/g, "").split(", ").map(words).join(", ")}, does ${codes} mean “no value”?`;
  }
  if (x.id.startsWith("missing:")) {
    const v = m.match(/\[(.*)\]/), col = x.id.slice(8);
    return v ? `In “${words(col)}”, does ${v[1].replace(/'/g, "“").replace(/“(?=[,\]]|$)/g, "”")} mean “no value”?` : m;
  }
  return m;
}
// Why the question is asked, in everyday words.
function plainWhy(x) {
  if (x.id === "analysis_type") return "My suggestion comes from the words in your goal.";
  if (x.id === "goal") return "Your question decides which findings come first.";
  if (x.id === "outcome_means") return "For example “the customer left”. The report then says “customers who left” instead of naming a column.";
  if (x.id === "after_cols") return "Like the length of a sales call that already happened: such a column gives the answer away. Name them, separated by commas; they are left out.";
  if (x.id === "cant_change") return "Actions are suggested only for the other columns. The first guess comes from the names (age, gender, region…); add or remove names, separated by commas.";
  if (x.id === "codebook") return "Paste the data dictionary, or write one column per line, like “tenure: months the customer stayed”. Units, currencies and codes come only from what you write here or from the column names, never from a guess.";
  if (x.id === "population") return "If it's only part, the results describe that part; they may not hold for everyone.";
  if (x.id === "duplicates") return /except/.test(x.question || "") ? "Every column matches except the row number, so these are most likely the same record saved twice. Look at the examples below."
    : "There's no ID column, so two identical rows could be two real, identical records, or one row saved twice. Look at the examples below.";
  if (x.id === "grain") return "Usually you can leave this as it is.";
  if (x.id === "target") return "Insights explain this column: what moves it up and down.";
  if (/^order(_fix)?:/.test(x.id)) return "With an order (light to dark, school to doctorate) values are compared in that order; without one they are just groups.";
  if (x.id === "__codes") return "Your answer applies to all of them. Ratings like 1 to 5 are usually “ordered categories”; product or area codes are “categories”.";
  if (x.id === "after") return "A column filled in after the result (like the height a climber reached) gives the answer away and hides what really matters. Say no only if these were known beforehand.";
  if (x.id.startsWith("missing_codes:")) return "The same code shows up in many columns, which is how files usually mark an empty cell.";
  if (x.id.startsWith("missing:")) return "Some files write “?” or “-” where nothing was known. Saying yes treats those as empty instead of as real values.";
  return cap(x.why);
}
const ADVANCED_Q = ["analysis_type", "grain", "codebook", "cant_change", "after_cols"];
// Real rows from the file for the questions that need them.
function questionExamples(x) {
  const d = S.data;
  if (x.id === "duplicates" && d.duplicate_examples && d.duplicate_examples.length) {
    const cols = Object.keys(d.duplicate_examples[0].values).slice(0, 6);
    return el("div", { class: "q-examples" }, el("div", { class: "muted small", text: "From your file: the same row, more than once (point at a cell to read it all)" }),
      el("div", { class: "tablewrap" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", { text: "Rows in the file" }), cols.map((c) => el("th", { text: c })))),
        el("tbody", {}, d.duplicate_examples.map((g) => el("tr", {},
          el("td", { text: g.rows.join(", ") + (g.copies > g.rows.length ? " …" : "") }), cols.map((c) => el("td", { text: g.values[c] ?? "", title: g.values[c] ?? "" }))))))));
  }
  if (x.examples && x.examples.length) {
    return el("div", { class: "q-examples" }, el("div", { class: "muted small", text: "From your file" }),
      el("ul", { class: "q-ex" }, x.examples.slice(0, 4).map((e) => el("li", {}, e.row ? el("span", { class: "muted", text: `row ${e.row}: ` }) : null,
        el("b", { text: shown(e.before) }), e.after !== undefined ? ` → ${shown(e.after)}` : ""))));
  }
  return null;
}

function saveAnswersFile() {
  const blob = new Blob([JSON.stringify(S.answers, null, 2)], { type: "application/json" });
  const a = el("a", { href: URL.createObjectURL(blob), download: "answers.json" });
  document.body.append(a); a.click(); a.remove();
}

// ================================================================ 4. cleaning

// Every change is one of five kinds, each with its own colour (validated palette; "missing" stays grey).
const FIX_KIND = {
  read: ["Read properly", "text turned into real numbers, dates or yes/no"],
  emptied: ["Emptied", "values that couldn't be read, or can't be true"],
  tidy: ["Tidied", "one thing written several ways made one (USA / U.S. / United States), spaces, capitals"],
  corrected: ["Corrected", "mistakes you approved"],
  missing: ["Marked as missing", "codes like -99 or NA that mean “no value”"],
};
function kindOf(rule) {
  if (rule === "missing-value code") return "missing";
  if (rule === "unreadable" || rule.startsWith("impossible")) return "emptied";
  if (rule.endsWith("(confirmed)")) return "corrected";
  if (rule === "spaces" || rule.startsWith("same value") || rule.startsWith("same name") || rule === "doubled apostrophe"
      || rule === "text encoding repaired") return "tidy";
  return "read";
}
const fixSentence = (g) => RULE[g.rule] ? RULE[g.rule](g) : `${g.rule} (${n(g.count)})`;
const kindColor = (k) => `var(--k-${k})`;

function legend(kinds) {
  return el("div", { class: "legend" }, kinds.map((k) => el("span", { class: "lg", title: FIX_KIND[k][1] },
    el("span", { class: "sw", style: `background:${kindColor(k)}` }), FIX_KIND[k][0])));
}

// ---------------------------------------------------------------- each column in one plain sentence

// The title a person knows: the header as written in their file ('Amount(in rupees)'), not our code name.
const titleOf = (c) => typeof c.source === "string" && c.source.trim() ? c.source.trim()
  : Array.isArray(c.source) ? `${c.name} (from ${c.source.length} columns)` : c.name;

function columnSentence(c) {
  const p = c.profile, t = typeOf(c), u = c.unit;
  if (!p.n) return "Empty in every row.";
  const empty = p.missing_share >= 0.05 ? ` ${pct(p.missing_share)} of rows are empty.` : "";
  const top = (k) => (p.most_common || []).slice(0, k).map((x) => q(String(x.value))).join(", ");
  if (t.family === "personal") return `Personal information (${t.label.toLowerCase()})${c.masked ? ", hidden as codes in the cleaned file" : ""}.${empty}`;
  if (t.family === "id") return `An identifier: it names each row, so it holds no amounts to add up.${empty}`;
  if (p.type === "date") return `Dates from ${niceDate(p.first)} to ${niceDate(p.last)} (${spanText(p.span_days)}).${empty}`;
  if (p.type === "yes/no" || t.meaning === "boolean") return `Yes or no: yes for ${pct(p.true_share ?? p.mean ?? 0)} of rows.${empty}`;
  if (p.type === "number" && !p.note) {
    const what = { currency: "Money", percentage: "A percentage", count: "A count" }[t.meaning] || (u ? `A measurement in ${u}` : "A number");
    const yr = /^(year|yr)s?$/i.test(String(c.name || "")), f_ = (v) => yr ? String(Math.round(v)) : fmtNum(v, u);   // 2004, not 2,004
    return `${what}: usually ${f_(p.median)}, from ${f_(p.min)} to ${f_(p.max)}.${empty}`;
  }
  if (t.meaning === "ordinal" && c.levels) return `Ranked: ${c.levels.join(" < ")}.${empty}`;
  if (t.family === "text") {
    const ex = String(((p.most_common || [])[0] || {}).value || "");
    return `Free text, such as ${q(ex.length > 60 ? ex.slice(0, 57).trimEnd() + "…" : ex)}.${empty}`;
  }
  if (p.distinct === 1) return `The same value in every row: ${top(1)}.${empty}`;
  return `One of ${n(p.distinct)} kinds${p.most_common && p.most_common.length ? `, most often ${top(3)}` : ""}.${empty}`;
}

function columnList(cols) {
  return el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "What each column holds" }), el("span", { class: "muted small", text: "Click one for its chart and details" })),
    el("div", { class: "clist" }, cols.map((c) => el("button", { class: "citem", onclick: () => openColumn(c) },
      el("span", { class: "dot", style: `background:var(--fam-${typeOf(c).family})` }),
      el("span", { class: "ci-title" }, el("b", { text: titleOf(c) }), titleOf(c) !== c.name ? el("span", { class: "ci-code", text: c.name }) : null),
      el("span", { class: "ci-what", text: columnSentence(c) })))));
}

// ---------------------------------------------------------------- decisions: what would change, highlighted

// Split two spellings into [same start, the part that differs, same end], to highlight just the difference.
function diffParts(a, b) {
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  let j = 0;
  while (j < a.length - i && j < b.length - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  return [[a.slice(0, i), a.slice(i, a.length - j), a.slice(a.length - j)], [b.slice(0, i), b.slice(i, b.length - j), b.slice(b.length - j)]];
}
function marked(parts, cls) {
  return el("span", { class: `dv ${cls}` }, parts[0], parts[1] ? el("mark", { text: parts[1] }) : null, parts[2]);
}

function decisionTitle(x) {
  const k = x.count || (x.examples || []).length || 1, col = q(x.column || "");
  if (x.id.startsWith("typo:")) {
    const e = (x.examples || [])[0];
    return [e ? `${q(e.before)} looks like a misspelling of ${q(e.after)}` : "Fix a likely misspelling",
      `In ${col}, ${plural(k, "row", "rows")}. Yes changes ${k === 1 ? "it" : "them"}; no keeps the file's spelling.`];
  }
  if (x.id.startsWith("short:")) {
    const e = (x.examples || [])[0];
    return [e ? `Is ${q(e.before)} short for ${q(e.after)}?` : "A short form of another value?",
      `In ${col}: its letters are the first letters of the longer name, and both appear. Yes makes them one value.`];
  }
  if (x.id.startsWith("typos:")) return [`Fix ${plural(k, "likely misspelling", "likely misspellings")}`, `Rare spellings in ${col} that look like slips of common ones`];
  if (x.id.startsWith("impossible")) return [`Empty ${plural(k, "value that can't be right", "values that can't be right")}`, `In ${col}: if you say yes, these are left empty in the cleaned file`];
  if (x.id.startsWith("entity")) {
    const e = (x.examples || [])[0], key = e && e.key ? e.key : (x.id.split(":")[1] || "").split("->")[0];
    return [`${plural(k, "row has", "rows have")} a different ${words(x.column || "value")} from the rest of their ${words(key)}`,
      e && e.key_value ? `Row ${n(e.row)} says ${q(e.before)}, but the other rows for ${words(key)} ${q(e.key_value)} say ${q(e.after)}. Most likely a typing slip.`
        : `Other rows with the same ${words(key)} say something different in ${col}.`];
  }
  return [x.question, ""];
}

function decisionCard(x) {
  const cur = S.answers[x.id];
  const [title, sub] = decisionTitle(x);
  const yes = el("button", { class: "yes" + (cur === "yes" ? " on" : "") }, icon("check", 14), "Yes, fix it");
  const no = el("button", { class: "no" + (cur === "no" ? " on" : "") }, icon("x", 14), "No, leave it");
  const card = el("div", { class: "dcard" + (cur ? ` decided ${cur}` : "") });
  yes.onclick = () => { setAnswer(x.id, "yes"); yes.classList.add("on"); no.classList.remove("on"); card.className = "dcard decided yes"; };
  no.onclick = () => { setAnswer(x.id, "no"); no.classList.add("on"); yes.classList.remove("on"); card.className = "dcard decided no"; };
  const ex = x.examples || [];
  fill(card,
    el("div", { class: "dc-head" },
      el("span", { class: "dc-icon" }, icon(x.id.startsWith("impossible") ? "alert" : "check", 16)),
      el("div", { class: "dc-titles" }, el("div", { class: "dc-title", text: title }), sub ? el("div", { class: "dc-sub", text: sub }) : null),
      el("span", { class: "badge", text: plural(x.count || ex.length || 1, "row", "rows") }),
      flagBtn({ kind: "decision", id: x.id, label: `the proposed fix “${title}”` }, { question: x.question, why: x.why, answer: S.answers[x.id] ?? null })),
    ex.length ? el("div", { class: "dc-ba" },
      el("div", { class: "dc-ba-head" }, el("span", { text: "Row" }), el("span", { text: "Now" }), el("span"), el("span", { text: "After the fix" })),
      ex.map((e) => {
        const [b, a] = e.after === "" ? [[e.before, "", ""], ["", "", ""]] : diffParts(String(e.before), String(e.after));
        return el("div", { class: "dc-ba-row" }, el("span", { class: "muted small", text: n(e.row) }), marked(b, "before"),
          el("span", { class: "dc-arrow", text: "→" }), e.after === "" ? el("span", { class: "dv after empty", text: "(left empty)" }) : marked(a, "after"));
      }),
      x.count > ex.length ? el("div", { class: "muted small dc-more", text: `…and ${n(x.count - ex.length)} more like these` }) : null) : null,
    el("details", { class: "dc-why" }, el("summary", { text: "Why I think so" }), el("p", { text: cap(x.why) }),
      el("p", { class: "muted small", text: x.question })),
    el("div", { class: "yesno" }, yes, no));
  return card;
}

// Several one-value spelling fixes in the same column ('12 Covered,' '20 Covered,' ...) are one decision.
function groupedDecisions(list) {
  const out = [], by = {};
  for (const x of list) {
    const m = x.id.match(/^typo:([^:]+):/);
    if (!m) { out.push([x]); continue; }
    if (!by[m[1]]) { by[m[1]] = []; out.push(by[m[1]]); }
    by[m[1]].push(x);
  }
  return out;
}
function decisionGroupCard(xs) {
  const col = xs[0].column || xs[0].id.split(":")[1], rows = xs.reduce((a, x) => a + (x.count || 1), 0);
  const ans = xs.map((x) => S.answers[x.id]), cur = ans.every((a) => a === "yes") ? "yes" : ans.every((a) => a === "no") ? "no" : null;
  const card = el("div", { class: "dcard" + (cur ? ` decided ${cur}` : "") });
  const yes = el("button", { class: "yes" + (cur === "yes" ? " on" : "") }, icon("check", 14), `Yes, fix all ${xs.length}`);
  const no = el("button", { class: "no" + (cur === "no" ? " on" : "") }, icon("x", 14), "No, leave them");
  const set = (v) => { xs.forEach((x) => setAnswer(x.id, v)); yes.classList.toggle("on", v === "yes"); no.classList.toggle("on", v === "no"); card.className = `dcard decided ${v}`; };
  yes.onclick = () => set("yes"); no.onclick = () => set("no");
  const ex = xs.flatMap((x) => (x.examples || []).slice(0, 1));
  fill(card,
    el("div", { class: "dc-head" }, el("span", { class: "dc-icon" }, icon("check", 16)),
      el("div", { class: "dc-titles" }, el("div", { class: "dc-title", text: `${cap(words(col))}: ${xs.length} values look like slips of a common value` }),
        el("div", { class: "dc-sub", text: "Each is rare and differs from a common value by a letter or a stray character. One answer covers them all." })),
      el("span", { class: "badge", text: plural(rows, "row", "rows") })),
    el("div", { class: "dc-ba" },
      el("div", { class: "dc-ba-head" }, el("span", { text: "Row" }), el("span", { text: "Now" }), el("span"), el("span", { text: "After the fix" })),
      ex.slice(0, 8).map((e) => { const [b, a] = diffParts(String(e.before), String(e.after));
        return el("div", { class: "dc-ba-row" }, el("span", { class: "muted small", text: n(e.row) }), marked(b, "before"), el("span", { class: "dc-arrow", text: "→" }), marked(a, "after")); }),
      ex.length > 8 ? el("div", { class: "muted small dc-more", text: `…and ${n(ex.length - 8)} more` }) : null),
    el("div", { class: "yesno" }, yes, no));
  return card;
}

function decisionsCard(d) {
  if (!d.decisions.length) return null;
  const pending = d.decisions.filter((x) => !(x.id in S.answers));
  return el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "Needs your decision" }),
      el("span", { class: "muted small", text: "Nothing here changes unless you say yes" })),
    el("div", { class: "dlist" }, groupedDecisions(d.decisions).map((g) => g.length === 1 ? decisionCard(g[0]) : decisionGroupCard(g))),
    el("div", { class: "card-foot" },
      pending.length ? el("span", { class: "muted small", text: `${pending.length} not decided yet — left as they are` }) : null,
      el("button", { class: "btn", text: "Apply my decisions", onclick: () => applyAnswers([...S.pending]) })));
}

const CLEAN_TABS = [["table", "Before → after"], ["where", "Where in the file"], ["rows", "Rows"], ["fixes", "Every fix"], ["flags", "Flagged"]];

function cleaning() {
  const d = S.data, tab = S.cleanTab || "table";
  const byKind = {};
  // values read in their real type ('1,200' as a number) are listed, not counted: the same count as Overview and the report
  d.fixes.groups.forEach((g) => { if (g.mapping) return; const k = kindOf(g.rule); byKind[k] = (byKind[k] || 0) + g.count; });
  const total = Object.values(byKind).reduce((a, b) => a + b, 0);
  const pending = d.decisions.filter((x) => !(x.id in S.answers));
  const removed = d.reading.rows_read - d.table.rows;
  const counts = { table: null, where: null, rows: removed > 0 ? removed : null, fixes: d.fixes.groups.length, flags: d.flags.length };
  const tabs = el("div", { class: "tabs", role: "tablist" }, CLEAN_TABS.map(([k, label]) => el("button", {
    class: "tab" + (k === tab ? " on" : ""), role: "tab", "aria-selected": k === tab ? "true" : "false",
    onclick: () => { S.cleanTab = k; render(); } }, label, counts[k] ? el("span", { class: "c", text: n(counts[k]) }) : null)));
  const body = { table: tablePreview, where: () => whereChanges(d), rows: () => rowJourney(d), fixes: () => fixList(d), flags: () => flagList(d) }[tab]();

  return el("div", { class: "stack" },
    pageHead("Cleaning", "Your original file is never changed. Anything that needs judgement waits for your OK."),
    S.lastChange && S.lastChange.view === "cleaning" ? changeCard(S.lastChange) : null,
    el("div", { class: "grid-4" },
      el("div", { class: "card tile" }, el("div", { class: "t-label", text: "Values changed" }), el("div", { class: "t-value", text: n(total) }),
        el("div", { class: "t-sub", text: total ? "every one listed" : "nothing needed fixing" })),
      el("div", { class: "card tile" + (pending.length ? " attn" : "") }, el("div", { class: "t-label", text: "Waiting for you" }),
        el("div", { class: "t-value", text: n(d.decisions.length) }), el("div", { class: "t-sub", text: d.decisions.length ? (pending.length ? `${pending.length} not decided yet` : "all decided") : "nothing to decide" })),
      el("div", { class: "card tile" }, el("div", { class: "t-label", text: "Flagged, not changed" }), el("div", { class: "t-value", text: n(d.flags.length) }),
        el("div", { class: "t-sub", text: d.flags.length ? "worth a look" : "none" })),
      el("div", { class: "card tile" }, el("div", { class: "t-label", text: "Rows" }), el("div", { class: "t-value", text: `${n(d.reading.rows_read)} → ${n(d.table.rows)}` }),
        el("div", { class: "t-sub", text: removed > 0 ? `${n(removed)} taken out` : removed < 0 ? "reshaped into more rows" : "none taken out" }))),
    total ? el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", { text: "What kind of changes" }), el("span", { class: "muted small", text: "Click a kind to see only those in the table" })),
      el("div", { class: "pad" }, stackBar(Object.keys(FIX_KIND).filter((k) => byKind[k]).map((k) =>
        ({ key: k, label: FIX_KIND[k][0], value: byKind[k], unit: "values", color: kindColor(k) })),
        { selected: S.kindFilter, onPick: (p) => { S.kindFilter = S.kindFilter === p.key ? null : p.key; S.cleanTab = "table"; render(); } }))) : null,
    decisionsCard(d),
    d.unclear.length ? el("div", { class: "alert warn" }, el("b", { text: "Couldn't tell which value is wrong: " }),
      d.unclear.map((u) => `row ${u.row}, ${u.column}`).join("; "), ". These are left as they are.") : null,
    el("div", { class: "card" }, tabs, body));
}

// Rows in, what took rows away, rows out; the rows taken out shown crossed out.
function rowJourney(d) {
  const t = d.table, by = Object.fromEntries(d.steps.map((s) => [s.step, s]));
  const skipped = [];
  const has = (flag) => d.warnings.some((w) => w.flag === flag);
  if (has("metadata_lines")) skipped.push("title lines");
  if (has("totals_row")) skipped.push("a Total row");
  if (has("footer_notes")) skipped.push("notes below");
  const stages = [el("div", { class: "stage start" }, el("div", { class: "num", text: n(d.reading.rows_read) }),
    el("div", { class: "lbl", text: "rows read" }), skipped.length ? el("div", { class: "sub", text: `skipped ${listOf(skipped)}` }) : null)];
  const arrow = () => el("span", { class: "flow-arrow", "aria-hidden": "true" }, icon("chevron", 18));
  const step = (num, lbl, sub) => stages.push(arrow(), el("div", { class: "stage minus" }, el("div", { class: "num", text: num }),
    el("div", { class: "lbl", text: lbl }), sub ? el("div", { class: "sub", text: sub }) : null));
  if (by.sections && by.sections.done) step(`−${n(by.sections.removed)}`, "group headings", "now a “section” column");
  if (by.duplicates && by.duplicates.done) step(`−${n(by.duplicates.removed)}`, "exact copies");
  if (by.duplicates && by.duplicates.done === false) step("0", "copies removed", "you chose to keep them");
  if (by.reshape && by.reshape.done) step("↻", "reshaped", "one row per period");
  stages.push(arrow(), el("div", { class: "stage end" }, el("div", { class: "num", text: n(t.rows) }),
    el("div", { class: "lbl", text: "rows kept" }),
    el("div", { class: "sub", text: d.reading.columns_read !== t.columns ? `${n(d.reading.columns_read)} → ${n(t.columns)} columns` : `${n(t.columns)} columns` })));
  const gone = [["sections", "a group heading (now in the “section” column)"], ["duplicates", "an exact copy of an earlier row"]]
    .filter(([k]) => by[k] && by[k].done && (by[k].examples || []).length)
    .flatMap(([k, why]) => by[k].examples.map((r) => ({ ...r, why })));
  const shapeSteps = d.steps.filter((s) => STEP[s.step]);
  return el("div", { class: "tabbody" },
    el("div", { class: "flow" }, stages),
    gone.length ? el("div", { class: "gone" }, el("div", { class: "sub-head", text: "Rows taken out (examples)" }),
      gone.map((r) => el("div", { class: "gone-row" }, el("span", { class: "gone-vals", text: r.values.join("  ·  ") }),
        el("span", { class: "gone-why", text: `line ${n(r.row)} · ${r.why}` })))) : null,
    shapeSteps.length ? el("div", { class: "gone" }, el("div", { class: "sub-head", text: "Changes to the table itself" }),
      el("ul", { class: "notes flat" }, shapeSteps.map((s) => el("li", { class: `note ${s.done === false ? "info" : "done"}` },
        el("span", { class: "ic" }, icon(s.done === false ? "info" : "check", 14)), el("span", { class: "tx", text: STEP[s.step](s) }))))) : null);
}

// One strip per column, first row on the left: a mark wherever values changed, coloured by kind.
function whereChanges(d) {
  const rows = d.table.rows || 1, B = 60, slice = rows / B, per = {};
  for (const g of d.fixes.groups) {
    const p = (per[g.column] ||= { total: 0, bins: Array.from({ length: B }, () => ({})) });
    const k = kindOf(g.rule);
    p.total += g.count;
    (g.bins || []).forEach((c, i) => { if (c) p.bins[i][k] = (p.bins[i][k] || 0) + c; });
  }
  const flagged = {};
  for (const f of d.flags) {
    const fl = (flagged[f.column] ||= { count: 0, bins: new Set() });
    fl.count++; fl.bins.add(Math.min(B - 1, Math.floor(f.row * B / rows)));
  }
  const names = d.columns.map((c) => c.name).filter((c) => per[c] || flagged[c]);
  if (!names.length) return el("div", { class: "empty-note", text: "Nothing was changed or flagged." });
  const used = new Set(), rowAt = (i) => n(Math.floor(i * slice) + 1);
  const lines = names.map((col) => {
    const p = per[col] || { total: 0, bins: Array.from({ length: B }, () => ({})) }, fl = flagged[col];
    const cells = p.bins.map((kinds, i) => {
      const total = Object.values(kinds).reduce((s, v) => s + v, 0), flag = fl && fl.bins.has(i);
      const top = total ? Object.keys(kinds).sort((a, b) => kinds[b] - kinds[a])[0] : null;
      Object.keys(kinds).forEach((k) => used.add(k));
      const cell = el("span", { class: flag ? "flagged" : "", style: top ? `background:${kindColor(top)};opacity:${(0.35 + 0.65 * Math.min(1, total / Math.max(1, slice))).toFixed(2)}` : null });
      return total || flag ? hover(cell, () => [`${col} · rows ${rowAt(i)}–${rowAt(i + 1)}`,
        [...Object.entries(kinds).map(([k, v]) => [n(v), FIX_KIND[k][0].toLowerCase(), kindColor(k)]), ...(flag ? [["flagged", "worth a look"]] : [])]]) : cell;
    });
    return el("div", { class: "wc-row" }, el("span", { class: "wc-name", text: col, title: col }), el("div", { class: "strip" }, cells),
      el("span", { class: "wc-num" }, p.total ? `${pct(Math.min(1, p.total / rows))} changed` : "no changes",
        fl ? el("span", { class: "badge warn", text: `${n(fl.count)} flagged` }) : null));
  });
  return el("div", { class: "tabbody" },
    el("div", { class: "tab-intro" }, el("span", { class: "muted small", text: "Each strip is one column from its first row (left) to its last. Point at a mark for details." }),
      legend(Object.keys(FIX_KIND).filter((k) => used.has(k)))),
    el("div", { class: "wc" }, lines,
      el("div", { class: "wc-row axisrow" }, el("span"), el("div", { class: "axis" }, el("span", { text: "row 1" }), el("span", { text: `row ${n(rows)}` })), el("span"))));
}

function fixList(d) {
  if (!d.fixes.groups.length) return el("div", { class: "empty-note", text: "Nothing needed fixing." });
  return el("div", { class: "tabbody flush" }, d.fixes.groups.map((g) => {
    const k = kindOf(g.rule), e0 = g.examples[0];
    return el("details", { class: "fix" },
      el("summary", {}, el("span", { class: "ic", style: `background:${kindColor(k)}` }, icon("check", 13)),
        el("span", { class: "what" }, el("b", { text: g.column }), " — ", fixSentence(g),
          e0 ? el("span", { class: "inline-ex" }, el("span", { class: "chip old", text: shown(e0.before) }), " → ", el("span", { class: "chip new", text: shown(e0.after) })) : null),
        el("span", { style: "display:flex;gap:6px;align-items:center" }, el("span", { class: "badge", text: n(g.count) }),
          flagBtn({ kind: "fix", id: `${g.column}|${g.rule}`, label: `the fix on “${g.column}”: ${fixSentence(g)}` }, { group: g })),
        el("span", { class: "chev" }, icon("chevron", 16))),
      el("div", { class: "examples" },
        g.mapping ? el("div", { class: "muted small", style: "padding:6px 0", text: "Each spelling always becomes the same value:" }) : null,
        g.examples.map((e) => el("div", { class: "ex" }, el("span", { class: "chip old", text: shown(e.before) }), el("span", { class: "arrow", text: "→" }),
          el("span", { class: "chip new", text: shown(e.after) }), el("span", { class: "r", text: e.row ? `row ${n(e.row)}` : "" })))));
  }));
}

function flagList(d) {
  if (!d.flags.length) return el("div", { class: "empty-note", text: "Nothing was flagged." });
  return el("div", { class: "tablewrap" }, el("table", {},
    el("thead", {}, el("tr", {}, ["Row", "Column", "Why it stands out"].map((h) => el("th", { text: h })))),
    el("tbody", {}, d.flags.slice(0, 300).map((x) => el("tr", {}, el("td", { class: "rownum", text: n(x.row + 1) }),
      el("td", { text: x.column }), el("td", { text: cap(x.evidence) }))))));
}

// The table three ways: before -> after in each changed cell (the default), the cleaned table, or the file as read.
const TABLE_MODES = [["diff", "Before → after"], ["clean", "Cleaned"], ["orig", "As in your file"]];

function tablePreview() {
  const d = S.data, prev = d.preview, mode = S.tableMode || "diff", kf = S.kindFilter;
  const flagged = {};
  for (const f of d.flags) if (f.row < prev.rows.length) (flagged[f.row] ||= {})[f.column] = f.evidence;
  const keep = (ch) => !kf || kindOf(ch[2]) === kf;
  const marked = new Set([...Object.entries(d.changed).filter(([, r]) => Object.values(r).some(keep)).map(([i]) => Number(i)),
    ...(kf ? [] : Object.keys(flagged).map(Number))]);
  const onlyMarked = mode === "diff" && !S.showAllRows;
  const seg = el("div", { class: "seg tight" }, TABLE_MODES.map(([k, label]) => el("button", { class: k === mode ? "on" : "", text: label,
    onclick: () => { S.tableMode = k; render(); } })));
  let body, note;
  if (mode === "orig") {
    const o = d.original;
    note = `First ${n(o.rows.length)} rows exactly as read, before any cleaning`;
    body = el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "#" }), o.columns.map((h) => el("th", { text: h })))),
      el("tbody", {}, o.rows.map((r, i) => el("tr", {}, el("td", { class: "rownum", text: i + 1 }), r.map((v) => el("td", { text: v, title: v }))))));
  } else {
    const rows = prev.rows.map((r, i) => [i, r]).filter(([i]) => !onlyMarked || marked.has(i));
    note = onlyMarked ? `${n(rows.length)} of the first ${n(prev.rows.length)} rows have a change${kf ? ` of this kind` : " or a flag"}` : `First ${n(prev.rows.length)} of ${n(prev.total)} rows`;
    body = rows.length ? el("table", { class: mode === "diff" ? "difftable" : "" },
      el("thead", {}, el("tr", {}, el("th", { text: "#" }), prev.columns.map((h) => el("th", { text: h })))),
      el("tbody", {}, rows.map(([i, r]) => el("tr", {}, el("td", { class: "rownum", text: i + 1 }), r.map((v, j) => {
        const col = prev.columns[j], ch = (d.changed[String(i)] || {})[col], fl = (flagged[i] || {})[col];
        const num = /^-?[\d.,]+$/.test(v) ? "num" : "";
        if (!ch || !keep(ch)) {
          const td = el("td", { class: `${num}${fl && !kf ? " flagcell" : ""}`, text: v });
          return fl && !kf ? hover(td, () => [`Row ${i + 1} · ${col}`, [["flagged", "not changed"], [cap(fl), ""]]]) : td;
        }
        const k = kindOf(ch[2]);
        const td = mode === "clean" ? el("td", { class: `changed ${num}`, style: `--k:${kindColor(k)}`, text: v })
          : el("td", { class: `diffcell ${num}`, style: `--k:${kindColor(k)}` }, el("div", { class: "old", text: shown(ch[0]) }), el("div", { class: "new", text: shown(v) }));
        return hover(td, () => [`Row ${i + 1} · ${col}`, [[shown(ch[0]), "was", "var(--bad)"], [shown(v), "now", kindColor(k)], [FIX_KIND[k][0], ""]]]);
      }))))) : null;
  }
  return el("div", { class: "tabbody flush" },
    el("div", { class: "tab-intro" },
      el("div", { style: "display:flex;gap:14px;align-items:center;flex-wrap:wrap" }, seg,
        kf ? el("button", { class: "chipbtn on", onclick: () => { S.kindFilter = null; render(); } }, `Only: ${FIX_KIND[kf][0]}  ✕`) : null),
      el("span", { class: "muted small" }, note,
        mode === "diff" ? el("label", { class: "toggle", style: "margin-left:12px" }, el("input", { type: "checkbox", checked: !!S.showAllRows,
          onchange: (e) => { S.showAllRows = e.target.checked; render(); } }), "Show unchanged rows") : null)),
    body ? el("div", { class: "tablewrap" }, body) : el("div", { class: "empty-note", text: "Nothing of this kind among the first rows." }));
}

// ================================================================ 5. findings (Part 3)

const EFFECT_WORDS = {
  r: "Correlation r (−1 to 1; 0 = no straight-line link)",
  rho: "Rank correlation (−1 to 1): does the bigger one usually go with the bigger one? Used when a few huge values would swamp r",
  V: "Strength of the link, Cramér's V (0 none, 1 complete)",
  d: "Size of the gap, in standard deviations (Cohen's d)",
  h: "Size of the gap between the two shares (Cohen's h)",
  eta2: "Share of the differences the groups explain (η²)",
  eta2_rank: "Share of the differences the groups explain, on ranks (used when a few huge values would swamp averages)",
  change: "Change over the whole period, in units of the ups and downs",
};
const strengthWord = (s) => s >= 0.5 ? "strong" : s >= 0.3 ? "moderate" : s >= 0.1 ? "weak" : "very weak";
const pairKey = (cols) => cols.slice().sort().join("|");

function findingChart(ch, f) {
  if (!ch) return null;
  if (ch.type === "bars") {
    const lead = f && f.detail && f.detail.high !== undefined ? String(f.detail.high) : null;
    return hbars(ch.items.map((x) => ({ label: yesNo(x.label), raw: x.label, value: x.value, n: x.n })), {
      unit: ch.unit === "%" ? "%" : "", highlight: lead !== null ? (x) => x.raw === lead : null });
  }
  if (ch.type === "scatter") return scatter(ch);
  if (ch.type === "line") return lineChart(ch);
  if (ch.type === "months") return monthsChart(ch.values, (f && f.detail.highs) || [], (f && f.detail.lows) || []);
  if (ch.type === "table") return heatTable(ch);
  return null;
}

function findingCard(f, open) {
  const e = f.effect || {};
  const card = el("article", { class: "card finding" + (f.reported ? "" : " held"), id: `f-${pairKey(f.columns)}-${f.kind}` },
    el("div", { class: "f-head" },
      el("div", { class: "f-title" },
        el("div", { class: "f-badges" },
          el("span", { class: `badge ${f.reported ? "good" : "warn"}`, text: f.reported ? "Clear finding" : "Held back" }),
          f.about_goal ? el("span", { class: "badge accent", text: "About your goal" }) : null),
        el("h3", { text: f.headline })),
      el("div", { class: "f-side" },
        f.reported ? hover(el("span", { class: "strength" },
          el("span", { class: "meter" }, el("span", { style: `width:${Math.min(100, 100 * f.strength).toFixed(0)}%` })), strengthWord(f.strength)),
          () => ["How strong", [[strengthWord(f.strength), ""], [`${fmt(e.value)}`, EFFECT_WORDS[e.name] || e.name]]]) : null,
        flagBtn({ kind: "finding", id: `${f.kind}|${f.columns.join("|")}`, label: `the finding “${f.headline}”` }, { headline: f.headline, summary: f.summary, why_not: f.why_not, effect: f.effect, q: f.q }))),
    !f.reported && f.why_not ? el("div", { class: "f-why" }, icon("alert", 15), el("span", { text: f.why_not })) : null,
    f.chart ? el("div", { class: "f-chart" }, findingChart(f.chart, f)) : null,
    f.notes.length ? el("div", { class: "f-notes" }, f.notes.map((t) => el("div", {}, icon("info", 13), el("span", { text: t })))) : null,
    el("details", { class: "tech", open: open || null }, el("summary", { text: "In detail" }),
      el("p", { class: "f-sum", text: f.summary }),
      el("div", { class: "kv f-kv" },
        e.name ? el("div", {}, el("div", { class: "k", text: EFFECT_WORDS[e.name] || e.name }),
          el("div", { class: "v", text: `${fmt(e.value)}${e.ci ? `  (95% interval ${fmt(e.ci[0])} to ${fmt(e.ci[1])})` : ""}` })) : null,
        el("div", {}, el("div", { class: "k", text: "Chance it's a false alarm, counting every comparison" }), el("div", { class: "v", text: f.q < 0.001 ? "below 0.1%" : pct(f.q) })),
        el("div", {}, el("div", { class: "k", text: "Rows used" }), el("div", { class: "v", text: n(f.n) })),
        f.detail.rank ? el("div", {}, el("div", { class: "k", text: `Check by order only (${f.detail.rank.name})` }),
          el("div", { class: "v", text: f.detail.rank.p < 0.05 ? "agrees" : "does not agree" })) : null)));
  return card;
}

// Every column against every other: the darker the cell, the stronger the link; outlined cells were held back.
function relationshipMap(x) {
  const cols = Object.keys(x.roles).filter((c) => x.roles[c] !== "time");
  if (cols.length < 3) return null;
  const best = {};
  for (const m of x.map) {
    if (m.kind === "missing_with" || m.kind === "seasonal" || m.kind === "trend") continue;
    const k = pairKey(m.columns);
    if (!best[k] || (m.reported && !best[k].reported) || (m.reported === best[k].reported && m.strength > best[k].strength)) best[k] = m;
  }
  const shown = cols.slice(0, 16);
  // Each pair once: the lower triangle (row below column).
  const grid = el("div", { class: "rmap", style: `grid-template-columns: max-content repeat(${shown.length - 1}, 34px)` });
  grid.append(el("span"));
  shown.slice(0, -1).forEach((c) => grid.append(el("span", { class: "rm-col", title: c }, el("span", { text: c }))));
  shown.slice(1).forEach((a, ii) => {
    const i = ii + 1;
    grid.append(el("span", { class: "rm-row", text: a, title: a }));
    shown.slice(0, -1).forEach((b, j) => {
      if (j >= i) { grid.append(el("span", { class: "rm-cell self" })); return; }
      const m = best[pairKey([a, b])];
      if (!m) { grid.append(el("span", { class: "rm-cell none", title: "not compared" })); return; }
      const cell = el("span", { class: "rm-cell" + (m.reported ? "" : " held"),
        style: m.reported ? `--a:${(0.15 + 0.85 * Math.min(1, m.strength / 0.6)).toFixed(2)}` : null });
      grid.append(hover(cell, () => [m.headline, [[m.reported ? strengthWord(m.strength) : "held back", m.reported ? "link" : "not reported"]]],
        () => { S.findSel = pairKey([a, b]); S.findTab = "all"; render(); setTimeout(() => { const t = document.querySelector(".finding"); if (t) t.scrollIntoView({ behavior: "smooth", block: "start" }); }, 30); }));
    });
  });
  return el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "Relationship map" }), el("span", { class: "muted small", text: "Every pair that was compared · click a square to see it" })),
    el("div", { class: "pad" }, el("div", { class: "rmap-layout" }, el("div", { class: "rmap-wrap" }, grid), strongest(x)),
      el("div", { class: "legend", style: "margin-top:12px" },
        el("span", { class: "lg" }, el("span", { class: "sw ramp" }), "weak → strong link"),
        el("span", { class: "lg" }, el("span", { class: "sw heldsw" }), "compared, held back"),
        el("span", { class: "lg" }, el("span", { class: "sw nonesw" }), "not compared")),
      cols.length > shown.length ? el("div", { class: "muted small", text: `The first ${shown.length} of ${cols.length} columns are shown.` }) : null));
}

// The strongest reported links, as a short list beside the map; each opens its finding.
function strongest(x) {
  const top = x.map.filter((m) => m.reported && m.kind !== "missing_with").sort((a, b) => b.strength - a.strength).slice(0, 6);
  if (!top.length) return null;
  return el("div", { class: "strongest" }, el("div", { class: "sub-head", style: "margin-top:0", text: "Strongest links" }),
    top.map((m) => el("button", { class: "sl-item", onclick: () => { S.findSel = pairKey(m.columns); S.findTab = "all"; render();
      setTimeout(() => { const t = document.querySelector(".finding"); if (t) t.scrollIntoView({ behavior: "smooth", block: "start" }); }, 30); } },
      el("span", { class: "meter" }, el("span", { style: `width:${Math.min(100, 100 * m.strength).toFixed(0)}%` })),
      el("span", { class: "sl-text", text: m.headline }))));
}

const FIND_TABS = [["goal", "About your goal"], ["all", "All clear findings"], ["gaps", "Gaps"], ["held", "Held back"]];

function findings() {
  const d = S.data, x = d.explore;
  if (!x) {
    ANIMATE.view = null;                                 // the findings, once here, are a first view
    { const w = waiting("explored", "Looking for what goes with what… already running in the background."); if (w) return w; }
    loadPart("explored"); { const w = waiting("explored", "Looking for what goes with what… You can open other pages meanwhile."); if (w) return w; }
    return el("div", { class: "card empty-note", text: "Looking for what goes with what…" });
  }
  const g = x.goal, type = GOAL_TYPES[g.type] ? GOAL_TYPES[g.type][0] : g.type;
  const about = x.findings.filter((f) => f.about_goal);
  const clear = x.findings.filter((f) => f.reported && f.kind !== "missing_with");
  const gaps = x.findings.filter((f) => f.reported && f.kind === "missing_with");
  const heldShown = x.findings.filter((f) => !f.reported);
  const lists = { goal: about, all: clear, gaps, held: heldShown };
  let tab = S.findTab || (about.length ? "goal" : "all");
  if (!lists[tab].length && !S.findSel) tab = about.length ? "goal" : clear.length ? "all" : "held";
  let list = lists[tab];
  if (S.findSel) list = x.findings.filter((f) => pairKey(f.columns) === S.findSel);
  const topAnswer = about.find((f) => f.reported) || clear[0];
  const tabs = el("div", { class: "tabs" }, FIND_TABS.map(([k, label]) => el("button", { class: "tab" + (k === tab && !S.findSel ? " on" : ""),
    onclick: () => { S.findTab = k; S.findSel = null; render(); } }, label, el("span", { class: "c", text: n(k === "held" ? x.tests - x.reported : lists[k].length) }))));

  return el("div", { class: "stack" },
    pageHead("Findings", "What goes with what. Every comparison is counted and checked before it's shown."),
    el("div", { class: "card fhero" },
      el("div", { class: "fhero-main" },
        el("div", { class: "eyebrow", text: g.text ? `Your goal · ${type}` : "No goal yet" }),
        el("h2", { class: "fhero-line", text: g.text ? `“${g.text}”` : "Everything that stands out is shown" }),
        el("div", { class: "facts" },
          g.target ? el("span", { class: "fact", text: `Outcome: ${g.target}` }) : null,
          x.split ? el("span", { class: "fact", text: `${n(x.split.explored_rows)} rows explored · ${n(x.split.held_out_rows)} kept unseen for testing a model` }) : null,
          !g.text ? el("button", { class: "link", text: "Add a goal", onclick: () => go("questions") }) : null)),
      el("div", { class: "fhero-nums" },
        el("div", {}, el("div", { class: "fhero-num", text: n(x.reported) }), el("div", { class: "fhero-cap", text: "clear findings" })),
        el("div", {}, el("div", { class: "fhero-num second", text: n(x.tests) }), el("div", { class: "fhero-cap", text: "comparisons checked" })))),
    g.randomised ? el("div", { class: "alert good", text: `${q(g.experiment)} split the rows at random, so differences between its groups can be read as effects.` }) : null,
    g.not_randomised ? el("div", { class: "alert warn", text: cap(g.not_randomised) + "." }) : null,
    topAnswer ? el("div", { class: "card answer" },
      el("div", { class: "eyebrow", text: about.includes(topAnswer) ? "The clearest answer to your goal" : "The strongest finding" }),
      el("h2", { class: "answer-line", text: topAnswer.headline }),
      el("div", { class: "answer-chart" }, findingChart(topAnswer.chart, topAnswer))) : el("div", { class: "card empty-note",
      text: "Nothing stood out clearly enough to report. That is a result too: the data doesn't show strong links between these columns." }),
    relationshipMap(x),
    el("div", { class: "card tabcard" }, tabs,
      S.findSel ? el("div", { class: "tab-intro" }, el("button", { class: "chipbtn on", onclick: () => { S.findSel = null; render(); } },
        `Showing: ${S.findSel.split("|").join(" and ")}  ✕`)) : null,
      tab === "held" && !S.findSel ? el("div", { class: "tab-intro" }, el("span", { class: "muted small",
        text: "Looked at but not reported: each says why. Most are simply not clear enough once every comparison is counted." })) : null),
    el("div", { class: "stack" }, list.length ? list.map((f) => findingCard(f, !!S.findSel)) : el("div", { class: "card empty-note", text: "Nothing here." }),
      tab === "held" && !S.findSel && x.held.length ? el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", { text: "Also held back" })),
        el("ul", { class: "heldlist" }, x.held.map((h) => el("li", {}, el("b", { text: h.headline }), el("div", { class: "muted small", text: h.why_not })))),
        x.held_total > x.held.length ? el("div", { class: "muted small pad", text: `The first ${x.held.length} are listed; all are in exploration.json.` }) : null) : null),
    el("details", { class: "card prose-card" }, el("summary", { text: "How to read this" }),
      el("ul", { class: "howto pad" },
        el("li", { text: "“Goes with” means two things move together in this data — not that one causes the other. Only a randomised experiment can show cause." }),
        el("li", { text: "Many comparisons are run, so some would look real by luck. Only results that stay clear after counting every comparison are reported: at most about 1 in 20 of them could be luck." }),
        el("li", { text: "Each is checked: does it hold without the most extreme rows, does it flip inside groups of another column, does a third column explain it away? If so it's held back, with the reason." }),
        el("li", { text: "Groups under 30 rows are drawn lighter: their numbers are rough." }))));
}

// ================================================================ 6. features (Part 4)

const HOW_WORDS = { number: "A number: used as it is", yesno: "Yes / no: becomes 1 / 0", date: "A date: year, month, weekday, age",
  onehot: "A few kinds: one yes/no column each", frequency: "Many kinds: how common each is", split: "Several facts in one cell: split apart" };

const slugOf = (t) => String(t).toLowerCase().replace(/[^0-9a-z]+/g, "_").replace(/^_+|_+$/g, "") || "x";
function featureChip(name, st, base) {
  // The part after the column's own name: 'overlooking_garden_park' -> 'garden park', 'floor_total' -> 'total'.
  const label = name !== base && name.startsWith(base) ? name.slice(base.length).replace(/^_+/, "") : name;
  const extra = name.endsWith("__missing") ? "was it empty?" : name.endsWith("__log") ? "log scale" : name.endsWith("__freq") ? "how common" : null;
  const chip = el("span", { class: "fchip" + (extra ? " aux" : "") }, el("span", { text: label.replace(/__/g, " · ").replace(/_/g, " ") }));
  return hover(chip, () => [name, st ? (st.yesno ? [[pct(st.mean), "of rows are 1 (yes)"]]
    : [[fmt(st.mean), "average"], [`${fmt(st.min)} – ${fmt(st.max)}`, "range"]]) : []]);
}

function features() {
  const d = S.data, x = d.features;
  if (!x) {
    ANIMATE.view = null;
    { const w = waiting("featured", "Turning the columns into features… already running in the background."); if (w) return w; }
    loadPart("featured"); { const w = waiting("featured", "Turning the columns into features… You can open other pages meanwhile."); if (w) return w; }
    return el("div", { class: "card empty-note", text: "Turning the columns into features…" });
  }
  const used = x.plan.filter((p) => p.use === "feature"), out = x.plan.filter((p) => p.use === "left out");
  const target = x.plan.find((p) => p.use === "target");
  const leakNotes = x.notes.filter((n) => n.startsWith("Held out"));
  // A real example: the cell as written, and the numbers it became. One-hot: only the kind that is 1.
  const asText = (v) => /^-?\d+(\.\d+)?$/.test(String(v)) ? fmt(Number(v)) : shown(v);
  const exampleOf = (p, partsOnly) => {
    const e = p.example;
    if (!e || p.use !== "feature") return null;
    const base = slugOf(p.column);
    let parts = Object.entries(e.features);
    if (p.how === "onehot") parts = parts.filter(([, v]) => v === 1);
    if (p.how === "frequency") parts = parts.filter(([k]) => k.endsWith("__freq"));
    if (p.how === "level") parts = parts.filter(([k]) => k.endsWith("__level"));
    parts = parts.filter(([k, v]) => !k.endsWith("__missing") || v === 1).slice(0, 5);
    const label = (k) => k.endsWith("__freq") ? "how common:" : k.endsWith("__level") ? "typical outcome:" : k.endsWith("__missing") ? "was it empty?"
      : (k !== base && k.startsWith(base) ? k.slice(base.length) : k).replace(/^_+/, "").replace(/__/g, " · ").replace(/_/g, " ") || "value";
    const yesno = (k) => p.how === "onehot" || /__missing$/.test(k) || (x.stats[k] && x.stats[k].yesno && p.how === "split");
    const val = (k, v) => k.endsWith("__freq") ? `${pct(v)} of rows` : yesno(k) ? (v === 1 ? "yes" : "no") : fmt(v);
    const head = partsOnly ? [] : [el("span", { class: "chip old nostrike", text: asText(e.value).slice(0, 60) }), el("span", { class: "dc-arrow", text: "→" })];
    return el("div", { class: "fm-ex" }, ...head,
      parts.length ? parts.map(([k, v]) => el("span", { class: "fm-exv" }, el("span", { class: "muted", text: label(k) + " " }), el("b", { text: val(k, v) })))
        : el("span", { class: "muted small", text: "all zero (a rare kind, counted as other)" }));
  };
  const row = (p) => {
    const base = slugOf(p.column);
    return el("div", { class: "fmap-row" + (p.use === "left out" ? " out" : p.use === "target" ? " target" : "") },
      el("div", { class: "fm-col" }, el("b", { text: p.column }), el("span", { class: "muted small", text: p.use === "feature" ? HOW_WORDS[p.how] || p.how : p.use === "target" ? "what to predict" : "left out" })),
      el("span", { class: "fm-arrow", "aria-hidden": "true" }, p.use === "feature" ? "→" : p.use === "target" ? "◎" : "✕"),
      el("div", { class: "fm-out" }, p.use === "feature"
        ? el("div", {}, exampleOf(p), el("div", { class: "fchips" }, p.features.map((f) => featureChip(f, x.stats[f], base))))
        : el("span", { class: "fm-why", text: cap(p.why) })));
  };
  // The clearest example first: a cell holding two facts ('3 out of 4'), then counts, options, a few kinds.
  const demo = ["position_of", "counts_by", "options"].map((k) => used.find((p) => p.how === "split" && p.split_kind === k && p.example)).find(Boolean)
    || used.find((p) => p.how === "onehot" && p.example) || used.find((p) => p.example);
  return el("div", { class: "stack" },
    pageHead("Features", "Your columns turned into numbers a model can learn from. Every step is learned from the training rows only, and saved so it can be repeated on new data."),
    el("div", { class: "card fhero" },
      el("div", { class: "fhero-main" },
        el("div", { class: "eyebrow", text: x.target ? `Ready to predict ${x.target}` : "No outcome chosen yet" }),
        el("h2", { class: "fhero-line", text: `${n(x.plan.filter((p) => p.use !== "target").length)} columns became ${n(x.features)} features` }),
        el("div", { class: "facts" },
          x.test ? el("span", { class: "fact", text: `Learned from ${n(x.train)} training rows · ${n(x.test)} kept unseen for testing` })
            : el("span", { class: "fact", text: `Learned from all ${n(x.rows)} rows` }),
          !x.target ? el("button", { class: "link", text: "Choose what to predict", onclick: () => go("questions") }) : null)),
      el("div", { class: "fhero-nums" },
        el("div", {}, el("div", { class: "fhero-num", text: n(x.features) }), el("div", { class: "fhero-cap", text: "features" })),
        el("div", {}, el("div", { class: "fhero-num second", text: n(out.length) }), el("div", { class: "fhero-cap", text: "left out" })))),
    el("div", { class: "card explain" },
      el("div", { class: "card-head" }, el("h3", { text: "What is a feature?" })),
      el("div", { class: "pad" },
        el("p", { class: "prose", text: "A model can only learn from numbers. So each column of your file is turned into one or more columns of numbers: those are the features. A rule decides how, from what the column holds:" }),
        demo ? el("div", { class: "explain-flow" },
          el("div", { class: "ef-box" }, el("div", { class: "ef-k", text: `Your file · ${demo.column}` }), el("div", { class: "ef-v", text: asText(demo.example.value).slice(0, 40) })),
          el("span", { class: "ef-arrow", text: "→" }),
          el("div", { class: "ef-box rule" }, el("div", { class: "ef-k", text: "The rule" }), el("div", { class: "ef-v small", text: HOW_WORDS[demo.how] || demo.how })),
          el("span", { class: "ef-arrow", text: "→" }),
          el("div", { class: "ef-box out" }, el("div", { class: "ef-k", text: "Numbers for the model" }), exampleOf(demo, true))) : null,
        el("p", { class: "muted small", style: "margin-top:12px", text: "Below, every column with a real example from your data. Columns that would mislead a model (IDs, free text, personal details, or anything that gives the answer away) are left out, with the reason." }))),
    leakNotes.length ? el("div", { class: "alert warn" }, el("b", { text: "Left out because it gives the answer away" }),
      out.filter((p) => p.why.startsWith("likely leak")).map((p) => el("div", { style: "margin-top:4px" },
        el("b", { text: `${p.column}: ` }), p.why.replace(/^likely leak: /, "").replace(/\.$/, "") + "."))) : null,
    x.notes.filter((t) => !t.startsWith("Held out")).map((t) => el("div", { class: "alert warn", text: t })),
    el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", { text: "From your columns to features" }), el("span", { class: "muted small", text: "Point at a feature for its numbers" })),
      el("div", { class: "fmap" }, target ? row(target) : null, used.map(row), out.length ? el("div", { class: "sub-head pad0", text: "Left out, and why" }) : null, out.map(row))),
    el("details", { class: "card prose-card" }, el("summary", { text: `The feature table (first ${x.preview.rows.length} rows)` }),
      el("div", { class: "tablewrap" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", { text: "#" }), x.preview.columns.map((c) => el("th", { text: c })))),
        el("tbody", {}, x.preview.rows.map((r, i) => el("tr", {}, el("td", { class: "rownum", text: i + 1 }), r.map((v) => el("td", { class: "num", text: v === null ? "" : fmt(v) })))))))),
    el("details", { class: "card prose-card" }, el("summary", { text: "How this was done" }),
      el("ul", { class: "howto pad" },
        el("li", { text: "Each column becomes features by a rule from its type — never picked by looking at results." }),
        el("li", { text: "Anything learned (the middle value used to fill gaps, the list of kinds, how common each kind is) comes from the training rows only, so the test rows stay a fair test." }),
        el("li", { text: "IDs, row numbers, free text, personal details and the outcome itself never become features. A column that gives the answer away — on its own, or multiplied by another — is held out." }),
        el("li", { text: "Kinds rarer than 1% fold into “other”. A column that is often empty also gets a “was it empty?” feature, because missing can itself mean something." }))));
}

// ================================================================ 7. model (Part 5)

// The model's numbers said with an example from this data, so 'R squared' and 'MAE' are never left bare.
function plainModel(m, money) {
  const reg = m.task === "regression";
  const lines = [];
  if (reg) {
    const mid = m.sample && m.sample.actual.length ? m.sample.actual.slice().sort((a, b) => a - b)[Math.floor(m.sample.actual.length / 2)] : null;
    const miss = m.test.mae.value;
    lines.push(["Typical miss " + money(miss), mid != null ? `For a row whose real ${words(m.target)} is ${money(mid)}, the prediction is usually somewhere between ${money(Math.max(0, mid - miss))} and ${money(mid + miss)}. (Technical name: mean absolute error.)`
      : `On average the prediction is this far from the real value. (Technical name: mean absolute error.)`]);
    lines.push([`Explains ${pct(Math.max(0, m.test.r2.value))}`, `Of all the differences in ${words(m.target)} from one row to another, the model predicts this share. 0% means no better than always guessing the average (${money(m.baseline.mae)} miss); 100% would be perfect. (Technical name: R squared.)`]);
    const w20 = m.test.within20 == null ? null : typeof m.test.within20 === "number" ? m.test.within20 : m.test.within20.value;
    if (w20 != null) lines.push([`${pct(w20)} within 20%`, `This share of predictions landed within 20% of the real value.`]);
  } else {
    lines.push([`${pct(m.test.balanced_accuracy.value)} right`, `Counted fairly across the answers, so a rare answer counts as much as a common one. Guessing would score ${pct(m.baseline.balanced_accuracy)}. (Technical name: balanced accuracy.)`]);
  }
  return el("div", { class: "card plain-model" }, el("div", { class: "card-head" }, el("h3", { text: "What these numbers mean" }),
    el("span", { class: "muted small", text: "Measured on rows the model never saw" })),
    el("ul", { class: "pm-list" }, lines.map(([k, t]) => el("li", {}, el("b", { text: k }), el("span", { text: t })))));
}

function modelPage() {
  const d = S.data, m = d.model;
  if (d.features && !d.features.target) {
    return el("div", { class: "stack" }, pageHead("Model", "A model learns to predict your outcome from the features."),
      el("div", { class: "card empty-note" }, "Choose what to predict first, in ",
        el("button", { class: "link", text: "Your answers", onclick: () => go("questions") }), "."));
  }
  if (!m) {
    ANIMATE.view = null;
    { const w = waiting("modelled", "Training and testing models… already running in the background."); if (w) return w; }
    loadPart("modelled"); { const w = waiting("modelled", "Training and testing models… You can open other pages meanwhile."); if (w) return w; }
    return el("div", { class: "card empty-note", text: "Training and testing models… this can take a few minutes on a big file." });
  }
  if (m.error) return el("div", { class: "stack" }, pageHead("Model", ""), el("div", { class: "alert warn", text: m.error }));
  const reg = m.task === "regression", u = m.unit;
  const ci = (x, f) => x && x.ci && x.ci[0] !== null ? `95% interval ${f(x.ci[0])} – ${f(x.ci[1])}` : "";
  const money = (v) => fmtNum(v, u);
  const tiles = reg ? [
    ["Typical miss", money(m.test.mae.value), ci(m.test.mae, money), `guessing the average: ${money(m.baseline.mae)}`],
    m.test.pct ? ["Typical miss, in percent", pct(m.test.pct.value), ci(m.test.pct, pct), "half the predictions are closer than this"] : null,
    ["Differences it explains", pct(Math.max(0, m.test.r2.value)), ci(m.test.r2, (v) => pct(Math.max(0, v))), "R squared: 100% would be perfect"],
  ] : [
    ["Right, balanced across answers", pct(m.test.balanced_accuracy.value), ci(m.test.balanced_accuracy, pct), `guessing: ${pct(m.baseline.balanced_accuracy)}`],
    m.test.auc ? ["Ranking skill (AUC)", fmt(m.test.auc.value), ci(m.test.auc, fmt), "0.5 is a coin toss, 1 is perfect"] : null,
  ];
  // Regression: predicted against actual, on held-out rows. Classes: how many of each answer it got right.
  let quality;
  if (reg) {
    quality = scatter({ x: m.sample.actual, y: m.sample.predicted, labels: [`actual ${m.target}`, `predicted ${m.target}`] });
  } else {
    const per = {};
    m.sample.actual.forEach((a, i) => { const p = (per[a] ||= { n: 0, ok: 0 }); p.n++; p.ok += a === m.sample.predicted[i]; });
    quality = hbars(Object.entries(per).map(([k, v]) => ({ label: `actual “${yesNo(k)}”`, value: 100 * v.ok / v.n, n: v.n })),
      { unit: "%", max: 100, sort: false });
  }
  const best = m.candidates.filter((c) => !c.name.startsWith("baseline"));
  const cvItems = m.candidates.map((c) => ({ label: c.name.startsWith("baseline") ? "guess the average (no model)" : c.name, value: Math.abs(c.score), raw: c.name,
    extra: [[`${c.seconds}s`, "to test"]] }));
  return el("div", { class: "stack" },
    pageHead("Model", "A model learns your outcome from the features. It was chosen using the training rows only, then tested once on rows it had never seen."),
    el("div", { class: "card fhero" },
      el("div", { class: "fhero-main" },
        el("div", { class: "eyebrow", text: `Predicting ${m.target}` }),
        el("h2", { class: "fhero-line", text: m.headline }),
        el("div", { class: "facts" }, el("span", { class: "fact", text: `Chosen: ${m.chosen}` }),
          el("span", { class: "fact", text: `Trained on ${n(m.trained_on)} rows · tested on ${n(m.held_out)} unseen rows` }))),
      el("div", { class: "fhero-nums" },
        el("div", {}, el("div", { class: "fhero-num", text: reg ? money(m.test.mae.value) : pct(m.test.balanced_accuracy.value) }),
          el("div", { class: "fhero-cap", text: reg ? "typical miss" : "right" })))),
    plainModel(m, money),
    m.leak ? el("div", { class: "alert bad" }, el("b", { text: "Too good to be true. " }), cap(m.leak) + ". Check the Features step for a column that gives the answer away.") : null,
    !m.beats ? el("div", { class: "alert warn" }, el("b", { text: "Not clearly better than guessing. " }),
      "No model beat the simple guess in every test. The columns may not hold what drives this outcome — that is a finding too.") : null,
    el("div", { class: "grid-4 tiles3" }, tiles.filter(Boolean).map(([k, v, c, sub]) => el("div", { class: "card tile" },
      el("div", { class: "t-label", text: k }), el("div", { class: "t-value", text: v }), c ? el("div", { class: "t-sub", text: c }) : null,
      el("div", { class: "t-sub", text: sub })))),
    el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", { text: reg ? "Predicted against actual, on unseen rows" : "How often it is right, by answer" }),
        el("span", { class: "muted small", text: reg ? "Each dot is a row it never saw: on the diagonal is a perfect guess" : "On rows it never saw" })),
      el("div", { class: "pad" }, quality)),
    m.importance.length ? el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", { text: "What drives the predictions" }),
        el("span", { class: "muted small", text: "How much worse it gets when a column is scrambled" })),
      el("div", { class: "pad" }, hbars(m.importance.filter((i) => i.clear).map((i) => ({ label: i.column, value: 100 * i.share })), { unit: "%", max: 100 }),
        el("p", { class: "muted small", style: "margin-top:10px", text: "This says what the model relies on — not that changing it would change the outcome." }))) : null,
    el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", { text: "The models compared" }),
        el("span", { class: "muted small", text: reg ? "Typical miss in testing on training rows — lower is better" : "Score in testing on training rows — higher is better" })),
      el("div", { class: "pad" }, hbars(cvItems, { sort: false, highlight: (x) => x.raw === m.chosen, format: (v) => reg ? `misses by ${money(v)}` : `${pct(v)} right` }),
        el("p", { class: "muted small", style: "margin-top:10px", text: `Each was tested 5 times on the training rows only (${best.length} models and the simple guess). The best, highlighted, was then trained on all training rows and tested once on the unseen rows.` }))),
    m.twins && m.twins.without ? el("div", { class: "alert warn" }, el("b", { text: "Some unseen rows were not really unseen. " }),
      m.notes.find((t) => t.includes("identical twin"))) : null,
    m.notes.filter((t) => !t.startsWith("Likely leak") && !t.startsWith("The best model was not") && !t.includes("identical twin"))
      .map((t) => el("div", { class: "alert", style: "background:var(--surface-2)", text: t })),
    el("details", { class: "card prose-card" }, el("summary", { text: "How this was tested" }),
      el("ul", { class: "howto pad" },
        el("li", { text: "The rows were split before anything was learned: most for training, a part kept unseen. The unseen rows were used exactly once, at the very end." }),
        el("li", { text: "Several kinds of model were each tested 5 times on the training rows (each time learning on most and checking on the rest). The one with the best average was chosen." }),
        el("li", { text: "Every number on this page comes from rows the model never saw, with a 95% interval: the range the true value most likely falls in." }),
        el("li", { text: "If no model beats the simple guess clearly, that is said plainly. If a score looks too good, it is flagged as a likely leak." }))));
}

// ================================================================ 8. review

const LEVEL = { problem: ["bad", "Problem"], caution: ["warn", "Caution"], note: ["info", "Note"], pass: ["good", "Passed"] };
const RV_VERDICT = { "ready to use": ["good", "check"], "use with care": ["warn", "alert"], "don't use yet": ["bad", "x"] };

function chanceChart(c) {
  // Each dot: one tenth of the unseen rows. Across: the chance the model gave; up: how often it happened.
  const W = 300, H = 220, L = 38, B = 30, T = 8, R = 8;
  const X = (v) => L + (W - L - R) * v, Y = (v) => T + (H - T - B) * (1 - v);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart chance" });
  [0, 0.5, 1].forEach((t) => svg.append(
    el("line", { _svg: true, x1: L, x2: W - R, y1: Y(t), y2: Y(t), class: "grid" }),
    el("text", { _svg: true, x: L - 6, y: Y(t) + 4, class: "tick", "text-anchor": "end", text: pct(t) }),
    el("text", { _svg: true, x: X(t), y: H - 14, class: "tick", "text-anchor": "middle", text: pct(t) })));
  svg.append(el("line", { _svg: true, x1: X(0), y1: Y(0), x2: X(1), y2: Y(1), class: "line trend" }));
  c.said.forEach((s, i) => {
    const dot = el("circle", { _svg: true, cx: X(s).toFixed(1), cy: Y(c.seen[i]).toFixed(1), r: 5, class: "dot" });
    svg.append(hover(dot, () => [`${n(c.rows[i])} rows`, [[pct(s), "chance it gave"], [pct(c.seen[i]), `really “${yesNo(c.label)}”`]]]));
  });
  svg.append(el("text", { _svg: true, x: (W + L) / 2, y: H - 1, class: "tick", "text-anchor": "middle", text: "chance it gave →" }));
  return el("div", { class: "chance-wrap" }, svg,
    el("p", { class: "muted small", text: "On the line: its chances are right. Above it: it happens more often than it says. Below: less often." }));
}

function checkChart(c) {
  const x = c.numbers || {};
  if (c.id === "groups" && c.chart) {
    const skill = c.chart.how === "skill";
    const weak = new Set((x.weak || []).map((w) => w.group));
    return el("div", {}, el("div", { class: "muted small", style: "margin-bottom:8px",
      text: skill ? `Ranking skill by ${c.chart.column}: 100% perfect, 50% a coin toss`
        : `Typical miss by ${c.chart.column}, against how much values vary within each group (lower is better)` }),
      hbars(c.chart.groups.map((g) => ({ label: g.group, value: 100 * g.error, n: g.rows })),
        { unit: "%", max: skill ? 100 : null, highlight: (g) => weak.has(g.label) }));
  }
  if (c.id === "chances" && c.chart) return chanceChart(c.chart);
  if (c.id === "drift" && x.columns && c.level !== "pass") {
    return el("div", {}, el("div", { class: "muted small", style: "margin-bottom:8px", text: "How well each column alone tells unseen rows from training rows (50% = no difference)" }),
      hbars(x.columns.map((a) => ({ label: a.column, value: 100 * a.auc })), { unit: "%", max: 100, highlight: (a) => a.value >= 60 }));
  }
  if (c.id === "grows" && c.level !== "pass") {
    return hbars([{ label: "highest 10% of predictions", value: x.top }, { label: "the other 90%", value: x.rest }],
      { sort: false, highlight: (b) => b.label.startsWith("highest") });
  }
  return null;
}

function checkCard(c) {
  const [tone, word] = LEVEL[c.level];
  const chart = checkChart(c);
  return el("div", { class: `card rv-card rv-${tone}` },
    el("div", { class: "rv-head" }, el("span", { class: `rv-badge ${tone}`, text: word }), el("h3", { text: c.title })),
    el("p", { class: "rv-says", text: c.says }),
    chart ? el("div", { class: "rv-chart" }, chart) : null);
}

function reviewPage() {
  const d = S.data, r = d.review;
  const head = pageHead("Review", "A second pair of eyes on everything, before you trust the model.");
  if (d.features && !d.features.target) {
    return el("div", { class: "stack" }, head, el("div", { class: "card empty-note" }, "Choose what to predict first, in ",
      el("button", { class: "link", text: "Your answers", onclick: () => go("questions") }), "."));
  }
  if (!r) {
    ANIMATE.view = null;
    { const w = waiting("reviewed", "Checking the model… already running in the background."); if (w) return w; }
    loadPart("reviewed"); { const w = waiting("reviewed", "Checking the model… You can open other pages meanwhile."); if (w) return w; }
    return el("div", { class: "card empty-note", text: "Checking the model… on a big file this includes training it first." });
  }
  if (r.error) return el("div", { class: "stack" }, head, el("div", { class: "alert warn", text: r.error }));
  const [tone, ic] = RV_VERDICT[r.verdict];
  const count = (lv) => r.checks.filter((c) => c.level === lv).length;
  const flagged = r.checks.filter((c) => c.level === "problem" || c.level === "caution");
  const notes = r.checks.filter((c) => c.level === "note");
  const passed = r.checks.filter((c) => c.level === "pass");
  return el("div", { class: "stack" }, head,
    el("div", { class: `card rv-hero ${tone}` },
      el("span", { class: `rv-icon ${tone}` }, icon(ic, 30)),
      el("div", { class: "rv-main" }, el("div", { class: "eyebrow", text: `Predicting ${r.target}` }),
        el("h2", { class: "rv-verdict", text: cap(r.verdict) }),
        el("p", { class: "rv-line", text: r.headline })),
      el("div", { class: "rv-counts" }, ["problem", "caution", "note", "pass"].map((lv) =>
        el("div", { class: `rv-count ${LEVEL[lv][0]}` }, el("b", { text: String(count(lv)) }), el("span", { text: LEVEL[lv][1] }))))),
    flagged.length ? el("div", { class: "rv-grid" }, flagged.map(checkCard)) : null,
    notes.length ? el("div", { class: "rv-grid" }, notes.map(checkCard)) : null,
    el("details", { class: "card prose-card", open: !flagged.length },
      el("summary", { text: `Passed: ${passed.length} checks` }),
      el("ul", { class: "rv-passed" }, passed.map((c) => el("li", {}, el("span", { class: "rv-tick" }, icon("check", 14)),
        el("span", {}, el("b", { text: c.title + ". " }), c.says))))),
    el("details", { class: "card prose-card" }, el("summary", { text: "How the review works" }),
      el("ul", { class: "howto pad" },
        el("li", { text: "It only reads what the model already did: the training rows, and its one score on unseen rows. Nothing is re-tuned." }),
        el("li", { text: "Each check has a fixed bar, set before it was built. A problem needs clear evidence, not one unlucky number." }),
        el("li", { text: "Any problem: don't use yet. Any caution: use with care, and look at what it names. Otherwise: ready to use." }))));
}

// ================================================================ 9. report

const RP_KIND = { finding: "accent", model: "accent", drivers: "accent", caution: "warn", problem: "bad",
  "use with care": "warn", "don't use yet": "bad", "ready to use": "good", held: "muted", passed: "muted", open: "muted" };

// The saved report itself (charts and all), shown in place; it grows to its own height.
function reportFrame(html) {
  const frame = el("iframe", { class: "rp-frame", title: "The report", sandbox: "allow-same-origin" });
  frame.srcdoc = html;
  frame.style.cssText = "width:100%;border:0;min-height:600px;display:block";
  frame.addEventListener("load", () => {
    try {
      const doc = frame.contentDocument;
      // the content's own height: the page's scrollHeight is never less than the frame, so it only ever grew
      const fit = () => { frame.style.height = Math.ceil(doc.body.getBoundingClientRect().height) + 48 + "px"; };
      fit();
      new ResizeObserver(fit).observe(doc.body);          // opening a folded section makes it taller
    } catch (e) { /* keep the minimum height */ }
  });
  return frame;
}

function reportPage() {
  const d = S.data, r = d.report;
  const head = pageHead("Report", "Everything above in one document, in the order an analyst's report has. Every number comes from the steps before.");
  if (!r) {
    ANIMATE.view = null;
    { const w = waiting("report", "Writing the report… already running in the background."); if (w) return el("div", { class: "stack" }, head, w); }
    loadPart("report"); { const w = waiting("report", "Writing the report… You can open other pages meanwhile."); if (w) return el("div", { class: "stack" }, head, w); }
    return el("div", { class: "card empty-note", text: "Writing the report… on a big file this includes every step before it." });
  }
  const link = (name) => d.saved && d.saved.files.find((x) => x.name === name);
  const html = link("report.html"), md = link("report.md");
  const tone = r.verdict ? RV_VERDICT[r.verdict][0] : null;
  return el("div", { class: "stack" }, head,
    el("div", { class: "card rp-doc" },
      el("div", { class: "rp-top" },
        el("div", {}, r.html ? null : el("h2", { class: "rp-title", text: r.title }),
          r.verdict ? el("span", { class: `rv-badge ${tone}`, text: cap(r.verdict) }) : null),
        el("div", { class: "rp-actions" },
          html ? el("a", { class: "btn small", href: html.url + "&token=" + encodeURIComponent(window.TOKEN), target: "_blank", rel: "noopener" }, icon("download", 14), "report.html") : null,
          md ? el("a", { class: "btn secondary small", href: md.url + "&token=" + encodeURIComponent(window.TOKEN) }, icon("download", 14), "report.md") : null,
          !html ? el("button", { class: "btn", text: "Save the report", onclick: () => analyze(true) }) : null)),
      r.html ? reportFrame(r.html) : r.sections.map((sec) => el("section", { class: "rp-sec" }, el("h3", { text: sec.title }),
        el("ul", {}, sec.items.map((it) => el("li", { class: `rp-item ${RP_KIND[it.kind] || ""}` },
          ["caution", "problem"].includes(it.kind) ? el("span", { class: `rv-badge ${RP_KIND[it.kind]}`, text: cap(it.kind) }) : null,
          el("span", { text: it.text })))))),
      el("p", { class: "muted small", text: "Saved as report.html (opens in any browser, works offline, prints well) and report.md (plain text), next to the cleaned files." })));
}

// ================================================================ 10. download

function download() {
  const d = S.data, saved = d.saved;
  const files = [
    ["table.csv", "Cleaned table (CSV)", "Opens in Excel or Google Sheets.", "table"],
    ["table.parquet", "Cleaned table (Parquet)", "For analysis tools: keeps numbers, dates and yes/no exactly.", "table"],
    ["changes.csv", "Change log (CSV)", "Every cell that changed: before, after and why.", "list"],
    ["cleaning.json", "Cleaning record", "Everything that was done, asked and flagged.", "file"],
    ["intake.json", "Understanding record", "What was worked out about the file, and your answers.", "file"],
    ["exploration.json", "Findings record", "Every comparison run, with its numbers, checks, and why it was reported or held back.", "file"],
    ["features.parquet", "Feature table", "The numbers a model learns from, with the outcome and which rows are for training or testing.", "table"],
    ["recipe.json", "Feature recipe", "Everything learned from the training rows — repeats the same features on new data.", "file"],
    ["features.json", "Feature plan", "Each column: what it became, or why it was left out.", "file"],
    ["model.joblib", "The trained model", "Predicts new rows (with recipe.json), on this computer.", "file"],
    ["model.json", "Model report", "Every model compared, the scores on unseen rows, and what drives it.", "file"],
    ["predictions.csv", "Predictions on unseen rows", "Each held-out row: what happened and what the model said.", "table"],
    ["review.json", "Review", "Every check on the model, its verdict, and the numbers behind it.", "file"],
    ["report.html", "The report", "Everything in one document: opens in any browser, works offline, prints well.", "file"],
    ["report.md", "The report, plain text", "The same report as text.", "file"],
  ];
  return el("div", { class: "stack" },
    pageHead("Download", "The cleaned files are written into the project's output folder on this computer. Your original file is not touched."),
    saved ? el("div", { class: "alert good" }, "Saved in ", el("b", { text: saved.folder })) : null,
    el("div", { class: "card" }, files.map(([name, title, sub, ic]) => {
      const link = saved && saved.files.find((x) => x.name === name);
      return el("div", { class: "dl" }, el("span", { class: "ic" }, icon(ic, 18)),
        el("div", { class: "tx" }, el("div", { class: "t", text: title }), el("div", { class: "s", text: sub })),
        link ? el("a", { class: "btn secondary small", href: link.url + "&token=" + encodeURIComponent(window.TOKEN) }, icon("download", 14), "Download")
          : el("span", { class: "muted small", text: "Not created yet" }));
    })),
    el("div", { class: "next" },
      el("div", {}, el("div", { class: "t", text: saved ? "Files are ready" : "Create the cleaned files" }),
        el("div", { class: "s", text: saved ? "Download them above. Changed an answer since? Create them again." : "Uses your answers and decisions so far." })),
      el("div", { style: "display:flex;gap:10px" },
        el("button", { class: "btn secondary", text: "Save my answers", onclick: saveAnswersFile }),
        el("button", { class: "btn", text: saved ? "Create again" : "Create the files", onclick: () => analyze(true) }))));
}

// ================================================================ 6. feedback

// A small flag next to anything the person may want to comment on.
function flagBtn(about, context) {
  return el("button", { class: "flag", title: "Give feedback on this", "aria-label": `Give feedback on ${about.label}`,
    onclick: (e) => { e.preventDefault(); e.stopPropagation(); openFeedback(about, context); } },
    el("svg", { viewBox: "0 0 24 24", width: 15, height: 15, "aria-hidden": "true" },
      el("path", { _svg: true, d: "M4 5h16v11H8l-4 4V5z", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linejoin": "round" })));
}

let FB = null;     // the feedback being written: { about, context, verdict }
function openFeedback(about, context) {
  FB = { about, context, verdict: null };
  $("fbAbout").textContent = "About: " + about.label;
  $("fbText").value = "";
  document.querySelectorAll("#fbVerdicts button").forEach((b) => b.classList.remove("on"));
  $("fbSave").disabled = true;
  $("modal").hidden = false;
  setTimeout(() => $("fbVerdicts").querySelector("button").focus(), 0);
}
function closeFeedback() { $("modal").hidden = true; FB = null; }

async function saveFeedback() {
  if (!FB || !FB.verdict) return;
  const d = S.data;
  try {
    await api("/api/feedback", { file: { name: d.file.name, path: d.file.path, sha256: d.file.sha256 }, view: S.view,
      about: FB.about, verdict: FB.verdict, text: $("fbText").value, context: FB.context, answers: S.answers });
    closeFeedback();
    toast("Saved. Thank you — I'll go through it.");
    await loadFeedback();
    if (S.view === "feedback") render();
  } catch (err) { alert(err.error || String(err)); }
}

function toast(text) {
  const t = $("toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => { t.hidden = true; }, 2600);
}

async function loadFeedback() {
  if (!S.data) return;
  try { S.feedback = (await api("/api/feedback/list", { sha256: S.data.file.sha256 })).items; }
  catch { S.feedback = []; }
  $("stepFeedback").textContent = S.feedback.length ? plural(S.feedback.length, "note saved", "notes saved") : "Notes you saved";
}

const VERDICT = { right: ["Looks right", "good"], wrong: ["Something's wrong", "bad"], idea: ["Idea", "accent"] };

function feedback() {
  const items = (S.feedback || []).slice().reverse();
  return el("div", { class: "stack" },
    pageHead("Your feedback", "Everything you've noted about this file. It's saved on this computer, together with what the app showed you, so it can be checked and fixed.",
      el("button", { class: "btn", text: "Add feedback", onclick: () => openFeedback(generalAbout(), generalContext()) })),
    el("div", { class: "card" }, items.length ? items.map((f) => el("div", { class: "fbitem" },
      el("span", { class: `badge ${VERDICT[f.verdict][1]}`, text: VERDICT[f.verdict][0] }),
      el("div", {}, el("div", { class: "about", text: cap(f.about.label || f.about.kind) }),
        f.text ? el("div", { class: "text", text: f.text }) : null,
        el("div", { class: "meta", text: `${f.time.replace("T", " ")} · on the ${f.view || ""} step` })),
      el("button", { class: "btn secondary small", text: "Delete", onclick: async () => {
        if (!confirm("Delete this feedback?")) return;
        await api("/api/feedback/delete", { id: f.id }); await loadFeedback(); render();
      } }))) : el("div", { class: "empty-note", text: "Nothing yet. Use the speech-bubble buttons next to columns, fixes and notes, or the Feedback button at the top." })));
}

const generalAbout = () => ({ kind: "general", label: `the whole file (${S.view} step)` });
const generalContext = () => ({ view: S.view, table: S.data.table, health: S.data.health });

// ================================================================ wiring

document.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => S.data && go(b.dataset.view)));
$("home").addEventListener("click", goHome);
$("home").addEventListener("keydown", (e) => { if (e.key === "Enter") goHome(); });
$("changeFile").addEventListener("click", goHome);
$("drawerBack").addEventListener("click", closeDrawer);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeFeedback(); closeDrawer(); } });
$("fbGeneral").addEventListener("click", () => S.data && openFeedback(generalAbout(), generalContext()));
$("exportBtn").addEventListener("click", async () => { if (!S.data) return; await analyze(true); if (S.data && S.data.saved) go("download"); });
document.querySelectorAll("[data-theme-pick]").forEach((b) => b.addEventListener("click", () => setTheme(b.dataset.themePick, true)));
setTheme(document.documentElement.dataset.theme);
$("modalBack").addEventListener("click", closeFeedback);
$("fbCancel").addEventListener("click", closeFeedback);
$("fbSave").addEventListener("click", saveFeedback);
document.querySelectorAll("#fbVerdicts button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#fbVerdicts button").forEach((x) => x.classList.toggle("on", x === b));
  FB.verdict = b.dataset.v; $("fbSave").disabled = false;
  $("fbText").focus();
}));

async function uploadFile(file) {
  if (!file) return;
  busy(true, `Copying ${file.name} into the project's folder…`);
  try {
    const r = await api("/api/upload", file);
    busy(false);
    openFile({ name: r.name, path: r.path, size: r.size });
  } catch (err) { busy(false); alert(err.error || String(err)); }
}
$("upload").addEventListener("change", (e) => { uploadFile(e.target.files[0]); e.target.value = ""; });
const dz = $("dropzone");
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
dz.addEventListener("drop", (e) => uploadFile(e.dataTransfer.files[0]));
$("pathgo").addEventListener("click", () => {
  const p = $("pathbox").value.trim().replace(/^"|"$/g, "");
  if (p) openFile({ name: p.split(/[\\/]/).pop(), path: p, size: 0 });
});
$("pathbox").addEventListener("keydown", (e) => { if (e.key === "Enter") $("pathgo").click(); });

loadFiles();
