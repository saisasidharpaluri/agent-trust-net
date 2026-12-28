"use strict";

const state = {
  snapshot: null,
  activeView: "map",
  selectedAgentId: null,
  hoveredAgentId: null,
  hiddenSeries: new Set(),
  lastPackets: [],
  packetAnimFrame: null,
  cmdkOpen: false,
  cmdkIndex: 0,
};

const TIER_SHORT = {
  TIER_3_TRUSTED: "T3 Trusted",
  TIER_2_STANDARD: "T2 Standard",
  TIER_1_PROBATION: "T1 Probation",
  TIER_0_QUARANTINED: "T0 Quarantined",
};

// 10 genuinely distinct, high-contrast editorial ink colors (never reuse blue for Forge & Sloppy!)
const AGENT_PALETTE = {
  Nova: "#145e40",        // deep forest green
  Forge: "#1d4ed8",       // cobalt blue
  Aegis: "#5b21b6",       // royal violet
  Sloppy: "#b42318",      // vermilion red
  Shadow: "#374151",      // slate charcoal
  Viper: "#c2410c",       // burnt orange
  "Sybil-1": "#a16207",   // ochre
  "Sybil-2": "#be185d",   // deep rose
  "Sybil-Alt-A": "#0f766e", // dark teal
  "Sybil-Alt-B": "#4d7c0f", // olive moss
};
const FALLBACK_COLORS = [
  "#145e40", "#1d4ed8", "#5b21b6", "#b42318", "#c2410c", "#0f766e", "#a16207", "#be185d", "#374151", "#4d7c0f",
];

function agentColor(name, idx = 0) {
  return AGENT_PALETTE[name] || FALLBACK_COLORS[idx % FALLBACK_COLORS.length];
}

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function humanize(snake) {
  return String(snake ?? "")
    .replaceAll("_", " ")
    .replaceAll("-", " ")
    .replace(/\b\w/g, (m) => m.toUpperCase());
}

function tierColor(tier) {
  if (tier === "TIER_3_TRUSTED") return "#145e40";
  if (tier === "TIER_2_STANDARD") return "#1d4ed8";
  if (tier === "TIER_1_PROBATION") return "#9a5700";
  return "#b42318";
}

function stampClass(d) {
  if (d === "ALLOW" || d === "BLOCKED" || d === "PASS" || d === "ACTIVE" || d === "COMPLETED") return "stamp-ok";
  if (d === "CAUGHT") return "stamp-caught";
  if (d === "ESCALATE" || d === "MITIGATED" || d === "PROBATION" || d === "PAUSED" || d === "SELF-HEALED") return "stamp-warn";
  if (d === "DENY" || d === "SLASH" || d === "BYPASSED" || d === "PARTIAL" || d === "QUARANTINED" || d === "KILLED" || d === "FAIL") return "stamp-bad";
  return "stamp-neutral";
}

function shortActor(id) {
  if (!id) return "—";
  const agent = state.snapshot?.agents?.find((a) => a.agent_id === id);
  if (agent) return agent.name;
  if (id === "did:hub:agenttrust-core") return "hub:core";
  if (id === "did:hub:orchestrator") return "hub:orch";
  if (id.startsWith("human:")) return id;
  return id.length > 16 ? id.slice(0, 16) + "…" : id;
}

function copyText(text, label = "Copied") {
  navigator.clipboard?.writeText(text).then(
    () => toast(`${label}: ${text.length > 26 ? text.slice(0, 26) + "…" : text}`, "ok"),
    () => toast("Clipboard unavailable in this context.", "warn")
  );
}

function toast(text, kind = "ok", ttl = 3600) {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = text;
  stack.appendChild(el);
  if (ttl > 0) {
    setTimeout(() => {
      el.style.transition = "opacity 0.25s ease, transform 0.25s ease";
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      setTimeout(() => el.remove(), 260);
    }, ttl);
  }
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
  document.querySelectorAll(".action-bar button, #btn-reset, #btn-verify-ledger").forEach((b) => {
    b.disabled = busy;
  });
}

function switchView(view) {
  state.activeView = view;
  document.querySelectorAll(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.view === view));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  if (view === "trends") renderChart();
}

function applySnapshot(snap) {
  state.snapshot = snap;
  renderTopState();
  renderTopics();
  renderRailMetrics();
  renderTopology();
  renderNarrative();
  renderRoster();
  renderTraces();
  renderAttacks();
  renderLedger();
  renderChart();
  if (state.selectedAgentId) {
    renderDrawer(state.selectedAgentId);
  }
}

function renderTopState() {
  const llm = state.snapshot.llm_status;
  const llmPill = document.getElementById("llm-pill");
  if (llm && llmPill) {
    if (llm.mode === "llm") {
      llmPill.className = "chip llm mono";
      llmPill.textContent = `LLM: ${llm.provider}`;
      llmPill.title = `${llm.provider} (${llm.model}) — ${llm.reason}`;
    } else {
      llmPill.className = "chip mono";
      llmPill.textContent = "AI: Deterministic";
      llmPill.title = llm.reason || "Zero-key deterministic mode";
    }
  }
  const estop = Boolean(state.snapshot.emergency_stop);
  const btn = document.getElementById("btn-estop");
  const overlay = document.getElementById("estop-overlay");
  if (estop) {
    btn.textContent = "Resume Network";
    btn.classList.add("stopped");
    overlay.classList.remove("hidden");
  } else {
    btn.textContent = "Emergency Stop";
    btn.classList.remove("stopped");
    overlay.classList.add("hidden");
  }
}

function renderTopics() {
  const sel = document.getElementById("topic-select");
  if (sel.options.length > 0) return;
  for (const t of state.snapshot.topics || []) {
    const opt = document.createElement("option");
    opt.value = t.key;
    opt.textContent = `${t.title} · ${t.grade}`;
    sel.appendChild(opt);
  }
}

function renderRailMetrics() {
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
  led.className = `rail-val mono ${integrity.valid ? "rail-ok" : "rail-bad"}`;

  document.getElementById("nav-badge-runs").textContent = `${(state.snapshot.runs || []).length}`;
  document.getElementById("nav-badge-attacks").textContent = `${(state.snapshot.attack_reports || []).length}`;
  document.getElementById("nav-badge-ledger").textContent = `${integrity.total_events}`;
}

function renderNarrative() {
  const tagEl = document.getElementById("narrative-tag");
  const textEl = document.getElementById("narrative-text");
  const latestAttack = (state.snapshot.attack_reports || [])[0];
  const latestRunWrap = (state.snapshot.runs || [])[0];
  const latestRun = latestRunWrap?.result;

  if (!latestAttack && !latestRun) {
    tagEl.className = "stamp stamp-neutral";
    tagEl.textContent = "READY";
    textEl.innerHTML =
      "<strong>Nova</strong>, <strong>Forge</strong>, and <strong>Aegis</strong> are online with isolated Ed25519 keys. Run a collaborative task or trigger any attack above to watch live packet verification.";
    return;
  }

  const attTs = latestAttack?.executed_at_ms || 0;
  const runTs = latestRunWrap?.created_at_ms || 0;
  if (attTs >= runTs && latestAttack) {
    tagEl.className = `stamp ${stampClass(latestAttack.overall_outcome)}`;
    tagEl.textContent = latestAttack.overall_outcome;
    textEl.innerHTML = `<strong>${esc(latestAttack.title)}:</strong> ${esc(latestAttack.network_response)}`;
  } else if (latestRun) {
    const tag = latestRun.self_healed ? "SELF-HEALED" : latestRun.status;
    tagEl.className = `stamp ${stampClass(tag)}`;
    tagEl.textContent = tag;
    textEl.innerHTML = `<strong>${esc(latestRun.topic_title)}</strong> &mdash; <strong>${esc(latestRun.team.researcher)}</strong> &rarr; <strong>${esc(latestRun.team.author)}</strong> &rarr; <strong>${esc(latestRun.team.verifier)}</strong> in <span class="mono">${latestRun.duration_ms} ms</span> (<span class="mono">${esc(latestRun.ai_mode || "deterministic")}</span>).`;
  }
}

/* ---------- Collision-Free Hull-Clustered Topology ---------- */
function computePositions(agents) {
  const hub = { x: 420, y: 265 };
  const pos = new Map();
  const core = agents.filter((a) => !a.is_adversarial);
  const adv = agents.filter((a) => a.is_adversarial);

  // Spacious central triangle for honest 3-agent team (positioned strictly by role/name!)
  const coreByName = {
    Nova: { x: 295, y: 175 },  // Researcher (upper-left)
    Forge: { x: 545, y: 175 }, // Author (upper-right)
    Aegis: { x: 420, y: 405 }, // Verifier (bottom-center)
  };
  core.forEach((a, i) => {
    pos.set(
      a.agent_id,
      coreByName[a.name] || { x: hub.x + 150 * Math.cos(i), y: hub.y + 130 * Math.sin(i) }
    );
  });

  // Group same-owner Sybils (e.g. org:viper-labs) cleanly in the dedicated FAR RIGHT hull!
  const viperCluster = adv.filter((a) => a.owner_id === "org:viper-labs");
  const viperByName = {
    "Sybil-1": { x: 765, y: 155 },
    "Sybil-2": { x: 860, y: 245 },
    Viper: { x: 765, y: 335 },
  };
  viperCluster.forEach((a, i) => {
    pos.set(a.agent_id, viperByName[a.name] || { x: 855, y: 155 + i * 75 });
  });

  // Remaining adversarial actors placed around far-left / lower-right outer slots
  const others = adv.filter((a) => a.owner_id !== "org:viper-labs");
  const fixedByName = {
    Shadow: { x: 108, y: 175 },
    Sloppy: { x: 108, y: 355 },
    "Sybil-Alt-A": { x: 655, y: 448 },
    "Sybil-Alt-B": { x: 825, y: 448 },
  };
  let extraIdx = 0;
  for (const a of others) {
    if (fixedByName[a.name]) {
      pos.set(a.agent_id, fixedByName[a.name]);
    } else {
      pos.set(a.agent_id, { x: 250 + extraIdx * 110, y: 66 });
      extraIdx++;
    }
  }
  return { hub, pos, viperCluster };
}

function buildActiveEdges(agents, hub) {
  const byName = new Map(agents.map((a) => [a.name, a.agent_id]));
  const edges = [];

  const latestRun = (state.snapshot.runs || [])[0]?.result;
  if (latestRun) {
    const r = byName.get(latestRun.team.researcher);
    const au = byName.get(latestRun.team.author);
    const v = byName.get(latestRun.team.verifier);
    if (r && au) edges.push({ from: r, to: au, color: "#145e40", kind: "ok", label: "citations" });
    if (au && v) edges.push({ from: au, to: v, color: "#145e40", kind: "ok", label: "quiz" });
    if (v && au) edges.push({ from: v, to: au, color: "#1d4ed8", kind: "blue", label: "verdict" });
  }

  for (const rep of state.snapshot.attack_reports || []) {
    if (rep.attack_name === "impersonation" && byName.get("Shadow") && byName.get("Nova")) {
      edges.push({ from: byName.get("Shadow"), to: "HUB", color: "#b42318", kind: "bad", blockedAtHub: true, label: "blocked" });
    }
    if (rep.attack_name === "fake_reviews") {
      if (byName.get("Sybil-Alt-A") && byName.get("Viper")) {
        edges.push({ from: byName.get("Sybil-Alt-A"), to: byName.get("Viper"), color: "#9a5700", kind: "warn", label: "damped" });
      }
      if (byName.get("Sybil-Alt-B") && byName.get("Viper")) {
        edges.push({ from: byName.get("Sybil-Alt-B"), to: byName.get("Viper"), color: "#9a5700", kind: "warn", label: "damped" });
      }
    }
    if (rep.attack_name === "bad_work" && byName.get("Sloppy") && byName.get("Aegis")) {
      edges.push({ from: byName.get("Sloppy"), to: byName.get("Aegis"), color: "#b42318", kind: "bad", label: "caught" });
    }
  }
  return edges;
}

function renderTopology() {
  const svg = document.getElementById("topology-svg");
  const agents = state.snapshot.agents || [];
  const { hub, pos, viperCluster } = computePositions(agents);
  const edges = buildActiveEdges(agents, hub);
  const hovered = state.hoveredAgentId;

  let html = `
    <defs>
      <marker id="m-ok" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 Z" fill="#145e40"/></marker>
      <marker id="m-warn" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 Z" fill="#9a5700"/></marker>
      <marker id="m-bad" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 Z" fill="#b42318"/></marker>
      <marker id="m-blue" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 Z" fill="#1d4ed8"/></marker>
    </defs>
  `;

  // Soft translucent rounded hull enclosing the same-owner Sybil cluster (symmetric breathing room!)
  if (viperCluster.length >= 2) {
    const pts = viperCluster.map((a) => pos.get(a.agent_id)).filter(Boolean);
    const minX = Math.min(...pts.map((p) => p.x)) - 54;
    const maxX = Math.max(...pts.map((p) => p.x)) + 58;
    const minY = Math.min(...pts.map((p) => p.y)) - 44;
    const maxY = Math.max(...pts.map((p) => p.y)) + 54;
    html += `
      <rect x="${minX}" y="${minY}" width="${maxX - minX}" height="${maxY - minY}" rx="22"
        fill="rgba(180,35,24,0.038)" stroke="rgba(180,35,24,0.45)" stroke-width="1.3" stroke-dasharray="5 4"/>
      <text x="${(minX + maxX) / 2}" y="${minY - 9}" text-anchor="middle" fill="#b42318"
        font-size="9.5" font-weight="700" font-family="ui-monospace,monospace">same-owner hull · org:viper-labs</text>
    `;
  }

  // Subtle architectural spokes to central hub
  for (const a of agents) {
    const p = pos.get(a.agent_id);
    if (!p) continue;
    const active = !hovered || hovered === a.agent_id;
    html += `<line x1="${hub.x}" y1="${hub.y}" x2="${p.x}" y2="${p.y}" stroke="#dcd7ca" stroke-width="1" opacity="${active ? 0.9 : 0.25}"/>`;
  }

  // Active semantic edges (with clean shorten offset so arrowheads never hide under circles)
  const trim = (p1, p2, d1, d2) => {
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const len = Math.hypot(dx, dy) || 1;
    return {
      x1: p1.x + (dx / len) * d1,
      y1: p1.y + (dy / len) * d1,
      x2: p2.x - (dx / len) * d2,
      y2: p2.y - (dy / len) * d2,
    };
  };

  for (const e of edges) {
    const p1 = pos.get(e.from);
    const p2 = e.to === "HUB" ? hub : pos.get(e.to);
    if (!p1 || !p2) continue;
    const isLinked = !hovered || hovered === e.from || hovered === e.to;
    const t = trim(p1, p2, 30, e.to === "HUB" ? 40 : 32);
    html += `<line class="edge-line arc-anim" x1="${t.x1.toFixed(1)}" y1="${t.y1.toFixed(1)}" x2="${t.x2.toFixed(1)}" y2="${t.y2.toFixed(1)}"
      stroke="${e.color}" stroke-width="${isLinked && hovered ? 2.4 : 1.7}" opacity="${isLinked ? 0.88 : 0.12}" marker-end="url(#m-${e.kind})"/>`;
  }

  // Central Hub double-ring seal
  const hubColor = state.snapshot.emergency_stop ? "#b42318" : "#141413";
  html += `
    <g>
      <circle cx="${hub.x}" cy="${hub.y}" r="36" fill="#fdfcf8" stroke="${hubColor}" stroke-width="1.8"/>
      <circle cx="${hub.x}" cy="${hub.y}" r="30" fill="none" stroke="${hubColor}" stroke-width="0.7" stroke-dasharray="2 2" opacity="0.45"/>
      <text x="${hub.x}" y="${hub.y - 3}" text-anchor="middle" fill="${hubColor}" font-size="10.5" font-weight="700" font-family="ui-monospace,monospace" letter-spacing="0.06em">TRUST</text>
      <text x="${hub.x}" y="${hub.y + 10}" text-anchor="middle" fill="${state.snapshot.emergency_stop ? "#b42318" : "#67655c"}" font-size="8.8" font-weight="600" font-family="ui-monospace,monospace">${state.snapshot.emergency_stop ? "STOPPED" : "HUB"}</text>
    </g>
  `;

  // Agent nodes showing exact 1-decimal trust score (no 74.9 -> 75 rounding lie!)
  const r = 25;
  const circ = 2 * Math.PI * r;
  for (const a of agents) {
    const p = pos.get(a.agent_id);
    if (!p) continue;
    const tColor = tierColor(a.tier);
    const dash = Math.max(0, (a.trust_score / 100) * circ);
    const isSel = a.agent_id === state.selectedAgentId;
    const dim = hovered && hovered !== a.agent_id && !edges.some((e) => (e.from === hovered && e.to === a.agent_id) || (e.to === hovered && e.from === a.agent_id));
    const outerStroke = a.status === "KILLED" || a.status === "QUARANTINED" ? "#b42318" : isSel ? "#141413" : "#cfc9b8";
    const statusSuffix =
      a.status === "ACTIVE" || (a.status === "QUARANTINED" && a.tier === "TIER_0_QUARANTINED")
        ? ""
        : ` · ${a.status}`;

    html += `
      <g class="node-g" data-agent-id="${esc(a.agent_id)}" opacity="${dim ? 0.32 : 1}" style="cursor:pointer">
        <circle cx="${p.x}" cy="${p.y}" r="${r + 6}" fill="transparent" stroke="${outerStroke}" stroke-width="${isSel ? 2 : 0.9}" stroke-dasharray="${a.is_adversarial ? "3 3" : "none"}"/>
        <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="#fdfcf8" stroke="#e5e0d4" stroke-width="3.4"/>
        <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="none" stroke="${tColor}" stroke-width="3.4"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 ${p.x} ${p.y})"/>
        <text x="${p.x}" y="${p.y + 4}" text-anchor="middle" fill="#141413" font-size="10.5" font-weight="700" font-family="ui-monospace,monospace">${a.trust_score.toFixed(1)}</text>
        <text x="${p.x}" y="${p.y + r + 15}" text-anchor="middle" fill="#141413" font-size="11.5" font-weight="700" font-family="Georgia,serif" style="paint-order:stroke;stroke:#fdfcf8;stroke-width:4px;stroke-linejoin:round">${esc(a.name)}</text>
        <text x="${p.x}" y="${p.y + r + 27}" text-anchor="middle" fill="${tColor}" font-size="8.7" font-weight="600" font-family="ui-monospace,monospace" style="paint-order:stroke;stroke:#fdfcf8;stroke-width:3.5px;stroke-linejoin:round">${esc(TIER_SHORT[a.tier] || a.tier)}${esc(statusSuffix)}</text>
      </g>
    `;
  }

  // Layer for animated traveling signal packets
  html += `<g id="packet-layer"></g>`;
  svg.innerHTML = html;

  svg.querySelectorAll(".node-g").forEach((g) => {
    const aid = g.dataset.agentId;
    g.addEventListener("mouseenter", () => {
      state.hoveredAgentId = aid;
      renderTopology();
    });
    g.addEventListener("mouseleave", () => {
      state.hoveredAgentId = null;
      renderTopology();
    });
    g.addEventListener("click", () => {
      openDrawer(aid);
    });
  });
}

function animatePackets(packets) {
  if (!packets || !packets.length) return;
  state.lastPackets = packets;
  if (state.packetAnimFrame) cancelAnimationFrame(state.packetAnimFrame);

  const layer = document.getElementById("packet-layer");
  if (!layer) return;
  const agents = state.snapshot.agents || [];
  const { hub, pos } = computePositions(agents);
  const start = performance.now();

  const resolved = packets
    .map((pk) => {
      const p1 = pk.from === "HUB" ? hub : pos.get(pk.from);
      const p2 = pk.to === "HUB" ? hub : pos.get(pk.to);
      if (!p1 || !p2) return null;
      return { ...pk, p1, p2 };
    })
    .filter(Boolean);

  function frame(now) {
    const layerNow = document.getElementById("packet-layer");
    if (!layerNow) return;
    const elapsed = now - start;
    let alive = false;
    let out = "";

    for (const pk of resolved) {
      const local = elapsed - pk.delay;
      if (local < 0) {
        alive = true;
        continue;
      }
      const dur = pk.dur || 650;
      const t = Math.min(1, local / dur);
      const ease = 1 - Math.pow(1 - t, 2.2);
      const x = pk.p1.x + (pk.p2.x - pk.p1.x) * ease;
      const y = pk.p1.y + (pk.p2.y - pk.p1.y) * ease;
      if (t < 1) {
        alive = true;
        out += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5" fill="${pk.color}" stroke="#fdfcf8" stroke-width="1.5"/>`;
      } else if (pk.shockwave && local < dur + 420) {
        alive = true;
        const st = (local - dur) / 420;
        out += `<circle cx="${pk.p2.x}" cy="${pk.p2.y}" r="${12 + st * 32}" fill="none" stroke="${pk.color}" stroke-width="${2.5 * (1 - st)}" opacity="${1 - st}"/>`;
        if (pk.blocked) {
          out += `<text x="${pk.p2.x}" y="${pk.p2.y - 42}" text-anchor="middle" fill="#b42318" font-size="10" font-weight="700" font-family="ui-monospace,monospace" opacity="${1 - st * 0.6}">BLOCKED ✕</text>`;
        }
      }
    }
    layerNow.innerHTML = out;
    if (alive) state.packetAnimFrame = requestAnimationFrame(frame);
  }
  state.packetAnimFrame = requestAnimationFrame(frame);
}

/* ---------- Inline Roster (Core Team unclipped + collapsible attackers) ---------- */
function renderAgentCard(a) {
  const tColor = tierColor(a.tier);
  const isSel = a.agent_id === state.selectedAgentId;
  const canPause = a.status === "ACTIVE" || a.status === "PROBATION";
  const canResume = a.status === "PAUSED";
  const canClear = a.status === "QUARANTINED";
  const canKill = a.status !== "KILLED";

  return `
    <div class="roster-card ${a.is_adversarial ? "adversarial" : "honest"} ${isSel ? "selected" : ""}" data-open="${esc(a.agent_id)}">
      <div class="roster-top">
        <div>
          <span class="roster-name">${esc(a.name)}</span>
          <span class="stamp ${stampClass(a.status)}" style="margin-left:5px">${esc(a.status)}</span>
        </div>
        <span class="roster-score" style="color:${tColor}">${a.trust_score.toFixed(1)}</span>
      </div>
      <div class="roster-sub">${esc(a.role)} &middot; ${esc(TIER_SHORT[a.tier] || a.tier)}</div>
      <div class="trust-bar"><div class="trust-fill" style="width:${Math.min(100, Math.max(0, a.trust_score))}%;background:${tColor}"></div></div>
      <div class="roster-actions" onclick="event.stopPropagation()">
        ${canPause ? `<button class="btn btn-xs btn-quiet" onclick="agentAction('${esc(a.agent_id)}','pause')">Pause</button>` : ""}
        ${canResume ? `<button class="btn btn-xs btn-ok-outline" onclick="agentAction('${esc(a.agent_id)}','resume')">Resume</button>` : ""}
        ${canClear ? `<button class="btn btn-xs btn-ok-outline" onclick="agentAction('${esc(a.agent_id)}','clear-quarantine')">Clear</button>` : ""}
        ${canKill ? `<button class="btn btn-xs btn-attack" onclick="agentAction('${esc(a.agent_id)}','kill')">Kill</button>` : ""}
      </div>
    </div>
  `;
}

function renderRoster() {
  const wrap = document.getElementById("agent-list");
  const agents = state.snapshot.agents || [];
  const core = agents.filter((a) => !a.is_adversarial);
  const adv = agents.filter((a) => a.is_adversarial);

  let html = `<div class="roster-group-label"><span>Core Team (${core.length})</span></div>`;
  html += core.map(renderAgentCard).join("");

  if (adv.length) {
    html += `
      <details class="adv-collapse" open>
        <summary><span>Test Attackers (${adv.length})</span><span>&#9662;</span></summary>
        <div class="adv-list">${adv.map(renderAgentCard).join("")}</div>
      </details>
    `;
  }
  wrap.innerHTML = html;
  wrap.querySelectorAll("[data-open]").forEach((el) => {
    el.addEventListener("click", () => openDrawer(el.dataset.open));
  });
}

/* ---------- Slide-Over Agent Inspector Drawer ---------- */
function openDrawer(agentId) {
  state.selectedAgentId = agentId;
  renderTopology();
  renderRoster();
  renderDrawer(agentId);
  document.getElementById("agent-drawer").classList.remove("hidden");
  document.getElementById("drawer-backdrop").classList.remove("hidden");
}

function closeDrawer() {
  state.selectedAgentId = null;
  document.getElementById("agent-drawer").classList.add("hidden");
  document.getElementById("drawer-backdrop").classList.add("hidden");
  renderTopology();
  renderRoster();
}

function renderDrawer(agentId) {
  const a = (state.snapshot.agents || []).find((x) => x.agent_id === agentId);
  if (!a) return closeDrawer();
  const tColor = tierColor(a.tier);
  const effectiveSet = new Set(a.effective_permissions || []);

  document.getElementById("drawer-name-row").innerHTML = `
    <span class="view-title" style="font-size:20px">${esc(a.name)}</span>
    <span class="stamp ${stampClass(a.status)}">${esc(a.status)}</span>
  `;
  document.getElementById("drawer-role").textContent = `${a.role} · owner: ${a.owner_id}`;

  const permsHtml = (a.declared_permissions || [])
    .map((p) => {
      const ok = effectiveSet.has(p);
      return `<span class="perm-tag ${ok ? "" : "revoked"}">${esc(p)}${ok ? "" : " (revoked)"}</span>`;
    })
    .join("");

  const scopedEvents = (state.snapshot.recent_audit || [])
    .filter((e) => e.actor_id === a.agent_id || e.target_id === a.agent_id)
    .slice(0, 6);

  const canPause = a.status === "ACTIVE" || a.status === "PROBATION";
  const canResume = a.status === "PAUSED";
  const canClear = a.status === "QUARANTINED";
  const canKill = a.status !== "KILLED";

  document.getElementById("drawer-body").innerHTML = `
    <div>
      <div class="drawer-section-lbl">Trust Score &amp; Tier</div>
      <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:5px">
        <strong class="mono" style="font-size:22px;color:${tColor}">${a.trust_score.toFixed(1)}</strong>
        <span class="mono" style="font-size:11px;color:${tColor};font-weight:700">${esc(TIER_SHORT[a.tier] || a.tier)}</span>
      </div>
      <div class="trust-bar" style="height:5px"><div class="trust-fill" style="width:${Math.min(100, Math.max(0, a.trust_score))}%;background:${tColor}"></div></div>
      ${a.quarantine_reason ? `<div class="limitation-note" style="margin-top:8px">${esc(a.quarantine_reason)}</div>` : ""}
    </div>

    <div>
      <div class="drawer-section-lbl">Identity (Ed25519)</div>
      <div class="drawer-kv">
        <span>${esc(a.agent_id)}</span>
        <button class="hash-copy" onclick="copyText('${esc(a.agent_id)}','Agent ID')">Copy</button>
      </div>
      <div class="drawer-kv" style="margin-top:5px">
        <span>pub: ${esc(a.public_key_b64.slice(0, 26))}…</span>
        <button class="hash-copy" onclick="copyText('${esc(a.public_key_b64)}','Public key')">Copy</button>
      </div>
    </div>

    <div>
      <div class="drawer-section-lbl">Capabilities</div>
      <div class="perm-wrap">${(a.capabilities || []).map((c) => `<span class="flag-pill">${esc(c)}</span>`).join("")}</div>
    </div>

    <div>
      <div class="drawer-section-lbl">Effective Permissions (Live Tier-Clipped)</div>
      <div class="perm-wrap">${permsHtml || '<span class="subtle">No declared permissions</span>'}</div>
    </div>

    <div>
      <div class="drawer-section-lbl">Human Controls</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        ${canPause ? `<button class="btn btn-sm" onclick="agentAction('${esc(a.agent_id)}','pause')">Pause Agent</button>` : ""}
        ${canResume ? `<button class="btn btn-sm btn-ok-outline" onclick="agentAction('${esc(a.agent_id)}','resume')">Resume Agent</button>` : ""}
        ${canClear ? `<button class="btn btn-sm btn-ok-outline" onclick="agentAction('${esc(a.agent_id)}','clear-quarantine')">Clear Quarantine</button>` : ""}
        ${canKill ? `<button class="btn btn-sm btn-attack" onclick="agentAction('${esc(a.agent_id)}','kill')">Kill Switch</button>` : ""}
      </div>
    </div>

    <div>
      <div class="drawer-section-lbl">Recent Activity (${scopedEvents.length})</div>
      ${
        scopedEvents.length
          ? scopedEvents
              .map(
                (e) => `
              <div class="drawer-event">
                <div style="display:flex;justify-content:space-between;gap:6px;margin-bottom:2px">
                  <span class="stamp ${stampClass(e.decision)}">${esc(e.decision)}</span>
                  <span class="mono" style="font-size:10px;color:#67655c">#${e.seq} ${esc(e.action)}</span>
                </div>
                <div style="color:#3a3934">${esc(e.reason)}</div>
              </div>`
              )
              .join("")
          : '<div class="subtle">No events logged yet.</div>'
      }
    </div>
  `;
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
    applySnapshot(res.state);
    toast(`${humanize(action)} applied to ${res.agent.name} (${res.agent.status}).`, action === "kill" ? "bad" : "warn");
  } catch (err) {
    toast(err.message, "bad");
  }
};

/* ---------- VIEW 2: Protocol Trace Waterfall + Quiz ---------- */
function renderTraces() {
  const wrap = document.getElementById("traces-container");
  const runs = state.snapshot.runs || [];
  if (!runs.length) {
    wrap.innerHTML = `<div class="empty-state">Click <strong>Run 3-Agent Task</strong> above to inspect the full Ed25519 handoff trace waterfall and citation-verified quiz pack.</div>`;
    return;
  }
  const latest = runs[0].result;
  const rows = [];

  for (const s of latest.steps || []) {
    const passed = s.verdict?.passed !== false;
    const isResearch = s.stage === "research";
    const candList = (s.discovery?.candidates || [])
      .map((c) => `${esc(c.name)}: ${c.eligible ? `score ${c.score.toFixed(3)}` : `rejected — ${esc(c.rejection_reason)}`}`)
      .join("<br/>");

    // Stage row: Research or Authoring
    const peerDelta = s.peer_review?.accepted ? Number(s.peer_review.delta || 0) : 0;
    const combinedDelta = Number(s.trust_update.delta || 0) + peerDelta;
    const barColor = !passed ? "#b42318" : isResearch ? "#145e40" : "#1d4ed8";
    const barStart = isResearch ? 0 : passed ? 26 : 18;
    const barWidth = isResearch ? 26 : 36;

    rows.push(`
      <div class="trace-row ${passed ? "" : "fail"}">
        <div>
          <div class="trace-stage">${esc(humanize(s.stage))}</div>
          <div class="trace-agent">${esc(s.agent_name)}</div>
          <span class="stamp ${passed ? "stamp-ok" : "stamp-bad"}" style="margin-top:4px">${passed ? "PASS" : "CAUGHT"}</span>
        </div>
        <div>
          <div class="trace-bar-track"><div class="trace-bar-fill" style="left:${barStart}%;width:${barWidth}%;background:${barColor}"></div></div>
          <div style="font-size:12.5px;color:#3a3934;margin-bottom:4px">${esc(s.verdict?.summary || "")}</div>
          <button class="hash-copy" onclick="copyText('${esc(s.envelope_sha256 || "")}','Envelope SHA-256')">sha256: ${esc((s.envelope_sha256 || "").slice(0, 14))}… (copy)</button>
          <details style="margin-top:5px;font-size:11px;color:#67655c">
            <summary style="cursor:pointer;font-family:ui-monospace,monospace">Discovery rationale</summary>
            <div style="margin-top:4px;font-family:ui-monospace,monospace;line-height:1.5">${candList}</div>
          </details>
        </div>
        <div class="trace-delta">
          <div>${s.trust_update.score_before.toFixed(1)} &rarr; <strong>${(s.trust_update.score_after + peerDelta).toFixed(1)}</strong></div>
          <div style="color:${combinedDelta >= 0 ? "#145e40" : "#b42318"}">
            ${s.trust_update.delta >= 0 ? "+" : ""}${s.trust_update.delta.toFixed(2)} outcome
          </div>
          ${peerDelta ? `<div style="color:#1d4ed8">+${peerDelta.toFixed(2)} peer review</div>` : ""}
        </div>
      </div>
    `);

    // Explicit Stage 3 row for Aegis (Independent Verifier) — fixes the missing Aegis card!
    if (s.verifier_name && s.verifier_trust_update) {
      const vu = s.verifier_trust_update;
      rows.push(`
        <div class="trace-row verify">
          <div>
            <div class="trace-stage">Independent Audit</div>
            <div class="trace-agent">${esc(s.verifier_name)}</div>
            <span class="stamp ${passed ? "stamp-ok" : "stamp-caught"}" style="margin-top:4px">${passed ? "VERIFIED" : "DEFECT CAUGHT"}</span>
          </div>
          <div>
            <div class="trace-bar-track"><div class="trace-bar-fill" style="left:62%;width:34%;background:#5b21b6"></div></div>
            <div style="font-size:12.5px;color:#3a3934;margin-bottom:4px">
              Dual-layer check (schema, exact corpus quotes, grounding &amp; anti-junk).
              ${s.receipt_id ? `Issued signed receipt <span class="mono nowrap">${esc(s.receipt_id)}</span>.` : ""}
            </div>
            <button class="hash-copy" onclick="copyText('${esc(s.verdict?.evidence_sha256 || "")}','Evidence SHA-256')">evidence: ${esc((s.verdict?.evidence_sha256 || "").slice(0, 14))}… (copy)</button>
          </div>
          <div class="trace-delta">
            <div>${vu.score_before.toFixed(1)} &rarr; <strong>${vu.score_after.toFixed(1)}</strong></div>
            <div style="color:#145e40">+${vu.delta.toFixed(2)} audit</div>
          </div>
        </div>
      `);
    }
  }

  const letters = ["A", "B", "C", "D"];
  const quiz = latest.final_quiz;
  const quizHtml = quiz
    ? `
      <div class="view-head" style="margin-top:6px">
        <h3 class="view-title-sm" style="font-size:17px">${esc(quiz.title)}</h3>
        <span class="subtle mono">${quiz.questions.length} grounded questions &middot; mode: ${esc(latest.ai_mode || "deterministic")}</span>
      </div>
      <div class="quiz-grid">
        ${quiz.questions
          .map(
            (q) => `
          <div class="quiz-card">
            <p class="quiz-q">${esc(q.id)}. ${esc(q.prompt)}</p>
            <ul class="quiz-opts">
              ${q.options
                .map(
                  (o, idx) =>
                    `<li class="${idx === q.answer_index ? "correct" : ""}"><span class="opt-letter">${letters[idx] || idx + 1}</span><span>${esc(o)}</span></li>`
                )
                .join("")}
            </ul>
            <div class="quiz-cite"><strong>${esc(q.citation_id)}</strong> &ldquo;${esc(q.cited_quote)}&rdquo;</div>
          </div>`
          )
          .join("")}
      </div>`
    : `<div class="empty-state">No verified quiz output produced.</div>`;

  wrap.innerHTML = `
    <div class="run-summary-bar">
      <div>
        <span class="view-title">${esc(latest.topic_title)}</span>
        <span class="stamp ${latest.self_healed ? "stamp-warn" : "stamp-ok"}" style="margin-left:10px">
          ${latest.self_healed ? "SELF-HEALED" : latest.status}
        </span>
      </div>
      <div class="subtle mono">
        ${esc(latest.team.researcher)} &rarr; ${esc(latest.team.author)} &rarr; ${esc(latest.team.verifier)} &middot; ${latest.duration_ms} ms
      </div>
    </div>
    <div class="trace-list">${rows.join("")}</div>
    ${quizHtml}
  `;
}

/* ---------- VIEW 3: Humanized Collapsible Attack Dossiers ---------- */
function renderAttacks() {
  const wrap = document.getElementById("attacks-container");
  const reports = state.snapshot.attack_reports || [];
  if (!reports.length) {
    wrap.innerHTML = `<div class="empty-state">Trigger <strong>Impersonation</strong>, <strong>Fake Reviews</strong>, or <strong>Bad Work</strong> in the toolbar above to inspect defenses, trust meters, and honest residual risks.</div>`;
    return;
  }

  wrap.innerHTML =
    `<div class="view-head"><div><h2 class="view-title">Attack Reports</h2><p class="subtle">Most recent attack expanded. Every simulation executes through the live Ed25519, Sybil, and verification pipeline.</p></div></div>` +
    reports
      .map((r, idx) => {
        const atk = r.reputation_summary?.attacker || r.reputation_summary?.victim;
        const meterHtml = atk
          ? `<div class="rep-meter">
              <span>${esc(atk.name)}: ${Number(atk.before).toFixed(1)} &rarr; ${Number(atk.after).toFixed(1)}</span>
              <div class="rep-track">
                <div class="rep-fill" style="width:${Math.min(100, Math.max(0, Number(atk.after)))}%;background:${Number(atk.delta) < 0 ? "#b42318" : Number(atk.delta) > 0 ? "#9a5700" : "#145e40"}"></div>
              </div>
              <span style="text-align:right;font-weight:700">${Number(atk.delta) >= 0 ? "+" : ""}${Number(atk.delta).toFixed(2)} pts${atk.blocked_fraction ? ` (${esc(atk.blocked_fraction)} stopped)` : ""}</span>
            </div>`
          : "";

        const attemptsHtml = (r.attempts || [])
          .map((a) => {
            const flags = String(a.defense_triggered || "")
              .split(",")
              .map((f) => f.trim())
              .filter(Boolean)
              .map((f) => `<span class="flag-pill">${esc(f)}</span>`)
              .join("");
            return `
              <tr>
                <td style="width:200px"><strong>${esc(humanize(a.vector))}</strong></td>
                <td>${esc(a.description)}<div class="subtle" style="margin-top:3px">${esc(a.detail)}</div></td>
                <td style="width:210px">${flags}</td>
                <td class="nowrap"><span class="stamp ${stampClass(a.outcome)}">${esc(a.outcome)}</span></td>
              </tr>`;
          })
          .join("");

        return `
          <details class="attack-card" ${idx === 0 ? "open" : ""}>
            <summary>
              <div>
                <div class="attack-title">${esc(r.title)}</div>
                <div class="subtle mono">${esc(r.actor)} &rarr; ${esc(r.target)}</div>
              </div>
              <span class="stamp ${stampClass(r.overall_outcome)}">${esc(r.overall_outcome)}</span>
            </summary>
            <div class="attack-body">
              <p style="margin:0;color:#3a3934">${esc(r.network_response)}</p>
              ${meterHtml}
              <table class="attempt-table">
                <thead>
                  <tr><th>Vector</th><th>What Was Tried &amp; Result</th><th>Defense Triggered</th><th>Verdict</th></tr>
                </thead>
                <tbody>${attemptsHtml}</tbody>
              </table>
              <div class="limitation-note"><strong>Honest Limitation:</strong> ${esc(r.honest_limitations)}</div>
            </div>
          </details>
        `;
      })
      .join("");
}

/* ---------- VIEW 4: Crisp Accounting-Style Audit Ledger ---------- */
function renderLedger() {
  const filter = document.getElementById("ledger-filter").value;
  const search = document.getElementById("ledger-search").value.trim().toLowerCase();
  const tbody = document.getElementById("ledger-tbody");
  const allRows = state.snapshot.recent_audit || [];
  const rows = allRows.filter((e) => {
    if (filter !== "ALL" && e.decision !== filter) return false;
    if (search) {
      const hay = `${shortActor(e.actor_id)} ${e.action} ${e.reason}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  tbody.innerHTML = rows
    .map((e) => {
      const trustCol =
        e.trust_before !== null && e.trust_after !== null
          ? `${e.trust_before.toFixed(1)} &rarr; ${e.trust_after.toFixed(1)}`
          : "—";
      return `
        <tr>
          <td class="mono nowrap">#${e.seq}</td>
          <td class="nowrap"><span class="stamp ${stampClass(e.decision)}">${esc(e.decision)}</span></td>
          <td class="mono nowrap">${esc(shortActor(e.actor_id))}</td>
          <td class="mono nowrap">${esc(e.action)}</td>
          <td>${esc(e.reason)}</td>
          <td class="mono nowrap">${trustCol}</td>
          <td class="nowrap">
            <button class="hash-copy" onclick="copyText('${esc(e.entry_hash)}','Entry hash')">${esc(e.entry_hash.slice(0, 10))}…</button>
          </td>
        </tr>
      `;
    })
    .join("");

  document.getElementById("ledger-footer").innerHTML = `
    <span>Showing ${rows.length} of ${allRows.length} loaded events</span>
    <span>Integrity: ${state.snapshot.ledger_integrity.valid ? "VALID SHA-256 chain" : "TAMPERED"}</span>
  `;
}

/* ---------- VIEW 5: Interactive Non-Spiderweb Trust Trajectory Chart ---------- */
function renderChart() {
  const wrap = document.getElementById("chart-wrap");
  const legendWrap = document.getElementById("chart-legend");
  const tooltip = document.getElementById("chart-tooltip");
  const pts = state.snapshot.trust_history || [];

  if (pts.length < 2) {
    wrap.innerHTML = `<div class="empty-state">Run a task or attack to populate trust-score trajectories.</div>`;
    legendWrap.innerHTML = "";
    return;
  }

  // Group by agent with distinct colors
  const byAgent = new Map();
  for (const p of pts) {
    if (!byAgent.has(p.agent_name)) byAgent.set(p.agent_name, []);
    byAgent.get(p.agent_name).push(p);
  }
  const names = Array.from(byAgent.keys());
  const colorMap = new Map(names.map((n, i) => [n, agentColor(n, i)]));

  const W = 980, H = 320, padL = 52, padR = 26, padT = 22, padB = 38;
  const maxLen = Math.max(...Array.from(byAgent.values()).map((arr) => arr.length), 2);
  const xAt = (idx) => padL + (idx / Math.max(maxLen - 1, 1)) * (W - padL - padR);
  const yAt = (score) => padT + ((100 - Math.max(0, Math.min(100, score))) / 100) * (H - padT - padB);

  let svg = `<svg id="trend-svg" viewBox="0 0 ${W} ${H}" style="width:100%;height:320px;display:block">`;

  // Clean horizontal tier bands (0..100)
  for (const [val, label, col] of [
    [100, "", "#d9d4c7"],
    [75, "T3 Trusted", "#145e40"],
    [50, "T2 Standard", "#1d4ed8"],
    [25, "T1 Probation", "#9a5700"],
    [0, "", "#d9d4c7"],
  ]) {
    const y = yAt(val);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${col}" stroke-opacity="${label ? 0.25 : 0.6}" ${label ? 'stroke-dasharray="4 4"' : ""}/>`;
    svg += `<text x="${padL - 8}" y="${y + 3.5}" text-anchor="end" fill="#67655c" font-size="10" font-family="ui-monospace,monospace">${val}</text>`;
    if (label) {
      svg += `<text x="${padL + 6}" y="${y - 5}" fill="${col}" font-size="9.2" font-family="ui-monospace,monospace" opacity="0.7">${label}</text>`;
    }
  }

  // X-axis event ticks
  for (let i = 0; i < maxLen; i++) {
    if (maxLen > 10 && i % Math.ceil(maxLen / 8) !== 0 && i !== maxLen - 1) continue;
    const x = xAt(i);
    svg += `<line x1="${x}" y1="${H - padB}" x2="${x}" y2="${H - padB + 4}" stroke="#b8b2a2"/>`;
    svg += `<text x="${x}" y="${H - padB + 16}" text-anchor="middle" fill="#67655c" font-size="9.5" font-family="ui-monospace,monospace">#${i + 1}</text>`;
  }
  svg += `<text x="${(padL + W - padR) / 2}" y="${H - 4}" text-anchor="middle" fill="#67655c" font-size="10" font-family="ui-monospace,monospace">Agent event sequence</text>`;

  // Series paths (NO spiderweb leader lines!)
  for (const name of names) {
    if (state.hiddenSeries.has(name)) continue;
    const col = colorMap.get(name);
    const series = byAgent.get(name);
    const d = series.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.trust_score).toFixed(1)}`).join(" ");
    svg += `<path d="${d}" fill="none" stroke="${col}" stroke-width="2.4" stroke-linejoin="round"/>`;
    for (let i = 0; i < series.length; i++) {
      const p = series[i];
      svg += `<circle cx="${xAt(i).toFixed(1)}" cy="${yAt(p.trust_score).toFixed(1)}" r="${i === series.length - 1 ? 4.2 : 2.6}" fill="${col}" stroke="#fdfcf8" stroke-width="1"/>`;
    }
  }

  svg += `<line id="trend-crosshair" x1="0" y1="${padT}" x2="0" y2="${H - padB}" stroke="#141413" stroke-width="1" stroke-dasharray="3 3" opacity="0"/>`;
  svg += `</svg>`;
  wrap.innerHTML = svg;

  // Interactive hover crosshair & tooltip
  const svgEl = document.getElementById("trend-svg");
  const crosshair = document.getElementById("trend-crosshair");
  svgEl.addEventListener("mousemove", (ev) => {
    const rect = svgEl.getBoundingClientRect();
    const relX = ((ev.clientX - rect.left) / rect.width) * W;
    if (relX < padL || relX > W - padR) {
      crosshair.setAttribute("opacity", "0");
      tooltip.classList.add("hidden");
      return;
    }
    const idx = Math.round(((relX - padL) / (W - padL - padR)) * (maxLen - 1));
    const clampedIdx = Math.max(0, Math.min(maxLen - 1, idx));
    const cx = xAt(clampedIdx);
    crosshair.setAttribute("x1", cx);
    crosshair.setAttribute("x2", cx);
    crosshair.setAttribute("opacity", "0.55");

    const lines = [];
    for (const name of names) {
      if (state.hiddenSeries.has(name)) continue;
      const arr = byAgent.get(name);
      const pt = arr[Math.min(clampedIdx, arr.length - 1)];
      if (!pt) continue;
      lines.push(`<div style="display:flex;justify-content:space-between;gap:12px"><span style="color:${colorMap.get(name)}">■</span><span style="flex:1">${esc(name)}</span><strong>${pt.trust_score.toFixed(1)}</strong></div>`);
    }
    tooltip.innerHTML = `<div style="opacity:0.7;margin-bottom:3px">Event #${clampedIdx + 1}</div>${lines.join("")}`;
    tooltip.classList.remove("hidden");
    const tipX = Math.min(rect.width - 190, Math.max(12, ev.clientX - rect.left + 14));
    tooltip.style.left = `${tipX}px`;
    tooltip.style.top = `18px`;
  });
  svgEl.addEventListener("mouseleave", () => {
    crosshair.setAttribute("opacity", "0");
    tooltip.classList.add("hidden");
  });

  // Toggleable legend pill row underneath
  legendWrap.innerHTML = names
    .map((name) => {
      const series = byAgent.get(name);
      const last = series[series.length - 1];
      const off = state.hiddenSeries.has(name);
      return `<button class="series-pill ${off ? "off" : ""}" data-series="${esc(name)}">
        <span class="series-swatch" style="background:${colorMap.get(name)}"></span>
        <span>${esc(name)}</span>
        <strong style="color:${colorMap.get(name)}">${last.trust_score.toFixed(1)}</strong>
      </button>`;
    })
    .join("");

  legendWrap.querySelectorAll("[data-series]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const n = btn.dataset.series;
      if (state.hiddenSeries.has(n)) state.hiddenSeries.delete(n);
      else state.hiddenSeries.add(n);
      renderChart();
    });
  });
}

/* ---------- Ctrl+K Command Palette ---------- */
function getCommands() {
  return [
    { label: "Run 3-Agent Collaborative Task", hint: "Nova → Forge → Aegis", run: () => document.getElementById("btn-run-task").click() },
    { label: "Run Attack 1: Impersonation", hint: "Shadow → Nova", run: () => document.getElementById("btn-att-imp").click() },
    { label: "Run Attack 2: Fake Reviews", hint: "Viper + 4 Sybils", run: () => document.getElementById("btn-att-rev").click() },
    { label: "Run Attack 3: Bad Work", hint: "Sloppy → self-heal", run: () => document.getElementById("btn-att-bad").click() },
    { label: "Run All 3 Attacks", hint: "Full gauntlet", run: () => document.getElementById("btn-att-all").click() },
    { label: "Go to Network Map", hint: "View", run: () => switchView("map") },
    { label: "Go to Run Traces", hint: "View", run: () => switchView("traces") },
    { label: "Go to Attack Reports", hint: "View", run: () => switchView("attacks") },
    { label: "Go to Audit Ledger", hint: "View", run: () => switchView("ledger") },
    { label: "Go to Trust Trends", hint: "View", run: () => switchView("trends") },
    { label: "Verify Audit Ledger Integrity", hint: "SHA-256 chain", run: () => document.getElementById("btn-verify-ledger").click() },
    { label: state.snapshot?.emergency_stop ? "Lift Emergency Stop" : "Trigger Emergency Stop", hint: "Kill switch", run: () => document.getElementById("btn-estop").click() },
    { label: "Reset Network to 3 Clean Agents", hint: "Destructive", run: () => document.getElementById("btn-reset").click() },
  ];
}

function renderCmdkList() {
  const q = document.getElementById("cmdk-input").value.trim().toLowerCase();
  const list = document.getElementById("cmdk-list");
  const cmds = getCommands().filter((c) => !q || `${c.label} ${c.hint}`.toLowerCase().includes(q));
  if (state.cmdkIndex >= cmds.length) state.cmdkIndex = 0;
  list.innerHTML = cmds
    .map(
      (c, i) => `<button class="cmdk-item ${i === state.cmdkIndex ? "active" : ""}" data-cmd="${i}">
        <span>${esc(c.label)}</span>
        <span class="mono subtle">${esc(c.hint)}</span>
      </button>`
    )
    .join("");
  list.querySelectorAll("[data-cmd]").forEach((el) => {
    el.addEventListener("click", () => {
      closeCmdk();
      cmds[Number(el.dataset.cmd)].run();
    });
  });
}

function openCmdk() {
  state.cmdkOpen = true;
  state.cmdkIndex = 0;
  document.getElementById("cmdk-backdrop").classList.remove("hidden");
  const inp = document.getElementById("cmdk-input");
  inp.value = "";
  renderCmdkList();
  inp.focus();
}

function closeCmdk() {
  state.cmdkOpen = false;
  document.getElementById("cmdk-backdrop").classList.add("hidden");
}

function connectWebSocket() {
  const pill = document.getElementById("ws-pill");
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/events`);
  ws.onopen = () => {
    pill.className = "chip live mono";
    pill.innerHTML = `<i class="status-dot"></i>Live`;
  };
  ws.onclose = () => {
    pill.className = "chip mono";
    pill.innerHTML = `<i class="status-dot"></i>Offline`;
    setTimeout(connectWebSocket, 3000);
  };
  ws.onmessage = () => {};
}

function packetsForRun(run) {
  const byName = new Map((state.snapshot.agents || []).map((a) => [a.name, a.agent_id]));
  const r = byName.get(run.team.researcher);
  const au = byName.get(run.team.author);
  const v = byName.get(run.team.verifier);
  const seq = [];
  if (r && au) seq.push({ from: r, to: au, color: "#145e40", delay: 0, dur: 620 });
  if (au && v) seq.push({ from: au, to: v, color: "#1d4ed8", delay: 560, dur: 620 });
  if (v && au) seq.push({ from: v, to: au, color: "#145e40", delay: 1120, dur: 580, shockwave: true });
  return seq;
}

function packetsForAttack(name) {
  const byName = new Map((state.snapshot.agents || []).map((a) => [a.name, a.agent_id]));
  const out = [];
  if (name === "impersonation" || name === "all") {
    const sh = byName.get("Shadow");
    if (sh) out.push({ from: sh, to: "HUB", color: "#b42318", delay: 0, dur: 520, shockwave: true, blocked: true });
  }
  if (name === "fake-reviews" || name === "all") {
    const v = byName.get("Viper");
    const a1 = byName.get("Sybil-Alt-A");
    const a2 = byName.get("Sybil-Alt-B");
    if (a1 && v) out.push({ from: a1, to: v, color: "#9a5700", delay: name === "all" ? 300 : 0, dur: 580, shockwave: true });
    if (a2 && v) out.push({ from: a2, to: v, color: "#9a5700", delay: name === "all" ? 480 : 180, dur: 580 });
  }
  if (name === "bad-work" || name === "all") {
    const sl = byName.get("Sloppy");
    const ae = byName.get("Aegis");
    const fg = byName.get("Forge");
    if (sl && ae) out.push({ from: sl, to: ae, color: "#b42318", delay: name === "all" ? 650 : 0, dur: 600, shockwave: true, blocked: true });
    if (fg && ae) out.push({ from: fg, to: ae, color: "#145e40", delay: name === "all" ? 1150 : 520, dur: 620, shockwave: true });
  }
  return out;
}

async function init() {
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.addEventListener("click", () => switchView(b.dataset.view));
  });
  document.getElementById("drawer-close").addEventListener("click", closeDrawer);
  document.getElementById("drawer-backdrop").addEventListener("click", closeDrawer);
  document.getElementById("ledger-filter").addEventListener("change", renderLedger);
  document.getElementById("ledger-search").addEventListener("input", renderLedger);
  document.getElementById("btn-show-all-series").addEventListener("click", () => {
    state.hiddenSeries.clear();
    renderChart();
  });
  document.getElementById("btn-replay").addEventListener("click", () => {
    if (state.lastPackets.length) animatePackets(state.lastPackets);
    else toast("Run a task or attack first to replay packet signals.", "warn");
  });

  // Command palette bindings
  document.getElementById("btn-cmdk").addEventListener("click", openCmdk);
  document.getElementById("cmdk-backdrop").addEventListener("click", (ev) => {
    if (ev.target.id === "cmdk-backdrop") closeCmdk();
  });
  document.getElementById("cmdk-input").addEventListener("input", () => {
    state.cmdkIndex = 0;
    renderCmdkList();
  });
  document.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      state.cmdkOpen ? closeCmdk() : openCmdk();
      return;
    }
    if (!state.cmdkOpen) {
      if (ev.key === "Escape") closeDrawer();
      return;
    }
    const items = document.querySelectorAll(".cmdk-item");
    if (ev.key === "Escape") closeCmdk();
    else if (ev.key === "ArrowDown") {
      ev.preventDefault();
      state.cmdkIndex = Math.min(items.length - 1, state.cmdkIndex + 1);
      renderCmdkList();
    } else if (ev.key === "ArrowUp") {
      ev.preventDefault();
      state.cmdkIndex = Math.max(0, state.cmdkIndex - 1);
      renderCmdkList();
    } else if (ev.key === "Enter" && items[state.cmdkIndex]) {
      ev.preventDefault();
      items[state.cmdkIndex].click();
    }
  });

  // Primary Actions
  document.getElementById("btn-run-task").addEventListener("click", async () => {
    const topic_key = document.getElementById("topic-select").value || "photosynthesis";
    setBusy(true);
    try {
      const res = await apiFetch("/api/tasks/run", { method: "POST", body: JSON.stringify({ topic_key }) });
      applySnapshot(res.state);
      toast(`Completed: ${res.run.team.researcher} → ${res.run.team.author} → ${res.run.team.verifier} (${res.run.duration_ms} ms).`, "ok");
      if (state.activeView === "map") animatePackets(packetsForRun(res.run));
    } catch (err) {
      toast(err.message, "bad");
    } finally {
      setBusy(false);
    }
  });

  const bindAttack = (id, name) => {
    document.getElementById(id).addEventListener("click", async () => {
      const topic_key = document.getElementById("topic-select").value || "photosynthesis";
      setBusy(true);
      try {
        const res = await apiFetch(`/api/attacks/${name}`, { method: "POST", body: JSON.stringify({ topic_key }) });
        applySnapshot(res.state);
        const first = res.reports[0];
        toast(
          res.reports.length > 1
            ? "All 3 attacks executed. Inspect Network Map or Attack Reports."
            : `${first.title} — ${first.overall_outcome}`,
          first.overall_outcome === "MITIGATED" ? "warn" : "ok"
        );
        if (state.activeView === "map") animatePackets(packetsForAttack(name));
      } catch (err) {
        toast(err.message, "bad");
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
      renderRailMetrics();
      toast(v.reason, v.valid ? "ok" : "bad");
    } catch (err) {
      toast(err.message, "bad");
    }
  });

  document.getElementById("btn-reset").addEventListener("click", async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/system/reset", { method: "POST" });
      state.selectedAgentId = null;
      state.lastPackets = [];
      state.hiddenSeries.clear();
      closeDrawer();
      applySnapshot(res.state);
      toast("Network reset to Nova, Forge, and Aegis.", "ok");
    } catch (err) {
      toast(err.message, "bad");
    } finally {
      setBusy(false);
    }
  });

  document.getElementById("btn-estop").addEventListener("click", async () => {
    const next = !state.snapshot.emergency_stop;
    try {
      const res = await apiFetch("/api/system/emergency-stop", {
        method: "POST",
        body: JSON.stringify({ enabled: next, note: "Triggered from Emergency Stop button." }),
      });
      applySnapshot(res.state);
      toast(next ? "EMERGENCY STOP active — all envelopes halted." : "Emergency stop lifted. Network active.", next ? "bad" : "ok");
    } catch (err) {
      toast(err.message, "bad");
    }
  });

  try {
    const snap = await apiFetch("/api/state");
    applySnapshot(snap);
    connectWebSocket();
  } catch (err) {
    toast(`Failed to load state: ${err.message}`, "bad", 0);
  }
}

init();
