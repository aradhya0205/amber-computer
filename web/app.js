/* AMBER – AI Procurement Assistant: single-page frontend (no build step). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const main = $("#main");
const state = { status: null, project: null, results: null, docs: [] };

// ------------------------------------------------------------------ helpers
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function money(v, cur = "") {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return (cur ? cur + " " : "") + Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function when(ts) { return ts ? new Date(ts * 1000).toLocaleString() : ""; }
function pct(v) { return v === null || v === undefined ? "—" : Math.round(v * 100) + "%"; }

async function api(path, opts = {}) {
  const init = { ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) { init.body = JSON.stringify(opts.json); init.headers["Content-Type"] = "application/json"; }
  let res;
  try { res = await fetch(path, init); } catch (e) { throw new Error("Cannot reach the AMBER server. Check that it is running and you are on the same network."); }
  const ct = res.headers.get("content-type") || "";
  const body = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) {
    let msg = body && body.detail !== undefined ? body.detail : body;
    if (Array.isArray(msg)) msg = msg.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
    if (msg && typeof msg === "object") msg = msg.message + (msg.rejected ? " – " + msg.rejected.map((r) => r.error).join(" ") : "");
    throw new Error(msg || `Request failed (${res.status})`);
  }
  return body;
}

function toast(msg, error = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (error ? " error" : ""); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), error ? 7000 : 3500);
}
function loading(text = "Loading…") { main.innerHTML = `<div class="loading-page" role="status"><span class="spinner dark"></span>${esc(text)}</div>`; }
function errorView(e) { main.innerHTML = `<div class="card"><h1>Something went wrong</h1><div class="error-box">${esc(e.message || e)}</div><a class="btn" href="#/dashboard">Back to dashboard</a></div>`; }

function modal(title, html) {
  const m = $("#modal");
  $("#modalTitle").textContent = title;
  $("#modalBody").innerHTML = html;
  if (!m.open) m.showModal();
  return m;
}
$("#modal").addEventListener("click", (e) => { if (e.target.matches("[data-close]") || e.target === $("#modal")) $("#modal").close(); });

const OUTCOME_CLASS = {
  "RECOMMENDED": "ok", "PROVISIONAL – ADDITIONAL INFORMATION REQUIRED": "warn", "MANUAL REVIEW REQUIRED": "warn",
  "BLOCKED – TECHNICAL NON-COMPLIANCE": "bad", "NO QUALIFIED SUPPLIER": "bad",
};
function statusBadge(s) {
  const map = {
    COMPLIANT: "b-ok", NON_COMPLIANT: "b-bad", UNKNOWN: "b-warn", QUALIFIED: "b-ok", COMPLETE: "b-ok", INCOMPLETE: "b-warn",
    NOT_COMPARABLE: "b-bad", RECOMMENDED: "b-ok", NON_COMPLIANT_CRITICAL: "b-bad", UNVERIFIED_CRITICAL: "b-warn",
    NON_COMPLIANT_MINOR: "b-warn", COMPLIANT_WITH_UNKNOWNS: "b-info", approved: "b-ok", rejected: "b-bad",
    pending_approval: "b-info", needs_information: "b-warn", manual_review: "b-warn", no_award: "b-bad", draft: "b-grey",
  };
  let cls = map[s] || "b-grey";
  if (String(s).startsWith("BLOCKED") || s === "NO QUALIFIED SUPPLIER") cls = "b-bad";
  if (String(s).startsWith("PROVISIONAL") || s === "MANUAL REVIEW REQUIRED") cls = "b-warn";
  return `<span class="badge ${cls}">${esc(String(s).replace(/_/g, " "))}</span>`;
}
function chargeText(ch, cur) {
  if (!ch) return "—";
  if (["missing", "excluded", "tbd"].includes(ch.status)) return `<span class="badge b-bad">MISSING · ${esc(ch.status)}</span>`;
  if (ch.status === "included") return `<span class="badge b-ok">Included</span>`;
  if (ch.status === "not_compared") return `<span class="badge b-grey">Not compared</span>`;
  if (ch.status === "not_required") return `<span class="badge b-grey">Not required</span>`;
  return esc(money(ch.amount, cur)) + (ch.status === "computed" ? ` <span class="badge b-info" title="Computed from stated rate">calc</span>` : "");
}
function isDemo(p) { return /DEMO/i.test(p?.name || ""); }
const demoBanner = (p) => (isDemo(p) ? `<div class="demo-banner">DEMONSTRATION DATA – all suppliers, prices and documents in this project are fictional.</div>` : "");

// evidence link: opens the cited page with the snippet highlighted
function evLink(ev, label) {
  if (!ev) return `<span class="muted small">No evidence</span>`;
  const verified = ev.verified === false ? ` <span class="badge b-bad">unverified</span>` : ev.verified ? ` <span class="badge b-ok" title="${esc(ev.verification || "")}">✓ verified</span>` : "";
  const data = encodeURIComponent(JSON.stringify(ev));
  return `<button type="button" class="ev-link" data-ev="${data}">${esc(label || `${ev.doc} · ${ev.page_label || "p." + ev.page}`)}</button>${verified}`;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-ev]");
  if (!b) return;
  const ev = JSON.parse(decodeURIComponent(b.dataset.ev));
  const doc = state.docs.find((d) => d.name === ev.doc);
  let pageHtml = `<p class="muted">Document text not available.</p>`;
  if (doc) {
    try {
      const full = await api(`/api/documents/${doc.id}`);
      const page = full.extracted.pages.find((p) => p.page === ev.page);
      if (page) {
        let text = page.text || "";
        for (const t of page.tables || []) text += "\n" + t.map((r) => r.filter(Boolean).join(" | ")).join("\n");
        let html = esc(text);
        const snip = esc(ev.snippet || "").trim();
        if (snip && html.includes(snip)) html = html.replace(snip, `<mark>${snip}</mark>`);
        else {
          const first = esc((ev.snippet || "").split("|")[0].trim());
          if (first && html.includes(first)) html = html.replace(first, `<mark>${first}</mark>`);
        }
        pageHtml = `<div class="page-text">${html || "<em>(no text on this page)</em>"}</div>`;
      }
    } catch (err) { pageHtml = `<div class="error-box">${esc(err.message)}</div>`; }
  }
  modal(`Evidence – ${ev.doc}`, `
    <dl class="kv"><dt>Document</dt><dd>${esc(ev.doc)}</dd><dt>Page</dt><dd>${esc(ev.page_label || ev.page)}${ev.page_reference_mode === "approximate" ? " (approximate – DOCX page breaks)" : ""}</dd>
    <dt>Extraction method</dt><dd>${esc(ev.method)}</dd><dt>Verification</dt><dd>${esc(ev.verification || "not yet verified")}</dd></dl>
    <h3>Cited text</h3><p><mark>${esc(ev.snippet)}</mark></p><h3>Full page</h3>${pageHtml}`);
});

// ------------------------------------------------------------------ nav
function setActiveNav(key) {
  $$("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === key));
  closeMenu();
}
function closeMenu() { $("#sidebar").classList.remove("open"); $("#scrim").hidden = true; $("#menuBtn").setAttribute("aria-expanded", "false"); }
$("#menuBtn").addEventListener("click", () => {
  const open = !$("#sidebar").classList.contains("open");
  $("#sidebar").classList.toggle("open", open); $("#scrim").hidden = !open; $("#menuBtn").setAttribute("aria-expanded", String(open));
});
$("#scrim").addEventListener("click", closeMenu);

const routes = {
  dashboard: renderDashboard, new: renderNew, project: renderProject, comparison: (a) => jumpToProjectTab("comparison", a),
  agents: (a) => jumpToProjectTab("agents", a), reports: (a) => jumpToProjectTab("reports", a), history: renderHistory, settings: renderSettings,
};
async function router() {
  const [key, ...args] = (location.hash.replace(/^#\/?/, "") || "dashboard").split("/");
  setActiveNav(key === "project" ? ({ comparison: "comparison", agents: "agents", reports: "reports" }[args[1]] || "") : key);
  const fn = routes[key] || renderDashboard;
  try { await fn(args); } catch (e) { console.error(e); errorView(e); }
  main.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", router);

async function loadStatus() {
  try {
    state.status = await api("/api/status");
    const llm = state.status.llm;
    $("#modePill").textContent = llm.connected ? `LLM: ${llm.model}` : "Deterministic mode";
    $("#modePill").title = llm.message;
    $("#sidebarFoot").innerHTML = `v${esc(state.status.version)} · ${llm.connected ? "LLM-assisted" : "Rule-based (no LLM)"}<br>OCR: ${state.status.ocr_available ? "available" : "not installed"}`;
  } catch (e) { $("#modePill").textContent = "Offline"; }
}

// ------------------------------------------------------------------ dashboard
async function renderDashboard() {
  loading();
  const d = await api("/api/dashboard");
  const act = d.recent_activity.map((a) => `<li><strong>${esc(a.action.replace(/_/g, " "))}</strong> <span class="muted">· ${esc(a.actor)} · ${when(a.created)}</span></li>`).join("");
  const projects = d.projects.map((p) => `<tr><td><a href="#/project/${p.id}">${esc(p.name)}</a></td><td>${statusBadge(p.status)}</td><td class="small muted">${when(p.updated)}</td></tr>`).join("");
  main.innerHTML = `
    <div class="page-head"><div><h1>Procurement dashboard</h1><p class="muted">Evaluate supplier quotations with evidence-backed AI agents.</p></div>
      <div class="row"><button class="btn" id="demoBtn">Load demo project</button><a class="btn primary" href="#/new">＋ New procurement</a></div></div>
    <div class="grid cols-4">
      ${[["Total procurement projects", d.total_projects], ["Active evaluations", d.active_evaluations], ["Completed evaluations", d.completed_evaluations], ["Pending human approvals", d.pending_approvals]]
        .map(([l, v]) => `<div class="card kpi"><span class="value">${v}</span><span class="label">${l}</span></div>`).join("")}
    </div>
    <div class="grid cols-2">
      <div class="card"><h2>Recent projects</h2>${projects ? `<div class="table-wrap"><table><thead><tr><th>Project</th><th>Status</th><th>Updated</th></tr></thead><tbody>${projects}</tbody></table></div>` :
        `<div class="empty">No projects yet. Create one or load the demonstration project.</div>`}</div>
      <div class="card"><h2>Recent procurement activity</h2>${act ? `<ul class="activity">${act}</ul>` : `<div class="empty">No activity yet.</div>`}</div>
    </div>
    <div class="card"><h2>How AMBER works</h2><ol class="clean small">
      <li><strong>Create a project</strong> with requirements, quantities, delivery date and currency rules.</li>
      <li><strong>Upload</strong> supplier quotations and technical specifications (PDF, DOCX, XLSX, CSV, TXT).</li>
      <li><strong>Review extraction</strong> – check what was read, edit requirements and criticality.</li>
      <li><strong>Run agents</strong> – Bid Leveling + Spec Compliance, coordinated by the Conductor via MCP-compatible tools.</li>
      <li><strong>Inspect evidence</strong>, send clarifications (drafts only) and <strong>approve</strong> – nothing is sent or ordered automatically.</li></ol></div>`;
  $("#demoBtn").addEventListener("click", loadDemo);
}

async function loadDemo(e) {
  const b = e.currentTarget; b.disabled = true; b.innerHTML = `<span class="spinner dark"></span> Loading demo…`;
  try {
    const p = await api("/api/demo", { method: "POST" });
    toast("Demonstration project created (fictional data).");
    location.hash = `#/project/${p.id}/extraction`;
  } catch (err) { toast(err.message, true); b.disabled = false; b.textContent = "Load demo project"; }
}

// ------------------------------------------------------------------ new / edit project
function projectForm(p = {}) {
  const items = (p.required_items || []).map(itemRow).join("") || itemRow({});
  const reqs = (p.manual_requirements || []).map(reqRow).join("");
  const fx = Object.entries(p.fx_rates || {}).map(([c, r]) => fxRow(c, r)).join("");
  return `<form id="projForm" novalidate>
    <div class="card"><h2>1. Project</h2>
      <div class="field"><label for="f_name">Project name *</label><input id="f_name" name="name" required minlength="2" maxlength="200" value="${esc(p.name || "")}" placeholder="e.g. Data Hall 3 – switchgear"></div>
      <div class="field"><label for="f_desc">Procurement requirements / scope</label><textarea id="f_desc" name="description" maxlength="5000" placeholder="Scope, technical summary, site constraints…">${esc(p.description || "")}</textarea></div>
      <div class="grid cols-2">
        <div class="field"><label for="f_cur">Base currency for comparison</label><input id="f_cur" name="base_currency" maxlength="3" value="${esc(p.base_currency || state.prefs?.default_currency || "USD")}"></div>
        <div class="field"><label for="f_date">Required on-site date</label><input id="f_date" name="required_delivery_date" type="date" value="${esc(p.required_delivery_date || "")}"></div>
        <div class="field"><label for="f_loc">Delivery location</label><input id="f_loc" name="delivery_location" value="${esc(p.delivery_location || "")}" placeholder="Site address / city"></div>
        <div class="field"><label for="f_df">Ambiguous date format in quotes <span class="hint">(e.g. 04/05/2026)</span></label>
          <select id="f_df" name="date_format"><option value="dmy" ${p.date_format !== "mdy" ? "selected" : ""}>Day/Month/Year</option><option value="mdy" ${p.date_format === "mdy" ? "selected" : ""}>Month/Day/Year</option></select></div>
      </div>
      <label class="check"><input type="checkbox" name="include_tax" ${p.include_tax !== false ? "checked" : ""}> Include taxes in comparable totals</label>
      <label class="check"><input type="checkbox" name="requires_installation" ${p.requires_installation ? "checked" : ""}> Installation / commissioning is required</label>
    </div>
    <div class="card"><h2>2. Required items & quantities</h2><p class="muted small">Used to detect missing items and normalise quoted quantities.</p>
      <div id="items">${items}</div><button type="button" class="btn sm" data-add="item">＋ Add item</button></div>
    <div class="card"><h2>3. Technical requirements <span class="hint">(optional – also extracted from uploaded specifications)</span></h2>
      <div id="reqs">${reqs}</div><button type="button" class="btn sm" data-add="req">＋ Add requirement</button></div>
    <div class="card"><h2>4. Exchange rates <span class="hint">(entered by you – never fetched automatically)</span></h2>
      <p class="muted small">1 unit of the quote currency = X units of the base currency.</p>
      <div id="fx">${fx}</div><button type="button" class="btn sm" data-add="fx">＋ Add rate</button></div>
    <div id="formErr"></div>
    <div class="row"><button class="btn primary" type="submit">${p.id ? "Save changes" : "Create project & continue to upload"}</button>
      ${p.id ? `<a class="btn" href="#/project/${p.id}">Cancel</a>` : ""}</div></form>`;
}
function itemRow(i) {
  return `<div class="repeat-row items"><div><label>Item</label><input data-k="name" value="${esc(i.name || "")}" placeholder="500 kVA UPS system"></div>
    <div><label>Quantity</label><input data-k="quantity" type="number" min="0" step="any" inputmode="decimal" value="${esc(i.quantity ?? "")}"></div>
    <div><label>Unit</label><input data-k="unit" value="${esc(i.unit || "EA")}"></div><button type="button" class="btn sm danger" data-del aria-label="Remove item">Remove</button></div>`;
}
function reqRow(r) {
  return `<div class="repeat-row reqs"><div><label>Requirement</label><input data-k="text" value="${esc(r.text || "")}" placeholder="Rated capacity ≥ 500 kVA / UL 1778 listed"></div>
    <div><label>Operator</label><select data-k="operator">${["", ">=", "<=", "=", "range", "contains"].map((o) => `<option ${r.operator === o ? "selected" : ""} value="${o}">${o || "auto"}</option>`).join("")}</select></div>
    <div><label>Value</label><input data-k="value" value="${esc(r.value || "")}"></div><div><label>Unit</label><input data-k="unit" value="${esc(r.unit || "")}"></div>
    <label class="check"><input type="checkbox" data-k="critical" ${r.critical !== false ? "checked" : ""}> Critical</label>
    <button type="button" class="btn sm danger" data-del aria-label="Remove requirement">Remove</button></div>`;
}
function fxRow(c = "", r = "") {
  return `<div class="repeat-row fx"><div><label>Quote currency</label><input data-k="cur" maxlength="3" value="${esc(c)}" placeholder="EUR"></div>
    <div><label>Rate to base</label><input data-k="rate" type="number" step="any" min="0" inputmode="decimal" value="${esc(r)}" placeholder="1.08"></div>
    <button type="button" class="btn sm danger" data-del aria-label="Remove rate">Remove</button></div>`;
}
function bindProjectForm(existing) {
  const f = $("#projForm");
  f.addEventListener("click", (e) => {
    if (e.target.matches("[data-del]")) e.target.closest(".repeat-row").remove();
    const add = e.target.dataset.add;
    if (add === "item") $("#items").insertAdjacentHTML("beforeend", itemRow({}));
    if (add === "req") $("#reqs").insertAdjacentHTML("beforeend", reqRow({}));
    if (add === "fx") $("#fx").insertAdjacentHTML("beforeend", fxRow());
  });
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(f);
    const rowVals = (sel) => $$(sel + " .repeat-row", f).map((r) => Object.fromEntries($$("[data-k]", r).map((i) => [i.dataset.k, i.type === "checkbox" ? i.checked : i.value.trim()])));
    const body = {
      name: fd.get("name").trim(), description: fd.get("description"), base_currency: (fd.get("base_currency") || "USD").trim().toUpperCase(),
      required_delivery_date: fd.get("required_delivery_date") || null, delivery_location: fd.get("delivery_location") || null,
      include_tax: !!fd.get("include_tax"), requires_installation: !!fd.get("requires_installation"), date_format: fd.get("date_format"),
      required_items: rowVals("#items").filter((i) => i.name).map((i) => ({ name: i.name, quantity: Number(i.quantity), unit: i.unit || "EA" })),
      manual_requirements: rowVals("#reqs").filter((r) => r.text).map((r) => ({ text: r.text, operator: r.operator || null, value: r.value || null, unit: r.unit || null, critical: r.critical })),
      fx_rates: Object.fromEntries(rowVals("#fx").filter((x) => x.cur && Number(x.rate) > 0).map((x) => [x.cur.toUpperCase(), Number(x.rate)])),
    };
    const errs = [];
    if (body.name.length < 2) errs.push("Project name is required.");
    if (!/^[A-Z]{3}$/.test(body.base_currency)) errs.push("Base currency must be a 3-letter code (e.g. USD).");
    if (body.required_items.some((i) => !(i.quantity > 0))) errs.push("Every required item needs a quantity greater than 0.");
    $("#formErr").innerHTML = errs.map((x) => `<div class="error-box">${esc(x)}</div>`).join("");
    if (errs.length) return;
    const btn = $("button[type=submit]", f); btn.disabled = true;
    try {
      const p = existing ? await api(`/api/projects/${existing.id}`, { method: "PUT", json: body }) : await api("/api/projects", { method: "POST", json: body });
      toast(existing ? "Project saved." : "Project created.");
      location.hash = `#/project/${p.id}/${existing ? "overview" : "documents"}`;
    } catch (err) { $("#formErr").innerHTML = `<div class="error-box">${esc(err.message)}</div>`; btn.disabled = false; }
  });
}
async function renderNew() {
  if (!state.prefs) { try { state.prefs = (await api("/api/settings")).preferences; } catch (_) {} }
  main.innerHTML = `<div class="page-head"><div><h1>New procurement</h1><p class="muted">Step 1 of 4 – describe what you are buying. Next you will upload quotations and specifications.</p></div></div>${projectForm({ include_tax: state.prefs?.include_tax, requires_installation: state.prefs?.requires_installation, date_format: state.prefs?.date_format })}`;
  bindProjectForm(null);
}

// ------------------------------------------------------------------ project workspace
const TABS = [["overview", "Overview"], ["documents", "Documents"], ["extraction", "Review extraction"], ["run", "Run agents"],
  ["comparison", "Supplier comparison"], ["agents", "Agent results"], ["emails", "Emails"], ["reports", "Reports"], ["approval", "Approval"]];

async function jumpToProjectTab(tab, args) {
  if (args && args[0]) { location.hash = `#/project/${args[0]}/${tab}`; return; }
  loading();
  const list = await api("/api/projects");
  const evaluated = list.filter((p) => p.outcome);
  const title = { comparison: "Supplier comparison", agents: "AI agent results", reports: "Reports" }[tab];
  if (evaluated.length === 1) { location.replace(`#/project/${evaluated[0].id}/${tab}`); return; }
  main.innerHTML = `<div class="page-head"><div><h1>${title}</h1><p class="muted">Choose an evaluated project.</p></div></div>
    <div class="card">${evaluated.length ? `<div class="table-wrap"><table><thead><tr><th>Project</th><th>Outcome</th><th>Updated</th></tr></thead><tbody>
    ${evaluated.map((p) => `<tr><td><a href="#/project/${p.id}/${tab}">${esc(p.name)}</a></td><td>${statusBadge(p.outcome)}</td><td class="small muted">${when(p.updated)}</td></tr>`).join("")}</tbody></table></div>`
    : `<div class="empty">No evaluated projects yet.<br><br><a class="btn primary" href="#/new">Start a procurement</a> <button class="btn" id="demoBtn2">Load demo project</button></div>`}</div>`;
  $("#demoBtn2")?.addEventListener("click", loadDemo);
}

async function renderProject(args) {
  const [id, tab = "overview"] = args;
  loading();
  const p = await api(`/api/projects/${id}`);
  state.project = p; state.docs = p.documents;
  state.results = null;
  if (p.latest_run && ["comparison", "agents", "emails", "reports", "approval", "run"].includes(tab)) {
    state.results = await api(`/api/projects/${id}/results`);
  }
  const hasQuotes = p.documents.some((d) => d.role === "quote");
  const steps = [["Project", true], ["Documents", hasQuotes], ["Agents run", !!p.latest_run], ["Approved", p.status === "approved"]];
  main.innerHTML = `${demoBanner(p)}<div class="page-head"><div><h1>${esc(p.name)}</h1><div class="row">${statusBadge(p.status)}${p.latest_run ? statusBadge(p.latest_run.outcome) : ""}</div></div></div>
    <div class="stepper" aria-label="Workflow progress">${steps.map(([l, ok]) => `<span class="${ok ? "done" : ""}">${ok ? "✓ " : ""}${l}</span>`).join("")}</div>
    <nav class="tabs" aria-label="Project sections">${TABS.map(([k, l]) => `<a href="#/project/${id}/${k}" class="${k === tab ? "active" : ""}" ${k === tab ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>
    <section id="tab"></section>`;
  const el = $("#tab");
  const needRun = () => (el.innerHTML = `<div class="card empty">Run the AI agents first.<br><br><a class="btn primary" href="#/project/${id}/run">Go to Run agents</a></div>`);
  const fns = { overview: tabOverview, documents: tabDocuments, extraction: tabExtraction, run: tabRun, comparison: tabComparison,
    agents: tabAgents, emails: tabEmails, reports: tabReports, approval: tabApproval };
  if (["comparison", "agents", "emails", "reports", "approval"].includes(tab) && !state.results) return needRun();
  await (fns[tab] || tabOverview)(el, p);
}

function tabOverview(el, p) {
  el.innerHTML = `<div class="card"><div class="row"><h2>Project details</h2><span class="spacer"></span><button class="btn sm" id="editBtn">Edit</button><button class="btn sm danger" id="delBtn">Delete project</button></div>
    <p>${esc(p.description || "No description.")}</p>
    <dl class="kv"><dt>Base currency</dt><dd>${esc(p.base_currency)}</dd><dt>Required on site</dt><dd>${esc(p.required_delivery_date || "—")}</dd>
    <dt>Delivery location</dt><dd>${esc(p.delivery_location || "—")}</dd><dt>Taxes in comparison</dt><dd>${p.include_tax ? "Included" : "Excluded"}</dd>
    <dt>Installation required</dt><dd>${p.requires_installation ? "Yes" : "No"}</dd>
    <dt>Exchange rates</dt><dd>${Object.entries(p.fx_rates || {}).map(([c, r]) => `1 ${esc(c)} = ${esc(r)} ${esc(p.base_currency)}`).join("<br>") || "None"}</dd></dl>
    <h3>Required items</h3>${(p.required_items || []).length ? `<ul class="clean">${p.required_items.map((i) => `<li>${esc(i.quantity)} ${esc(i.unit)} × ${esc(i.name)}</li>`).join("")}</ul>` : `<p class="muted">None specified.</p>`}
    <h3>Manual requirements</h3>${(p.manual_requirements || []).length ? `<ul class="clean">${p.manual_requirements.map((r) => `<li>${esc(r.text)} ${r.critical ? statusBadge("critical") : ""}</li>`).join("")}</ul>` : `<p class="muted">None – requirements are taken from uploaded specifications.</p>`}
    <div class="row"><a class="btn primary" href="#/project/${p.id}/documents">Next: documents (${p.documents.length})</a></div></div>`;
  $("#editBtn").addEventListener("click", () => { el.innerHTML = projectForm(p); bindProjectForm(p); });
  $("#delBtn").addEventListener("click", async () => {
    if (!confirm(`Delete project "${p.name}" and its uploaded documents? This cannot be undone.`)) return;
    try { await api(`/api/projects/${p.id}`, { method: "DELETE" }); toast("Project deleted."); location.hash = "#/dashboard"; } catch (e) { toast(e.message, true); }
  });
}

function tabDocuments(el, p) {
  const maxMb = state.status?.max_upload_mb || 20;
  const rows = p.documents.map((d) => `<tr><td>${esc(d.name)}${d.warnings.length ? `<div class="small" style="color:var(--warn)">⚠ ${d.warnings.map(esc).join("<br>⚠ ")}</div>` : ""}</td>
      <td><select data-doc="${d.id}" data-field="role" aria-label="Document role">${["quote", "specification", "datasheet"].map((r) => `<option ${r === d.role ? "selected" : ""}>${r}</option>`).join("")}</select></td>
      <td><input data-doc="${d.id}" data-field="supplier" value="${esc(d.supplier || "")}" placeholder="auto-detect" aria-label="Supplier name"></td>
      <td><input data-doc="${d.id}" data-field="currency" value="${esc(d.currency || "")}" placeholder="auto" maxlength="3" style="width:80px" aria-label="Currency"></td>
      <td class="num">${(d.size / 1024).toFixed(0)} KB</td><td><button class="btn sm danger" data-rm="${d.id}">Remove</button></td></tr>`).join("");
  el.innerHTML = `<div class="card"><h2>Upload documents</h2>
    <form id="upForm"><div class="dropzone" id="drop"><p><strong>Choose files</strong> or drag & drop here</p>
      <p class="muted small">PDF, DOCX, XLSX, CSV, TXT · max ${maxMb} MB each · up to 20 files. Scanned PDFs need OCR (${state.status?.ocr_available ? "available" : "not installed – pages will be flagged unreadable"}).</p>
      <input type="file" id="files" name="files" multiple accept=".pdf,.docx,.xlsx,.xlsm,.csv,.txt" aria-label="Select files"></div>
      <div class="grid cols-2" style="margin-top:12px">
        <div class="field"><label for="u_role">Document type</label><select id="u_role" name="role"><option value="quote">Supplier quotation</option><option value="specification">Technical specification</option><option value="datasheet">Supplier datasheet / certificate</option></select></div>
        <div class="field"><label for="u_sup">Supplier name <span class="hint">(optional, single file; required for datasheets)</span></label><input id="u_sup" name="supplier"></div>
      </div><div id="upErr"></div><button class="btn primary" type="submit" id="upBtn">Upload</button></form></div>
    <div class="card"><h2>Uploaded documents (${p.documents.length})</h2>${rows ? `<div class="table-wrap"><table><thead><tr><th>File</th><th>Type</th><th>Supplier</th><th>Currency</th><th class="num">Size</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` : `<div class="empty">No documents yet.</div>`}
    ${p.documents.length ? `<div class="row" style="margin-top:12px"><a class="btn primary" href="#/project/${p.id}/extraction">Next: review extraction</a></div>` : ""}</div>`;
  const drop = $("#drop"), input = $("#files");
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("drag"); }));
  drop.addEventListener("drop", (e) => { input.files = e.dataTransfer.files; });
  $("#upForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const files = [...input.files];
    const err = [];
    if (!files.length) err.push("Select at least one file.");
    files.forEach((f) => { if (!/\.(pdf|docx|xlsx|xlsm|csv|txt)$/i.test(f.name)) err.push(`${f.name}: unsupported type`); if (f.size > maxMb * 1048576) err.push(`${f.name}: larger than ${maxMb} MB`); });
    if ($("#u_role").value === "datasheet" && !$("#u_sup").value.trim()) err.push("Datasheets need a supplier name so they can be linked to a quotation.");
    $("#upErr").innerHTML = err.map((x) => `<div class="error-box">${esc(x)}</div>`).join("");
    if (err.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("role", $("#u_role").value); fd.append("supplier", $("#u_sup").value.trim());
    const b = $("#upBtn"); b.disabled = true; b.innerHTML = `<span class="spinner"></span> Uploading & extracting…`;
    try {
      const r = await api(`/api/projects/${p.id}/documents`, { method: "POST", body: fd });
      toast(`${r.accepted.length} file(s) uploaded${r.rejected.length ? `, ${r.rejected.length} rejected` : ""}.`, r.rejected.length > 0);
      if (r.rejected.length) alert(r.rejected.map((x) => `${x.name}: ${x.error}`).join("\n"));
      router();
    } catch (e2) { $("#upErr").innerHTML = `<div class="error-box">${esc(e2.message)}</div>`; b.disabled = false; b.textContent = "Upload"; }
  });
  $$("[data-doc]", el).forEach((i) => i.addEventListener("change", async () => {
    try { await api(`/api/documents/${i.dataset.doc}`, { method: "PATCH", json: { [i.dataset.field]: i.value } }); toast("Saved."); } catch (e) { toast(e.message, true); }
  }));
  $$("[data-rm]", el).forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Remove this document from the project?")) return;
    try { await api(`/api/documents/${b.dataset.rm}`, { method: "DELETE" }); router(); } catch (e) { toast(e.message, true); }
  }));
}

async function tabExtraction(el, p) {
  el.innerHTML = `<div class="loading-page"><span class="spinner dark"></span>Reading documents…</div>`;
  const x = await api(`/api/projects/${p.id}/extraction`);
  const docs = x.documents.map((d) => `<tr><td>${esc(d.name)}</td><td>${esc(d.role)}</td><td class="num">${d.pages}</td>
    <td>${d.unreadable_pages.length ? `<span class="badge b-bad">Unreadable: ${d.unreadable_pages.join(", ")}</span>` : `<span class="badge b-ok">Readable</span>`}${d.ocr_used ? ` <span class="badge b-warn">OCR</span>` : ""}${d.page_reference_mode === "approximate" ? ` <span class="badge b-grey">approx. pages</span>` : ""}</td>
    <td class="small">${d.warnings.map(esc).join("<br>") || "—"}</td></tr>`).join("");
  const field = (f) => f && f.value !== null && f.value !== undefined ? `${esc(f.value)} ${f.evidence ? evLink(f.evidence, "source") : ""}${(f.warnings || []).length ? `<div class="small" style="color:var(--warn)">⚠ ${f.warnings.map(esc).join("; ")}</div>` : ""}` : `<span class="badge b-warn">Not found</span>`;
  const quotes = x.quotes.map((q) => `<div class="scard"><h3>${esc(q.supplier.value || q.document)}</h3><p class="small muted">${esc(q.document)}</p>
    <dl class="kv"><dt>Supplier</dt><dd>${field(q.supplier)}</dd><dt>Quote no.</dt><dd>${field(q.terms.quote_number)}</dd><dt>Date</dt><dd>${field(q.terms.quote_date)}</dd>
    <dt>Currency</dt><dd>${esc(q.currency || "unknown")}</dd><dt>Delivery terms</dt><dd>${field(q.incoterm)}</dd><dt>Payment</dt><dd>${field(q.terms.payment_terms)}</dd>
    <dt>Warranty</dt><dd>${field(q.terms.warranty)}</dd><dt>Lead time</dt><dd>${field(q.terms.delivery)}</dd></dl>
    <h3>Line items (${q.line_items.length})</h3>${q.line_items.length ? `<div class="table-wrap"><table><thead><tr><th>Description</th><th class="num">Qty</th><th class="num">Unit price</th><th class="num">Total</th><th>Source</th></tr></thead><tbody>
      ${q.line_items.map((i) => `<tr><td>${esc(i.description)}${i.warnings.length ? `<div class="small" style="color:var(--warn)">⚠ ${i.warnings.map(esc).join("; ")}</div>` : ""}</td><td class="num">${esc(i.quantity ?? "—")}</td><td class="num">${money(i.unit_price)}</td><td class="num">${money(i.line_total)}</td><td>${evLink(i.evidence, "view")}</td></tr>`).join("")}</tbody></table></div>` : `<div class="error-box">No priced line items found.</div>`}
    <h3>Charges found</h3><ul class="clean small">${Object.entries(q.charges).map(([k, ms]) => `<li><strong>${esc(k)}</strong>: ${ms.length ? ms.map((m) => `${esc(m.status)}${m.amount !== null ? " " + money(m.amount) : ""}${m.rate !== null ? ` (${m.rate}%)` : ""} ${evLink(m.evidence, "source")}`).join("; ") : `<span class="badge b-warn">not mentioned</span>`}</li>`).join("")}</ul>
    ${q.exclusions.length ? `<h3>Exclusions</h3><ul class="clean small">${q.exclusions.map((e) => `<li>${esc(e.text)} ${evLink(e.evidence, "source")}</li>`).join("")}</ul>` : ""}
    ${q.warnings.length ? `<div class="small" style="color:var(--warn)">⚠ ${q.warnings.map(esc).join("<br>⚠ ")}</div>` : ""}</div>`).join("");
  el.innerHTML = `<div class="card"><h2>Documents read</h2><div class="table-wrap"><table><thead><tr><th>Document</th><th>Type</th><th class="num">Pages</th><th>Readability</th><th>Warnings</th></tr></thead><tbody>${docs || `<tr><td colspan="5" class="empty">No documents</td></tr>`}</tbody></table></div></div>
    <div class="card"><h2>Extracted quotation data</h2><p class="muted small">Check these values against the source. If a supplier name or currency is wrong, correct it on the Documents tab.</p><div class="supplier-cards">${quotes || `<div class="empty">No quotations uploaded.</div>`}</div></div>
    <div class="card"><div class="row"><h2>Technical requirements (${x.requirements.length})</h2><span class="spacer"></span>${statusBadge(x.requirements_source)}</div>
      <p class="muted small">Review what will be checked. Toggle criticality, edit wording/values, or remove rows. Critical failures block an award.</p>
      <div class="table-wrap"><table id="reqTable"><thead><tr><th>ID</th><th>Requirement</th><th>Interpreted as</th><th>Critical</th><th>Source</th><th></th></tr></thead><tbody>
      ${x.requirements.map((r, i) => `<tr data-i="${i}"><td>${esc(r.id)}</td><td><input data-k="text" value="${esc(r.text)}" aria-label="Requirement text"></td>
        <td class="small">${esc(r.label || "")} ${r.type === "numeric" ? `${esc(r.operator)} ${esc(r.value)}${r.value_max ? "–" + esc(r.value_max) : ""} ${esc(r.unit || "")}` : r.type === "certification" ? "certified: " + esc(r.value) : r.type === "text" ? "contains: " + esc(r.value) : `<span class="badge b-warn">manual check</span>`}
        ${(r.warnings || []).length ? `<div style="color:var(--warn)">⚠ ${r.warnings.map(esc).join("; ")}</div>` : ""}</td>
        <td><input type="checkbox" data-k="critical" ${r.critical ? "checked" : ""} aria-label="Critical"></td><td>${r.evidence ? evLink(r.evidence, "spec") : r.source === "manual" ? "manual" : "—"}</td>
        <td><button class="btn sm danger" data-delreq aria-label="Remove requirement">✕</button></td></tr>`).join("") || `<tr><td colspan="6" class="empty">No requirements found. Upload a specification or add requirements in project details.</td></tr>`}</tbody></table></div>
      <div class="row" style="margin-top:12px"><button class="btn" id="saveReqs">Save reviewed requirements</button>${x.requirements_source === "user-reviewed" ? `<button class="btn" id="resetReqs">Reset to extracted</button>` : ""}<span class="spacer"></span><a class="btn primary" href="#/project/${p.id}/run">Next: run agents</a></div></div>`;
  $$("[data-delreq]").forEach((b) => b.addEventListener("click", () => b.closest("tr").remove()));
  $("#saveReqs")?.addEventListener("click", async () => {
    const out = $$("#reqTable tbody tr[data-i]").map((tr) => {
      const orig = x.requirements[Number(tr.dataset.i)];
      const text = $("[data-k=text]", tr).value.trim();
      return { ...orig, text, critical: $("[data-k=critical]", tr).checked, _reparse: text !== orig.text };
    });
    try { const r = await api(`/api/projects/${p.id}/requirements`, { method: "PUT", json: out }); toast(`${r.saved} requirements saved.`); router(); } catch (e) { toast(e.message, true); }
  });
  $("#resetReqs")?.addEventListener("click", async () => { await api(`/api/projects/${p.id}/requirements`, { method: "DELETE" }); router(); });
}

function tabRun(el, p) {
  const r = state.results;
  const stepNames = ["Understand project requirements", "Extract supplier quotations", "Bid Leveling Agent", "Spec Compliance Agent", "Validate agent outputs & evidence", "Combine results & decide", "Prepare supplier communications (drafts)"];
  const stepList = (steps) => `<ul class="steps">${stepNames.map((n) => { const s = steps?.find((x) => x.name === n); return `<li><span class="dot ${s ? s.status : ""}"></span><strong>${esc(n)}</strong><span class="muted small">${s ? `${esc(s.agent)} · ${s.status} · ${s.duration_ms} ms` : "waiting"}</span>${s?.error ? `<span class="error-box">${esc(s.error)}</span>` : ""}</li>`; }).join("")}</ul>`;
  el.innerHTML = `<div class="card"><h2>Run AI agents</h2>
    <p class="muted">The Conductor calls the Bid Leveling and Spec Compliance agents through MCP-compatible tools, verifies every evidence reference against the cited page, then applies the procurement decision rules.</p>
    <p class="small"><strong>Mode:</strong> ${esc(state.status?.llm?.message || "")}</p>
    <button class="btn primary" id="runBtn" ${p.documents.some((d) => d.role === "quote") ? "" : "disabled"}>${r ? "Re-run evaluation" : "Run evaluation"}</button>
    ${p.documents.some((d) => d.role === "quote") ? "" : `<p class="error-box">Upload at least one supplier quotation first.</p>`}
    <div id="runStatus" style="margin-top:14px">${stepList(r?.steps)}</div>
    ${r ? `<div class="row"><a class="btn navy" href="#/project/${p.id}/comparison">View supplier comparison</a><a class="btn" href="#/project/${p.id}/agents">Agent results</a></div>` : ""}</div>`;
  $("#runBtn").addEventListener("click", async (e) => {
    const b = e.currentTarget; b.disabled = true; b.innerHTML = `<span class="spinner"></span> Agents running…`;
    $("#runStatus").innerHTML = `<ul class="steps">${stepNames.map((n, i) => `<li><span class="dot ${i === 0 ? "running" : ""}"></span><strong>${esc(n)}</strong><span class="muted small">${i === 0 ? "running…" : "queued"}</span></li>`).join("")}</ul>`;
    try {
      const res = await api(`/api/projects/${p.id}/evaluate`, { method: "POST" });
      toast(`Evaluation complete: ${res.decision.outcome}`);
      location.hash = `#/project/${p.id}/comparison`;
    } catch (err) {
      $("#runStatus").innerHTML = `<div class="error-box">${esc(err.message)}</div>`; b.disabled = false; b.textContent = "Retry evaluation";
    }
  });
}

function outcomeBox(d) {
  return `<div class="outcome ${OUTCOME_CLASS[d.outcome] || "info"}" role="region" aria-label="Final recommendation">
    <div class="row"><span class="title">${esc(d.outcome)}</span><span class="spacer"></span>
    <span class="small">Confidence: <strong>${esc(d.confidence_level)}</strong> ${pct(d.confidence)} <span class="conf-bar" aria-hidden="true"><i style="width:${Math.round(d.confidence * 100)}%"></i></span></span></div>
    ${d.recommended_supplier ? `<p><strong>Recommended (subject to human approval):</strong> ${esc(d.recommended_supplier)}</p>` : d.leading_candidate ? `<p><strong>Leading candidate (not confirmed):</strong> ${esc(d.leading_candidate)}</p>` : ""}
    <ul>${d.explanation.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    ${d.unresolved_issues.length ? `<h3>Unresolved issues</h3><ul>${d.unresolved_issues.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    <p class="small muted">Confidence basis: ${esc(d.confidence_reasons.join("; "))}${d.human_verification_required ? " · <strong>Human verification required.</strong>" : ""}</p></div>`;
}

function priceChart(d) {
  const rows = d.suppliers.filter((r) => r.known_total_base !== null);
  if (!rows.length) return "";
  const max = Math.max(...rows.map((r) => r.known_total_base)) * 1.08;
  const W = 640, barH = 30, gap = 14, left = 170, H = rows.length * (barH + gap) + 24;
  const color = (r) => r.status === "QUALIFIED" ? "#2563eb" : r.status.startsWith("BLOCKED") ? "#b91c1c" : "#d97706";
  return `<div class="chart" role="img" aria-label="Comparable totals by supplier"><svg viewBox="0 0 ${W} ${H}">
    <defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="8" height="8" fill="#fde68a"/><line x1="0" y1="0" x2="0" y2="8" stroke="#d97706" stroke-width="3"/></pattern></defs>
    ${rows.map((r, i) => { const y = i * (barH + gap) + 8; const w = Math.max(2, (r.known_total_base / max) * (W - left - 110)); const inc = r.comparable_total === null;
      return `<text x="${left - 8}" y="${y + barH / 2 + 4}" text-anchor="end" font-size="12" fill="#18202f">${esc(r.supplier.length > 24 ? r.supplier.slice(0, 23) + "…" : r.supplier)}</text>
      <rect x="${left}" y="${y}" width="${w}" height="${barH}" rx="4" fill="${inc ? "url(#hatch)" : color(r)}" stroke="${color(r)}"/>
      <text x="${left + w + 6}" y="${y + barH / 2 + 4}" font-size="11" fill="#5b6577">${inc ? "≥ " : ""}${esc(money(r.known_total_base))}</text>`; }).join("")}
    </svg><p class="small muted">Blue = qualified · red = blocked (non-compliant) · amber/hatched = provisional or incomplete (known-cost floor only, missing costs not assumed zero). Values in ${esc(d.base_currency)}.</p></div>`;
}

function tabComparison(el, p) {
  const r = state.results, d = r.decision, base = d.base_currency;
  const cell = (s) => (s.comparable_total !== null ? `<strong>${money(s.comparable_total, base)}</strong>` : s.known_total_base !== null ? `≥ ${money(s.known_total_base, base)}<br><span class="badge b-warn">incomplete</span>` : `<span class="badge b-bad">N/A</span>`);
  const techBadge = (s) => s.technical_summary ? `${statusBadge(s.technical)}<div class="small muted">${s.technical_summary.compliant}✓ ${s.technical_summary.non_compliant}✗ ${s.technical_summary.unknown}?</div>` : statusBadge(s.technical);
  const risk = (s) => s.issues.length ? `<ul class="clean small">${s.issues.slice(0, 5).map((x) => `<li>${esc(x)}</li>`).join("")}${s.issues.length > 5 ? `<li>+${s.issues.length - 5} more</li>` : ""}</ul>` : `<span class="muted small">None</span>`;
  const wide = `<div class="table-wrap"><table><thead><tr><th class="sticky-col">Supplier</th><th>Decision</th><th class="num">Quoted price</th><th>Freight</th><th>Taxes</th><th>Installation</th><th class="num">Comparable total</th><th>Technical compliance</th><th>Missing information</th><th>Commercial risks</th></tr></thead><tbody>
    ${d.suppliers.map((s) => `<tr><td class="sticky-col"><strong>${esc(s.supplier)}</strong><div class="small muted">${esc(s.currency || "")}</div></td><td>${statusBadge(s.status)}</td>
      <td class="num">${money(s.quoted_price, s.currency)}</td><td>${chargeText(s.freight, s.currency)}</td><td>${chargeText(s.tax, s.currency)}</td><td>${chargeText(s.installation, s.currency)}</td>
      <td class="num">${cell(s)}</td><td>${techBadge(s)}</td><td class="small">${s.missing.length ? s.missing.map(esc).join("<br>") : "None"}</td><td>${risk(s)}</td></tr>`).join("")}</tbody></table></div>`;
  const cards = `<div class="supplier-cards">${d.suppliers.map((s) => `<article class="scard"><h3>${esc(s.supplier)}</h3><div class="row">${statusBadge(s.status)}${statusBadge(s.technical)}</div>
    <dl class="kv" style="margin-top:8px"><dt>Quoted price</dt><dd>${money(s.quoted_price, s.currency)}</dd><dt>Freight</dt><dd>${chargeText(s.freight, s.currency)}</dd>
    <dt>Taxes</dt><dd>${chargeText(s.tax, s.currency)}</dd><dt>Installation</dt><dd>${chargeText(s.installation, s.currency)}</dd><dt>Comparable total</dt><dd>${cell(s)}</dd></dl>
    ${s.missing.length ? `<h3>Missing information</h3><ul class="clean small">${s.missing.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}<h3>Risks</h3>${risk(s)}</article>`).join("")}</div>`;
  const bl = r.bid_leveling.suppliers;
  el.innerHTML = `${outcomeBox(d)}
    <div class="card"><h2>Comparable totals</h2>${priceChart(d)}</div>
    <div class="card"><h2>Unified supplier comparison</h2><div class="only-wide">${wide}</div><div class="only-narrow">${cards}</div></div>
    <div class="card"><h2>Price breakdown</h2><div class="supplier-cards">${bl.map((e) => `<div class="scard"><h3>${esc(e.supplier)}</h3><p class="small">${esc(e.explanation)}</p>
      <div class="table-wrap"><table><tbody>${e.breakdown.map((b) => `<tr><td>${esc(b.label)}<div class="small muted">${esc(b.note)}</div></td><td class="num">${b.amount === null ? `<span class="badge b-bad">NOT PRICED</span>` : money(b.amount, e.currency)}</td></tr>`).join("")}
      <tr><td><strong>Known total</strong></td><td class="num"><strong>${money(e.known_total, e.currency)}</strong></td></tr>
      ${e.currency !== r.bid_leveling.base_currency ? `<tr><td>Converted (${esc(e.fx.source || "no rate")})</td><td class="num">${money(e.known_total_base, r.bid_leveling.base_currency)}</td></tr>` : ""}</tbody></table></div></div>`).join("")}</div></div>
    <div class="row"><a class="btn" href="#/project/${p.id}/agents">Inspect evidence</a><a class="btn" href="#/project/${p.id}/emails">Supplier emails (${r.email_drafts.length})</a><a class="btn primary" href="#/project/${p.id}/approval">Human approval</a></div>`;
}

function tabAgents(el, p, sub) {
  const r = state.results;
  const current = sub || "conductor";
  const subTabs = [["conductor", "Conductor"], ["bid", "Bid Leveling Agent"], ["spec", "Spec Compliance Agent"], ["evidence", "Evidence & tools"]];
  el.innerHTML = `<div class="tabs" role="tablist">${subTabs.map(([k, l]) => `<button role="tab" aria-selected="${k === current}" class="${k === current ? "active" : ""}" data-sub="${k}">${l}</button>`).join("")}</div><div id="subTab"></div>`;
  $$("[data-sub]", el).forEach((b) => b.addEventListener("click", () => tabAgents(el, p, b.dataset.sub)));
  const t = $("#subTab");
  if (current === "conductor") {
    t.innerHTML = `${outcomeBox(r.decision)}<div class="card"><h2>Agent execution</h2><ul class="steps">${r.steps.map((s) => `<li><span class="dot ${s.status}"></span><strong>${esc(s.name)}</strong><span class="muted small">${esc(s.agent)} · ${s.status} · ${s.duration_ms} ms</span></li>`).join("")}</ul>
      <p class="small muted">Mode: ${esc(r.mode)}. Started ${esc(r.started)}, finished ${esc(r.finished)}.</p></div>
      ${r.llm_summary ? `<div class="card"><h2>AI-generated summary</h2>${r.llm_summary.text ? `<p>${esc(r.llm_summary.text)}</p><p class="small muted">${esc(r.llm_summary.label || "")} (${esc(r.llm_summary.model)})</p>` : `<div class="error-box">LLM summary unavailable: ${esc(r.llm_summary.error)}</div>`}</div>` : ""}
      <div class="card"><h2>Decision per supplier</h2><div class="table-wrap"><table><thead><tr><th>Supplier</th><th>Status</th><th>Reasoning</th><th>Commercial conf.</th><th>Technical conf.</th></tr></thead><tbody>
      ${r.decision.suppliers.map((s) => `<tr><td>${esc(s.supplier)}</td><td>${statusBadge(s.status)}</td><td class="small">${s.reasons.map(esc).join("<br>")}</td><td class="num">${pct(s.commercial_confidence)}</td><td class="num">${pct(s.technical_confidence)}</td></tr>`).join("")}</tbody></table></div>
      <h3>Rules applied</h3><ul class="clean small">${r.decision.rules_applied.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
  } else if (current === "bid") {
    t.innerHTML = r.bid_leveling.suppliers.map((e) => `<div class="card"><div class="row"><h2>${esc(e.supplier)}</h2>${statusBadge(e.status)}<span class="spacer"></span><span class="small">Extraction confidence ${pct(e.confidence)}</span></div>
      <p class="small muted">${esc(e.document)} · currency ${esc(e.currency || "?")} · Incoterm ${esc(e.incoterm.value || "not stated")} ${e.incoterm.evidence ? evLink(e.incoterm.evidence, "source") : ""}</p>
      <p>${esc(e.explanation)}</p>
      <div class="table-wrap"><table><thead><tr><th>Line item</th><th class="num">Qty quoted</th><th class="num">Qty used</th><th class="num">Unit price</th><th class="num">Line total</th><th>Evidence</th></tr></thead><tbody>
      ${e.line_items.map((i) => `<tr><td>${esc(i.description)}${i.matched_requirement ? `<div class="small muted">↔ ${esc(i.matched_requirement)}</div>` : ""}</td><td class="num">${esc(i.quantity ?? "—")}</td><td class="num">${esc(i.normalized_quantity ?? "—")}</td><td class="num">${money(i.unit_price)}</td><td class="num">${money(i.normalized_line_total)}</td><td>${evLink(i.evidence, "view")}</td></tr>`).join("")}</tbody></table></div>
      <h3>Charges</h3><div class="table-wrap"><table><thead><tr><th>Charge</th><th>Status</th><th class="num">Amount</th><th>Basis</th><th>Evidence</th></tr></thead><tbody>
      ${Object.values(e.charges).map((c) => `<tr><td>${esc(c.category)}</td><td>${chargeText(c, "")}</td><td class="num">${money(c.comparison_amount ?? c.amount)}</td><td class="small">${esc(c.basis)}${c.warnings.length ? `<div style="color:var(--warn)">⚠ ${c.warnings.map(esc).join("; ")}</div>` : ""}</td><td>${(c.evidence || []).filter(Boolean).map((ev) => evLink(ev, "source")).join("<br>") || "—"}</td></tr>`).join("")}</tbody></table></div>
      ${e.missing.length ? `<h3>Missing</h3><ul class="clean small">${e.missing.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${e.risks.length ? `<h3>Risks</h3><ul class="clean small">${e.risks.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${e.warnings.length ? `<h3>Warnings</h3><ul class="clean small">${e.warnings.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      <p class="small muted">Confidence basis: ${esc(e.confidence_reasons.join("; "))}</p></div>`).join("");
  } else if (current === "spec") {
    const sups = r.spec_compliance.suppliers;
    t.innerHTML = `<div class="card"><h2>Compliance matrix</h2><div class="table-wrap"><table><thead><tr><th class="sticky-col">Requirement</th><th>Critical</th>${sups.map((s) => `<th>${esc(s.supplier)}</th>`).join("")}</tr></thead><tbody>
      ${r.spec_compliance.requirements.map((q) => `<tr><td class="sticky-col"><strong>${esc(q.id)}</strong> ${esc(q.text)}</td><td>${q.critical ? `<span class="badge b-info">Critical</span>` : `<span class="badge b-grey">No</span>`}</td>
        ${sups.map((s) => { const x = s.results.find((y) => y.requirement_id === q.id); return `<td>${x ? statusBadge(x.status) : "—"}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div></div>
      ${sups.map((s) => `<div class="card"><div class="row"><h2>${esc(s.supplier)}</h2>${statusBadge(s.overall)}<span class="spacer"></span><span class="small">Evidence confidence ${pct(s.confidence)}</span></div>
        <div class="table-wrap"><table><thead><tr><th>Req.</th><th>Status</th><th>Found</th><th>Why</th><th>Evidence (document · page)</th></tr></thead><tbody>
        ${s.results.map((x) => `<tr><td>${esc(x.requirement_id)}${x.critical ? " <span class='badge b-info'>C</span>" : ""}</td><td>${statusBadge(x.status)}</td><td>${esc(x.found_value || "—")}</td><td class="small">${esc(x.reason)}</td><td>${evLink(x.evidence)}${(x.additional_evidence || []).map((ev) => "<br>" + evLink(ev)).join("")}</td></tr>`).join("")}</tbody></table></div></div>`).join("")}`;
  } else {
    const v = r.validation;
    t.innerHTML = `<div class="card"><h2>Evidence verification</h2><p>${v.evidence_checked} evidence references were re-checked against the cited document page: <strong>${v.evidence_failed} failed</strong> (${pct(v.verification_rate)} verified).</p>
      ${v.failures.length ? `<ul class="clean small">${v.failures.map((f) => `<li>${esc(JSON.stringify(f))}</li>`).join("")}</ul>` : ""}${v.consistency_issues.map((c) => `<div class="error-box">${esc(c)}</div>`).join("")}</div>
      <div class="card"><h2>MCP tool calls</h2><p class="small muted">Specialist agents were invoked only through these MCP-compatible tools (also available via <code>python -m amber.mcp_tools.server</code>).</p>
      <div class="table-wrap"><table><thead><tr><th>Tool</th><th>Result</th><th class="num">Duration</th><th>Error</th></tr></thead><tbody>${r.tool_calls.map((c) => `<tr><td><code>${esc(c.tool)}</code></td><td>${c.ok ? statusBadge("COMPLETE") : statusBadge("NOT_COMPARABLE")}</td><td class="num">${c.duration_ms} ms</td><td class="small">${esc(c.error || "")}</td></tr>`).join("")}</tbody></table></div></div>`;
  }
}

async function tabEmails(el, p) {
  const data = await api(`/api/projects/${p.id}/emails`);
  const suppliers = state.results.decision.suppliers.map((s) => s.supplier);
  el.innerHTML = `<div class="card"><h2>Supplier communication</h2><p class="muted small">Drafts are editable and are <strong>never sent automatically</strong>. Copy them into your email client, or use “Open in mail app”, after review.</p>
    <form id="newEmail" class="grid cols-2"><div class="field"><label for="e_type">Email type</label><select id="e_type">${Object.entries(data.types).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></div>
    <div class="field"><label for="e_sup">Supplier</label><select id="e_sup">${suppliers.map((s) => `<option>${esc(s)}</option>`).join("")}</select></div>
    <div><button class="btn" type="submit">Generate draft</button></div></form></div>
    ${data.emails.length ? data.emails.map((m) => `<div class="card" data-email="${m.id}"><div class="row"><h2>${esc(m.type_label)}</h2>${statusBadge(m.status)}<span class="spacer"></span><span class="small muted">${esc(m.supplier || "Internal")}</span></div>
      ${m.generated_because?.length ? `<p class="small muted">Generated because: ${esc(m.generated_because.join("; ").slice(0, 300))}</p>` : ""}
      <div class="field"><label>To</label><input data-f="to" value="${esc(m.to)}" placeholder="supplier@example.com" inputmode="email"></div>
      <div class="field"><label>Subject</label><input data-f="subject" value="${esc(m.subject)}"></div>
      <div class="field"><label>Body</label><textarea data-f="body" class="email-body">${esc(m.body)}</textarea></div>
      <div class="row"><button class="btn primary" data-save>Save draft</button><button class="btn" data-status="reviewed">Mark reviewed</button><button class="btn" data-copy>Copy</button><button class="btn" data-mailto>Open in mail app</button><button class="btn danger" data-status="discarded">Discard</button></div></div>`).join("")
    : `<div class="card empty">No drafts were needed for this evaluation.</div>`}`;
  $("#newEmail").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api(`/api/projects/${p.id}/emails`, { method: "POST", json: { type: $("#e_type").value, supplier: $("#e_sup").value } }); toast("Draft generated."); tabEmails(el, p); } catch (err) { toast(err.message, true); }
  });
  $$("[data-email]", el).forEach((card) => {
    const id = card.dataset.email;
    const vals = () => Object.fromEntries($$("[data-f]", card).map((i) => [i.dataset.f, i.value]));
    $("[data-save]", card).addEventListener("click", async () => { try { await api(`/api/emails/${id}`, { method: "PUT", json: vals() }); toast("Draft saved (not sent)."); } catch (e) { toast(e.message, true); } });
    $$("[data-status]", card).forEach((b) => b.addEventListener("click", async () => { try { await api(`/api/emails/${id}`, { method: "PUT", json: { ...vals(), status: b.dataset.status } }); tabEmails(el, p); } catch (e) { toast(e.message, true); } }));
    $("[data-copy]", card).addEventListener("click", async () => { const v = vals(); try { await navigator.clipboard.writeText(`Subject: ${v.subject}\n\n${v.body}`); toast("Copied to clipboard."); } catch (_) { toast("Copy not permitted by browser – select the text manually.", true); } });
    $("[data-mailto]", card).addEventListener("click", () => { const v = vals(); location.href = `mailto:${encodeURIComponent(v.to)}?subject=${encodeURIComponent(v.subject)}&body=${encodeURIComponent(v.body)}`; });
  });
}

function tabReports(el, p) {
  const kinds = [["comparison", "Supplier comparison report"], ["technical", "Technical compliance report"], ["commercial", "Commercial evaluation report"],
    ["recommendation", "Final procurement recommendation"], ["evidence", "Evidence and audit report"], ["full", "Complete evaluation (all sections)"]];
  el.innerHTML = `<div class="card"><h2>Download reports</h2><p class="muted small">Generated from the latest evaluation (${esc(state.results.finished)}). Includes evidence references, calculations and the approval status.</p>
    <div class="table-wrap"><table><thead><tr><th>Report</th><th>PDF</th><th>Excel</th></tr></thead><tbody>
    ${kinds.map(([k, l]) => `<tr><td>${esc(l)}</td><td><a class="btn sm" href="/api/projects/${p.id}/reports/${k}.pdf" download>PDF</a></td><td><a class="btn sm" href="/api/projects/${p.id}/reports/${k}.xlsx" download>Excel</a></td></tr>`).join("")}
    </tbody></table></div></div>`;
}

function tabApproval(el, p) {
  const d = state.results.decision;
  const approvals = p.approvals || [];
  const canApprove = !["BLOCKED – TECHNICAL NON-COMPLIANCE", "NO QUALIFIED SUPPLIER"].includes(d.outcome);
  el.innerHTML = `${outcomeBox(d)}<div class="card"><h2>Human approval</h2>
    <p>AMBER prepares recommendations only. <strong>No purchase order is issued and no email is sent</strong> by this application. Record your decision below; it is written to the audit trail.</p>
    ${d.outcome !== "RECOMMENDED" ? `<div class="demo-banner">The outcome is <strong>${esc(d.outcome)}</strong>. ${canApprove ? "Approving now requires a written override justification." : "Approval is not possible – no supplier qualifies."}</div>` : ""}
    <form id="apForm"><div class="grid cols-2"><div class="field"><label for="a_name">Approver name *</label><input id="a_name" required minlength="2" autocomplete="name"></div>
      <div class="field"><label for="a_dec">Decision</label><select id="a_dec">${canApprove ? `<option value="approve">Approve recommendation</option>` : ""}<option value="request_information">Request more information</option><option value="reject">Reject</option></select></div></div>
      <div class="field"><label for="a_com">Comment</label><textarea id="a_com" maxlength="2000"></textarea></div>
      ${d.outcome !== "RECOMMENDED" && canApprove ? `<div class="field"><label for="a_ovr">Override justification <span class="hint">(required to approve; min. 20 characters)</span></label><textarea id="a_ovr" maxlength="2000"></textarea></div>` : ""}
      <div id="apErr"></div><button class="btn primary" type="submit">Record decision</button></form></div>
    <div class="card"><h2>Approval history</h2>${approvals.length ? `<ul class="activity">${approvals.map((a) => `<li>${statusBadge(a.decision)} <strong>${esc(a.approver)}</strong> · ${when(a.created)}<br><span class="small">${esc(a.comment)}</span></li>`).join("")}</ul>` : `<p class="muted">No decision recorded yet.</p>`}</div>`;
  $("#apForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { approver: $("#a_name").value.trim(), decision: $("#a_dec").value, comment: $("#a_com").value, override_reason: $("#a_ovr")?.value || null };
    if (body.approver.length < 2) { $("#apErr").innerHTML = `<div class="error-box">Enter the approver's name.</div>`; return; }
    try { const r = await api(`/api/projects/${p.id}/approval`, { method: "POST", json: body }); toast(r.note); router(); }
    catch (err) { $("#apErr").innerHTML = `<div class="error-box">${esc(err.message)}</div>`; }
  });
}

// ------------------------------------------------------------------ history & settings
async function renderHistory() {
  loading();
  const [runs, projects] = await Promise.all([api("/api/history"), api("/api/projects")]);
  main.innerHTML = `<div class="page-head"><div><h1>History</h1><p class="muted">Previously evaluated procurement projects and every evaluation run.</p></div></div>
    <div class="card"><h2>Projects</h2>${projects.length ? `<div class="table-wrap"><table><thead><tr><th>Project</th><th>Status</th><th>Latest outcome</th><th class="num">Docs</th><th>Updated</th></tr></thead><tbody>
      ${projects.map((p) => `<tr><td><a href="#/project/${p.id}">${esc(p.name)}</a></td><td>${statusBadge(p.status)}</td><td>${p.outcome ? statusBadge(p.outcome) : "—"}</td><td class="num">${p.documents}</td><td class="small muted">${when(p.updated)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">No projects yet.</div>`}</div>
    <div class="card"><h2>Evaluation runs</h2>${runs.length ? `<div class="table-wrap"><table><thead><tr><th>When</th><th>Project</th><th>Outcome</th></tr></thead><tbody>
      ${runs.map((r) => `<tr><td class="small">${when(r.created)}</td><td><a href="#/project/${r.project_id}/comparison">${esc(r.project_name)}</a></td><td>${statusBadge(r.outcome)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">No evaluations yet.</div>`}</div>`;
}

async function renderSettings() {
  loading();
  const s = await api("/api/settings");
  const tools = await api("/api/mcp/tools");
  const pr = s.preferences;
  main.innerHTML = `<div class="page-head"><div><h1>Settings</h1></div></div>
    <div class="card"><h2>AI model / API</h2><p>${s.llm.connected ? statusBadge("COMPLETE") : statusBadge("draft")} ${esc(s.llm.message)}</p>
      <p class="small muted">${esc(s.configuration_note)} To enable Claude summaries set <code>AMBER_LLM_PROVIDER=anthropic</code> and <code>ANTHROPIC_API_KEY</code> in <code>.env</code> (see <code>.env.example</code>), then restart. Decisions always remain rule-based and evidence-checked.</p></div>
    <div class="card"><h2>Project preferences</h2><form id="prefForm">
      <div class="grid cols-2"><div class="field"><label for="p_cur">Default base currency</label><input id="p_cur" maxlength="3" value="${esc(pr.default_currency)}"></div>
      <div class="field"><label for="p_df">Default ambiguous date format</label><select id="p_df"><option value="dmy" ${pr.date_format === "dmy" ? "selected" : ""}>Day/Month/Year</option><option value="mdy" ${pr.date_format === "mdy" ? "selected" : ""}>Month/Day/Year</option></select></div></div>
      <label class="check"><input type="checkbox" id="p_tax" ${pr.include_tax ? "checked" : ""}> Include taxes in comparisons by default</label>
      <label class="check"><input type="checkbox" id="p_inst" ${pr.requires_installation ? "checked" : ""}> Installation required by default</label>
      <button class="btn primary" type="submit">Save preferences</button></form></div>
    <div class="card"><h2>Document processing</h2><dl class="kv"><dt>Max upload size</dt><dd>${esc(s.max_upload_mb)} MB (AMBER_MAX_UPLOAD_MB)</dd><dt>OCR for scanned PDFs</dt><dd>${s.ocr_available ? "Available (Tesseract)" : "Not installed – scanned pages flagged unreadable"}</dd>
      <dt>Supported formats</dt><dd>PDF, DOCX, XLSX/XLSM, CSV, TXT</dd><dt>Data folder</dt><dd>${esc(s.data_dir)}</dd></dl>
      <p class="small muted">Terminology used to match requirement wording (synonyms, units, standards) is configurable in <code>amber/parsing/terminology.json</code>.</p></div>
    <div class="card"><h2>MCP tools exposed</h2><ul class="clean small">${tools.tools.map((t) => `<li><code>${esc(t.name)}</code> – ${esc(t.description)}</li>`).join("")}</ul></div>`;
  $("#prefForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { state.prefs = await api("/api/settings", { method: "PUT", json: { default_currency: $("#p_cur").value.toUpperCase(), date_format: $("#p_df").value, include_tax: $("#p_tax").checked, requires_installation: $("#p_inst").checked } }); toast("Preferences saved."); }
    catch (err) { toast(err.message, true); }
  });
}

// ------------------------------------------------------------------ boot
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
loadStatus().then(router);
