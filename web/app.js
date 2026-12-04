/* ScamGraph web UI. Plain JS, no build step. All text from the API is escaped
   before it reaches the page: scam page content is data, never markup. */

const TYPE_COLORS = {
  domain: "#2f5bea", upi: "#c0392b", phone: "#d35400", kit: "#8e44ad",
  cert: "#16a085", nameserver: "#7f8c8d", ip: "#95a5a6", analytics: "#b7791f",
};
const REJECT_LABELS = {
  shared_only: "Only shares busy infrastructure",
  time_mismatch: "Same server, different time",
  warning_mention: "Awareness page naming it as a warning",
};
const VERDICT_CLASS = {
  "Likely legitimate": "ok", "Likely impersonation": "bad",
  "Inactive entity": "warn", "Unverified": "warn",
};

const $ = (sel) => document.querySelector(sel);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const typeOf = (id) => id.split(":")[0];
const valueOf = (id) => id.slice(id.indexOf(":") + 1);

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" }, ...options,
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
  return body;
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function busy(button, isBusy, label) {
  if (isBusy) { button.dataset.label = button.textContent; button.textContent = label; }
  else if (button.dataset.label) button.textContent = button.dataset.label;
  button.disabled = isBusy;
}

/** Make every [ev-00123] / [campaign/K1] / [registry/...] reference clickable. */
function linkCitations(text) {
  return esc(text).replace(/\[(ev-\d{5})\]/g, '<span class="ev" data-ev="$1">[$1]</span>')
    .replace(/\[campaign\/(K\d+)\]/g, '<span class="ev" data-campaign="$1">[campaign/$1]</span>');
}

/* ---------------- tabs ---------------- */

function showView(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  if (name === "campaigns") loadCampaigns();
  if (name === "kundli") loadKundliSamples();
}
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => showView(tab.dataset.view)));

/* ---------------- graph helpers ---------------- */

function legend(el, types) {
  el.innerHTML = [...types].sort().map((t) => `<span style="--c:${TYPE_COLORS[t] || "#999"}">${t}</span>`).join("");
}

function makeGraph(container, elements, layout) {
  return cytoscape({
    container, elements, layout, wheelSensitivity: 0.25, minZoom: 0.2, maxZoom: 3,
    style: [
      { selector: "node", style: {
        "background-color": (n) => TYPE_COLORS[n.data("type")] || "#999",
        label: "data(label)", "font-size": 9, color: "#334", "text-valign": "bottom",
        "text-margin-y": 4, width: 16, height: 16, "text-max-width": 120, "text-wrap": "ellipsis" } },
      { selector: "node[?seed]", style: { width: 28, height: 28, "border-width": 4, "border-color": "#111827", "font-weight": 700, "font-size": 11 } },
      { selector: "node[?shared]", style: { "background-opacity": 0.25, "border-width": 1.5, "border-style": "dashed", "border-color": "#8a94a6" } },
      { selector: "edge", style: {
        width: (e) => 1 + 3 * (e.data("weight") || 0.4), "line-color": "#c5ccd8",
        "curve-style": "bezier", opacity: 0.85 } },
      { selector: ":selected", style: { "border-width": 3, "border-color": "#f39c12", "line-color": "#f39c12" } },
      { selector: ".faded", style: { opacity: 0.15 } },
    ],
  });
}

const RELATION_WEIGHT = {
  collects_to: 0.9, embeds_analytics: 0.9, phone_linked_upi: 0.85, lists_contact: 0.85,
  serves_cert: 0.85, uses_kit: 0.55, hosted_on: 0.5, uses_nameserver: 0.4,
};

function focusNode(cy, id) {
  if (!cy) return;
  const node = cy.getElementById(id);
  if (!node.length) return;
  cy.elements().unselect().removeClass("faded");
  cy.elements().not(node.closedNeighborhood()).addClass("faded");
  node.select();
  cy.animate({ center: { eles: node }, zoom: 1.4 }, { duration: 300 });
}

async function showEvidence(target, evidenceId) {
  try {
    const ev = await api(`/api/evidence/${encodeURIComponent(evidenceId)}`);
    target.innerHTML = `
      <h3>Evidence <code>${esc(ev.id)}</code></h3>
      <dl>
        <dt>Relation</dt><dd>${esc(ev.relation.replaceAll("_", " "))}</dd>
        <dt>From</dt><dd><code>${esc(ev.subject_value)}</code></dd>
        <dt>To</dt><dd><code>${esc(ev.object_value)}</code></dd>
        <dt>Source</dt><dd>${esc(ev.source.replaceAll("_", " "))}</dd>
        <dt>Observed</dt><dd>${esc(ev.observed_at)}</dd>
        ${ev.detail ? `<dt>Detail</dt><dd>${esc(ev.detail)}</dd>` : ""}
      </dl>`;
  } catch (err) { toast(err.message); }
}

/* ---------------- Part A: pivot ---------------- */

const state = { pivot: null, cy: null, campaignCy: null, campaigns: null, samples: null };

function renderPivotGraph(result) {
  const nodes = new Map();
  const edges = new Map();
  const links = new Map(result.links.map((l) => [l.id, l]));
  const addNode = (id) => {
    if (nodes.has(id)) return;
    const link = links.get(id);
    nodes.set(id, { data: {
      id, type: typeOf(id), label: link ? link.value : valueOf(id), seed: id === result.seed,
      shared: Boolean(link && link.shared), hops: link ? link.hops : 0 } });
  };
  addNode(result.seed);
  for (const link of result.links) {
    addNode(link.id);
    for (const step of link.path) {
      addNode(step.source); addNode(step.target);
      if (!edges.has(step.evidence_id)) {
        edges.set(step.evidence_id, { data: {
          id: step.evidence_id, source: step.source, target: step.target,
          relation: step.relation, weight: RELATION_WEIGHT[step.relation] ?? 0.4 } });
      }
    }
  }
  const elements = [...nodes.values(), ...edges.values()];
  if (state.cy) state.cy.destroy();
  state.cy = makeGraph($("#pivot-graph"), elements, {
    name: "cose", animate: false, randomize: false, nodeRepulsion: 9000, idealEdgeLength: 60,
  });
  legend($("#pivot-legend"), new Set([...nodes.values()].map((n) => n.data.type)));

  state.cy.on("tap", "node", (e) => showLink(e.target.id()));
  state.cy.on("tap", "edge", (e) => showEvidence($("#pivot-detail"), e.target.id()));
  state.cy.on("tap", (e) => { if (e.target === state.cy) state.cy.elements().removeClass("faded"); });
}

function showLink(id) {
  const detail = $("#pivot-detail");
  const result = state.pivot;
  focusNode(state.cy, id);
  if (id === result.seed) {
    detail.innerHTML = `<h3>Seed</h3><p><code>${esc(result.seed_value)}</code></p>
      <p class="muted small">Everything in the graph is reached from here through evidence records.</p>`;
    return;
  }
  const link = result.links.find((l) => l.id === id);
  if (!link) { detail.innerHTML = `<h3>${esc(valueOf(id))}</h3>`; return; }
  detail.innerHTML = `
    <h3><code>${esc(link.value)}</code></h3>
    <dl>
      <dt>Type</dt><dd>${esc(link.type)}</dd>
      <dt>Confidence</dt><dd><span class="badge ${esc(link.level)}">${link.confidence.toFixed(2)} · ${esc(link.level)}</span></dd>
      <dt>Hops</dt><dd>${link.hops}</dd>
      <dt>Corroboration</dt><dd>${link.corroborations} independent connection(s)</dd>
      ${link.shared ? `<dt>Note</dt><dd>Shared infrastructure: shown for context, never used to link sites.</dd>` : ""}
    </dl>
    <h4>Why</h4><p>${linkCitations(link.reason)}</p>
    <h4>Evidence path</h4>
    <ul class="path">${link.path.map((s) => `<li>${linkCitations(s.text)}</li>`).join("")}</ul>`;
}

function renderLinksTable(result) {
  const rows = result.links.filter((l) => !l.shared).map((l) => `
    <tr class="clickable" data-id="${esc(l.id)}">
      <td><code>${esc(l.value)}</code></td><td>${esc(l.type)}</td>
      <td><span class="badge ${esc(l.level)}">${l.confidence.toFixed(2)}</span></td><td>${l.hops}</td>
    </tr>`).join("");
  $("#links-table").innerHTML = `<thead><tr><th>Indicator</th><th>Type</th><th>Confidence</th><th>Hops</th></tr></thead><tbody>${rows}</tbody>`;
  $("#links-table").parentElement.classList.add("wrap-table");
}

function renderRejected(result) {
  const groups = {};
  for (const r of result.rejected) (groups[r.kind] ||= []).push(r);
  const kinds = Object.keys(groups);
  if (!kinds.length) { $("#rejected-list").innerHTML = `<p class="muted">Nothing was rejected.</p>`; return; }
  $("#rejected-list").innerHTML = kinds.map((kind) => `
    <div class="group-title">${esc(REJECT_LABELS[kind] || kind)} (${groups[kind].length})</div>
    ${groups[kind].slice(0, 6).map((r) => `
      <div class="reject"><b><code>${esc(r.value)}</code></b>
        <div class="why">${esc(r.reason)} ${r.evidence_id ? `<span class="ev" data-ev="${esc(r.evidence_id)}">[${esc(r.evidence_id)}]</span>` : ""}</div>
      </div>`).join("")}
    ${groups[kind].length > 6 ? `<p class="muted small">and ${groups[kind].length - 6} more</p>` : ""}`).join("");
}

async function renderSummary(result) {
  const owned = result.links.filter((l) => !l.shared);
  const count = (level) => owned.filter((l) => l.level === level).length;
  const rejected = Object.values(result.rejected_counts).reduce((a, b) => a + b, 0);
  let campaignStat = "";
  try {
    const where = await api(`/api/case-for-seed?seed=${encodeURIComponent(result.seed_value)}`);
    campaignStat = where.campaign
      ? `<div class="stat link" data-open-campaign="${esc(where.campaign)}"><b>${esc(where.campaign)} →</b><span>campaign · open case file</span></div>`
      : `<div class="stat"><b>None</b><span>not part of a detected campaign</span></div>`;
  } catch { /* summary still renders without it */ }
  $("#pivot-summary").innerHTML = `
    <div class="stat"><b>${owned.length}</b><span>linked indicators</span></div>
    <div class="stat"><b>${count("high")} / ${count("medium")} / ${count("low")}</b><span>high / medium / low</span></div>
    <div class="stat"><b>${rejected}</b><span>deliberately not linked</span></div>
    <div class="stat"><b>${result.elapsed_ms} ms</b><span>pivot time</span></div>
    ${campaignStat}`;
}

async function runPivot(seed) {
  const button = $("#seed-form button[type=submit]");
  busy(button, true, "Pivoting…");
  try {
    const result = await api(`/api/pivot?seed=${encodeURIComponent(seed)}`);
    state.pivot = result;
    $("#pivot-empty").classList.add("hidden");
    $("#pivot-result").classList.remove("hidden");
    renderPivotGraph(result);
    renderLinksTable(result);
    renderRejected(result);
    await renderSummary(result);
    $("#pivot-detail").innerHTML = `<h3>Details</h3><p class="muted">Select something in the graph.</p>`;
    return true;
  } catch (err) {
    toast(err.message);
    return false;
  } finally {
    busy(button, false);
  }
}

/* ---------------- AI investigator ---------------- */

async function runInvestigator(seed) {
  const button = $("#ask-ai");
  const panel = $("#ai-panel");
  busy(button, true, "Investigating…");
  panel.classList.remove("hidden");
  $("#ai-mode").textContent = "running";
  $("#ai-steps").innerHTML = "";
  $("#ai-report").innerHTML = `<p class="muted">The investigator is calling ScamGraph's tools…</p>`;
  try {
    const run = await api("/api/investigate", { method: "POST", body: JSON.stringify({ seed }) });
    const live = run.mode.startsWith("groq:");
    $("#ai-mode").className = `badge ${live ? "accent" : ""}`;
    $("#ai-mode").textContent = `${live ? run.mode.replace("groq:", "Groq · ") : "Offline investigator"} · ${run.duration_s}s`;
    $("#ai-steps").innerHTML = run.steps.map((s) => `
      <li><code>${esc(s.tool)}(${esc(Object.values(s.arguments).join(", "))})</code> → ${esc(s.summary)}</li>`).join("")
      + (run.note ? `<li class="small">${esc(run.note)}</li>` : "");
    $("#ai-report").innerHTML = run.report.split("\n").filter(Boolean)
      .map((line) => `<p>${linkCitations(line)}</p>`).join("");
    $("#ai-removed-count").textContent = run.removed_sentences.length;
    $("#ai-removed").innerHTML = run.removed_sentences.map((r) => `
      <li>${esc(r.text)}<span class="why">${esc(r.reason)}</span></li>`).join("")
      || `<li class="muted">Nothing was removed.</li>`;
  } catch (err) {
    $("#ai-report").innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    $("#ai-mode").textContent = "error";
  } finally {
    busy(button, false);
  }
}

/* ---------------- search box ---------------- */

$("#seed-form").addEventListener("submit", (e) => {
  e.preventDefault();
  runPivot($("#seed-input").value.trim());
});
$("#ask-ai").addEventListener("click", async () => {
  const seed = $("#seed-input").value.trim();
  if (!seed) { toast("Enter an indicator first."); return; }
  if (!state.pivot || state.pivot.seed_value !== seed) {
    if (!(await runPivot(seed))) return;
  }
  runInvestigator(seed);
  $("#ai-panel").scrollIntoView({ behavior: "smooth", block: "start" });
});
document.querySelectorAll(".chip[data-seed]").forEach((chip) => chip.addEventListener("click", () => {
  $("#seed-input").value = chip.dataset.seed;
  runPivot(chip.dataset.seed);
}));

let suggestTimer;
$("#seed-input").addEventListener("input", (e) => {
  clearTimeout(suggestTimer);
  const q = e.target.value.trim();
  if (q.length < 3) return;
  suggestTimer = setTimeout(async () => {
    const hits = await api(`/api/indicators?q=${encodeURIComponent(q)}&limit=12`).catch(() => []);
    $("#seed-suggestions").innerHTML = hits.map((h) => `<option value="${esc(h.value)}">${esc(h.type)}</option>`).join("");
  }, 200);
});

/* ---------------- Parts B + C: campaigns and case files ---------------- */

async function loadCampaigns(force = false) {
  if (state.campaigns && !force) return;
  try {
    state.campaigns = await api("/api/campaigns");
  } catch (err) { toast(err.message); return; }
  $("#campaign-cards").innerHTML = state.campaigns.map((c) => `
    <div class="ccard" data-campaign="${esc(c.id)}">
      <h4>${esc(c.id)} · ${esc(c.scam_type)}</h4>
      <div class="meta">${esc(c.active_from)} → ${esc(c.active_to)}</div>
      <div class="nums">
        <span><b>${c.domains.length}</b> sites</span>
        <span><b>${c.upi_ids.length}</b> UPI IDs</span>
        <span><b>${c.phones.length}</b> phones</span>
        <span><b>${c.victim_reports}</b> reports</span>
      </div>
    </div>`).join("");
}

async function openCampaign(id) {
  showView("campaigns");
  await loadCampaigns();
  document.querySelectorAll(".ccard").forEach((c) => c.classList.toggle("active", c.dataset.campaign === id));
  let graph, caseFile;
  try {
    [graph, caseFile] = await Promise.all([
      api(`/api/campaigns/${encodeURIComponent(id)}/graph`), api(`/api/case/${encodeURIComponent(id)}.json`)]);
  } catch (err) { toast(err.message); return; }

  $("#campaign-detail").classList.remove("hidden");
  $("#campaign-title").textContent = caseFile.title;
  $("#case-pdf").href = `/api/case/${id}.pdf`;
  $("#case-json").href = `/api/case/${id}.json`;

  const elements = [
    ...graph.nodes.map((n) => ({ data: { id: n.id, type: n.type, label: n.type === "domain" || n.type === "upi" ? n.value : "" , value: n.value } })),
    ...graph.edges.map((e) => ({ data: { id: e.id, source: e.source, target: e.target, relation: e.relation, weight: RELATION_WEIGHT[e.relation] ?? 0.4 } })),
  ];
  if (state.campaignCy) state.campaignCy.destroy();
  state.campaignCy = makeGraph($("#campaign-graph"), elements, { name: "cose", animate: false, randomize: false, nodeRepulsion: 9000, idealEdgeLength: 60 });
  state.campaignCy.on("tap", "edge", (e) => showEvidence($("#campaign-side"), e.target.id()));
  state.campaignCy.on("tap", "node", (e) => {
    focusNode(state.campaignCy, e.target.id());
    $("#campaign-side").innerHTML = `<h3><code>${esc(e.target.data("value"))}</code></h3>
      <p class="muted">${esc(e.target.data("type"))} · ${e.target.degree()} evidence link(s) inside this campaign</p>
      <button class="secondary" data-pivot="${esc(e.target.data("value"))}">Pivot from here</button>`;
  });

  const facts = Object.entries(caseFile.key_facts).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  $("#campaign-side").innerHTML = `
    <h3>Summary</h3>
    <p>${esc(caseFile.summary)}</p>
    <p><span class="badge accent">${esc(caseFile.assessment)}</span></p>
    <dl>${facts}</dl>
    ${caseFile.flagged_pages.length ? `<h4>Pages with text aimed at automated tools</h4>
      <p class="small">${caseFile.flagged_pages.map((p) => `<code>${esc(p)}</code>`).join(", ")}: treated as data and ignored.</p>` : ""}
    <h4>Limitations</h4>
    <ul class="plain small">${caseFile.limitations.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`;

  $("#campaign-actions").innerHTML = caseFile.top_actions.map((a) => `<li>${esc(a)}</li>`).join("");
  $("#campaign-excluded").innerHTML = Object.entries(caseFile.not_included)
    .map(([k, v]) => `<li>${esc(k)}: ${v}</li>`).join("")
    + caseFile.not_included_examples.slice(0, 3).map((x) => `<li class="small"><code>${esc(x)}</code></li>`).join("");
  $("#campaign-drafts").innerHTML = caseFile.takedown_drafts.map((d, i) => `
    <details class="draft">
      <summary><b>To:</b> ${esc(d.to)} · ${esc(d.subject)}</summary>
      <pre id="draft-${i}">Subject: ${esc(d.subject)}\n\n${esc(d.body)}</pre>
      <div class="row"><button class="secondary" data-copy="draft-${i}">Copy</button></div>
    </details>`).join("");
}

/* ---------------- Part D: Business Kundli ---------------- */

async function loadKundliSamples() {
  if (state.samples) return;
  try { state.samples = await api("/api/kundli/samples"); } catch { return; }
  $("#kundli-samples").innerHTML = state.samples.map((s) => `
    <button class="sample" data-sample="${esc(s.id)}"><b>${esc(s.id)}</b>${esc(s.text)}</button>`).join("");
}

async function runKundli() {
  const text = $("#kundli-text").value.trim();
  if (!text) { toast("Enter a business name or paste a message."); return; }
  const button = $("#kundli-run");
  busy(button, true, "Checking…");
  try {
    const r = await api("/api/kundli", { method: "POST", body: JSON.stringify({ text }) });
    const tone = VERDICT_CLASS[r.verdict] || "warn";
    const color = { ok: "var(--high)", bad: "var(--danger)", warn: "var(--medium)" }[tone];
    const statusClass = (s) => `status-${s.toLowerCase().replace(/\s/g, "")}`;
    $("#kundli-result").innerHTML = `
      <div class="verdict ${tone}">
        <span class="label">${esc(r.verdict)}</span>
        <div class="meter"><div style="width:${r.trust_score}%;background:${color}"></div></div>
        <b>${r.trust_score}/100</b>
      </div>
      <p>${esc(r.explanation)}</p>
      <div class="detail"><dl>
        <dt>Matched</dt><dd>${esc(r.matched_name || "No registered business matched")}</dd>
        ${r.similar_names.length ? `<dt>Similar names</dt><dd>${r.similar_names.map(esc).join(", ")}</dd>` : ""}
      </dl></div>
      ${r.claims.length ? `<h4>What the message claims</h4><ul class="plain">${r.claims.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
      <h4>Every check, with its source</h4>
      <div class="wrap-table"><table class="table">
        <thead><tr><th>Check</th><th>Status</th><th>Detail</th><th>Source</th><th>Effect</th></tr></thead>
        <tbody>${r.findings.map((f) => `
          <tr><td>${esc(f.field)}</td><td class="${statusClass(f.status)}">${esc(f.status)}</td>
          <td>${esc(f.detail)}</td><td><code class="small">${esc(f.source || "—")}</code></td>
          <td class="effect ${f.effect > 0 ? "pos" : f.effect < 0 ? "neg" : ""}">${f.effect > 0 ? "+" : ""}${f.effect || ""}</td></tr>`).join("")}
        </tbody></table></div>`;
  } catch (err) {
    toast(err.message);
  } finally {
    busy(button, false);
  }
}
$("#kundli-run").addEventListener("click", runKundli);

/* ---------------- Bonus: ingest ---------------- */

$("#ingest-load").addEventListener("click", async () => {
  try {
    const sample = await api("/api/ingest/sample");
    $("#ingest-text").value = JSON.stringify({ indicators: sample.indicators, evidence: sample.evidence }, null, 2);
  } catch (err) { toast(err.message); }
});

$("#ingest-run").addEventListener("click", async () => {
  let payload;
  try { payload = JSON.parse($("#ingest-text").value); } catch { toast("That is not valid JSON."); return; }
  const button = $("#ingest-run");
  busy(button, true, "Adding…");
  try {
    const r = await api("/api/ingest", { method: "POST", body: JSON.stringify(payload) });
    state.campaigns = null;  // campaigns were recomputed on the server
    $("#ingest-result").innerHTML = `
      <h3>Added ${r.added_indicators} indicators and ${r.added_evidence} evidence records</h3>
      <h4>Where the new indicators landed</h4>
      <table class="table"><tbody>${Object.entries(r.placed).map(([value, cid]) => `
        <tr><td><code>${esc(value)}</code></td><td>${cid
          ? `<span class="badge high stat-link" data-open-campaign="${esc(cid)}">joined ${esc(cid)}</span>`
          : `<span class="badge">not linked to any campaign</span>`}</td></tr>`).join("")}</tbody></table>
      <h4>Campaign sizes after recomputing</h4>
      <p>${r.campaigns.map((c) => `${esc(c.id)}: ${c.size}`).join(" · ")}</p>
      <p class="muted small">No rebuild or restart. Pivot from a new indicator to see its evidence.</p>`;
  } catch (err) {
    toast(err.message);
  } finally {
    busy(button, false);
  }
});

/* ---------------- shared click handling ---------------- */

document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-ev],[data-campaign],[data-open-campaign],[data-id],[data-pivot],[data-copy],[data-sample]");
  if (!t) return;
  if (t.dataset.ev) {
    const inPivot = t.closest("#view-investigate");
    if (inPivot && state.cy && state.cy.getElementById(t.dataset.ev).length) {
      state.cy.elements().unselect();
      state.cy.getElementById(t.dataset.ev).select();
    }
    showEvidence(inPivot ? $("#pivot-detail") : $("#campaign-side"), t.dataset.ev);
    if (inPivot) $("#pivot-detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else if (t.dataset.openCampaign) {
    openCampaign(t.dataset.openCampaign);
  } else if (t.dataset.campaign) {
    openCampaign(t.dataset.campaign);
  } else if (t.dataset.id) {
    showLink(t.dataset.id);
    $("#pivot-graph").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else if (t.dataset.pivot) {
    showView("investigate");
    $("#seed-input").value = t.dataset.pivot;
    runPivot(t.dataset.pivot);
  } else if (t.dataset.copy) {
    navigator.clipboard.writeText($(`#${t.dataset.copy}`).textContent).then(() => toast("Copied"));
  } else if (t.dataset.sample) {
    const sample = state.samples.find((s) => s.id === t.dataset.sample);
    $("#kundli-text").value = sample.text;
    runKundli();
  }
});
