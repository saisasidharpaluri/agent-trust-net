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

// High-contrast editorial ink palette for light paper background
const CHART_COLORS = [
  "#156243", "#1d4ed8", "#7c2d12", "#6d28d9", "#b42318", "#0f766e", "#9a5700", "#374151",
];

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function tierColor(tier) {
  if (tier === "TIER_3_TRUSTED") return "#156243";
  if (tier === "TIER_2_STANDARD") return "#1d4ed8";
  if (tier === "TIER_1_PROBATION") return "#9a5700";
  return "#b42318";
}

function stampClass(d) {
  if (d === "ALLOW" || d === "BLOCKED" || d === "CAUGHT" || d === "PASS" || d === "ACTIVE" || d === "COMPLETED") return "stamp-ok";
  if (d === "ESCALATE" || d === "MITIGATED" || d === "PROBATION" || d === "PAUSED" || d === "SELF-HEALED") return "stamp-warn";
  if (d === "DENY" || d === "SLASH" || d === "BYPASSED" || d === "PARTIAL" || d === "QUARANTINED" || d === "KILLED" || d === "FAIL") return "stamp-bad";
  return "stamp-neutral";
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

function setNarrative(tag, cls, html) {
  const tagEl = document.getElementById("narrative-tag");
  const textEl = document.getElementById("narrative-text");
  if (tagEl) {
    tagEl.className = `stamp ${cls}`;
    tagEl.textContent = tag;
  }
  if (textEl) textEl.innerHTML = html;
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
  document.querySelectorAll(".controls-inline button, #btn-reset, #btn-verify-ledger").forEach((b) => {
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
  renderNarrativeFromState();
  renderAgents();
  renderTeamwork();
  renderAttacks();
  renderLedger();
  renderChart();
}

function renderTopState() {
  const llm = state.snapshot.llm_status;
  const llmPill = document.getElementById("llm-pill");
  if (llm && llmPill) {
    if (llm.mode === "llm") {
      llmPill.className = "status-tag llm";
      llmPill.textContent = `LLM: ${llm.provider}`;
      llmPill.title = `${llm.provider} (${llm.model}) — ${llm.reason}`;
    } else {
      llmPill.className = "status-tag";
      llmPill.textContent = "AI: Deterministic";
      llmPill.title = llm.reason || "Zero-key deterministic mode";
    }
  }
  const estop = Boolean(state.snapshot.emergency_stop);
  const btn = document.getElementById("btn-estop");
  if (estop) {
    btn.textContent = "Resume Network";
    btn.classList.add("stopped");
    showBanner("EMERGENCY STOP ACTIVE — All agent task executions and signed envelopes are halted.", "bad");
  } else {
    btn.textContent = "Emergency Stop";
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
  led.className = `metric-num ${integrity.valid ? "metric-ok" : "metric-bad"}`;
}

function renderNarrativeFromState() {
  const latestAttack = (state.snapshot.attack_reports || [])[0];
  const latestRun = (state.snapshot.runs || [])[0]?.result;
  const lastAudit = (state.snapshot.recent_audit || [])[0];

  if (!latestAttack && !latestRun) {
    setNarrative(
      "READY",
      "stamp-neutral",
      "Three verified agents — <strong>Nova</strong> (Researcher), <strong>Forge</strong> (Quiz Author), and <strong>Aegis</strong> (Verifier) — hold isolated Ed25519 keys. Run a collaborative task or trigger any attack above to inspect the live response."
    );
    return;
  }

  // Show whichever happened more recently
  const attTs = latestAttack?.executed_at_ms || 0;
  const runTs = (state.snapshot.runs || [])[0]?.created_at_ms || 0;
  if (attTs >= runTs && latestAttack) {
    setNarrative(
      latestAttack.overall_outcome,
      stampClass(latestAttack.overall_outcome),
      `<strong>${esc(latestAttack.title)}:</strong> ${esc(latestAttack.network_response)}`
    );
  } else if (latestRun) {
    const tag = latestRun.self_healed ? "SELF-HEALED" : latestRun.status;
    setNarrative(
      tag,
      stampClass(tag),
      `<strong>${esc(latestRun.topic_title)}</strong> completed via autonomous discovery: <strong>${esc(latestRun.team.researcher)}</strong> &rarr; <strong>${esc(latestRun.team.author)}</strong> &rarr; <strong>${esc(latestRun.team.verifier)}</strong> in <span class="mono">${latestRun.duration_ms} ms</span> (mode: <span class="mono">${esc(latestRun.ai_mode || "deterministic")}</span>).`
    );
  } else if (lastAudit) {
    setNarrative(lastAudit.decision, stampClass(lastAudit.decision), esc(lastAudit.reason));
  }
}

function deriveRecentEdges() {
  const events = (state.snapshot.recent_audit || []).slice(0, 18);
  const edges = [];
  const seen = new Set();

  for (const ev of events) {
    if (!ev.actor_id || !ev.target_id || ev.actor_id === ev.target_id) continue;
    const key = `${ev.actor_id}->${ev.target_id}:${ev.decision}`;
    if (seen.has(key)) continue;
    seen.add(key);
    let color = "#1d4ed8";
    if (ev.decision === "ALLOW") color = "#156243";
    else if (ev.decision === "ESCALATE") color = "#9a5700";
    else if (ev.decision === "DENY" || ev.decision === "SLASH") color = "#b42318";
    edges.push({ from: ev.actor_id, to: ev.target_id, color, decision: ev.decision });
    if (edges.length >= 10) break;
  }
  return edges;
}

function renderTopology() {
  const svg = document.getElementById("topology-svg");
  const agents = state.snapshot.agents || [];
  const W = 800, H = 410, cx = 400, cy = 196;

  const core = agents.filter((a) => !a.is_adversarial);
  const adv = agents.filter((a) => a.is_adversarial);
  const pos = new Map();

  const coreCoords = [
    { x: 255, y: 118 },
    { x: 545, y: 118 },
    { x: 400, y: 312 },
  ];
  core.forEach((a, i) => {
    pos.set(
      a.agent_id,
      coreCoords[i] || {
        x: cx + 150 * Math.cos((i * 2 * Math.PI) / Math.max(1, core.length) - Math.PI / 2),
        y: cy + 120 * Math.sin((i * 2 * Math.PI) / Math.max(1, core.length) - Math.PI / 2),
      }
    );
  });

  const advSlots = [
    { x: 96, y: 120 },
    { x: 92, y: 268 },
    { x: 185, y: 356 },
    { x: 704, y: 120 },
    { x: 708, y: 268 },
    { x: 615, y: 356 },
    { x: 400, y: 58 },
  ];
  adv.forEach((a, i) => {
    if (i < advSlots.length) {
      pos.set(a.agent_id, advSlots[i]);
    } else {
      const ang = (i * 2 * Math.PI) / adv.length;
      pos.set(a.agent_id, {
        x: Math.max(70, Math.min(W - 70, cx + 310 * Math.cos(ang))),
        y: Math.max(58, Math.min(H - 60, cy + 165 * Math.sin(ang))),
      });
    }
  });

  let html = `
    <defs>
      <marker id="arrow-ok" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#156243"/></marker>
      <marker id="arrow-warn" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#9a5700"/></marker>
      <marker id="arrow-bad" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#b42318"/></marker>
      <marker id="arrow-blue" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto"><path d="M0,0 L8,3.5 L0,7 Z" fill="#1d4ed8"/></marker>
    </defs>
  `;

  // Highlight same-owner adversarial clusters (e.g., Viper + Sybil-1 + Sybil-2)
  const ownerGroups = new Map();
  for (const a of adv) {
    if (!ownerGroups.has(a.owner_id)) ownerGroups.set(a.owner_id, []);
    ownerGroups.get(a.owner_id).push(a);
  }
  for (const [owner, members] of ownerGroups.entries()) {
    if (members.length < 2) continue;
    const pts = members.map((m) => pos.get(m.agent_id)).filter(Boolean);
    if (pts.length < 2) continue;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i];
      const b = pts[(i + 1) % pts.length];
      html += `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="rgba(180,35,24,0.34)" stroke-width="1.4" stroke-dasharray="4 4"/>`;
    }
    const avgX = pts.reduce((s, p) => s + p.x, 0) / pts.length;
    const avgY = pts.reduce((s, p) => s + p.y, 0) / pts.length;
    html += `<text x="${avgX}" y="${avgY - 12}" text-anchor="middle" fill="#b42318" font-size="9" font-family="ui-monospace,monospace" font-weight="600">cluster: ${esc(owner)}</text>`;
  }

  // Subtle architectural lines to Hub
  for (const a of agents) {
    const p = pos.get(a.agent_id);
    if (!p) continue;
    html += `<line x1="${cx}" y1="${cy}" x2="${p.x}" y2="${p.y}" stroke="#d8d4c8" stroke-width="1.1"/>`;
  }

  // Recent event animated edges
  const edges = state.lastEdges.length ? state.lastEdges : deriveRecentEdges();
  for (const e of edges) {
    const p1 = pos.get(e.from) || { x: cx, y: cy };
    const p2 = pos.get(e.to) || { x: cx, y: cy };
    const marker =
      e.color === "#156243" ? "url(#arrow-ok)"
        : e.color === "#9a5700" ? "url(#arrow-warn)"
          : e.color === "#b42318" ? "url(#arrow-bad)"
            : "url(#arrow-blue)";
    html += `<line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="${e.color}" stroke-width="1.8" class="arc-anim" opacity="0.88" marker-end="${marker}"/>`;
  }

  // Central Hub (editorial crisp double-ring seal)
  const hubColor = state.snapshot.emergency_stop ? "#b42318" : "#141413";
  html += `
    <g>
      <circle cx="${cx}" cy="${cy}" r="33" fill="#fdfcf9" stroke="${hubColor}" stroke-width="1.8"/>
      <circle cx="${cx}" cy="${cy}" r="28" fill="none" stroke="${hubColor}" stroke-width="0.7" stroke-dasharray="2 2" opacity="0.5"/>
      <text x="${cx}" y="${cy - 3}" text-anchor="middle" fill="${hubColor}" font-size="10.5" font-weight="700" font-family="ui-monospace,monospace" letter-spacing="0.06em">TRUST</text>
      <text x="${cx}" y="${cy + 10}" text-anchor="middle" fill="${state.snapshot.emergency_stop ? "#b42318" : "#6e6c63"}" font-size="9" font-weight="600" font-family="ui-monospace,monospace">${state.snapshot.emergency_stop ? "STOPPED" : "HUB"}</text>
    </g>
  `;

  // Agent nodes on drafting paper
  const r = 24;
  const circ = 2 * Math.PI * r;
  for (const a of agents) {
    const p = pos.get(a.agent_id);
    if (!p) continue;
    const tColor = tierColor(a.tier);
    const dash = Math.max(0, (a.trust_score / 100) * circ);
    const isSel = a.agent_id === state.selectedAgentId;
    const outerStroke = a.status === "KILLED" || a.status === "QUARANTINED" ? "#b42318" : isSel ? "#141413" : "#cfc9ba";
    html += `
      <g class="node-g" data-agent-id="${esc(a.agent_id)}" style="cursor:pointer">
        <circle cx="${p.x}" cy="${p.y}" r="${r + 6}" fill="transparent" stroke="${outerStroke}" stroke-width="${isSel ? 2 : 0.9}" stroke-dasharray="${a.is_adversarial ? "3 3" : "none"}"/>
        <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="#fdfcf9" stroke="#e4e0d5" stroke-width="3.5"/>
        <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="none" stroke="${tColor}" stroke-width="3.5" stroke-linecap="butt"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 ${p.x} ${p.y})"/>
        <text x="${p.x}" y="${p.y + 4}" text-anchor="middle" fill="#141413" font-size="11.5" font-weight="700" font-family="ui-monospace,monospace">${a.trust_score.toFixed(0)}</text>
        <text x="${p.x}" y="${p.y + r + 16}" text-anchor="middle" fill="#141413" font-size="11.5" font-weight="700" font-family="Georgia,serif">${esc(a.name)}</text>
        <text x="${p.x}" y="${p.y + r + 28}" text-anchor="middle" fill="${tColor}" font-size="9" font-weight="600" font-family="ui-monospace,monospace">${esc(TIER_SHORT[a.tier] || a.tier)}${a.status !== "ACTIVE" ? " · " + a.status : ""}</text>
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
          return `<span class="perm-chip ${active ? "" : "revoked"}" title="${active ? "Active permission" : "Revoked by trust tier or kill switch"}">${esc(p)}</span>`;
        })
        .join("");

      const tColor = tierColor(a.tier);
      const isSelected = a.agent_id === state.selectedAgentId;
      const canPause = a.status === "ACTIVE" || a.status === "PROBATION";
      const canResume = a.status === "PAUSED";
      const canClear = a.status === "QUARANTINED";
      const canKill = a.status !== "KILLED";

      return `
        <div class="agent-row ${a.is_adversarial ? "adversarial" : "honest"} ${isSelected ? "selected" : ""}">
          <div class="agent-top">
            <div>
              <span class="agent-name">${esc(a.name)}</span>
              <span class="stamp ${stampClass(a.status)}" style="margin-left:6px">${esc(a.status)}</span>
              <div class="agent-meta">${esc(a.role)} &middot; ${esc(a.owner_id)}</div>
            </div>
            <span class="mono" style="font-size:10.5px;color:${tColor};font-weight:700">${esc(TIER_SHORT[a.tier] || a.tier)}</span>
          </div>
          <div class="agent-score-line">
            <div class="trust-bar"><div class="trust-fill" style="width:${Math.min(100, Math.max(0, a.trust_score))}%;background:${tColor}"></div></div>
            <span class="trust-num" style="color:${tColor}">${a.trust_score.toFixed(1)}</span>
          </div>
          <div class="perm-row">${permsHtml}</div>
          ${a.quarantine_reason ? `<div class="agent-reason">${esc(a.quarantine_reason)}</div>` : ""}
          <div class="agent-controls">
            ${canPause ? `<button class="ctrl-inline" onclick="agentAction('${esc(a.agent_id)}','pause')">Pause</button>` : ""}
            ${canResume ? `<button class="ctrl-inline ok" onclick="agentAction('${esc(a.agent_id)}','resume')">Resume</button>` : ""}
            ${canClear ? `<button class="ctrl-inline ok" onclick="agentAction('${esc(a.agent_id)}','clear-quarantine')">Clear Quarantine</button>` : ""}
            ${canKill ? `<button class="ctrl-inline danger" onclick="agentAction('${esc(a.agent_id)}','kill')">Kill Switch</button>` : ""}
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
    wrap.innerHTML = `<div class="empty-state">Click <strong>Run 3-Agent Task</strong> above to watch Nova, Forge, and Aegis discover each other, sign handoffs with Ed25519, and produce a citation-verified quiz pack.</div>`;
    return;
  }
  const latest = runs[0].result;
  const stepsHtml = (latest.steps || [])
    .map((s) => {
      const passed = s.verdict?.passed !== false;
      const candList = (s.discovery?.candidates || [])
        .map((c) => `${esc(c.name)}: ${c.eligible ? `score ${c.score.toFixed(3)}` : `rejected — ${esc(c.rejection_reason)}`}`)
        .join("<br/>");
      return `
        <div class="step-item ${passed ? "" : "fail"}">
          <div class="step-head">
            <strong>${esc(s.stage.replaceAll("_", " "))} &rarr; ${esc(s.agent_name)}</strong>
            <span class="stamp ${passed ? "stamp-ok" : "stamp-bad"}">${passed ? "PASS" : "CAUGHT"}</span>
          </div>
          <div class="agent-meta">sha256: ${esc((s.envelope_sha256 || "").slice(0, 14))}…</div>
          <p style="margin:5px 0;font-size:12px;color:#3d3c37">${esc(s.verdict?.summary || "")}</p>
          <div class="agent-meta">Trust ${s.trust_update.score_before.toFixed(1)} &rarr; <strong>${s.trust_update.score_after.toFixed(1)}</strong> (${s.trust_update.delta >= 0 ? "+" : ""}${s.trust_update.delta})</div>
          <details style="margin-top:6px;font-size:11px;color:#6e6c63">
            <summary style="cursor:pointer;font-family:ui-monospace,monospace">Discovery rationale</summary>
            <div style="margin-top:4px;font-family:ui-monospace,monospace">${candList}</div>
          </details>
        </div>
      `;
    })
    .join("");

  const quiz = latest.final_quiz;
  const quizHtml = quiz
    ? `
      <div class="quiz-grid">
        ${quiz.questions
          .map(
            (q) => `
          <div class="quiz-item">
            <p class="quiz-q">${esc(q.id)}. ${esc(q.prompt)}</p>
            <ul class="quiz-opts">
              ${q.options.map((o, idx) => `<li class="${idx === q.answer_index ? "correct" : ""}">${esc(o)}</li>`).join("")}
            </ul>
            <div class="quiz-cite"><strong>${esc(q.citation_id)}</strong> &ldquo;${esc(q.cited_quote)}&rdquo;</div>
          </div>`
          )
          .join("")}
      </div>`
    : `<div class="empty-state">No verified quiz output produced.</div>`;

  wrap.innerHTML = `
    <div class="run-header">
      <div>
        <span class="run-title">${esc(latest.topic_title)}</span>
        <span class="stamp ${latest.self_healed ? "stamp-warn" : "stamp-ok"}" style="margin-left:10px">
          ${latest.self_healed ? "SELF-HEALED" : latest.status}
        </span>
      </div>
      <div class="agent-meta">
        ${esc(latest.team.researcher)} &rarr; ${esc(latest.team.author)} &rarr; ${esc(latest.team.verifier)} &middot; ${latest.duration_ms} ms &middot; ${esc(latest.ai_mode || "deterministic")}
      </div>
    </div>
    <div class="step-strip">${stepsHtml}</div>
    ${quizHtml}
  `;
}

function renderAttacks() {
  const wrap = document.getElementById("tab-attacks");
  const reports = state.snapshot.attack_reports || [];
  if (!reports.length) {
    wrap.innerHTML = `<div class="empty-state">Trigger <strong>Impersonation</strong>, <strong>Fake Reviews</strong>, or <strong>Bad Work</strong> to inspect live attack vectors, defenses triggered, trust changes, and honest residual limitations.</div>`;
    return;
  }

  wrap.innerHTML = reports
    .map((r) => {
      const rowsHtml = (r.attempts || [])
        .map(
          (a) => `
        <tr>
          <td class="mono" style="white-space:nowrap"><strong>${esc(a.vector)}</strong></td>
          <td>${esc(a.description)}<div class="agent-meta" style="margin-top:2px">${esc(a.detail)}</div></td>
          <td class="mono">${esc(a.defense_triggered)}</td>
          <td><span class="stamp ${stampClass(a.outcome)}">${esc(a.outcome)}</span></td>
        </tr>`
        )
        .join("");

      return `
        <article class="attack-dossier">
          <div class="attack-head">
            <div>
              <span class="attack-title">${esc(r.title)}</span>
              <span class="agent-meta" style="margin-left:10px">${esc(r.actor)} &rarr; ${esc(r.target)}</span>
            </div>
            <span class="stamp ${stampClass(r.overall_outcome)}">${esc(r.overall_outcome)}</span>
          </div>
          <p class="attack-summary">${esc(r.network_response)}</p>
          <table class="attempt-table">
            <thead>
              <tr><th>Vector</th><th>What Was Tried &amp; Result</th><th>Defense</th><th>Verdict</th></tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
          <div class="limitation-note"><strong>Honest Limitation:</strong> ${esc(r.honest_limitations)}</div>
        </article>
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
          <td><span class="stamp ${stampClass(e.decision)}">${esc(e.decision)}</span></td>
          <td class="mono">${esc(shortId(e.actor_id))}</td>
          <td class="mono">${esc(e.action)}</td>
          <td>${esc(e.reason)}</td>
          <td>${trustCol}</td>
          <td class="mono" style="color:#6e6c63" title="entry_hash">${esc(e.entry_hash.slice(0, 10))}…</td>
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

  const W = 940, H = 280, padL = 46, padR = 195, padT = 20, padB = 30;
  const byAgent = new Map();
  for (const p of pts) {
    if (!byAgent.has(p.agent_name)) byAgent.set(p.agent_name, []);
    byAgent.get(p.agent_name).push(p);
  }

  const maxLen = Math.max(...Array.from(byAgent.values()).map((arr) => arr.length), 2);
  const xAt = (idx) => padL + (idx / Math.max(maxLen - 1, 1)) * (W - padL - padR);
  const yAt = (score) => padT + ((100 - Math.max(0, Math.min(100, score))) / 100) * (H - padT - padB);

  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:280px;display:block">`;
  for (const [val, label, col] of [
    [75, "T3 Trusted (75)", "#156243"],
    [50, "T2 Standard (50)", "#1d4ed8"],
    [25, "T1 Probation (25)", "#9a5700"],
  ]) {
    const y = yAt(val);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${col}" stroke-opacity="0.26" stroke-dasharray="4 4"/>`;
    svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#6e6c63" font-size="10" font-family="ui-monospace,monospace">${val}</text>`;
    svg += `<text x="${padL + 6}" y="${y - 4}" text-anchor="start" fill="${col}" font-size="9.2" font-family="ui-monospace,monospace" opacity="0.72">${label}</text>`;
  }

  const labels = [];
  let ci = 0;
  for (const [name, series] of byAgent.entries()) {
    const col = CHART_COLORS[ci % CHART_COLORS.length];
    ci++;
    const d = series
      .map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.trust_score).toFixed(1)}`)
      .join(" ");
    svg += `<path d="${d}" fill="none" stroke="${col}" stroke-width="2.1" stroke-linejoin="round"/>`;
    const last = series[series.length - 1];
    const lx = xAt(series.length - 1);
    const ly = yAt(last.trust_score);
    svg += `<circle cx="${lx}" cy="${ly}" r="3.4" fill="${col}"/>`;
    labels.push({ name, score: last.trust_score, lx, ly, labelY: ly, col });
  }

  labels.sort((a, b) => a.labelY - b.labelY);
  const minGap = 15;
  for (let i = 1; i < labels.length; i++) {
    if (labels[i].labelY - labels[i - 1].labelY < minGap) {
      labels[i].labelY = labels[i - 1].labelY + minGap;
    }
  }
  const maxLabelY = H - padB + 8;
  for (let i = labels.length - 1; i >= 0; i--) {
    if (labels[i].labelY > maxLabelY) labels[i].labelY = maxLabelY;
    if (i > 0 && labels[i].labelY - labels[i - 1].labelY < minGap) {
      labels[i - 1].labelY = Math.max(padT - 2, labels[i].labelY - minGap);
    }
  }

  const labelX = W - padR + 12;
  for (const lbl of labels) {
    svg += `<line x1="${lbl.lx.toFixed(1)}" y1="${lbl.ly.toFixed(1)}" x2="${(labelX - 4).toFixed(1)}" y2="${lbl.labelY.toFixed(1)}" stroke="${lbl.col}" stroke-opacity="0.35" stroke-width="1"/>`;
    svg += `<text x="${labelX}" y="${(lbl.labelY + 3.5).toFixed(1)}" fill="${lbl.col}" font-size="10.2" font-weight="600" font-family="ui-monospace,monospace">${esc(lbl.name)} ${lbl.score.toFixed(1)}</text>`;
  }

  svg += `</svg>`;
  wrap.innerHTML = svg;
}

function connectWebSocket() {
  const pill = document.getElementById("ws-pill");
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/events`);
  ws.onopen = () => {
    pill.className = "status-tag live";
    pill.innerHTML = `<span class="dot"></span>Live`;
  };
  ws.onclose = () => {
    pill.className = "status-tag";
    pill.innerHTML = `<span class="dot"></span>Offline`;
    setTimeout(connectWebSocket, 3000);
  };
  ws.onmessage = () => {};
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
      showBanner(`Run completed: ${res.run.team.researcher} -> ${res.run.team.author} -> ${res.run.team.verifier} (${res.run.duration_ms} ms).`, "ok");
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
            ? "All 3 mandatory attacks executed. Review verdicts and honest residual limitations below."
            : `${first.title} — ${first.overall_outcome}`,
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
