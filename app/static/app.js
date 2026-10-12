// Analyst Studio. Talks only to the local server it came from. Every value from a data file is put on the
// page as text (textContent), never as HTML.
"use strict";

const S = { file: null, sheet: "", answers: {}, data: null, view: "overview", groups: [], sampleTab: null,
            colFilter: "all", colSearch: "", onlyChanged: false };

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
  "spaces": (g) => `removed extra spaces in ${n(g.count)} values`,
  "same value, different case or spacing": (g) => `made ${n(g.count)} spellings consistent`,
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

function icon(name, size = 16) {
  const paths = {
    check: "M5 12l5 5L20 7", info: "M12 8h.01M11 12h1v5h1", alert: "M12 9v4m0 3h.01M10.3 3.9L2.5 18a2 2 0 001.7 3h15.6a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
    chevron: "M9 6l6 6-6 6", x: "M6 6l12 12M18 6L6 18", download: "M12 4v12m0 0l-4-4m4 4l4-4M4 20h16",
    file: "M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9l-6-6zm0 0v6h6", table: "M3 5h18v14H3zM3 10h18M9 5v14",
    list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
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

function busy(on, text) { $("busy").hidden = !on; if (text) $("busyText").textContent = text; }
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
  return el("span", { class: `typebadge t-${t.family}` }, el("span", { class: "dot" }), t.label);
}
function fmtNum(v, unit) {
  if (v === null || v === undefined) return "–";
  const s = Math.abs(v) >= 1e7 ? (v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " Cr"
    : Number(v).toLocaleString("en-IN", { maximumFractionDigits: Math.abs(v) < 10 ? 2 : 1 });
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

function bigChart(c) {
  const ch = c.chart;
  if (!ch) return null;
  const w = 520, h = 140, counts = ch.counts, max = Math.max(...counts) || 1, gap = 3;
  const bw = (w - gap * (counts.length - 1)) / counts.length;
  const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, "aria-hidden": "true" });
  counts.forEach((v, i) => {
    const bh = Math.max(1, (v / max) * (h - 4));
    const label = ch.kind === "range" ? `${fmtNum(ch.edges[i], c.unit)} – ${fmtNum(ch.edges[i + 1], c.unit)}: ${n(v)} rows` : `${ch.labels[i]}: ${n(v)} rows`;
    svg.append(el("rect", { _svg: true, x: i * (bw + gap), y: h - bh, width: bw, height: bh, rx: 2, fill: "var(--bar)" },
      el("title", { _svg: true, text: label })));
  });
  const left = ch.kind === "range" ? fmtNum(ch.edges[0], c.unit) : ch.labels[0];
  const right = ch.kind === "range" ? fmtNum(ch.edges[ch.edges.length - 1], c.unit) : ch.labels[ch.labels.length - 1];
  return el("div", { class: "chart-big" }, svg, el("div", { class: "axis" }, el("span", { text: left }), el("span", { text: right })),
    ch.outside ? el("div", { class: "muted small", text: `${n(ch.outside)} values far outside this range are left off the chart.` }) : null);
}

function valueBars(list) {
  const max = Math.max(...list.map((x) => x.count)) || 1;
  return el("div", { class: "bars" }, list.map((x) => el("div", { class: "barrow" },
    el("span", { class: "lab", title: String(x.value), text: String(x.value) }),
    el("span", { class: "track" }, el("span", { style: `width:${(100 * x.count / max).toFixed(1)}%` })),
    el("span", { class: "num", text: `${n(x.count)} · ${pct(x.share)}` }))));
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
  S.file = null; S.data = null;
  $("workspace").hidden = true; $("landing").hidden = false; $("appbarFile").hidden = true;
  loadFiles();
}

// ================================================================ the file

function openFile(f) {
  Object.assign(S, { file: f, sheet: "", answers: {}, data: null, view: "overview", colFilter: "all", colSearch: "", onlyChanged: false });
  $("landing").hidden = true; $("workspace").hidden = false; $("appbarFile").hidden = false;
  $("barName").textContent = f.name; $("barName").title = f.path;
  fill($("view"));
  analyze(false);
}

async function analyze(save) {
  $("error").hidden = true;
  busy(true, save ? "Writing the cleaned files…" : S.data ? "Updating with your answers…" : `Reading ${S.file.name}…`);
  try {
    S.data = await api("/api/analyze", { path: S.file.path, sheet: S.sheet, answers: S.answers, save });
    if (!S.sheet && S.data.file.sheet) S.sheet = S.data.file.sheet;
    await loadFeedback();
    render();
  } catch (err) { showError(err); }
  finally { busy(false); }
}

function setAnswer(id, value) {
  if (value === "" || value === null || value === undefined) delete S.answers[id]; else S.answers[id] = value;
}

function render() {
  const d = S.data;
  document.querySelectorAll(".step").forEach((b) => b.classList.toggle("on", b.dataset.view === S.view));
  $("stepColumns").textContent = `${d.columns.length} columns explained`;
  const answered = d.questions.filter((x) => x.id in S.answers || x.confirmed).length;
  $("stepQuestions").textContent = `${answered} of ${d.questions.length} answered`;
  const pending = d.decisions.filter((x) => !(x.id in S.answers)).length;
  const tidied = d.steps.some((s) => STEP[s.step] && s.done !== false);
  $("stepCleaning").textContent = pending ? `${pending} need${pending === 1 ? "s" : ""} your decision`
    : d.fixes.total ? `${n(d.fixes.total)} values fixed` : tidied ? "Table tidied" : "Nothing to fix";
  const views = { overview, columns, questions, cleaning, download, feedback };
  fill($("view"), views[S.view]());
}

function go(view) { S.view = view; render(); window.scrollTo({ top: 0 }); }

function pageHead(title, sub, ...right) {
  return el("div", { class: "page-head" }, el("div", {}, el("h2", { text: title }), sub ? el("p", { text: sub }) : null),
    right.length ? el("div", { style: "display:flex;gap:10px;align-items:center" }, right) : null);
}

// ================================================================ 1. overview

function formatName(f) {
  const sep = (f.dialect || {}).delimiter;
  if (f.format === "delimited") return sep === "," || sep === ";" ? "CSV file" : sep === "\t" ? "Tab-separated text file" : "Text file";
  return { xlsx: "Excel workbook", xls: "Excel workbook", json: "JSON file", jsonl: "JSON lines file", parquet: "Parquet file" }[f.format]
    || `${(f.format || "").toUpperCase()} file`;
}

function overview() {
  const d = S.data, t = d.table, f = d.file, h = d.health;
  const grain = (t.grain || "").startsWith("one row per") ? `Each row is ${t.grain.replace("one row per", "one").trim()}.`
    : "No single column tells the rows apart.";
  const [kindTitle, kindText] = KIND[t.kind] || ["A table", ""];
  const dl = f.dialect || {};
  const sep = { ",": "commas", ";": "semicolons", "\t": "tabs", "|": "bars ( | )" }[dl.delimiter] || `“${dl.delimiter}”`;
  const facts = [
    el("span", { class: "fact" }, icon("file", 13), `${formatName(f)}${f.size ? " · " + sizeText(f.size) : ""}`),
    f.sheets && f.sheets.length > 1 ? el("span", { class: "fact" }, "Sheet",
      el("select", { onchange: (e) => { S.sheet = e.target.value; S.answers = {}; analyze(false); } },
        f.sheets.map((s) => el("option", { value: s, selected: s === f.sheet, text: s })))) : f.sheet ? el("span", { class: "fact", text: `Sheet “${f.sheet}”` }) : null,
    dl.delimiter ? el("span", { class: "fact", text: `Values separated by ${sep}` }) : null,
    t.key && t.key.length ? el("span", { class: "fact", text: `Rows told apart by ${t.key.map(q).join(" + ")}` }) : null,
    d.reading.rows_read !== t.rows ? el("span", { class: "fact", text: `${n(d.reading.rows_read)} rows in the file → ${n(t.rows)} after cleaning` }) : null,
  ];
  const notes = noticed(d);
  const order = { attn: 0, info: 1, done: 2 };
  notes.sort((a, b) => order[a[0]] - order[b[0]]);
  const attn = notes.filter((x) => x[0] === "attn").length;
  const metric = (k, v, s, meter) => el("div", { class: "card metric" }, el("div", { class: "k", text: k }), el("div", { class: "v", text: v }),
    el("div", { class: "s", text: s }), meter);
  return el("div", { class: "stack" },
    el("div", { class: "card summary" },
      el("div", { class: "big", text: `${n(t.rows)} rows · ${n(t.columns)} columns` }),
      el("div", { class: "sentence", text: `${grain} ${kindTitle}: ${kindText.charAt(0).toLowerCase() + kindText.slice(1)}` }),
      t.time_column ? el("div", { class: "sub", text: `Time runs along ${q(t.time_column)}${t.frequency ? `, one step ${STEP_FREQ[t.frequency] || t.frequency}` : ""}.` }) : null,
      el("div", { class: "facts" }, facts)),
    el("div", { class: "grid-4" },
      metric("Complete", pct(h.complete), h.missing_cells ? `${n(h.missing_cells)} empty cells` : "No empty cells",
        el("div", { class: "meter" + (h.complete < 0.95 ? " warn" : "") }, el("span", { style: `width:${(h.complete * 100).toFixed(1)}%` }))),
      metric("Columns with gaps", n(h.columns_with_missing), h.columns_with_missing ? `of ${n(t.columns)} have empty cells` : "Every column is filled"),
      metric("Duplicate rows", n(t.duplicates), t.duplicates ? "exact copies of other rows" : "None"),
      metric("Personal info", n(h.personal.length), h.personal.length ? h.personal.join(", ") : "None found")),
    el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", { text: "What I noticed" }),
        attn ? el("span", { class: "badge warn", text: `${attn} need${attn === 1 ? "s" : ""} a look` }) : el("span", { class: "badge good", text: "Nothing needs a look" })),
      notes.length ? el("ul", { class: "notes" }, notes.map(([kind, text]) => el("li", { class: `note ${kind}` },
        el("span", { class: "ic" }, icon(kind === "attn" ? "alert" : kind === "done" ? "check" : "info", 14)),
        el("span", { class: "tx", text }),
        flagBtn({ kind: "note", label: `the note “${text.slice(0, 80)}${text.length > 80 ? "…" : ""}”` }, { text })))) : el("div", { class: "empty-note", text: "Nothing unusual: the file reads cleanly." })),
    el("div", { class: "next" },
      el("div", {}, el("div", { class: "t", text: "Next: a few quick questions" }),
        el("div", { class: "s", text: "Your goal decides what matters. The data can't tell me that, so I ask." })),
      el("div", { style: "display:flex;gap:10px" },
        el("button", { class: "btn secondary", text: "See the columns", onclick: () => go("columns") }),
        el("button", { class: "btn", text: "Answer the questions", onclick: () => go("questions") }))));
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
    c.chart ? el("div", { class: "sect" }, el("h4", { text: c.chart.kind === "time" ? "Rows over time" : "How the values are spread" }), bigChart(c)) : null,
    p.most_common && p.most_common.length && t.family !== "id" && !c.masked ? el("div", { class: "sect" },
      el("h4", { text: p.distinct > 5 ? `Most common (top 5 of ${n(p.distinct)})` : "Values" }), valueBars(p.most_common)) : null,
    p.note ? el("div", { class: "sect" }, el("h4", { text: "Good to know" }), el("p", { text: cap(p.note) + "." })) : null,
    flagText.length ? el("div", { class: "sect" }, el("h4", { text: "Notes" }), el("ul", { class: "notes", style: "padding:0" },
      flagText.map((tx) => el("li", { class: "note info", style: "padding:8px 0" }, el("span", { class: "ic" }, icon("info", 13)), el("span", { class: "tx", text: tx }))))) : null,
    c.why ? el("details", { class: "tech" }, el("summary", { text: `Why I think this is “${t.label}”` }), el("div", { class: "tx", text: cap(c.why) })) : null);
  $("drawer").hidden = false;
}
function closeDrawer() { $("drawer").hidden = true; }

// ================================================================ 3. questions

const GROUP_OF = (id) => ["goal", "analysis_type", "target"].includes(id) ? 0
  : ["grain", "population", "pii", "last_period"].includes(id) ? 1 : 2;

function questions() {
  const d = S.data, qs = d.questions;
  const groups = [["Your goal", []], ["About the data", []], ["Please confirm what I found", []]];
  qs.forEach((x) => groups[GROUP_OF(x.id)][1].push(x));
  const answered = qs.filter((x) => x.id in S.answers || x.confirmed).length;
  return el("div", {},
    pageHead("Your answers", "Only what the data can't tell me. A suggested answer is already picked: change anything that's wrong, then press Update.",
      el("div", { class: "progress" }, el("div", { class: "meter" }, el("span", { style: `width:${qs.length ? (100 * answered / qs.length).toFixed(0) : 100}%` })),
        el("span", { class: "muted small", text: `${answered} of ${qs.length}` }))),
    groups.filter(([, list]) => list.length).map(([title, list]) => el("div", { class: "qgroup" },
      el("h3", { text: title }), el("div", { class: "card" }, list.map(questionBlock)))),
    el("div", { class: "sticky-actions" },
      el("span", { class: "muted small", text: "Some answers change what is asked next — for example a 'Predict' goal asks which column to predict." }),
      el("button", { class: "btn secondary", text: "Save answers to a file", onclick: saveAnswersFile }),
      el("button", { class: "btn", text: "Update", onclick: () => analyze(false) })));
}

const OPTION_WORDS = { yes: "Yes", no: "No", "not sure": "Not sure", all: "All of it", sample: "A sample of it", keep: "Keep as is",
  mask: "Replace with codes", "leave out": "Leave out", none: "None of these", "day first": "Day first (03-04 = 3 April)",
  "month first": "Month first (03-04 = 4 March)", categories: "Categories", "ordered categories": "Ordered categories",
  "counts or amounts": "Real counts or amounts", "nothing happened": "Nothing happened then", "data lost": "Data was lost" };
const prettyOption = (o) => OPTION_WORDS[o] || String(o);

function questionBlock(x) {
  const current = S.answers[x.id] ?? x.answer ?? "";
  const mark = x.id in S.answers ? el("span", { class: "badge accent", text: "changed" })
    : x.confirmed ? el("span", { class: "badge good", text: "answered" }) : el("span", { class: "badge", text: "suggested" });
  let control;
  const pick = (value, node) => {
    setAnswer(x.id, value);
    node.parentNode.querySelectorAll(".choice").forEach((b) => b.classList.remove("on"));
    node.classList.add("on");
  };
  if (!x.options || !x.options.length) {
    control = el("input", { type: "text", value: current,
      placeholder: x.id === "goal" ? "e.g. Why did sales drop in the South last quarter?" : "Type your answer",
      onchange: (e) => setAnswer(x.id, e.target.value.trim()) });
  } else if (x.options.length <= 7) {
    control = el("div", { class: "choices" }, x.options.map((o) => {
      const label = x.id === "analysis_type" && GOAL_TYPES[o] ? GOAL_TYPES[o] : null;
      return el("button", { class: "choice" + (String(o) === String(current) ? " on" : ""), onclick: (e) => pick(o, e.currentTarget) },
        label ? label[0] : prettyOption(o), label ? el("small", { text: label[1] }) : null);
    }));
  } else {
    control = el("select", { onchange: (e) => setAnswer(x.id, e.target.value) },
      x.options.map((o) => el("option", { value: o, selected: String(o) === String(current), text: prettyOption(o) })));
  }
  const plain = { analysis_type: ["What kind of answer are you looking for?", "My suggestion is picked from the words in your goal."] }[x.id];
  return el("div", { class: "q" }, el("div", { class: "qt" }, el("span", { text: plain ? plain[0] : x.question }),
    el("span", { style: "display:flex;gap:6px;align-items:center" }, mark,
      flagBtn({ kind: "question", id: x.id, label: `the question “${plain ? plain[0] : x.question}”` }, { question: x.question, suggested: x.answer, answer: S.answers[x.id] ?? null }))),
    el("div", { class: "qw", text: plain ? plain[1] : cap(x.why) }), control);
}

function saveAnswersFile() {
  const blob = new Blob([JSON.stringify(S.answers, null, 2)], { type: "application/json" });
  const a = el("a", { href: URL.createObjectURL(blob), download: "answers.json" });
  document.body.append(a); a.click(); a.remove();
}

// ================================================================ 4. cleaning

function cleaning() {
  const d = S.data;
  const auto = d.fixes.groups.filter((g) => !g.rule.includes("(confirmed)"));
  const autoCount = auto.reduce((s, g) => s + g.count, 0);
  const pending = d.decisions.filter((x) => !(x.id in S.answers));
  const item = (num, a, b) => el("div", { class: "item" }, el("span", { class: "n", text: num }), el("span", { class: "l" }, a, el("br"), b));
  const banner = el("div", { class: "card banner" },
    item(n(autoCount), "values fixed", "automatically"), el("div", { class: "sep" }),
    item(n(d.decisions.length), "fixes wait for", "your decision"), el("div", { class: "sep" }),
    item(n(d.flags.length), "values flagged", "to look at"), el("div", { class: "sep" }),
    item(`${n(d.reading.rows_read)} → ${n(d.table.rows)}`, "rows before", "and after"));

  const decisions = d.decisions.length ? el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "Needs your decision" }),
      el("span", { class: "muted small", text: "Nothing here changes unless you say yes." })),
    d.decisions.map((x) => {
      const cur = S.answers[x.id];                 // nothing highlighted until the person decides
      const yes = el("button", { class: "yes" + (cur === "yes" ? " on" : ""), text: "Yes, fix it" });
      const no = el("button", { class: "no" + (cur === "no" ? " on" : ""), text: "No, leave it" });
      yes.onclick = () => { setAnswer(x.id, "yes"); yes.classList.add("on"); no.classList.remove("on"); };
      no.onclick = () => { setAnswer(x.id, "no"); no.classList.add("on"); yes.classList.remove("on"); };
      return el("div", { class: "decision" },
        el("div", { class: "dt", style: "display:flex;gap:8px;justify-content:space-between" }, el("span", { text: x.question }),
          flagBtn({ kind: "decision", id: x.id, label: `the proposed fix “${x.question}”` }, { question: x.question, why: x.why, answer: S.answers[x.id] ?? null })),
        el("div", { class: "dw", text: "Why: " + x.why }), el("div", { class: "yesno" }, yes, no));
    }),
    el("div", { style: "padding:14px 22px;border-top:1px solid var(--line-2);display:flex;justify-content:flex-end;gap:12px;align-items:center" },
      pending.length ? el("span", { class: "muted small", text: `${pending.length} not answered yet — left unchanged` }) : null,
      el("button", { class: "btn", text: "Apply my decisions", onclick: () => analyze(false) }))) : null;

  const fixes = el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "What was fixed" }),
      el("span", { class: "muted small", text: "Open a line to see examples." })),
    d.fixes.groups.length ? d.fixes.groups.map((g) => el("details", { class: "fix" },
      el("summary", {}, el("span", { class: "ic" }, icon("check", 14)),
        el("span", { class: "what" }, el("b", { text: g.column }), " — ", RULE[g.rule] ? RULE[g.rule](g) : `${g.rule} (${n(g.count)})`),
        el("span", { style: "display:flex;gap:6px;align-items:center" }, el("span", { class: "badge", text: n(g.count) }),
          flagBtn({ kind: "fix", id: `${g.column}|${g.rule}`, label: `the fix on “${g.column}”: ${RULE[g.rule] ? RULE[g.rule](g) : g.rule}` }, { group: g })),
        el("span", { class: "chev" }, icon("chevron", 16))),
      el("div", { class: "examples" },
        g.mapping ? el("div", { class: "muted small", style: "padding:6px 0", text: "Each spelling always becomes the same value:" }) : null,
        g.examples.map((e) => el("div", { class: "ex" },
          el("span", { class: "b", text: e.before === "" ? "(empty)" : e.before }), el("span", { class: "arrow", text: "→" }),
          el("span", { class: "a", text: e.after === "" ? "(empty)" : e.after }),
          el("span", { class: "r", text: e.row ? `row ${n(e.row)}` : "" })))))) : el("div", { class: "empty-note", text: "Nothing needed fixing." }));

  const shapeSteps = d.steps.filter((s) => STEP[s.step]);
  const shape = shapeSteps.length ? el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "Changes to the table itself" })),
    el("ul", { class: "notes" }, shapeSteps.map((s) => el("li", { class: `note ${s.done === false ? "info" : "done"}` },
      el("span", { class: "ic" }, icon(s.done === false ? "info" : "check", 14)), el("span", { class: "tx", text: STEP[s.step](s) }))))) : null;

  const flags = d.flags.length ? el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "Flagged for a look (not changed)" })),
    el("div", { class: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Row", "Column", "Why"].map((h) => el("th", { text: h })))),
      el("tbody", {}, d.flags.slice(0, 300).map((x) => el("tr", {}, el("td", { class: "rownum", text: n(x.row + 1) }),
        el("td", { text: x.column }), el("td", { text: cap(x.evidence) }))))))) : null;

  const unclear = d.unclear.length ? el("div", { class: "alert warn" }, el("b", { text: "Couldn't tell which value is wrong: " }),
    d.unclear.map((u) => `row ${u.row}, ${u.column}`).join("; "), ". These are left as they are.") : null;

  return el("div", { class: "stack" },
    pageHead("Cleaning", "Your original file is never changed. Every fix is listed, and anything that needs judgement waits for your OK."),
    banner, decisions, unclear, fixes, shape, flags, tablePreview());
}

function tablePreview() {
  const d = S.data, prev = d.preview;
  const changedRows = new Set(Object.keys(d.changed).map(Number));
  const rows = prev.rows.map((r, i) => [i, r]).filter(([i]) => !S.onlyChanged || changedRows.has(i));
  const toggle = el("label", { class: "toggle" }, el("input", { type: "checkbox", checked: S.onlyChanged,
    onchange: (e) => { S.onlyChanged = e.target.checked; render(); } }), "Only rows that changed");
  return el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: "The cleaned table" }),
      el("div", { style: "display:flex;gap:16px;align-items:center;flex-wrap:wrap" },
        el("span", { class: "muted small", text: `First ${n(prev.rows.length)} of ${n(prev.total)} rows · yellow = changed (hover for the old value)` }), toggle)),
    rows.length ? el("div", { class: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", { text: "#" }), prev.columns.map((h) => el("th", { text: h })))),
      el("tbody", {}, rows.map(([i, r]) => el("tr", {}, el("td", { class: "rownum", text: i + 1 }), r.map((v, j) => {
        const ch = (d.changed[String(i)] || {})[prev.columns[j]];
        return el("td", { class: (ch ? "changed " : "") + (/^-?[\d.,]+$/.test(v) ? "num" : ""), title: ch ? `Was “${ch[0] || "(empty)"}”` : v, text: v });
      })))))) : el("div", { class: "empty-note", text: "No changed rows among the rows shown." }));
}

// ================================================================ 5. download

function download() {
  const d = S.data, saved = d.saved;
  const files = [
    ["table.csv", "Cleaned table (CSV)", "Opens in Excel or Google Sheets.", "table"],
    ["table.parquet", "Cleaned table (Parquet)", "For analysis tools: keeps numbers, dates and yes/no exactly.", "table"],
    ["changes.csv", "Change log (CSV)", "Every cell that changed: before, after and why.", "list"],
    ["cleaning.json", "Cleaning record", "Everything that was done, asked and flagged.", "file"],
    ["intake.json", "Understanding record", "What was worked out about the file, and your answers.", "file"],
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
