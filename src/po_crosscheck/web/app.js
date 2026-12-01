"use strict";
// PO Crosscheck front end — plain JavaScript, no build step, no network access beyond this local app.

const LABELS = { po: "PO", so: "SO", quote: "Quote" };
const SEVERITIES = ["high", "medium", "low", "info"];
const state = {
  docs: { po: null, so: null, quote: null },
  active: "po",
  result: null,
  filters: new Set(SEVERITIES),
  status: null,
};

// ---------- tiny helpers ----------
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const $ = (s) => document.querySelector(s);
function toast(msg, ms = 4000) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), ms);
}
async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
const money = (v) => (v === null || v === undefined || v === "" ? "" : Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
function fileToB64(file) {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(",")[1]);
    r.onerror = rej;
    r.readAsDataURL(file);
  });
}

// ---------- status / settings ----------
async function refreshStatus() {
  try {
    const s = await api("/api/status");
    state.status = s;
    $("#version").textContent = "v" + s.version;
    const pill = $("#model-pill");
    if (s.model.ok) {
      pill.textContent = `Model: ${s.model.model} · ${s.model.server}`;
      pill.className = "pill pill-ok";
    } else {
      pill.textContent = "No model running — rules only";
      pill.className = "pill pill-off";
    }
    renderRuntime();
  } catch (e) {
    $("#model-pill").textContent = "App not responding";
  }
}

function renderRuntime() {
  const s = state.status; if (!s) return;
  const rt = s.runtime;
  const box = $("#runtime-info"); box.replaceChildren();
  box.append(
    h("div", {}, "Model server: ", s.model.ok ? `${s.model.server} at ${s.model.url} (${s.model.model})` : "none found"),
    h("div", {}, "Built-in llama-server: ", rt.llama_server || "not found (use the release zip, or install Ollama / llama.cpp)"),
    h("div", {}, "Model files: ", rt.gguf_files.length ? rt.gguf_files.map((p) => p.split(/[\\/]/).pop()).join(", ") : `none in ${rt.models_dir}`),
  );
  const dl = rt.download, bar = $("#dl-progress"), txt = $("#dl-text");
  if (dl.state === "running") {
    bar.hidden = false; bar.max = dl.total || 1; bar.value = dl.done;
    txt.textContent = `Downloading ${dl.file || "…"} — ${(dl.done / 1e9).toFixed(2)} / ${(dl.total / 1e9).toFixed(2)} GB`;
  } else {
    bar.hidden = true;
    txt.textContent = dl.state === "done" ? `Downloaded ${dl.file}. Click "Start local model".` : dl.state === "error" ? dl.message : "";
  }
  const list = $("#model-list"); list.replaceChildren(...(s.model.models || []).map((m) => h("option", { value: m })));
}

function openSettings() {
  const s = state.status?.settings || {};
  const f = $("#settings form");
  for (const el of f.elements) {
    if (!el.name || !(el.name in s)) continue;
    if (el.type === "checkbox") el.checked = !!s[el.name]; else el.value = s[el.name];
  }
  renderRuntime();
  $("#settings").showModal();
}
async function saveSettings() {
  const f = $("#settings form"), data = {};
  for (const el of f.elements) {
    if (!el.name) continue;
    data[el.name] = el.type === "checkbox" ? el.checked : el.value;
  }
  await api("/api/settings", data);
  await refreshStatus();
  toast("Settings saved");
}

// ---------- loading documents ----------
async function loadFile(type, file) {
  const drop = document.querySelector(`.drop[data-type="${type}"]`);
  drop.querySelector(".drop-file").textContent = file.name;
  const stateEl = drop.querySelector(".drop-state");
  drop.className = "drop busy";
  const useModel = $("#use-model").checked;
  const started = Date.now();
  const timer = setInterval(() => (stateEl.textContent = `${useModel ? "Reading with model" : "Reading text"}… ${Math.round((Date.now() - started) / 1000)}s`), 500);
  try {
    const doc = await api("/api/extract", { doc_type: type, filename: file.name, data_b64: await fileToB64(file), use_model: useModel });
    state.docs[type] = doc;
    drop.className = "drop done";
    const n = doc.data.lines.length;
    stateEl.textContent = `${doc.pages.length} page(s) · ${n} line${n === 1 ? "" : "s"} read`;
    showDoc(type);
  } catch (e) {
    drop.className = "drop err";
    stateEl.textContent = e.message;
  } finally {
    clearInterval(timer);
  }
}

async function loadExample() {
  const docs = await api("/api/example");
  for (const t of Object.keys(LABELS)) {
    state.docs[t] = docs[t];
    const drop = document.querySelector(`.drop[data-type="${t}"]`);
    drop.className = "drop done";
    drop.querySelector(".drop-file").textContent = docs[t].filename + " (example)";
    drop.querySelector(".drop-state").textContent = `${docs[t].data.lines.length} lines (fictional data)`;
  }
  showDoc("po");
  runChecks(false);
}

// ---------- editor ----------
const HEADER_FIELDS = [
  ["number", "Document number"], ["revision", "Revision"], ["date", "Date (YYYY-MM-DD)"],
  ["quote_ref", "Quote referenced"], ["customer_po_ref", "Customer PO ref (SO)"], ["valid_until", "Valid until (quote)"],
  ["required_date", "Header due / ship date"], ["delivery_terms", "Delivery terms"], ["ship_via", "Ship via / freight"],
  ["lead_time_weeks_min", "Lead time min (weeks)", "num"], ["lead_time_weeks_max", "Lead time max (weeks)", "num"],
  ["export_classification", "Export classification"], ["subtotal", "Subtotal", "num"], ["tax_total", "Tax", "num"],
  ["freight", "Freight", "num"], ["total", "Total", "num"], ["payment_terms", "Payment terms (as written)", "wide"],
];
const LINE_COLS = [
  ["line", "Line", 50], ["part_number", "Part number", 120], ["description", "Description", 260],
  ["quantity", "Qty", 60, "num"], ["unit", "Unit", 55], ["unit_price", "Unit price", 100, "num"],
  ["extended_price", "Amount", 110, "num"], ["tax", "Tax", 90, "num"], ["date", "Date", 105],
  ["export_class", "Export", 90], ["optional", "Opt.", 40, "bool"],
];
const numOrNull = (v) => { const x = String(v).replace(/[$,\s]/g, ""); return x === "" || isNaN(Number(x)) ? null : Number(x); };

function showDoc(type) {
  state.active = type;
  $("#data-section").hidden = false;
  $("#results-section").hidden = false;
  const tabs = $("#tabs"); tabs.replaceChildren();
  for (const t of Object.keys(LABELS)) {
    if (!state.docs[t]) continue;
    tabs.append(h("button", { class: t === type ? "active" : "", onclick: () => showDoc(t) }, LABELS[t]));
  }
  renderEditor();
}

function renderEditor() {
  const doc = state.docs[state.active], ed = $("#editor");
  ed.replaceChildren();
  if (!doc) return;
  const d = doc.data;
  const fields = h("div", { class: "fields" });
  for (const [key, label, kind] of HEADER_FIELDS) {
    const input = kind === "wide"
      ? h("textarea", { value: d[key] ?? "", oninput: (e) => (d[key] = e.target.value || null) })
      : h("input", { value: kind === "num" ? (d[key] ?? "") : (d[key] ?? ""), oninput: (e) => (d[key] = kind === "num" ? numOrNull(e.target.value) : e.target.value || null) });
    fields.append(h("label", { class: kind === "wide" ? "wide" : "" }, label, input));
  }
  fields.append(h("label", { class: "wide" }, "Payment milestones — one per line as: percent | when due",
    h("textarea", {
      rows: Math.max(2, (d.payment_milestones || []).length + 1),
      value: (d.payment_milestones || []).map((m) => `${m.percent} | ${m.trigger}`).join("\n"),
      oninput: (e) => (d.payment_milestones = e.target.value.split("\n").map((l) => l.split("|")).filter((p) => p.length >= 2 && numOrNull(p[0]) !== null)
        .map((p) => ({ percent: numOrNull(p[0]), trigger: p.slice(1).join("|").trim() }))),
    })));
  fields.append(h("label", { class: "wide" }, "Special requirements — one per line",
    h("textarea", { rows: Math.max(2, (d.special_requirements || []).length + 1), value: (d.special_requirements || []).join("\n"), oninput: (e) => (d.special_requirements = e.target.value.split("\n").map((s) => s.trim()).filter(Boolean)) })));

  const tbody = h("tbody");
  d.lines.forEach((ln, i) => {
    const tr = h("tr");
    for (const [key, , , kind] of LINE_COLS) {
      if (kind === "bool") {
        tr.append(h("td", {}, h("input", { type: "checkbox", checked: !!ln[key], onchange: (e) => (ln[key] = e.target.checked) })));
      } else {
        tr.append(h("td", { class: kind === "num" ? "num" : "" }, h("input", {
          value: ln[key] ?? "",
          oninput: (e) => (ln[key] = kind === "num" ? numOrNull(e.target.value) : e.target.value || (key === "description" ? "" : null)),
        })));
      }
    }
    tr.append(h("td", {}, h("button", { class: "ghost", title: "Remove line", onclick: () => { d.lines.splice(i, 1); renderEditor(); } }, "×")));
    tbody.append(tr);
  });
  const table = h("table", {},
    h("colgroup", {}, ...LINE_COLS.map(([, , w]) => h("col", { style: `width:${w}px` })), h("col", { style: "width:32px" })),
    h("thead", {}, h("tr", {}, ...LINE_COLS.map(([, label]) => h("th", {}, label)), h("th"))),
    tbody);
  const sum = d.lines.filter((l) => !l.optional).reduce((a, l) => a + (l.extended_price ?? (l.unit_price ?? 0) * (l.quantity ?? 0)), 0);

  ed.append(...[
    fields,
    h("div", { class: "section-head" }, h("strong", {}, `Line items (${d.lines.length})`),
      h("div", { class: "row" },
        h("span", { class: "muted small" }, `Sum of non-optional lines: ${money(sum)}`),
        h("button", { class: "ghost", onclick: () => { d.lines.push({ description: "", optional: false }); renderEditor(); } }, "+ Add line"))),
    h("div", { class: "table-wrap" }, table),
    doc.extraction_notes?.length ? h("div", { class: "notes" }, doc.extraction_notes.join(" ")) : null,
    h("div", { class: "row", style: "margin-top:12px" },
      h("button", { class: "ghost", onclick: saveTraining, disabled: !doc.pages?.length || doc.sha256?.startsWith("example") }, "Save corrections as training example"),
      h("span", { class: "muted small" }, doc.filename)),
    doc.pages?.length ? h("details", { class: "source" }, h("summary", {}, `Source text (${doc.pages.length} pages)`),
      ...doc.pages.map((p, i) => h("div", {}, h("div", { class: "muted small" }, `Page ${i + 1}`), h("pre", {}, p)))) : null,
  ].filter(Boolean));
}

async function saveTraining() {
  try {
    const r = await api("/api/feedback", { document: state.docs[state.active] });
    toast(`Saved. ${r.count} ${LABELS[state.active]} example(s) in ${r.path}`, 6000);
  } catch (e) { toast(e.message); }
}

// ---------- findings ----------
async function runChecks(useModel = true) {
  const docs = Object.fromEntries(Object.entries(state.docs).filter(([, v]) => v));
  if (Object.keys(docs).length < 2) { toast("Load at least two documents first."); return; }
  const btn = $("#run"); btn.disabled = true; btn.textContent = "Checking…";
  try {
    state.result = await api("/api/review", { documents: docs, use_model: useModel && $("#use-model").checked });
    renderFindings();
  } catch (e) { toast(e.message, 8000); }
  finally { btn.disabled = false; btn.textContent = "Run checks"; }
}

function renderFilters() {
  const box = $("#filters"); box.replaceChildren();
  const counts = Object.fromEntries(SEVERITIES.map((s) => [s, state.result.findings.filter((f) => f.severity === s).length]));
  for (const s of SEVERITIES) {
    box.append(h("button", {
      class: `chip ${s} ${state.filters.has(s) ? "on" : ""}`,
      onclick: () => { state.filters.has(s) ? state.filters.delete(s) : state.filters.add(s); renderFindings(); },
    }, `${s} ${counts[s]}`));
  }
}

function renderFindings() {
  const res = state.result; if (!res) return;
  $("#toolbar").hidden = false;
  renderFilters();
  const hideDismissed = $("#hide-dismissed").checked;
  const list = $("#findings"); list.replaceChildren();
  const shown = res.findings.filter((f) => state.filters.has(f.severity) && !(hideDismissed && f.status === "dismissed"));
  $("#summary").textContent = `${res.findings.length} findings · ${res.model ? "terms compared with " + res.model : "rules only (no model used)"}`;
  for (const f of shown) {
    const setStatus = (s) => { f.status = f.status === s ? "open" : s; renderFindings(); };
    list.append(h("div", { class: `finding ${f.severity} ${f.status}` },
      h("div", { class: "finding-head" },
        h("span", { class: `chip ${f.severity}` }, f.severity),
        h("span", { class: "finding-title" }, f.title),
        h("span", { class: "finding-meta" }, `${f.id} · ${f.category} · ${f.method === "model" ? "model" : "rule"}`)),
      h("div", { class: "finding-detail" }, f.detail),
      f.evidence?.length ? h("div", { class: "evidence" }, ...f.evidence.map((e) =>
        h("span", { class: "ev", title: e.value }, `${e.doc}${e.page ? " p." + e.page : ""} · ${e.field}: ${e.value.length > 80 ? e.value.slice(0, 80) + "…" : e.value}`))) : null,
      h("div", { class: "finding-actions" },
        h("button", { class: f.status === "accepted" ? "on" : "ghost", onclick: () => setStatus("accepted") }, "Accept"),
        h("button", { class: f.status === "dismissed" ? "on" : "ghost", onclick: () => setStatus("dismissed") }, "Dismiss"),
        h("input", { placeholder: "Note", value: f.note || "", oninput: (e) => (f.note = e.target.value) })),
    ));
  }
  if (!shown.length) list.append(h("p", { class: "muted" }, "Nothing to show with the current filters."));
}

async function exportResult(fmt) {
  if (!state.result) return;
  const r = await fetch(`/api/export/${fmt}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ result: state.result }) });
  if (!r.ok) { toast("Export failed"); return; }
  const blob = await r.blob();
  const a = h("a", { href: URL.createObjectURL(blob), download: `po-review.${fmt}` });
  document.body.append(a); a.click(); a.remove();
}

// ---------- wiring ----------
for (const drop of document.querySelectorAll(".drop")) {
  const type = drop.dataset.type, input = drop.querySelector("input");
  input.addEventListener("change", () => input.files[0] && loadFile(type, input.files[0]));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); const f = e.dataTransfer.files[0]; if (f) loadFile(type, f); });
}
$("#load-example").addEventListener("click", loadExample);
$("#run").addEventListener("click", () => runChecks(true));
$("#hide-dismissed").addEventListener("change", renderFindings);
for (const b of document.querySelectorAll("[data-export]")) b.addEventListener("click", () => exportResult(b.dataset.export));
$("#settings-btn").addEventListener("click", openSettings);
$("#model-pill").addEventListener("click", openSettings);
$("#save-settings").addEventListener("click", (e) => { e.preventDefault(); saveSettings().then(() => $("#settings").close()); });
$("#download-model").addEventListener("click", async () => {
  await saveSettings();
  await api("/api/model/download", {});
  toast("Download started (about 3 GB). You can keep working.");
  refreshStatus();
});
$("#start-model").addEventListener("click", async (e) => {
  e.target.disabled = true; e.target.textContent = "Starting…";
  try { const r = await api("/api/model/start", {}); toast(r.message, 7000); }
  catch (err) { toast(err.message, 7000); }
  finally { e.target.disabled = false; e.target.textContent = "Start local model"; refreshStatus(); }
});
refreshStatus();
setInterval(() => { if (state.status?.runtime?.download?.state === "running" || !state.status?.model?.ok) refreshStatus(); }, 4000);
