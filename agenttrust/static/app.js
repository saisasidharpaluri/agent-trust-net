"use strict";

const state = {
  snapshot: null,
  selectedAgentId: null,
  lastEdges: [],
};

const TIER_SHORT = {
  TIER_3_TRUSTED: "T3 Trusted",
  TIER_2_STANDARD: "T2 Standard",
  TIER_1_PROBATION: "T1 Probation",
  TIER_0_QUARANTINED: "T0 Quarantined",
};

const CHART_COLORS = [
  "#38bdf8", "#10b981", "#a78bfa", "#f59e0b", "#ef4444", "#f472b6", "#2dd4bf", "#fb923c",
];

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function tierColor(tier) {
  if (tier === "TIER_3_TRUSTED") return "#10b981";
  if (tier === "TIER_2_STANDARD") return "#38bdf8";
  if (tier === "TIER_1_PROBATION") return "#f59e0b";
  return "#ef4444";
}

function decisionBadgeClass(d) {
  if (d === "ALLOW" || d === "BLOCKED" || d === "CAUGHT") return "badge-ok";
  if (d === "ESCALATE" || d === "MITIGATED") return "badge-warn";
  if (d === "DENY" || d === "SLASH" || d === "BYPASSED" || d === "PARTIAL") return "badge-bad";
  return "badge-neutral";
}

function statusBadgeClass(status) {
  if (status === "ACTIVE") return "badge-ok";
  if (status === "PROBATION" || status === "PAUSED") return "badge-warn";
  return "badge-bad";
}

function shortId(id) {
  if (!id) return "—";
  const agent = state.snapshot?.agents?.find((a) => a.agent_id === id);
  if (agent) return agent.name;
  if (id.startsWith("did:hub:")) return id.replace("did:hub:", "hub:");
  if (id.startsWith("human:")) return id;
  return id.length > 18 ? id.slice(0, 18) + "…" : id;
}

function showBanner(text, kind = "ok") {
  const el = document.getElementById("banner");
  el.className = `banner ${kind}`;
  el.textContent = text;
}

function clearBanner() {
  document.getElementById("banner").className = "banner hidden";
}

async function apiFetch(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = typeof data.detail === "string" ? data.detail : data.detail?.reason || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

function setBusy(busy) {
  document.querySelectorAll(".action-dock button, #btn-reset, #btn-verify-ledger").forEach((b) => {
    b.disabled = busy;
  });
}

function activateTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  document.querySelectorAll(".tab-content").forEach((c) => c.classList.toggle("active", c.id === `tab-${name}`));
}

function applySnapshot(snap) {
  state.snapshot = snap;
  renderTopState();
  renderTopics();
  renderKPIs();
  renderTopology();
  renderAgents();
  renderTeamwork();
  renderAttacks();
  renderLedger();
  renderChart();
}

function renderTopState() {
  const estop = Boolean(state.snapshot.emergency_stop);
  const btn = document.getElementById("btn-estop");
  if (estop) {
    btn.textContent = "RESUME NETWORK";
    btn.classList.add("stopped");
    showBanner("EMERGENCY STOP ACTIVE — All agent task executions and signed envelopes are halted.", "bad");
  } else {
    btn.textContent = "EMERGENCY STOP";
    btn.classList.remove("stopped");
  }
}

function renderTopics() {
  const sel = document.getElementById("topic-select");
  if (sel.options.length > 0) return;
  for (const t of state.snapshot.topics || []) {
    const opt = document.createElement("option");
    opt.value = t.key;
    opt.textContent = `${t.title} (${t.grade})`;
    sel.appendChild(opt);
  }
}

function renderKPIs() {
  const agents = state.snapshot.agents || [];
  const core = agents.filter((a) => !a.is_adversarial);
  const avg = core.length ? core.reduce((s, a) => s + a.trust_score, 0) / core.length : 0;
  const threats = (state.snapshot.recent_audit || []).filter((e) => e.decision === "DENY" || e.decision === "SLASH").length;
  const integrity = state.snapshot.ledger_integrity;

  document.getElementById("kpi-agents").textContent = `${agents.length}`;
  document.getElementById("kpi-avg-trust").textContent = avg.toFixed(1);
  document.getElementById("kpi-threats").textContent = `${threats}`;
  const led = document.getElementById("kpi-ledger");
  led.textContent = integrity.valid ? `VALID (${integrity.total_events})` : "TAMPERED";
  led.className = `kpi-value ${integrity.valid ? "kpi-ok" : "kpi-bad"}`;
}

function deriveRecentEdges() {
  const events = (state.snapshot.recent_audit || []).slice(0, 18);
  const hubPos = { x: 380, y: 180 };
  const edges = [];
  const seen = new Set();

  for (const ev of events) {
    if (!ev.actor_id || !ev.target_id || ev.actor_id === ev.target_id) continue;
    const key = `${ev.actor_id}->${ev.target_id}:${ev.decision}`;
    if (seen.has(key)) continue;
    seen.add(key);
    let color = "#38bdf8";
    if (ev.decision === "ALLOW") color = "#10b981";
    else if (ev.decision === "ESCALATE") color = "#f59e0b";
    else if (ev.decision === "DENY" || ev.decision === "SLASH") color = "#ef4444";
    edges.push({ from: ev.actor_id, to: ev.target_id, color, decision: ev.decision, hubPos });
    if (edges.length >= 10) break;
  }
  return edges;
}

function renderTopology() {
  const svg = document.getElementById("topology-svg");
  const agents = state.snapshot.agents || [];
  const W = 760, H = 360, cx = 380, cy = 180;

  // Place honest core team in a balanced upper triangle, attackers on outer lower ring
  const core = agents.filter((a) => !a.is_adversarial);
  const adv = agents.filter((a) => a.is_adversarial);
  const pos = new Map();

  const coreCoords = [
    { x: 185, y: 105 },
    { x: 575, y: 105 },
    { x: 380, y: 278 },
  ];
  core.forEach((a, i) => {
    pos.set(a.agent_id, coreCoords[i] || { x: cx + 190 * Math.cos((i * 2 * Math.PI) / core.length), y: cy + 120 * Math.sin((i * 2 * Math.PI) / core.length) });
  });
  adv.forEach((a, i) => {
    const spread = Math.max(1, adv.length - 1);
    const x = adv.length === 1 ? 110 : 88 + (i * (W - 176)) / spread;
    const y = i % 2 === 0 ? 295 : 225;
    pos.set(a.agent_id, { x, y });
  });

  let html = `
    <defs>
      <marker id="arrow-ok" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#10b981"/></marker>
      <marker id="arrow-warn" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#f59e0b"/></marker>
      <marker id="arrow-bad" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#ef4444"/></marker>
    </defs>
  `;

  // Faint radial links to Hub
  for (const a of agents) {
    const p = pos.get(a.agent_id);
    if (!p) continue;
    html += `<line x1="${cx}" y1="${cy}" x2="${p.x}" y2="${p.y}" stroke="rgba(148,163,184,0.14)" stroke-width="1.2"/>`;
  }

  // Recent event animated edges
  const edges = state.lastEdges.length ? state.lastEdges : deriveRecentEdges();
  for (const e of edges) {
    const p1 = pos.get(e.from) || { x: cx, y: cy };
    const p2 = pos.get(e.to) || { x: cx, y: cy };
    const marker = e.color === "#10b981" ? "url(#arrow-ok)" : e.color === "#f59e0b" ? "url(#arrow-warn)" : "url(#arrow-bad)";
    html += `<line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="${e.color}" stroke-width="2" class="arc-anim" opacity="0.82" marker-end="${marker}"/>`;
  }

  // Hub node
  const hubColor = state.snapshot.emergency_stop ? "#ef4444" : "#38bdf8";
  html += `
    <g>
      <circle cx="${cx}" cy="${cy}" r="30" fill="#101a2f" stroke="${hubColor}" stroke-width="2.5"/>
      <text x="${cx}" y="${cy - 3}" text-anchor="middle" fill="#e6edf7" font-size="11" font-weight="700">TRUST</text>
      <text x="${cx}" y="${cy + 11}" text-anchor="middle" fill="${hubColor}" font-size="10" font-weight="600">${state.snapshot.emergency_stop ? "STOPPED" : "HUB"}</text>
    </g>
  `;

  // Agent nodes with trust rings
  const r = 27;
  const circ = 2 * Math.PI * r;
  for (const a of agents) {
    const p = pos.get(a.agent_id);
    if (!p) continue;
    const tColor = tierColor(a.tier);
    const dash = Math.max(0, (a.trust_score / 100) * circ);
    const isSel = a.agent_id === state.selectedAgentId;
    const statusRing = a.status === "KILLED" || a.status === "QUARANTINED" ? "#ef4444" : isSel ? "#38bdf8" : "rgba(148,163,184,0.28)";
    html += `
      <g class="node-g" data-agent-id="${esc(a.agent_id)}" style="cursor:pointer">
        <circle cx="${p.x}" cy="${p.y}" r="${r + 6}" fill="transparent" stroke="${statusRing}" stroke-width="${isSel ? 2.5 : 1}" stroke-dasharray="${a.is_adversarial ? "3 3" : "none"}"/>
        <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="#121b2e" stroke="rgba(148,163,184,0.18)" stroke-width="4"/>
        <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="none" stroke="${tColor}" stroke-width="4" stroke-linecap="round"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 ${p.x} ${p.y})"/>
        <text x="${p.x}" y="${p.y + 4}" text-anchor="middle" fill="#e6edf7" font-size="12" font-weight="700" font-family="ui-monospace,monospace">${a.trust_score.toFixed(0)}</text>
        <text x="${p.x}" y="${p.y + r + 18}" text-anchor="middle" fill="#e6edf7" font-size="11.5" font-weight="700">${esc(a.name)}</text>
        <text x="${p.x}" y="${p.y + r + 31}" text-anchor="middle" fill="${tColor}" font-size="9.5" font-weight="600">${esc(TIER_SHORT[a.tier] || a.tier)}${a.status !== "ACTIVE" ? " · " + a.status : ""}</text>
      </g>
    `;
  }

  svg.innerHTML = html;
  svg.querySelectorAll(".node-g").forEach((g) => {
    g.addEventListener("click", () => {
      state.selectedAgentId = g.dataset.agentId;
      renderTopology();
      renderAgents();
    });
  });
}

function renderAgents() {
  const list = document.getElementById("agent-list");
  const agents = state.snapshot.agents || [];
  list.innerHTML = agents
    .map((a) => {
      const effectiveSet = new Set(a.effective_permissions || []);
      const permsHtml = (a.declared_permissions || [])
        .map((p) => {
          const active = effectiveSet.has(p);
          return `<span class="perm-chip ${active ? "" : "revoked"}" title="${active ? "Active permission" : "Revoked by trust tier / kill switch"}">${esc(p)}</span>`;
        })
        .join("");

      const tColor = tierColor(a.tier);
      const isSelected = a.agent_id === state.selectedAgentId;
      const canPause = a.status === "ACTIVE" || a.status === "PROBATION";
      const canResume = a.status === "PAUSED";
      const canClear = a.status === "QUARANTINED";
      const canKill = a.status !== "KILLED";

      return `
        <div class="agent-card ${a.is_adversarial ? "adversarial" : "honest"} ${isSelected ? "selected" : ""}">
          <div class="agent-top">
            <div>
              <div class="agent-name">${esc(a.name)} <span class="badge ${statusBadgeClass(a.status)}">${esc(a.status)}</span></div>
              <div class="agent-meta">${esc(a.role)} &middot; owner: ${esc(a.owner_id)}</div>
            </div>
            <span class="badge" style="color:${tColor};border-color:${tColor}66;background:${tColor}1a">${esc(TIER_SHORT[a.tier] || a.tier)}</span>
          </div>
          <div class="trust-bar-wrap">
            <div class="trust-bar"><div class="trust-fill" style="width:${Math.min(100, Math.max(0, a.trust_score))}%;background:${tColor}"></div></div>
            <span class="trust-num" style="color:${tColor}">${a.trust_score.toFixed(1)}</span>
          </div>
          <div class="perm-row">${permsHtml}</div>
          ${a.quarantine_reason ? `<div class="agent-meta" style="color:#fcd34d">${esc(a.quarantine_reason)}</div>` : ""}
          <div class="agent-controls">
            ${canPause ? `<button class="btn btn-xs" onclick="agentAction('${esc(a.agent_id)}','pause')">Pause</button>` : ""}
            ${canResume ? `<button class="btn btn-xs" onclick="agentAction('${esc(a.agent_id)}','resume')">Resume</button>` : ""}
            ${canClear ? `<button class="btn btn-xs" style="border-color:#10b981;color:#6ee7b7" onclick="agentAction('${esc(a.agent_id)}','clear-quarantine')">Clear Quarantine</button>` : ""}
            ${canKill ? `<button class="btn btn-xs btn-attack" onclick="agentAction('${esc(a.agent_id)}','kill')">Kill Switch</button>` : ""}
          </div>
        </div>
      `;
    })
    .join("");
}

window.agentAction = async function (agentId, action) {
  let note = `Operator clicked ${action} in console.`;
  if (action === "clear-quarantine") {
    const promptNote = window.prompt("Review note for clearing quarantine into PROBATION:", "Reviewed evidence log; allow sandboxed recovery.");
    if (!promptNote) return;
    note = promptNote;
  }
  try {
    const res = await apiFetch(`/api/agents/${encodeURIComponent(agentId)}/${action}`, {
      method: "POST",
      body: JSON.stringify({ note }),
    });
    state.lastEdges = [];
    applySnapshot(res.state);
    showBanner(`Executed '${action}' on ${res.agent.name} -> status: ${res.agent.status}.`, action === "kill" ? "bad" : "warn");
  } catch (err) {
    showBanner(err.message, "bad");
  }
};

function renderTeamwork() {
  const wrap = document.getElementById("tab-teamwork");
  const runs = state.snapshot.runs || [];
  if (!runs.length) {
    wrap.innerHTML = `<div class="empty-state">Click <strong>Run 3-Agent Task</strong> above to watch Nova, Forge, and Aegis discover each other, sign handoffs with Ed25519, and produce a verified quiz pack.</div>`;
    return;
  }
  const latest = runs[0].result;
  const stepsHtml = (latest.steps || [])
    .map((s) => {
      const passed = s.verdict?.passed !== false;
      const candList = (s.discovery?.candidates || [])
        .map((c) => `${c.name}: ${c.eligible ? `score ${c.score.toFixed(3)}` : `rejected (${c.rejection_reason})`}`)
        .join("<br/>");
      return `
        <div class="step-card ${passed ? "" : "fail"}">
          <h3>
            <span>${esc(s.stage.replaceAll("_", " ").toUpperCase())} &rarr; ${esc(s.agent_name)}</span>
            <span class="badge ${passed ? "badge-ok" : "badge-bad"}">${passed ? "PASS" : "CAUGHT"}</span>
          </h3>
          <div class="agent-meta">Envelope SHA-256: ${esc((s.envelope_sha256 || "").slice(0, 14))}…</div>
          <p style="margin:6px 0;font-size:12px">${esc(s.verdict?.summary || "")}</p>
          <div class="agent-meta">Trust: ${s.trust_update.score_before.toFixed(1)} &rarr; <strong>${s.trust_update.score_after.toFixed(1)}</strong> (${s.trust_update.delta >= 0 ? "+" : ""}${s.trust_update.delta})</div>
          <details style="margin-top:6px;font-size:11px;color:#93a4bd">
            <summary style="cursor:pointer">Discovery rationale</summary>
            <div style="margin-top:4px">${candList}</div>
          </details>
        </div>
      `;
    })
    .join("");

  const quiz = latest.final_quiz;
  const quizHtml = quiz
    ? `
      <h3 style="margin:8px 0 10px;font-size:13.5px">${esc(quiz.title)}</h3>
      <div class="quiz-grid">
        ${quiz.questions
          .map(
            (q) => `
          <div class="quiz-card">
            <p class="quiz-q">${esc(q.id)}. ${esc(q.prompt)}</p>
            <ul class="quiz-opts">
              ${q.options.map((o, idx) => `<li class="${idx === q.answer_index ? "correct" : ""}">${esc(o)}</li>`).join("")}
            </ul>
            <div class="quiz-cite"><strong>${esc(q.citation_id)}:</strong> &ldquo;${esc(q.cited_quote)}&rdquo;</div>
          </div>`
          )
          .join("")}
      </div>`
    : `<div class="empty-state">No verified quiz output produced.</div>`;

  wrap.innerHTML = `
    <div class="run-header">
      <div>
        <strong>${esc(latest.topic_title)}</strong>
        <span class="badge ${latest.self_healed ? "badge-warn" : "badge-ok"}" style="margin-left:8px">
          ${latest.self_healed ? "SELF-HEALED" : latest.status}
        </span>
      </div>
      <div class="agent-meta">
        Team: ${esc(latest.team.researcher)} &rarr; ${esc(latest.team.author)} &rarr; ${esc(latest.team.verifier)} &middot; ${latest.duration_ms} ms
      </div>
    </div>
    <div class="step-grid">${stepsHtml}</div>
    ${quizHtml}
  `;
}

function renderAttacks() {
  const wrap = document.getElementById("tab-attacks");
  const reports = state.snapshot.attack_reports || [];
  if (!reports.length) {
    wrap.innerHTML = `<div class="empty-state">Run <strong>1. Impersonation</strong>, <strong>2. Fake Reviews</strong>, or <strong>3. Bad Work</strong> to inspect live attack responses, trust impacts, and honest limitations.</div>`;
    return;
  }

  wrap.innerHTML = reports
    .map((r) => {
      const attemptsHtml = (r.attempts || [])
        .map(
          (a) => `
        <div class="attempt-row">
          <div class="attempt-top">
            <strong>${esc(a.vector)}</strong>
            <span>
              <span class="badge badge-neutral">${esc(a.defense_triggered)}</span>
              <span class="badge ${decisionBadgeClass(a.outcome)}">${esc(a.outcome)}</span>
            </span>
          </div>
          <div style="font-size:12px;color:#cbd5e1">${esc(a.description)}</div>
          <div class="agent-meta">${esc(a.detail)}</div>
        </div>`
        )
        .join("");

      return `
        <div class="attack-card">
          <div class="attack-head">
            <div>
              <strong style="font-size:14px">${esc(r.title)}</strong>
              <div class="agent-meta">Actor: ${esc(r.actor)} &rarr; Target: ${esc(r.target)}</div>
            </div>
            <span class="badge ${decisionBadgeClass(r.overall_outcome)}" style="font-size:12px">${esc(r.overall_outcome)}</span>
          </div>
          <div style="font-size:12.5px;margin-bottom:6px">${esc(r.network_response)}</div>
          <div class="attack-attempts">${attemptsHtml}</div>
          <div class="limitation-box"><strong>Honest Limitation:</strong> ${esc(r.honest_limitations)}</div>
        </div>
      `;
    })
    .join("");
}

function renderLedger() {
  const filter = document.getElementById("ledger-filter").value;
  const search = document.getElementById("ledger-search").value.trim().toLowerCase();
  const tbody = document.getElementById("ledger-tbody");
  const rows = (state.snapshot.recent_audit || []).filter((e) => {
    if (filter !== "ALL" && e.decision !== filter) return false;
    if (search) {
      const hay = `${shortId(e.actor_id)} ${e.action} ${e.reason}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  tbody.innerHTML = rows
    .map((e) => {
      const trustCol =
        e.trust_before !== null && e.trust_after !== null
          ? `<span class="mono">${e.trust_before.toFixed(1)} &rarr; ${e.trust_after.toFixed(1)}</span>`
          : "—";
      return `
        <tr>
          <td class="mono">#${e.seq}</td>
          <td><span class="badge ${decisionBadgeClass(e.decision)}">${esc(e.decision)}</span></td>
          <td class="mono">${esc(shortId(e.actor_id))}</td>
          <td class="mono">${esc(e.action)}</td>
          <td>${esc(e.reason)}</td>
          <td>${trustCol}</td>
          <td class="mono" title="entry_hash">${esc(e.entry_hash.slice(0, 10))}…</td>
        </tr>
      `;
    })
    .join("");
}

function renderChart() {
  const wrap = document.getElementById("chart-wrap");
  const pts = state.snapshot.trust_history || [];
  if (pts.length < 2) {
    wrap.innerHTML = `<div class="empty-state">Run a task or attack to populate trust-score trajectories.</div>`;
    return;
  }

  const W = 900, H = 260, padL = 46, padR = 130, padT = 20, padB = 30;
  const byAgent = new Map();
  for (const p of pts) {
    if (!byAgent.has(p.agent_name)) byAgent.set(p.agent_name, []);
    byAgent.get(p.agent_name).push(p);
  }

  const maxLen = Math.max(...Array.from(byAgent.values()).map((arr) => arr.length), 2);
  const xAt = (idx, len) => padL + ((len <= 1 ? 0 : idx / (Math.max(maxLen - 1, 1))) * (W - padL - padR));
  const yAt = (score) => padT + ((100 - Math.max(0, Math.min(100, score))) / 100) * (H - padT - padB);

  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:260px;display:block">`;
  // Tier threshold bands
  for (const [val, label, col] of [
    [75, "T3 Trusted (75)", "#10b981"],
    [50, "T2 Standard (50)", "#38bdf8"],
    [25, "T1 Probation (25)", "#f59e0b"],
  ]) {
    const y = yAt(val);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${col}" stroke-opacity="0.28" stroke-dasharray="4 4"/>`;
    svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#93a4bd" font-size="10" font-family="ui-monospace,monospace">${val}</text>`;
    svg += `<text x="${W - padR + 8}" y="${y + 4}" fill="${col}" font-size="10" opacity="0.85">${label}</text>`;
  }

  let ci = 0;
  for (const [name, series] of byAgent.entries()) {
    const col = CHART_COLORS[ci % CHART_COLORS.length];
    ci++;
    const d = series.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i, series.length).toFixed(1)},${yAt(p.trust_score).toFixed(1)}`).join(" ");
    svg += `<path d="${d}" fill="none" stroke="${col}" stroke-width="2.4" stroke-linejoin="round"/>`;
    const last = series[series.length - 1];
    const lx = xAt(series.length - 1, series.length);
    const ly = yAt(last.trust_score);
    svg += `<circle cx="${lx}" cy="${ly}" r="3.8" fill="${col}"/>`;
    svg += `<text x="${Math.min(lx + 6, W - 8)}" y="${ly + 3}" fill="${col}" font-size="10" font-weight="600">${esc(name)} (${last.trust_score.toFixed(0)})</text>`;
  }
  svg += `</svg>`;
  wrap.innerHTML = svg;
}

function connectWebSocket() {
  const pill = document.getElementById("ws-pill");
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/events`);
  ws.onopen = () => {
    pill.className = "pill pill-live";
    pill.innerHTML = `<span class="dot"></span>Live Stream`;
  };
  ws.onclose = () => {
    pill.className = "pill pill-muted";
    pill.innerHTML = `<span class="dot"></span>Offline`;
    setTimeout(connectWebSocket, 3000);
  };
  ws.onmessage = () => {
    // Full state refreshes come directly from REST responses; WS keeps connection indicator live
  };
}

async function init() {
  document.querySelectorAll(".tab").forEach((t) => {
    t.addEventListener("click", () => activateTab(t.dataset.tab));
  });
  document.getElementById("ledger-filter").addEventListener("change", renderLedger);
  document.getElementById("ledger-search").addEventListener("input", renderLedger);

  document.getElementById("btn-run-task").addEventListener("click", async () => {
    const topic_key = document.getElementById("topic-select").value || "photosynthesis";
    setBusy(true);
    try {
      const res = await apiFetch("/api/tasks/run", {
        method: "POST",
        body: JSON.stringify({ topic_key }),
      });
      state.lastEdges = [];
      applySnapshot(res.state);
      activateTab("teamwork");
      showBanner(`3-agent run completed: ${res.run.team.researcher} -> ${res.run.team.author} -> ${res.run.team.verifier} (${res.run.duration_ms} ms).`, "ok");
    } catch (err) {
      showBanner(err.message, "bad");
    } finally {
      setBusy(false);
    }
  });

  const bindAttack = (btnId, name) => {
    document.getElementById(btnId).addEventListener("click", async () => {
      const topic_key = document.getElementById("topic-select").value || "photosynthesis";
      setBusy(true);
      try {
        const res = await apiFetch(`/api/attacks/${name}`, {
          method: "POST",
          body: JSON.stringify({ topic_key }),
        });
        state.lastEdges = [];
        applySnapshot(res.state);
        activateTab("attacks");
        const first = res.reports[0];
        showBanner(
          res.reports.length > 1
            ? "All 3 mandatory attacks executed! Review detailed verdicts and honest limitations below."
            : `${first.title} -> ${first.overall_outcome}`,
          first.overall_outcome === "MITIGATED" ? "warn" : "ok"
        );
      } catch (err) {
        showBanner(err.message, "bad");
      } finally {
        setBusy(false);
      }
    });
  };
  bindAttack("btn-att-imp", "impersonation");
  bindAttack("btn-att-rev", "fake-reviews");
  bindAttack("btn-att-bad", "bad-work");
  bindAttack("btn-att-all", "all");

  document.getElementById("btn-verify-ledger").addEventListener("click", async () => {
    try {
      const v = await apiFetch("/api/ledger/verify");
      state.snapshot.ledger_integrity = v;
      renderKPIs();
      showBanner(v.reason, v.valid ? "ok" : "bad");
    } catch (err) {
      showBanner(err.message, "bad");
    }
  });

  document.getElementById("btn-reset").addEventListener("click", async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/system/reset", { method: "POST" });
      state.selectedAgentId = null;
      state.lastEdges = [];
      applySnapshot(res.state);
      clearBanner();
      showBanner("Network reset to 3 honest agents (Nova, Forge, Aegis) with clean ledger.", "ok");
    } catch (err) {
      showBanner(err.message, "bad");
    } finally {
      setBusy(false);
    }
  });

  document.getElementById("btn-estop").addEventListener("click", async () => {
    const next = !state.snapshot.emergency_stop;
    try {
      const res = await apiFetch("/api/system/emergency-stop", {
        method: "POST",
        body: JSON.stringify({ enabled: next, note: "Triggered from header Emergency Stop button." }),
      });
      applySnapshot(res.state);
      if (!next) showBanner("Emergency stop lifted. Network resumed.", "ok");
    } catch (err) {
      showBanner(err.message, "bad");
    }
  });

  try {
    const snap = await apiFetch("/api/state");
    applySnapshot(snap);
    connectWebSocket();
  } catch (err) {
    showBanner(`Failed to load network state: ${err.message}`, "bad");
  }
}

init();
