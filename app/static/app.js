// Analyst Studio: talks only to the local server (same address it came from).
// Every value from a data file is put on the page as text, never as HTML.
"use strict";

const S = { file: null, sheet: "", answers: {}, tab: "understand", understand: null, clean: null };

// ---------------------------------------------------------------- small helpers

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    n.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return n;
}
const $ = (id) => document.getElementById(id);
const fill = (n, ...kids) => n.replaceChildren(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
const fmtSize = (b) => b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : b > 1e3 ? (b / 1e3).toFixed(0) + " KB" : b + " B";
const fmtNum = (v) => typeof v === "number" ? (Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 4 })) : (v ?? "");
const pct = (a, b) => b ? Math.round(100 * a / b) + "%" : "0%";

async function api(path, body) {
  const opts = { headers: { "X-Token": window.TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    if (body instanceof File) {
      opts.body = body;
      opts.headers["X-File-Name"] = encodeURIComponent(body.name);
    } else {
      opts.body = JSON.stringify(body);
      opts.headers["Content-Type"] = "application/json";
    }
  }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({ error: `The server answered ${r.status}` }));
  if (!r.ok || data.error) throw data;
  return data;
}

function busy(on, text) {
  $("busy").hidden = !on;
  if (text) $("busytext").textContent = text;
}

function showError(err) {
  const box = $("error");
  fill(box, el("div", { text: err.error || String(err) }),
    err.trace ? el("details", {}, el("summary", { text: "Details" }), el("pre", { text: err.trace })) : null);
  box.hidden = false;
}

function table(headers, rows, opts = {}) {
  const head = el("tr", {}, headers.map((h) => el("th", { text: h })));
  const body = rows.map((r, i) => el("tr", {}, r.map((c, j) => {
    if (c instanceof Node) return el("td", {}, c);
    const cls = [typeof c === "number" ? "num" : "", opts.cellClass ? opts.cellClass(i, j) : ""].join(" ").trim();
    return el("td", { class: cls || null, title: opts.cellTitle ? opts.cellTitle(i, j) : null, text: fmtNum(c) });
  })));
  return el("div", { class: "tablewrap" + (opts.preview ? " preview" : "") },
    el("table", {}, el("thead", {}, head), el("tbody", {}, body)));
}

const stat = (k, v, s) => el("div", { class: "stat" }, el("div", { class: "k", text: k }),
  el("div", { class: "v", text: v }), s ? el("div", { class: "s", text: s }) : null);
const title = (t) => el("div", { class: "section-title", text: t });

// ---------------------------------------------------------------- files

async function loadFiles(select) {
  const data = await api("/api/files");
  const box = $("groups");
  box.replaceChildren();
  for (const g of data.groups) {
    const d = el("details", { class: "group", open: g.title !== "Real data" },
      el("summary", {}, el("span", { text: g.title }), el("span", { class: "count", text: g.files.length })));
    if (!g.files.length) d.append(el("div", { class: "muted small pad", text: "Nothing here yet" }));
    for (const f of g.files) {
      const item = el("div", { class: "fileitem", "data-path": f.path, title: f.path, onclick: () => openFile(f) },
        el("div", { class: "n", text: f.name }),
        el("div", { class: "h", text: (f.hint ? f.hint + " · " : "") + fmtSize(f.size) }));
      d.append(item);
    }
    box.append(d);
  }
  if (select) markActive(select);
}

function markActive(path) {
  document.querySelectorAll(".fileitem").forEach((n) => n.classList.toggle("active", n.dataset.path === path));
}

function openFile(f) {
  S.file = f; S.sheet = ""; S.answers = {}; S.understand = null; S.clean = null;
  markActive(f.path);
  $("empty").hidden = true; $("work").hidden = false; $("error").hidden = true;
  $("fname").textContent = f.name;
  $("fpath").textContent = f.path;
  $("fhint").hidden = !f.hint;
  $("fhint").textContent = f.hint ? "What this test file hides: " + f.hint : "";
  $("sheetlabel").hidden = true;
  $("tab-clean").replaceChildren();
  updateAnswerPill();
  switchTab("understand");
  runUnderstand(false);
}

// ---------------------------------------------------------------- answers

function setAnswer(id, value) {
  if (value === "" || value === null) delete S.answers[id]; else S.answers[id] = value;
  updateAnswerPill();
}
function updateAnswerPill() {
  const n = Object.keys(S.answers).length;
  $("answerpill").textContent = n === 1 ? "1 answer" : `${n} answers`;
}

function questionCard(q, onChange) {
  const current = S.answers[q.id] ?? q.answer ?? "";
  const tag = q.confirmed ? el("span", { class: "chip good tag", text: "your answer" })
    : el("span", { class: "chip tag", text: "suggestion" });
  let control;
  if (!q.options || !q.options.length) {
    control = el("input", { type: "text", value: current, placeholder: q.id === "goal" ? "e.g. Why did sales drop in the South?" : "",
      onchange: (e) => onChange(q.id, e.target.value.trim()) });
  } else if (q.options.length <= 6) {
    control = el("div", { class: "pills" }, q.options.map((o) => el("button", {
      class: "pill" + (String(o) === String(current) ? " on" : ""), text: o,
      onclick: (e) => {
        e.target.parentNode.querySelectorAll(".pill").forEach((p) => p.classList.remove("on"));
        e.target.classList.add("on");
        onChange(q.id, o);
      },
    })));
  } else {
    control = el("select", { onchange: (e) => onChange(q.id, e.target.value) },
      q.options.map((o) => el("option", { value: o, selected: String(o) === String(current), text: o })));
  }
  return el("div", { class: "q" }, el("div", { class: "text" }, q.question, tag),
    el("div", { class: "why", text: "Why: " + q.why }), control);
}

// ---------------------------------------------------------------- Part 1

async function runUnderstand(save) {
  $("error").hidden = true;
  busy(true, save ? "Saving the intake record…" : "Reading the file and working out what it is… (big files take a while)");
  try {
    S.understand = await api("/api/understand", { path: S.file.path, sheet: S.sheet, answers: S.answers, save });
    renderUnderstand();
  } catch (err) { showError(err); } finally { busy(false); }
}

function renderUnderstand() {
  const d = S.understand, f = d.file, r = d.reading, ds = d.dataset;
  const sheets = r.sheets || [];
  $("sheetlabel").hidden = sheets.length < 2;
  if (sheets.length > 1) {
    $("sheet").replaceChildren(...sheets.map((s) => el("option", { value: s, selected: s === f.sheet, text: s })));
  }
  const dl = f.dialect || {};
  const fileFacts = [f.format, f.encoding, dl.delimiter ? `separator "${dl.delimiter === "\t" ? "tab" : dl.delimiter}"` : null,
    dl.decimal && dl.decimal !== "." ? `decimal "${dl.decimal}"` : null, dl.thousands ? `thousands "${dl.thousands}"` : null]
    .filter(Boolean).join(" · ");
  const strong = (ds.target_candidates || []).map((t) => t.column);
  const targetNote = d.person.target ? `target: ${d.person.target}` : strong.length ? `possible target: ${strong.join(", ")}` : null;

  const body = $("tab-understand");
  fill(body,
    d.saved ? el("div", { class: "saved" }, "Intake record saved: ", d.saved) : null,
    el("div", { class: "stats" },
      stat("File", fileFacts || f.format, f.sheet ? `sheet "${f.sheet}"` : null),
      stat("Table", `${fmtNum(ds.n_rows)} rows × ${ds.n_columns} columns`,
        `header on line ${r.header_row ?? "-"}${r.footer_lines ? `, ${r.footer_lines} footer lines left out` : ""}`),
      stat("One row is", ds.grain || "-", ds.key && ds.key.length ? `key: ${ds.key.join(" + ")}` : "no key column"),
      stat("Kind of data", (ds.kind || "-").replaceAll("_", " "), ds.frequency ? `steps: ${ds.frequency}` : null),
      stat("Question type", d.person.analysis_type, targetNote)),
    d.person.causal_warning ? el("div", { class: "hint" }, d.person.causal_warning) : null,
    d.warnings.length ? el("div", {}, title("Warnings"), el("div", { class: "chips" },
      d.warnings.map((w) => el("span", { class: "chip warn", title: w.where, text: `${w.flag.replaceAll("_", " ")} · ${w.where}` })))) : null,
    el("div", { class: "grid2" },
      el("div", {},
        title(`Columns (${d.columns.length})`),
        table(["Column", "Stored as", "Means", "Missing", "Distinct", "Flags", "Why"], d.columns.map((c) => [
          c.name, c.storage,
          el("span", {}, c.meaning || "-", c.meaning_from === "person" ? el("span", { class: "chip good tag", text: "you said" }) : null),
          c.n_missing ? `${fmtNum(c.n_missing)} (${pct(c.n_missing, c.n_values)})` : "0",
          c.n_distinct, c.flags.length ? c.flags.join(", ") : "",
          el("div", { class: "why" }, c.meaning_evidence || "", c.evidence && c.evidence[0] ? el("div", { text: c.evidence[0] }) : null),
        ])),
        ds.functional_dependencies && ds.functional_dependencies.length ? el("div", {}, title("Facts that belong to an entity"),
          el("ul", { class: "list" }, ds.functional_dependencies.map((fd) => el("li", { text: `${fd.from.join(" + ")} decides ${fd.to}` })))) : null,
        title(`The file as read (first ${d.preview.rows.length} of ${fmtNum(d.preview.total)} rows)`),
        table(d.preview.columns, d.preview.rows, { preview: true })),
      el("div", {},
        title("Questions the data can't answer"),
        el("div", {}, d.questions.map((q) => questionCard(q, setAnswer))),
        el("div", { class: "actions", style: "margin-top:12px" },
          el("button", { class: "btn", text: "Re-run with my answers", onclick: () => runUnderstand(false) }),
          el("button", { class: "btn ghost", text: "Save intake record", onclick: () => runUnderstand(true) })),
        el("div", { class: "muted small", text: "Answers change what is asked next (a 'predictive' goal asks for a target; a 'no' to an order asks for the right one). Re-run to see." }))));
}

// ---------------------------------------------------------------- Part 2

async function runClean(save) {
  $("error").hidden = true;
  busy(true, save ? "Cleaning and writing the files…" : "Cleaning… (Part 1 runs first; big files take a while)");
  try {
    S.clean = await api("/api/clean", { path: S.file.path, sheet: S.sheet, answers: S.answers, save });
    renderClean();
  } catch (err) { showError(err); } finally { busy(false); }
}

const STEP_NAMES = { sections: "Group rows → column", empty_columns: "Empty columns", names: "Column names",
  duplicates: "Duplicate rows", reshape: "Wide → long", types: "Kept as text", personal: "Personal data",
  outliers: "Heavy-tailed column", unclear_conflicts: "Unclear conflicts" };

function renderClean() {
  const d = S.clean;
  const body = $("tab-clean");
  const typeRows = d.columns.map((c) => [c.name, Array.isArray(c.from) ? c.from.join(", ") : (c.from ?? "(made by cleaning)"),
    c.type || "-", c.unit || "", c.missing,
    c.mapping ? c.mapping.map(([t, v]) => `${t} → ${v}`).join(", ") : ""]);
  const prev = d.preview;
  const shape = d.steps.filter((x) => x.step !== "suspicious");
  const changeRows = d.changes.shown;
  const columns = [...new Set(changeRows.map((x) => x.column))];
  const rules = [...new Set(changeRows.map((x) => x.rule))];

  const filterBox = el("input", { type: "text", placeholder: "Search before / after…", oninput: () => drawChanges() });
  const colSel = el("select", { onchange: () => drawChanges() }, el("option", { value: "", text: "All columns" }),
    columns.map((c) => el("option", { value: c, text: c })));
  const ruleSel = el("select", { onchange: () => drawChanges() }, el("option", { value: "", text: "All reasons" }),
    rules.map((r) => el("option", { value: r, text: r })));
  const changesHolder = el("div");
  function drawChanges() {
    const q = filterBox.value.toLowerCase();
    const rows = changeRows.filter((x) => (!colSel.value || x.column === colSel.value) && (!ruleSel.value || x.rule === ruleSel.value)
      && (!q || String(x.before).toLowerCase().includes(q) || String(x.after).toLowerCase().includes(q)));
    fill(changesHolder, table(["File row", "Column", "Before", "After", "Why"],
      rows.slice(0, 1000).map((x) => [x.origin + 1, x.column, String(x.before ?? "empty"), String(x.after ?? "empty"), x.rule])),
      rows.length > 1000 ? el("div", { class: "muted small", text: `Showing 1,000 of ${rows.length.toLocaleString()} matching changes` }) : null);
  }
  drawChanges();

  fill(body,
    d.saved ? el("div", { class: "saved" }, el("div", { text: "Saved in " + d.saved.folder }),
      el("div", { style: "margin-top:6px" }, d.saved.files.map((f) => el("a", { href: f.url + "&token=" + encodeURIComponent(window.TOKEN), text: f.name })))) : null,
    el("div", { class: "stats" },
      stat("Rows", `${fmtNum(d.before.rows)} → ${fmtNum(d.after.rows)}`, `columns ${d.before.columns} → ${d.after.columns}`),
      stat("Cells changed", fmtNum(d.changes.total), "each one in the change log"),
      stat("Fixes needing a yes", `${d.proposals.applied} of ${d.proposals.total} applied`, d.questions.length ? `${d.questions.length} question(s) below` : "none found"),
      stat("Flagged, not changed", fmtNum(d.flags.length), "unusual or unreadable values")),
    el("div", { class: "grid2" },
      el("div", {},
        title("Shape of the table"),
        shape.length ? el("ul", { class: "list" }, shape.map((s) => el("li", {},
          el("b", { text: (STEP_NAMES[s.step] || s.step.replaceAll("_", " ")) + (s.done === false ? " (not done)" : "") + ": " }),
          (s.column ? s.column + " — " : "") + (s.why || ""),
          s.removed ? el("span", { class: "muted", text: ` (${s.removed} rows taken out, kept in the record)` }) : null)))
          : el("div", { class: "muted", text: "Nothing to change." }),
        title("Columns after cleaning"),
        table(["Column", "From the file's", "Type", "Unit", "Missing", "Read as"], typeRows),
        title(`Cleaned table (first ${prev.rows.length} of ${fmtNum(prev.total)} rows; changed cells are yellow, hover for the old value)`),
        table(prev.columns, prev.rows, {
          preview: true,
          cellClass: (i, j) => (d.changed[String(i)] || {})[prev.columns[j]] ? "changed" : "",
          cellTitle: (i, j) => (d.changed[String(i)] || {})[prev.columns[j]] || null,
        }),
        title(`Change log (${fmtNum(d.changes.total)} cells${d.changes.total > changeRows.length ? `, first ${changeRows.length.toLocaleString()} shown` : ""})`),
        el("div", { class: "filters" }, filterBox, colSel, ruleSel),
        changesHolder,
        d.flags.length ? el("div", {}, title("Flagged, not changed"),
          table(["Row", "Column", "Flag", "Why"], d.flags.slice(0, 300).map((f) => [f.row + 1, f.column, f.flag, f.evidence]))) : null),
      el("div", {},
        title("Fixes that need your yes"),
        d.questions.length ? el("div", {}, d.questions.map((q) => questionCard(q, setAnswer)))
          : el("div", { class: "muted", text: "No typos, conflicts or impossible values found." }),
        d.unclear.length ? el("div", {}, title("Unclear (listed, never changed)"), el("ul", { class: "list" },
          d.unclear.map((u) => el("li", { text: `row ${u.row}, ${u.column}: ${u.evidence}` })))) : null,
        el("div", { class: "actions", style: "margin-top:12px" },
          el("button", { class: "btn", text: "Apply my answers", onclick: () => runClean(false) }),
          el("button", { class: "btn ghost", text: "Save cleaned files", onclick: () => runClean(true) })),
        el("div", { class: "muted small", text: "Part 1's answers (from tab 1) are used here too. Your original file is never changed." }))));
}

// ---------------------------------------------------------------- tabs and wiring

function switchTab(t) {
  S.tab = t;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
  $("tab-understand").hidden = t !== "understand";
  $("tab-clean").hidden = t !== "clean";
  if (t === "clean" && !S.clean && S.file) runClean(false);
}

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));

$("upload").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  busy(true, `Copying ${file.name} into the project's uploads folder…`);
  try {
    const r = await api("/api/upload", file);
    await loadFiles(r.path);
    openFile({ name: r.name, path: r.path, size: file.size });
  } catch (err) { $("work").hidden = false; $("empty").hidden = true; showError(err); }
  finally { busy(false); e.target.value = ""; }
});

$("pathgo").addEventListener("click", () => {
  const p = $("pathbox").value.trim().replace(/^"|"$/g, "");
  if (p) openFile({ name: p.split(/[\\/]/).pop(), path: p, size: 0 });
});
$("pathbox").addEventListener("keydown", (e) => { if (e.key === "Enter") $("pathgo").click(); });

$("sheet").addEventListener("change", (e) => {
  S.sheet = e.target.value; S.clean = null; $("tab-clean").replaceChildren();
  S.tab === "clean" ? runClean(false) : runUnderstand(false);
});

$("resetanswers").addEventListener("click", () => {
  S.answers = {}; updateAnswerPill(); S.clean = null;
  S.tab === "clean" ? runClean(false) : runUnderstand(false);
});

$("dlanswers").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify(S.answers, null, 2)], { type: "application/json" });
  const a = el("a", { href: URL.createObjectURL(blob), download: "answers.json" });
  document.body.append(a); a.click(); a.remove();
});

loadFiles().catch(showError);
