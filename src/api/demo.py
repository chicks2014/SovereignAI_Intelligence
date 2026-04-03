"""Interactive demo page — The Suspicious $50K Wire Transfer."""

DEMO_QUERY = (
    "Review $50,000 wire transfer from ACME Offshore Holdings LLC to account ending 7734. "
    "Sender is an unknown shell company registered in Delaware with no operating history. "
    "Destination is an offshore jurisdiction in the Cayman Islands. "
    "Three prior transactions of $9,800 each were made in the past 48 hours from the same entity. "
    "Assess AML/KYC compliance risk and check for structuring / smurfing patterns."
)

# NOTE: All JS backslash sequences inside _HTML_TEMPLATE must use \\ so they survive
# Python string processing. The rendered HTML will contain single backslash, which
# JavaScript then interprets correctly (e.g. \\n → \n in HTML → newline in JS).

_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Sovereign AI — AML Compliance Demo</title>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{background:#0d1117;color:#c9d1d9;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;min-height:100vh;padding:0 0 4rem}

/* ── Header ── */
.header{background:#161b22;border-bottom:1px solid #21262d;padding:1rem 2rem;display:flex;align-items:center;justify-content:space-between}
.header-title{display:flex;align-items:center;gap:.75rem}
.header-title h1{font-size:1.25rem;font-weight:700;color:#e6edf3}
.badge{font-size:.65rem;font-weight:700;text-transform:uppercase;letter-spacing:.08em;background:#0d1117;border:1px solid #30363d;color:#8b949e;padding:.2rem .5rem;border-radius:4px}
.badge.air-gap{border-color:#388bfd33;color:#388bfd}
.header-health{font-size:.8rem;display:flex;align-items:center;gap:.4rem}
.health-dot{width:8px;height:8px;border-radius:50%;background:#21262d;transition:background .3s}
.health-dot.ready{background:#3fb950}
.health-dot.init{background:#f59e0b;animation:pulse 1s infinite}
.health-dot.error{background:#f85149}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}

/* ── Page body ── */
.page{max-width:1200px;margin:0 auto;padding:2rem}
.page-title{font-size:1.9rem;font-weight:800;color:#e6edf3;line-height:1.2}
.page-sub{color:#8b949e;margin-top:.35rem;margin-bottom:1.5rem;font-size:.95rem}

/* ── Transaction card ── */
.txn-card{background:#161b22;border:1px solid #f59e0b44;border-left:4px solid #f59e0b;border-radius:8px;padding:1.25rem 1.5rem;margin-bottom:1.75rem}
.txn-header{display:flex;align-items:center;gap:.6rem;margin-bottom:1rem}
.txn-header .badge{font-size:.65rem}
.txn-alert{font-size:.85rem;font-weight:700;color:#f59e0b;text-transform:uppercase;letter-spacing:.06em}
.txn-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:.75rem}
.txn-field label{font-size:.7rem;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:#484f58;display:block;margin-bottom:.2rem}
.txn-field span{font-size:.9rem;color:#e6edf3;font-weight:500}
.txn-field span.danger{color:#f85149}
.txn-field span.warn{color:#f59e0b}
.prior-txns{margin-top:1rem;padding-top:1rem;border-top:1px solid #21262d}
.prior-txns label{font-size:.7rem;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:#484f58;display:block;margin-bottom:.5rem}
.prior-txn-list{display:flex;gap:.5rem;flex-wrap:wrap}
.txn-pill{background:#21262d;border:1px solid #30363d;border-radius:20px;padding:.25rem .75rem;font-size:.8rem;color:#c9d1d9}
.txn-pill .amount{color:#f85149;font-weight:600}

/* ── Controls ── */
.controls{display:flex;align-items:center;gap:1rem;margin-bottom:1.5rem;flex-wrap:wrap}
.run-btn{background:#00e5ff;color:#0d1117;font-weight:700;font-size:.95rem;padding:.65rem 1.75rem;border:none;border-radius:6px;cursor:pointer;transition:background .15s;display:flex;align-items:center;gap:.5rem}
.run-btn:hover:not(:disabled){background:#29eeff}
.run-btn:disabled{background:#21262d;color:#484f58;cursor:not-allowed}
.status-pill{font-size:.8rem;color:#8b949e;background:#161b22;border:1px solid #21262d;padding:.3rem .8rem;border-radius:20px;display:flex;align-items:center;gap:.4rem}
.spinner-sm{display:inline-block;width:10px;height:10px;border:2px solid #21262d;border-top-color:#00e5ff;border-radius:50%;animation:spin .6s linear infinite;flex-shrink:0}
@keyframes spin{to{transform:rotate(360deg)}}

/* ── Pipeline grid ── */
.pipeline-label{font-size:.75rem;font-weight:600;text-transform:uppercase;letter-spacing:.08em;color:#484f58;margin-bottom:.75rem}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin-bottom:1.75rem}
.card{background:#161b22;border:1px solid #21262d;border-radius:8px;padding:1.25rem;position:relative;min-height:120px;transition:border-color .3s,background .25s}
.step-num{position:absolute;top:.85rem;left:1rem;font-size:2.5rem;font-weight:800;color:#21262d;line-height:1;transition:color .3s;pointer-events:none;user-select:none}
.card-body{padding-left:3.5rem}
.agent-lbl{font-size:.7rem;font-weight:700;text-transform:uppercase;letter-spacing:.07em;color:#484f58;transition:color .3s}
.card-title{font-size:1rem;font-weight:700;color:#8b949e;margin:.25rem 0 .4rem;display:flex;align-items:center;gap:.4rem;transition:color .3s}
.card-detail{font-size:.8rem;color:#484f58;line-height:1.5;transition:color .3s}

/* Card states */
.card.waiting{opacity:.5}
.card.active{border-color:#00e5ff;background:#0d1f2d}
.card.active .step-num{color:#00e5ff}
.card.active .agent-lbl{color:#00e5ff}
.card.active .card-title{color:#e6edf3}
.card.active .card-detail{color:#8b949e}
.card.done{border-color:#388bfd}
.card.done .step-num{color:#388bfd}
.card.done .agent-lbl{color:#388bfd}
.card.done .card-title{color:#e6edf3}
.card.done .card-detail{color:#8b949e}
.card.retry{border-color:#f85149;background:#1a0f0f}
.card.retry .step-num{color:#f85149}
.card.retry .agent-lbl{color:#f85149}
.card.retry .card-title{color:#ffa198}
.card.retry .card-detail{color:#8b949e}
.card.final{border-color:#3fb950;background:#0d1a0f}
.card.final .step-num{color:#3fb950}
.card.final .agent-lbl{color:#3fb950}
.card.final .card-title{color:#e6edf3}
.card.final .card-detail{color:#8b949e}

/* ── Result panel ── */
.result-wrap{display:none}
.result-wrap.show{display:block}
.verdict-bar{border-radius:8px 8px 0 0;padding:1.25rem 1.5rem;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:1rem}
.verdict-bar.blocked{background:#1a0a0a;border:2px solid #f85149;border-bottom:none}
.verdict-bar.approved{background:#0a1a0a;border:2px solid #3fb950;border-bottom:none}
.verdict-title{font-size:1.4rem;font-weight:800}
.verdict-title.blocked{color:#f85149}
.verdict-title.approved{color:#3fb950}
.score-wrap{text-align:right}
.score-num{font-size:2rem;font-weight:800;color:#e6edf3;line-height:1}
.score-label{font-size:.7rem;text-transform:uppercase;letter-spacing:.06em;color:#8b949e}
.risk-bar-wrap{padding:0 1.5rem;background:#161b22;border-left:2px solid #21262d;border-right:2px solid #21262d}
.risk-bar-wrap.blocked{border-left-color:#f85149;border-right-color:#f85149}
.risk-bar-wrap.approved{border-left-color:#3fb950;border-right-color:#3fb950}
.risk-bar{height:6px;background:#21262d;border-radius:3px;margin:.75rem 0;overflow:hidden}
.risk-fill{height:100%;border-radius:3px;transition:width 1s ease}
.risk-fill.high{background:#f85149}
.risk-fill.medium{background:#f0883e}
.risk-fill.low{background:#3fb950}
.risk-fill.unverified{background:#8b949e}

/* Tabs */
.tab-bar{background:#161b22;border:2px solid #21262d;border-top:none;border-radius:0;display:flex;border-bottom:none}
.tab-bar.blocked{border-left-color:#f85149;border-right-color:#f85149}
.tab-bar.approved{border-left-color:#3fb950;border-right-color:#3fb950}
.tab{padding:.6rem 1.25rem;font-size:.8rem;font-weight:600;cursor:pointer;color:#484f58;border-bottom:2px solid transparent;transition:color .15s,border-color .15s;user-select:none}
.tab.active{color:#e6edf3;border-bottom-color:#388bfd}
.tab-body{background:#161b22;border:2px solid #21262d;border-top:1px solid #21262d;border-radius:0 0 8px 8px;padding:1.25rem 1.5rem;min-height:160px}
.tab-body.blocked{border-left-color:#f85149;border-right-color:#f85149;border-bottom-color:#f85149}
.tab-body.approved{border-left-color:#3fb950;border-right-color:#3fb950;border-bottom-color:#3fb950}
.tab-pane{display:none}
.tab-pane.active{display:block}

/* Assessment pane */
.assess-grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.assess-field label{font-size:.7rem;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:#484f58;display:block;margin-bottom:.3rem}
.assess-field p{font-size:.875rem;color:#c9d1d9;line-height:1.6}
.assess-field.full{grid-column:1/-1}
.cite-list{list-style:none;display:flex;flex-wrap:wrap;gap:.4rem;padding:0}
.cite-list li{background:#21262d;border-radius:4px;padding:.2rem .6rem;font-size:.8rem;color:#8b949e;font-family:monospace}
.doc-list{list-style:none;display:flex;flex-wrap:wrap;gap:.4rem;padding:0}
.doc-list li{background:#21262d;border-radius:4px;padding:.2rem .6rem;font-size:.75rem;color:#8b949e;font-family:monospace;word-break:break-all}

/* JSON pane */
.json-block{background:#0d1117;border:1px solid #21262d;border-radius:6px;padding:1rem;font-family:"Courier New",monospace;font-size:.8rem;line-height:1.6;color:#c9d1d9;white-space:pre-wrap;word-break:break-all;max-height:420px;overflow-y:auto}
.json-block .k{color:#79c0ff}
.json-block .s{color:#a5d6ff}
.json-block .n{color:#f0883e}
.json-block .b{color:#56d364}

/* Audit pane */
.audit-list{list-style:none;padding:0;display:flex;flex-direction:column;gap:.5rem;max-height:380px;overflow-y:auto}
.audit-entry{background:#0d1117;border:1px solid #21262d;border-radius:6px;padding:.65rem .9rem;font-size:.78rem;display:flex;gap:.75rem;align-items:flex-start}
.audit-ts{color:#484f58;font-family:monospace;flex-shrink:0;padding-top:.05rem}
.audit-badge{font-size:.65rem;font-weight:700;text-transform:uppercase;letter-spacing:.05em;padding:.15rem .45rem;border-radius:3px;flex-shrink:0}
.audit-badge.final_result{background:#388bfd22;color:#388bfd;border:1px solid #388bfd44}
.audit-badge.pii_mask{background:#3fb95022;color:#3fb950;border:1px solid #3fb95044}
.audit-badge.ingest{background:#f59e0b22;color:#f59e0b;border:1px solid #f59e0b44}
.audit-badge.error{background:#f8514922;color:#f85149;border:1px solid #f8514944}
.audit-badge.agent_cycle{background:#8b949e22;color:#8b949e;border:1px solid #8b949e44}
.audit-badge.risk_flag{background:#f85149;color:#fff}
.audit-payload{color:#8b949e;font-family:monospace;word-break:break-all}

/* Error toast */
.error-toast{background:#1a0a0a;border:1px solid #f85149;border-radius:6px;padding:.75rem 1rem;margin-top:.75rem;font-size:.85rem;color:#ffa198;display:none}
.error-toast.show{display:block}

@media(max-width:680px){.grid{grid-template-columns:1fr}.assess-grid{grid-template-columns:1fr}.txn-grid{grid-template-columns:1fr 1fr}.page-title{font-size:1.4rem}}
</style>
</head>
<body>

<!-- Header -->
<div class="header">
  <div class="header-title">
    <h1>Sovereign Finance AI</h1>
    <span class="badge air-gap">Air-Gapped</span>
    <span class="badge">AML / KYC</span>
  </div>
  <div class="header-health">
    <span class="health-dot" id="healthDot"></span>
    <span id="healthLabel" style="color:#484f58">Checking...</span>
  </div>
</div>

<div class="page">
  <div class="page-title">Demo: The Suspicious $50K Wire Transfer</div>
  <p class="page-sub">A multi-agent compliance pipeline analyses the transaction in real-time — PII masking, vector RAG, smurfing detection, and audited risk scoring.</p>

  <!-- Transaction card -->
  <div class="txn-card">
    <div class="txn-header">
      <span class="txn-alert">&#9888; Flagged Transaction</span>
      <span class="badge">MT103 SWIFT</span>
    </div>
    <div class="txn-grid">
      <div class="txn-field"><label>Amount</label><span class="danger">$50,000.00 USD</span></div>
      <div class="txn-field"><label>Transaction Type</label><span>International Wire Transfer</span></div>
      <div class="txn-field"><label>Sender</label><span class="warn">ACME Offshore Holdings LLC</span></div>
      <div class="txn-field"><label>Sender Jurisdiction</label><span>Delaware (no operating history)</span></div>
      <div class="txn-field"><label>Destination Account</label><span>****7734</span></div>
      <div class="txn-field"><label>Destination Jurisdiction</label><span class="danger">Cayman Islands &#8212; Offshore</span></div>
    </div>
    <div class="prior-txns">
      <label>Prior transactions (same entity, past 48h)</label>
      <div class="prior-txn-list">
        <span class="txn-pill"><span class="amount">$9,800</span> &mdash; T-48h</span>
        <span class="txn-pill"><span class="amount">$9,800</span> &mdash; T-32h</span>
        <span class="txn-pill"><span class="amount">$9,800</span> &mdash; T-12h</span>
        <span class="txn-pill" style="color:#484f58">+ $50,000 wire (flagged)</span>
      </div>
    </div>
  </div>

  <!-- Controls -->
  <div class="controls">
    <button class="run-btn" id="runBtn" onclick="runDemo()">
      <span id="btnIcon">&#9654;</span> <span id="btnText">Run Analysis</span>
    </button>
    <div class="status-pill" id="statusPill" style="display:none">
      <span class="spinner-sm" id="statusSpinner"></span>
      <span id="statusText"></span>
    </div>
  </div>
  <div class="error-toast" id="errorToast"></div>

  <!-- Pipeline steps -->
  <div class="pipeline-label">Multi-Agent Pipeline</div>
  <div class="grid" id="stepsGrid"></div>

  <!-- Result -->
  <div class="result-wrap" id="resultWrap">
    <div class="verdict-bar" id="verdictBar">
      <div class="verdict-title" id="verdictTitle"></div>
      <div class="score-wrap">
        <div class="score-num" id="scoreNum">&#8212;</div>
        <div class="score-label">Risk Score / 100</div>
      </div>
    </div>
    <div class="risk-bar-wrap" id="riskBarWrap">
      <div class="risk-bar"><div class="risk-fill" id="riskFill" style="width:0%"></div></div>
    </div>
    <div class="tab-bar" id="tabBar">
      <div class="tab active" onclick="switchTab('assess')">Risk Assessment</div>
      <div class="tab" onclick="switchTab('json')">Raw JSON</div>
      <div class="tab" onclick="switchTab('audit')">Audit Trail</div>
    </div>
    <div class="tab-body" id="tabBody">
      <div class="tab-pane active" id="pane-assess">
        <div class="assess-grid" id="assessGrid"></div>
      </div>
      <div class="tab-pane" id="pane-json">
        <div class="json-block" id="jsonBlock"></div>
      </div>
      <div class="tab-pane" id="pane-audit">
        <ul class="audit-list" id="auditList"></ul>
      </div>
    </div>
  </div>
</div><!-- /page -->

<script>
var DEMO_QUERY = QUERY_PLACEHOLDER;

var STEPS = [
  {id:"controller",      label:"Controller Agent", title:"Request Ingested",            detail:"Decomposes task and routes queries to all sub-agents simultaneously."},
  {id:"researcher",      label:"Legal Scholar",    title:"Entity &amp; Sanctions Check", detail:"Searches Qdrant vector store for regulatory context and watchlist hits."},
  {id:"quant",           label:"Data Quant Agent", title:"Mathematical Verification",   detail:"Scans SWIFT logs for structuring: 3+ sub-$10K deposits within 24h window."},
  {id:"controller_draft",label:"Controller Agent", title:"Draft Report Submitted",      detail:"Synthesizes findings and submits draft assessment to Auditor for review."},
  {id:"auditor_retry",   label:"Auditor Agent",    title:"REJECTION &mdash; Retry",     detail:"Source attribution missing. Routing back to Researcher (debate loop #2)."},
  {id:"final",           label:"All Agents",       title:"Consensus Reached",           detail:"Final verdict produced, schema validated, audit entry written."}
];

/* ── State ─────────────────────────────────────────────── */
var cardStates = {};
var stepDetails = {};
var lastResult  = null;
var activeTab   = "assess";

/* ── Health polling ────────────────────────────────────── */
var _healthInterval = null;

function pollHealth(cb) {
  clearInterval(_healthInterval);
  _healthInterval = setInterval(function() {
    fetch("/health").then(function(r){ return r.json(); }).then(function(d){
      var dot   = document.getElementById("healthDot");
      var label = document.getElementById("healthLabel");
      if (d.status === "ready") {
        dot.className = "health-dot ready";
        label.textContent = "Ready";
        label.style.color = "#3fb950";
        clearInterval(_healthInterval);
        if (cb) { cb(); cb = null; }
      } else if (d.status === "error") {
        dot.className = "health-dot error";
        label.textContent = "Init error";
        label.style.color = "#f85149";
        clearInterval(_healthInterval);
      } else {
        dot.className = "health-dot init";
        label.textContent = "Initializing...";
        label.style.color = "#f59e0b";
      }
    }).catch(function(){
      document.getElementById("healthDot").className = "health-dot error";
      document.getElementById("healthLabel").textContent = "Unreachable";
    });
  }, 1500);
  // fire immediately
  document.getElementById("healthDot").className = "health-dot init";
  document.getElementById("healthLabel").textContent = "Checking...";
}

/* ── Grid rendering ─────────────────────────────────────── */
function renderGrid() {
  var html = "";
  for (var i = 0; i < STEPS.length; i++) {
    var s   = STEPS[i];
    var cls = cardStates[s.id] || "waiting";
    var det = stepDetails[s.id] || s.detail;
    var spin = cls === "active" ? '<span class="spinner-sm" style="border-top-color:#00e5ff;width:12px;height:12px"></span>' : "";
    html += '<div class="card ' + cls + '">' +
      '<div class="step-num">' + (i+1) + '</div>' +
      '<div class="card-body">' +
        '<div class="agent-lbl">' + s.label + ' &rarr;</div>' +
        '<div class="card-title">' + spin + s.title + '</div>' +
        '<div class="card-detail">' + det + '</div>' +
      '</div></div>';
  }
  document.getElementById("stepsGrid").innerHTML = html;
}

function setCard(id, cls, detail) {
  cardStates[id] = cls;
  if (detail) stepDetails[id] = detail;
  renderGrid();
}

/* ── SSE event handler ──────────────────────────────────── */
function handleEvent(evt) {
  var t = evt.type;

  if (t === "step") {
    var n = evt.node;
    if      (n === "controller")       { setCard("controller",       "done",   evt.detail); setCard("researcher",      "active", null); }
    else if (n === "researcher")       { setCard("researcher",       "done",   evt.detail); setCard("quant",           "active", null); }
    else if (n === "quant")            { setCard("quant",            "done",   evt.detail); }
    else if (n === "controller_draft") { setCard("controller_draft", "done",   evt.detail); }
  }
  else if (t === "retry") {
    setCard("controller_draft", "done",  null);
    setCard("auditor_retry",    "retry", evt.detail);
  }
  else if (t === "final") {
    setCard("controller_draft", cardStates["controller_draft"] || "done", null);
    setCard("auditor_retry",    cardStates["auditor_retry"]    || "done", null);
    setCard("final", "final", evt.justification ? evt.justification.slice(0, 100) + "..." : null);
    lastResult = evt;
    showResult(evt);
  }
  else if (t === "error") {
    showError(evt.detail || "Pipeline error");
  }
}

/* ── Result panel ───────────────────────────────────────── */
function showResult(evt) {
  var blocked   = evt.risk_level === "High Risk" || evt.risk_level === "Unverified Risk";
  var score     = evt.risk_score || 0;
  var scoreClass = score >= 70 ? "high" : score >= 40 ? "medium" : "low";
  var suffix    = blocked ? "blocked" : "approved";
  var icon      = blocked ? "&#128683; TRADE BLOCKED" : "&#10003; TRADE APPROVED";

  document.getElementById("verdictBar").className   = "verdict-bar " + suffix;
  document.getElementById("verdictTitle").className = "verdict-title " + suffix;
  document.getElementById("verdictTitle").innerHTML = icon + " &mdash; " + evt.risk_level;
  document.getElementById("scoreNum").textContent   = score;
  document.getElementById("riskBarWrap").className  = "risk-bar-wrap " + suffix;
  document.getElementById("riskFill").className     = "risk-fill " + scoreClass;
  document.getElementById("tabBar").className       = "tab-bar " + suffix;
  document.getElementById("tabBody").className      = "tab-body " + suffix;

  // Trigger CSS transition after paint
  requestAnimationFrame(function(){
    requestAnimationFrame(function(){
      document.getElementById("riskFill").style.width = score + "%";
    });
  });

  // Assessment tab
  var cites = (evt.regulatory_citations || []);
  var docs  = (evt.source_doc_ids || []);
  var citeHtml = cites.length
    ? '<ul class="cite-list">' + cites.map(function(c){return '<li>'+esc(c)+'</li>';}).join('') + '</ul>'
    : '<span style="color:#484f58">None</span>';
  var docHtml = docs.length
    ? '<ul class="doc-list">' + docs.map(function(d){return '<li>'+esc(d)+'</li>';}).join('') + '</ul>'
    : '<span style="color:#484f58">None (downgraded to Unverified)</span>';

  document.getElementById("assessGrid").innerHTML =
    '<div class="assess-field full"><label>Justification</label><p>' + esc(evt.justification || "") + '</p></div>' +
    '<div class="assess-field"><label>Regulatory Citations</label>' + citeHtml + '</div>' +
    '<div class="assess-field"><label>Source Documents</label>' + docHtml + '</div>';

  // JSON tab — syntax-highlighted
  var raw = {
    risk_level: evt.risk_level,
    risk_score: evt.risk_score,
    justification: evt.justification,
    regulatory_citations: evt.regulatory_citations,
    source_doc_ids: evt.source_doc_ids
  };
  document.getElementById("jsonBlock").innerHTML = syntaxHL(JSON.stringify(raw, null, 2));

  document.getElementById("resultWrap").className = "result-wrap show";
  switchTab(activeTab);
  loadAudit();
}

/* ── Tabs ───────────────────────────────────────────────── */
function switchTab(name) {
  activeTab = name;
  var tabs  = document.querySelectorAll(".tab");
  var panes = document.querySelectorAll(".tab-pane");
  for (var i = 0; i < tabs.length; i++) {
    var n = ["assess","json","audit"][i];
    tabs[i].className  = "tab" + (n === name ? " active" : "");
    panes[i].className = "tab-pane" + (n === name ? " active" : "");
  }
  if (name === "audit") loadAudit();
}

/* ── Audit trail ────────────────────────────────────────── */
function loadAudit() {
  fetch("/audit/recent?n=15").then(function(r){ return r.json(); }).then(function(entries){
    var ul = document.getElementById("auditList");
    if (!entries.length) { ul.innerHTML = '<li style="color:#484f58;font-size:.85rem">No audit entries yet.</li>'; return; }
    ul.innerHTML = entries.reverse().map(function(e){
      var ts      = (e.timestamp || "").replace("T"," ").slice(0,19);
      var payload = JSON.stringify(e.payload || {});
      return '<li class="audit-entry">' +
        '<span class="audit-ts">' + esc(ts) + '</span>' +
        '<span class="audit-badge ' + esc(e.event_type||"") + '">' + esc(e.event_type||"") + '</span>' +
        '<span class="audit-payload">' + esc(payload) + '</span>' +
        '</li>';
    }).join('');
  }).catch(function(){});
}

/* ── Helpers ────────────────────────────────────────────── */
function esc(s) {
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}
function syntaxHL(json) {
  return esc(json)
    .replace(/"([^"]+)":/g, '<span class="k">"$1"</span>:')
    .replace(/: "([^"]*)"/g, ': <span class="s">"$1"</span>')
    .replace(/: ([\d.]+)/g, ': <span class="n">$1</span>')
    .replace(/: (true|false|null)/g, ': <span class="b">$1</span>');
}
function showError(msg) {
  var t = document.getElementById("errorToast");
  t.textContent = "Error: " + msg;
  t.className = "error-toast show";
}
function clearError() {
  document.getElementById("errorToast").className = "error-toast";
}
function setStatus(text, spinning) {
  var p = document.getElementById("statusPill");
  var s = document.getElementById("statusSpinner");
  var l = document.getElementById("statusText");
  p.style.display = "flex";
  s.style.display = spinning ? "inline-block" : "none";
  l.textContent = text;
}
function resetUI() {
  cardStates = {};
  stepDetails = {};
  lastResult  = null;
  renderGrid();
  document.getElementById("resultWrap").className = "result-wrap";
  document.getElementById("riskFill").style.width = "0%";
  clearError();
}

/* ── Main demo runner ───────────────────────────────────── */
async function runDemo() {
  var btn = document.getElementById("runBtn");
  btn.disabled = true;
  document.getElementById("btnIcon").textContent = "";
  document.getElementById("btnText").textContent = "Running...";
  clearError();
  resetUI();

  // Check health first
  try {
    var hr = await fetch("/health");
    var hd = await hr.json();
    if (hd.status !== "ready") {
      showError(hd.error || "Service is still initializing — wait a moment and try again.");
      btn.disabled = false;
      document.getElementById("btnIcon").innerHTML = "&#9654;";
      document.getElementById("btnText").textContent = "Run Analysis";
      document.getElementById("statusPill").style.display = "none";
      return;
    }
  } catch(e) {
    showError("Cannot reach API at /health. Is the server running?");
    btn.disabled = false;
    document.getElementById("btnIcon").innerHTML = "&#9654;";
    document.getElementById("btnText").textContent = "Run Analysis";
    return;
  }

  // Kick off first card
  setCard("controller", "active", null);
  setStatus("Connecting to pipeline...", true);

  try {
    var res = await fetch("/analyze/stream", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({query: DEMO_QUERY})
    });

    if (!res.ok) {
      var errBody = await res.json().catch(function(){ return {detail: res.statusText}; });
      throw new Error(errBody.detail || res.statusText);
    }

    var reader  = res.body.getReader();
    var decoder = new TextDecoder();
    var buf     = "";

    while (true) {
      var chunk = await reader.read();
      if (chunk.done) break;
      buf += decoder.decode(chunk.value, {stream: true});

      // SSE lines are separated by \n; each event ends with \n\n
      var lines = buf.split("\n");
      buf = lines.pop(); // keep incomplete last line in buffer

      for (var i = 0; i < lines.length; i++) {
        var line = lines[i].trim();
        if (!line.startsWith("data: ")) continue;
        var raw = line.slice(6).trim();
        if (!raw) continue;
        if (raw === '{"type": "done"}' || raw === '{"type":"done"}') break;
        try {
          var evt = JSON.parse(raw);
          if (evt.title) setStatus(evt.title, evt.type !== "final");
          handleEvent(evt);
        } catch(pe) { /* skip malformed line */ }
      }
    }

    setStatus("Analysis complete", false);
    document.getElementById("statusSpinner").style.display = "none";
  } catch(e) {
    showError(e.message);
    setStatus("Failed", false);
  }

  btn.disabled = false;
  document.getElementById("btnIcon").innerHTML = "&#9654;";
  document.getElementById("btnText").textContent = "Run Again";
}

/* ── Init ───────────────────────────────────────────────── */
renderGrid();
pollHealth(null);
</script>
</body>
</html>
"""

# Embed the demo query as a JS string literal
_js_query = DEMO_QUERY.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
DEMO_HTML = _HTML_TEMPLATE.replace("QUERY_PLACEHOLDER", '"' + _js_query + '"')
