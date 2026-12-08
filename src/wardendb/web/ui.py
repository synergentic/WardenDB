"""Self-contained single-page Web Dashboard for headless/Docker WardenDB."""

from __future__ import annotations

WEB_DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>WardenDB — Agentic Database Gateway</title>
<style>
  :root {
    --bg: #0b1020;
    --panel: #131a2e;
    --panel-alt: #19223b;
    --border: #273459;
    --text: #e6ecf8;
    --muted: #93a3c7;
    --accent: #4f8cff;
    --ok: #22c55e;
    --warn: #f59e0b;
    --danger: #ef4444;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 22px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 18px; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: var(--panel-alt); border: 1px solid var(--border);
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
  .dot.ok { background: var(--ok); }
  .dot.warn { background: var(--warn); }
  nav { display: flex; gap: 8px; }
  button {
    cursor: pointer; border: 1px solid var(--border); border-radius: 7px;
    background: var(--panel-alt); color: var(--text); padding: 7px 13px;
    font-size: 13px; font-weight: 600;
  }
  button:hover { border-color: var(--accent); }
  button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  button.ok { background: var(--ok); border-color: var(--ok); color: #052e16; }
  button.danger { background: var(--danger); border-color: var(--danger); color: #fff; }
  button.warn { background: var(--warn); border-color: var(--warn); color: #271500; }
  button.tab.active { background: var(--accent); border-color: var(--accent); color: #fff; }
  main { padding: 18px 22px; max-width: 1400px; margin: 0 auto; }
  .grid { display: grid; grid-template-columns: 340px 1fr; gap: 16px; }
  @media (max-width: 960px) { .grid { grid-template-columns: 1fr; } }
  .card {
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 14px;
  }
  .card h2 { margin: 0 0 10px 0; font-size: 15px; color: var(--text); }
  .muted { color: var(--muted); font-size: 12px; }
  .list-item {
    border: 1px solid var(--border); background: var(--panel-alt);
    border-radius: 8px; padding: 10px; margin-bottom: 8px;
  }
  .badge {
    display: inline-block; padding: 2px 7px; border-radius: 5px;
    font-size: 11px; font-weight: 700; text-transform: uppercase;
  }
  .badge.ok { background: rgba(34,197,94,.18); color: #4ade80; }
  .badge.blocked { background: rgba(245,158,11,.18); color: #fbbf24; }
  .badge.error { background: rgba(239,68,68,.18); color: #f87171; }
  .badge.pending { background: rgba(79,140,255,.2); color: #93c5fd; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td {
    text-align: left; padding: 8px 9px; border-bottom: 1px solid var(--border);
    vertical-align: top;
  }
  th { color: var(--muted); font-weight: 600; position: sticky; top: 0; background: var(--panel); }
  tr.selectable { cursor: pointer; }
  tr.selectable:hover { background: var(--panel-alt); }
  .scroll-box { max-height: 360px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px; }
  pre {
    background: #080c17; border: 1px solid var(--border); border-radius: 8px;
    padding: 10px; overflow: auto; font-family: var(--mono); font-size: 12px;
    max-height: 220px; margin: 6px 0 0 0; white-space: pre-wrap; word-break: break-word;
  }
  .split-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 12px; }
  @media (max-width: 800px) { .split-2 { grid-template-columns: 1fr; } }
  .hidden { display: none !important; }
  .modal-backdrop {
    position: fixed; inset: 0; background: rgba(0,0,0,.72);
    display: flex; align-items: center; justify-content: center; padding: 16px; z-index: 50;
  }
  .modal {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    width: 100%; max-width: 760px; max-height: 90vh; overflow-y: auto; padding: 20px;
  }
  .perm-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(185px, 1fr)); gap: 6px; }
  label.chk {
    display: flex; align-items: center; gap: 7px; padding: 5px 8px;
    background: var(--panel-alt); border: 1px solid var(--border); border-radius: 6px;
    font-size: 12.5px; cursor: pointer;
  }
  input, select {
    width: 100%; padding: 8px 10px; border-radius: 6px;
    border: 1px solid var(--border); background: #080c17; color: var(--text);
    font-size: 13px;
  }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .row-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>WardenDB</span>
    <span class="pill" id="versionPill">...</span>
    <span class="pill" id="trayStatusPill"><span class="dot" id="trayDot"></span><span id="trayStatusText">Idle</span></span>
  </div>
  <nav>
    <button class="tab active" data-tab="monitor">Live Monitor</button>
    <button class="tab" data-tab="connections">Connections</button>
    <button class="tab" data-tab="setup">MCP Setup</button>
  </nav>
</header>

<main>
  <div id="expiredBanner" class="card hidden" style="border-color:var(--danger);background:rgba(239,68,68,.12);margin-bottom:14px;"></div>
  <section id="tab-monitor">
    <div class="grid">
      <div>
        <div class="card" style="margin-bottom:14px;">
          <h2>Pending Approvals</h2>
          <div id="pendingList" class="muted">No pending requests.</div>
        </div>
        <div class="card">
          <h2>Active Agent Grants</h2>
          <div id="grantsList" class="muted">No active agent sessions.</div>
        </div>
      </div>

      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap;">
          <h2 style="margin:0;">Scrolling Activity Monitor</h2>
          <div style="display:flex;gap:8px;">
            <button id="pauseBtn">Pause Auto-Scroll</button>
            <button id="clearBtn">Clear View</button>
          </div>
        </div>
        <div class="scroll-box" id="activityScroll">
          <table>
            <thead>
              <tr>
                <th>Time</th><th>Agent</th><th>Connection / DB</th><th>Action</th><th>Status</th><th>ms</th><th>Summary</th>
              </tr>
            </thead>
            <tbody id="activityBody"></tbody>
          </table>
        </div>
        <div class="split-2">
          <div>
            <div class="muted">Agent Sent (Request)</div>
            <pre id="detailReq">(select or wait for an event)</pre>
          </div>
          <div>
            <div class="muted">Database Returned (Response)</div>
            <pre id="detailRes">(select or wait for an event)</pre>
          </div>
        </div>
      </div>
    </div>
  </section>

  <section id="tab-connections" class="hidden">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
        <h2 style="margin:0;">Database Connections</h2>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button id="demoSqliteBtn">+ Add Demo SQLite DB</button>
          <button id="importBtn">Import Local Configs</button>
          <button class="primary" id="addConnBtn">+ Add Connection</button>
        </div>
      </div>
      <div id="connectionsList"></div>
    </div>
  </section>

  <section id="tab-setup" class="hidden">
    <div class="card">
      <h2>Connect AI Agents via MCP</h2>
      <p class="muted">Streamable HTTP MCP endpoint:</p>
      <pre id="mcpUrlPre"></pre>
      <p class="muted" style="margin-top:14px;">Stdio Bridge config (Claude Desktop / Gemini CLI / Cursor):</p>
      <pre id="stdioConfigPre"></pre>
    </div>
  </section>
</main>

<!-- Approval Modal -->
<div id="approvalModal" class="modal-backdrop hidden">
  <div class="modal">
    <h2 style="margin-top:0;">Database Access Request</h2>
    <p id="approvalPromptText" style="font-size:15px;line-height:1.45;"></p>
    <p id="approvalReasonText" class="muted"></p>

    <div id="approvalStep1" class="row-actions">
      <button class="ok" id="allowAllBtn">Allow All</button>
      <button class="primary" id="allowLimitedBtn">Allow Limited...</button>
      <button class="danger" id="denyBtn">Deny</button>
    </div>

    <div id="approvalStep2" class="hidden" style="margin-top:14px;">
      <div class="split-2">
        <div>
          <h3 style="margin:0 0 8px 0;font-size:14px;">Accessible Databases</h3>
          <div id="dbCheckboxes" class="perm-grid" style="grid-template-columns:1fr;"></div>
          <div style="display:flex;gap:6px;margin-top:8px;">
            <input id="customDbInput" placeholder="Add database name..." />
            <button id="addCustomDbBtn" type="button">Add</button>
          </div>
        </div>
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <h3 style="margin:0;font-size:14px;" id="permHeader">Permissions</h3>
            <div style="display:flex;gap:6px;">
              <button type="button" id="presetReadBtn">Read-Only</button>
              <button type="button" id="presetAllPermBtn">All</button>
            </div>
          </div>
          <div id="permCheckboxes" class="perm-grid"></div>
        </div>
      </div>
      <div class="row-actions" style="margin-top:16px;">
        <button class="ok" id="confirmLimitedBtn">Grant Limited Access</button>
        <button id="backToStep1Btn">Back</button>
      </div>
    </div>
  </div>
</div>

<!-- Add Connection Modal -->
<div id="connModal" class="modal-backdrop hidden">
  <div class="modal">
    <h2 style="margin-top:0;">Add Database Connection</h2>
    <form id="connForm">
      <div class="form-grid">
        <div><label class="muted">Connection Name</label><input name="name" required placeholder="e.g. xyz" /></div>
        <div><label class="muted">Database Type</label>
          <select name="db_type" id="connDbType">
            <option value="sqlite">SQLite</option>
            <option value="postgresql">PostgreSQL</option>
            <option value="mysql">MySQL</option>
            <option value="snowflake">Snowflake</option>
            <option value="mssql">SQL Server</option>
            <option value="mongodb">MongoDB</option>
          </select>
        </div>
        <div><label class="muted">Host / Account</label><input name="host" placeholder="localhost or Snowflake account" /></div>
        <div><label class="muted">Port</label><input name="port" type="number" placeholder="5432" /></div>
        <div><label class="muted">Database / File Path</label><input name="database" placeholder="db name or /path/to/file.db" /></div>
        <div><label class="muted">Username</label><input name="username" /></div>
        <div><label class="muted">Password / URI</label><input name="password" type="password" /></div>
        <div><label class="muted">Warehouse (Snowflake)</label><input name="warehouse" placeholder="COMPUTE_WH" /></div>
        <div><label class="muted">Authenticator (Snowflake SSO)</label><input name="authenticator" placeholder="externalbrowser or https://org.okta.com" /></div>
      </div>
      <label class="chk" style="margin-top:10px;"><input type="checkbox" name="keep_alive" checked style="width:auto;" /> Keep session alive &amp; notify me when expired</label>
      <div class="row-actions" style="margin-top:14px;">
        <button type="submit" class="primary">Save Connection</button>
        <button type="button" id="closeConnModalBtn">Cancel</button>
      </div>
    </form>
  </div>
</div>

<script>
const state = {
  events: [],
  paused: false,
  pending: [],
  activeModalReq: null,
  permissionsCache: {},
};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
  }[c]));
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(txt || res.statusText);
  }
  return res.json();
}

document.querySelectorAll("button.tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("button.tab").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.tab;
    ["monitor", "connections", "setup"].forEach(t => {
      document.getElementById("tab-" + t).classList.toggle("hidden", t !== target);
    });
  });
});

document.getElementById("pauseBtn").addEventListener("click", (e) => {
  state.paused = !state.paused;
  e.target.textContent = state.paused ? "Resume Auto-Scroll" : "Pause Auto-Scroll";
});
document.getElementById("clearBtn").addEventListener("click", () => {
  state.events = [];
  renderEvents();
});

function renderEvents() {
  const body = document.getElementById("activityBody");
  body.innerHTML = state.events.map((ev, idx) => {
    const t = (ev.timestamp || "").split("T")[1]?.slice(0, 8) || "";
    const summary = String(ev.request_payload || "").replace(/\s+/g, " ").slice(0, 70);
    return `<tr class="selectable" data-idx="${idx}">
      <td>${esc(t)}</td>
      <td>${esc(ev.agent_name)}</td>
      <td>${esc(ev.connection_name)}${ev.database ? " / " + esc(ev.database) : ""}</td>
      <td>${esc(ev.action)}</td>
      <td><span class="badge ${esc(ev.status)}">${esc(ev.status)}</span></td>
      <td>${ev.duration_ms ?? ""}</td>
      <td><code>${esc(summary)}</code></td>
    </tr>`;
  }).join("");

  body.querySelectorAll("tr").forEach(tr => {
    tr.addEventListener("click", () => {
      const ev = state.events[Number(tr.dataset.idx)];
      showEventDetail(ev);
    });
  });

  if (!state.paused) {
    const box = document.getElementById("activityScroll");
    box.scrollTop = box.scrollHeight;
    if (state.events.length > 0) showEventDetail(state.events[state.events.length - 1]);
  }
}

function showEventDetail(ev) {
  if (!ev) return;
  document.getElementById("detailReq").textContent = ev.request_payload || "";
  document.getElementById("detailRes").textContent = ev.response_payload || "";
}

async function refreshStatus() {
  const status = await api("/api/status");
  if (status.display_version) {
    document.getElementById("versionPill").textContent = status.display_version;
  }
  state.pending = status.pending || [];
  const grants = status.grants || [];

  const expired = status.expired_connections || [];
  const banner = document.getElementById("expiredBanner");
  if (expired.length > 0) {
    banner.classList.remove("hidden");
    banner.innerHTML = expired.map(h => `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:6px;">
        <div>
          <strong>Connection Expired:</strong> ${esc(h.db_type)} <strong>${esc(h.connection_name)}</strong>
          ${h.waiting_agents?.length ? `<span class="badge blocked">Waiting: ${esc(h.waiting_agents.join(", "))}</span>` : ""}
          <div class="muted">${esc(h.last_error || "Authentication session expired.")}</div>
        </div>
        <div style="display:flex;gap:8px;">
          <button class="warn" onclick="renewConn('${esc(h.connection_id)}')">Renew Connection (SSO)</button>
          <button onclick="dismissRenewal('${esc(h.connection_id)}')">Dismiss</button>
        </div>
      </div>
    `).join("");
  } else {
    banner.classList.add("hidden");
    banner.innerHTML = "";
  }

  const pillText = document.getElementById("trayStatusText");
  const dot = document.getElementById("trayDot");
  dot.className = "dot";
  if (state.pending.length > 0) {
    dot.classList.add("warn");
    const p = state.pending[0];
    pillText.textContent = `Approval needed: ${p.agent_name} -> ${p.connection_name}`;
  } else if (expired.length > 0) {
    dot.classList.add("warn");
    pillText.textContent = `Session expired: ${expired[0].connection_name}`;
  } else if (grants.length > 0) {
    dot.classList.add("ok");
    const g = grants[0];
    pillText.textContent = `${g.agent_name} / ${g.db_type_label} ${g.connection_name}` +
      (grants.length > 1 ? ` (+${grants.length - 1})` : "");
  } else {
    pillText.textContent = "Idle";
  }

  const pList = document.getElementById("pendingList");
  if (!state.pending.length) {
    pList.innerHTML = `<span class="muted">No pending requests.</span>`;
  } else {
    pList.innerHTML = state.pending.map(req => `
      <div class="list-item">
        <div><strong>${esc(req.agent_name)}</strong> → ${esc(req.db_type_label)} <strong>${esc(req.connection_name)}</strong></div>
        <div class="muted">${esc(req.reason || "")}</div>
        <div class="row-actions">
          <button class="primary" onclick='openApprovalModal(${JSON.stringify(req)})'>Review Request</button>
        </div>
      </div>
    `).join("");
    if (!state.activeModalReq) {
      openApprovalModal(state.pending[0]);
    }
  }

  const gList = document.getElementById("grantsList");
  if (!grants.length) {
    gList.innerHTML = `<span class="muted">No active agent sessions.</span>`;
  } else {
    gList.innerHTML = grants.map(g => `
      <div class="list-item">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${esc(g.agent_name)} / ${esc(g.db_type_label)} ${esc(g.connection_name)}</strong>
          <span class="badge ok">${esc(g.access_level)}</span>
        </div>
        <div class="muted" style="margin-top:4px;">
          DBs: ${g.access_level === "all" ? "All" : esc((g.allowed_databases || []).join(", "))}<br/>
          Perms: ${g.access_level === "all" ? "All" : esc((g.allowed_permissions || []).join(", "))}
        </div>
        <div class="row-actions">
          <button class="danger" onclick="revokeGrant('${esc(g.grant_id)}')">Revoke</button>
        </div>
      </div>
    `).join("");
  }
}

async function revokeGrant(grantId) {
  await api(`/api/grants/${grantId}`, { method: "DELETE" });
  await refreshStatus();
}

async function openApprovalModal(req) {
  state.activeModalReq = req;
  document.getElementById("approvalPromptText").textContent =
    `Agent ${req.agent_name} would like to access your connection to the ${req.db_type_label || req.db_type} database through the ${req.connection_name} connection.`;
  document.getElementById("approvalReasonText").textContent = req.reason ? `Reason: ${req.reason}` : "";
  document.getElementById("approvalStep1").classList.remove("hidden");
  document.getElementById("approvalStep2").classList.add("hidden");
  document.getElementById("approvalModal").classList.remove("hidden");
}

function closeApprovalModal() {
  state.activeModalReq = null;
  document.getElementById("approvalModal").classList.add("hidden");
}

async function resolveCurrent(payload) {
  if (!state.activeModalReq) return;
  const reqId = state.activeModalReq.request_id;
  await api(`/api/approvals/${reqId}/resolve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  closeApprovalModal();
  await refreshStatus();
}

document.getElementById("allowAllBtn").addEventListener("click", () => {
  resolveCurrent({ access_level: "all", allowed_databases: [], allowed_permissions: [] });
});
document.getElementById("denyBtn").addEventListener("click", () => {
  resolveCurrent({ access_level: "denied", allowed_databases: [], allowed_permissions: [] });
});
document.getElementById("backToStep1Btn").addEventListener("click", () => {
  document.getElementById("approvalStep2").classList.add("hidden");
  document.getElementById("approvalStep1").classList.remove("hidden");
});

document.getElementById("allowLimitedBtn").addEventListener("click", async () => {
  const req = state.activeModalReq;
  if (!req) return;
  document.getElementById("approvalStep1").classList.add("hidden");
  document.getElementById("approvalStep2").classList.remove("hidden");

  const dbs = req.available_databases && req.available_databases.length
    ? req.available_databases
    : await api(`/api/connections/${req.connection_id}/databases`).then(r => r.databases);

  const dbBox = document.getElementById("dbCheckboxes");
  dbBox.innerHTML = dbs.map(d =>
    `<label class="chk"><input type="checkbox" name="dbChk" value="${esc(d)}" checked /> ${esc(d)}</label>`
  ).join("") || `<div class="muted">No databases listed; add one below.</div>`;

  let perms = state.permissionsCache[req.db_type];
  if (!perms) {
    perms = await api(`/api/permissions/${req.db_type}`).then(r => r.permissions);
    state.permissionsCache[req.db_type] = perms;
  }
  document.getElementById("permHeader").textContent = `Permissions (${req.db_type_label || req.db_type})`;
  const permBox = document.getElementById("permCheckboxes");
  permBox.innerHTML = perms.map(p =>
    `<label class="chk" title="${esc(p.description)}"><input type="checkbox" name="permChk" data-cat="${esc(p.category)}" value="${esc(p.code)}" ${p.category === "Read" ? "checked" : ""} /> ${esc(p.label)}</label>`
  ).join("");
});

document.getElementById("addCustomDbBtn").addEventListener("click", () => {
  const inp = document.getElementById("customDbInput");
  const val = inp.value.trim();
  if (!val) return;
  const box = document.getElementById("dbCheckboxes");
  const lbl = document.createElement("label");
  lbl.className = "chk";
  lbl.innerHTML = `<input type="checkbox" name="dbChk" value="${esc(val)}" checked /> ${esc(val)}`;
  box.appendChild(lbl);
  inp.value = "";
});

document.getElementById("presetReadBtn").addEventListener("click", () => {
  document.querySelectorAll('input[name="permChk"]').forEach(el => {
    el.checked = el.dataset.cat === "Read";
  });
});
document.getElementById("presetAllPermBtn").addEventListener("click", () => {
  document.querySelectorAll('input[name="permChk"]').forEach(el => { el.checked = true; });
});

document.getElementById("confirmLimitedBtn").addEventListener("click", () => {
  const dbs = [...document.querySelectorAll('input[name="dbChk"]:checked')].map(e => e.value);
  const perms = [...document.querySelectorAll('input[name="permChk"]:checked')].map(e => e.value);
  if (!dbs.length || !perms.length) {
    alert("Select at least one database and one permission.");
    return;
  }
  resolveCurrent({
    access_level: "limited",
    allowed_databases: dbs,
    allowed_permissions: perms,
  });
});

async function refreshConnections() {
  const data = await api("/api/connections");
  const el = document.getElementById("connectionsList");
  if (!data.connections.length) {
    el.innerHTML = `<p class="muted">No connections configured yet. Click "+ Add Demo SQLite DB" or "+ Add Connection".</p>`;
    return;
  }
  el.innerHTML = data.connections.map(c => {
    const hStatus = c.health?.status || "unknown";
    const statusBadge = hStatus === "expired"
      ? `<span class="badge error">expired</span>`
      : (hStatus === "connected" ? `<span class="badge ok">connected</span>` : "");
    return `
    <div class="list-item" style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
      <div>
        <strong>${esc(c.name)}</strong> <span class="badge pending">${esc(c.db_type)}</span> ${statusBadge}
        <div class="muted">${esc(c.account || c.host || "")} ${c.database ? "· " + esc(c.database) : ""}</div>
      </div>
      <div style="display:flex;gap:8px;">
        <button onclick="testConn('${esc(c.id)}')">Test</button>
        <button onclick="renewConn('${esc(c.id)}')">Renew</button>
        <button class="danger" onclick="delConn('${esc(c.id)}')">Delete</button>
      </div>
    </div>
  `}).join("");
}

async function testConn(id) {
  const res = await api(`/api/connections/${id}/test`, { method: "POST" });
  alert((res.ok ? "SUCCESS: " : "FAILED: ") + res.message);
  await refreshStatus();
  await refreshConnections();
}
async function renewConn(id) {
  const res = await api(`/api/connections/${id}/renew`, { method: "POST" });
  alert((res.ok ? "RENEWED: " : "FAILED: ") + res.message);
  await refreshStatus();
  await refreshConnections();
}
async function dismissRenewal(id) {
  await api(`/api/connections/${id}/dismiss-renewal`, {
    method: "POST",
    body: JSON.stringify({ snooze_minutes: 15 }),
  });
  await refreshStatus();
}
async function delConn(id) {
  if (!confirm("Delete this connection?")) return;
  await api(`/api/connections/${id}`, { method: "DELETE" });
  await refreshConnections();
}

document.getElementById("demoSqliteBtn").addEventListener("click", async () => {
  await api("/api/connections/demo-sqlite", { method: "POST" });
  await refreshConnections();
});
document.getElementById("importBtn").addEventListener("click", async () => {
  const res = await api("/api/connections/import", { method: "POST" });
  alert(`Imported ${res.imported.length} connection(s).`);
  await refreshConnections();
});
document.getElementById("addConnBtn").addEventListener("click", () => {
  document.getElementById("connModal").classList.remove("hidden");
});
document.getElementById("closeConnModalBtn").addEventListener("click", () => {
  document.getElementById("connModal").classList.add("hidden");
});
document.getElementById("connForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const dbType = fd.get("db_type");
  const hostVal = fd.get("host") || null;
  const pwdVal = fd.get("password") || null;
  const body = {
    name: fd.get("name"),
    db_type: dbType,
    host: dbType === "snowflake" ? null : hostVal,
    account: dbType === "snowflake" ? hostVal : null,
    port: fd.get("port") ? Number(fd.get("port")) : null,
    database: fd.get("database") || null,
    username: fd.get("username") || null,
    warehouse: fd.get("warehouse") || null,
    authenticator: fd.get("authenticator") || null,
    keep_alive: Boolean(fd.get("keep_alive")),
    password: dbType === "mongodb" && pwdVal?.startsWith("mongodb") ? null : pwdVal,
    uri: dbType === "mongodb" && pwdVal?.startsWith("mongodb") ? pwdVal : null,
  };
  await api("/api/connections", { method: "POST", body: JSON.stringify(body) });
  e.target.reset();
  document.getElementById("connModal").classList.add("hidden");
  await refreshConnections();
});

async function init() {
  const mcpUrl = `${location.origin}/mcp`;
  document.getElementById("mcpUrlPre").textContent = mcpUrl;
  document.getElementById("stdioConfigPre").textContent = JSON.stringify({
    mcpServers: {
      wardendb: {
        command: "uv",
        args: ["run", "wardendb-bridge", "--url", mcpUrl],
      }
    }
  }, null, 2);

  const hist = await api("/api/activity");
  state.events = hist.events || [];
  renderEvents();
  await refreshStatus();
  await refreshConnections();

  const es = new EventSource("/api/events");
  es.addEventListener("activity", (e) => {
    state.events.push(JSON.parse(e.data));
    if (state.events.length > 500) state.events.shift();
    renderEvents();
  });
  es.addEventListener("approval_requested", () => refreshStatus());
  es.addEventListener("approval_resolved", () => {
    closeApprovalModal();
    refreshStatus();
  });
  es.addEventListener("grants_changed", () => refreshStatus());
  es.addEventListener("connection_expired", () => { refreshStatus(); refreshConnections(); });
  es.addEventListener("connection_renewed", () => { refreshStatus(); refreshConnections(); });
  es.addEventListener("connection_renewal_dismissed", () => { refreshStatus(); refreshConnections(); });
}
init();
</script>
</body>
</html>
"""
