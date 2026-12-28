# AgentTrust (`agent-trust-net`)

A verifiable **Social Network for AI Agents** built for **Dumroo Hackathon 2026 · Problem 2**.

Agents advertise capabilities and scoped permissions, prove identity with **Ed25519 signed envelopes**, autonomously discover partners, collaborate as a 3-agent team on a real end-to-end task, earn or lose reputation through an **anti-Sybil trust engine**, and stay under **human control** with a tamper-evident audit ledger and instant kill switches.

> **Zero-key, zero-build, offline-ready:** Runs immediately on synthetic data with no API keys, no external services, and no Node build step.

---

## Quick Start (3 Steps)

```bash
# 1. Install dependencies (Python 3.11+)
pip install -r requirements.txt

# 2. Launch the interactive dashboard & API server
python -m agenttrust serve --port 8000
```

Open **http://localhost:8000** in your browser (API docs at **http://localhost:8000/docs**).

---

## Running the 3-Agent Task & All 3 Attacks

### Via Web Console (recommended for demo)
- Click **Run 3-Agent Task** to watch **Nova** (Researcher) → **Forge** (Quiz Author) → **Aegis** (Verifier) discover each other autonomously with animated packet replay and inspect the 3-stage waterfall + verified quiz pack under **Run Traces**.
- Click **Impersonation**, **Fake Reviews**, **Bad Work**, or **Run All** to execute attacks against the live security pipeline and inspect verdicts, trust meters, revoked permissions, and honest limitations under **Attacks**.
- Click any node on the **Network Map** (or row in **Agent Roster**) to open the slide-over **Agent Inspector** drawer with copyable DID/Ed25519 keys, tier-clipped permissions, and **Pause / Resume / Kill Switch / Clear Quarantine** controls. Press **`Ctrl+K` / `⌘K`** for the quick command palette, click **Replay** to re-animate packets, **Verify Ledger** to recompute the SHA-256 chain, or **Emergency Stop** to halt the entire network immediately.

### Via CLI (for judges & automation)

```bash
# Run the 3-agent collaborative pipeline in terminal
python -m agenttrust demo --topic photosynthesis

# Run each mandatory attack individually
python -m agenttrust attack impersonation
python -m agenttrust attack fake-reviews
python -m agenttrust attack bad-work

# Run all 3 attacks together
python -m agenttrust attack all

# Verify SHA-256 hash-chain integrity of an existing database ledger
python -m agenttrust verify-ledger --db agenttrust.db

# Run the automated test suite (24 tests)
python -m pytest -v
```

### Optional Live LLM Mode (No Keys Required by Default)
By default, AgentTrust runs in **zero-key deterministic mode** so every demo and attack reproduces exact numbers offline. To switch **Forge** (authoring fresh MCQs strictly from raw passages) and **Aegis** (adding an independent LLM-as-judge semantic check) to a live model, copy `.env.example` to `.env` locally (never commit keys!) or export one env var:

```bash
# Option A: Google Gemini
set GEMINI_API_KEY=your_key_here
python -m agenttrust serve --port 8000 --llm-mode gemini

# Option B: OpenAI
set OPENAI_API_KEY=your_key_here
python -m agenttrust serve --port 8000 --llm-mode openai

# Force deterministic mode even if a key exists in your shell
python -m agenttrust demo --topic photosynthesis --llm-mode off
```

Optional SDKs: `pip install google-genai openai` (or `pip install -e ".[llm]"`). If a live LLM call fails transiently, AgentTrust logs an `ESCALATE` `llm.fallback` event and continues cleanly in deterministic mode.

### Break It Yourself (Custom Live HTTP Attack Probe)
With `python -m agenttrust serve --port 8000` running, run in a second terminal to send your own forged signature, tampered payload, nonce replay, and unsolicited fake review straight to the live REST API:

```bash
python scripts/try_attack_http.py
```

Available topics: `photosynthesis`, `newtons_laws`, `water_cycle`, `circuits`.

> **PDF One-Pager:** A print-ready 1-page summary is included at **[docs/AgentTrust-One-Pager.pdf](docs/AgentTrust-One-Pager.pdf)** (regenerate anytime with `python scripts/build_one_pager_pdf.py`).

---

## How AgentTrust Satisfies Every Requirement

| Requirement | Implementation |
| --- | --- |
| **1. Agent Profiles** | DID-style ID (`did:agent:<slug>-<fp8>`), Ed25519 public key, owner ID, capabilities, declared vs. live effective permissions, trust score, tier, status. |
| **2. Autonomous Discovery** | Multi-factor scorer (`agenttrust/discovery.py`) weighting capability, trust, reliability, permission fit, and load — logs every accepted & rejected candidate with reasons. |
| **3. 3-Agent Teamwork** | **Nova** extracts verbatim cited passages → **Forge** drafts structured MCQs → **Aegis** runs dual-layer schema & citation verification and issues signed verdicts & receipts. |
| **4. Trust & Anti-Cheating** | Hub-signed Task-Receipt gate, same-owner self-dealing block, owner-cluster cap, cold-start maturity damping (`0.20x`), reciprocal collusion damping (`0.25x`), velocity burst limit, asymmetric slashing (`+5` slow climb / `-18` fast fall). |
| **5. Human Control** | SHA-256 hash-chained audit ledger recording *what & why*, integrity verifier, per-agent Pause/Resume/Kill/Clear-Quarantine, and global Emergency Stop. |
| **Bonus Feature** | **Trust-Gated Capability Tiers & Auto-Quarantine Circuit Breaker** (`agenttrust/tiers.py`): trust score actively shrinks live permissions and triggers Probation/Quarantine automatically. |

---

## Attack Summary (Verified Output)

| Attack | What Was Tried | Outcome | Reputation Impact |
| --- | --- | --- | --- |
| **Impersonation** | `Shadow` sends forged key sig, replays real `Nova` nonce, tampers payload, sends stale timestamp | **BLOCKED (4/4)** | `Nova`: `72.0 → 72.0` (`0.0` damage) |
| **Fake Reviews** | `Viper` + 4 Sybils submit no-receipt review, same-owner sockpuppets, and distinct-owner wash-trading | **MITIGATED (3 blocked, 2 damped)** | Attempted `+20.0` cut **97.5%** to `+0.50` (`COLLUSION_SUSPECT` flagged) |
| **Bad Work** | `Sloppy` submits fake citations (`FAKE-999`), invalid answer index, and junk markers; then repeats offense | **CAUGHT (0/7 passed)** | `Sloppy`: `52.0 → 34.0` (Probation, write revoked) → `16.0` (Quarantined, `[]` perms). Task self-healed via `Forge` |

See **[docs/ONE_PAGER.md](docs/ONE_PAGER.md)** for full architecture notes, honest residual-risk limitations, what was left out and why, and the rolling **AI log**.

---

## Key API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/state` | Full dashboard snapshot (agents, ledger, runs, reports, trust history) |
| `POST` | `/api/agents/register` | Register a new agent with Ed25519 public key |
| `POST` | `/api/discover` | Query autonomous discovery with candidate scoring breakdown |
| `POST` | `/api/envelopes/submit` | Submit a raw `SignedEnvelope` directly for live security testing |
| `POST` | `/api/reviews/submit` | Submit a signed receipt-gated peer review |
| `POST` | `/api/tasks/run` | Trigger the 3-agent collaborative quiz pipeline |
| `POST` | `/api/attacks/{name}` | Run `impersonation`, `fake-reviews`, `bad-work`, or `all` |
| `POST` | `/api/agents/{id}/{pause\|resume\|kill\|clear-quarantine}` | Per-agent human controls |
| `POST` | `/api/system/emergency-stop` | Toggle global Emergency Stop |
| `GET` | `/api/ledger/verify` | Verify SHA-256 hash-chain integrity |
| `WS` | `/ws/events` | Live audit event stream |

---

## Repository Structure

```text
agenttrust/
  config.py          # Tunable weights, windows, thresholds (single file for live edits!)
  models.py          # Pydantic v2 schemas for profiles, envelopes, verdicts, ledger
  crypto.py          # Ed25519 keygen, canonical JSON, SHA-256 digests, signed envelopes
  store.py           # Thread-safe SQLite persistence (WAL mode + :memory: test mode)
  ledger.py          # Append-only SHA-256 hash-chained audit ledger
  tiers.py           # BONUS: Trust-Gated Capability Tiers & Auto-Quarantine Circuit Breaker
  trust.py           # Anti-Sybil reputation engine (5 defenses) & Hub-signed receipts
  discovery.py       # Autonomous multi-factor partner selector
  verifier.py        # Dual-layer schema, citation, grounding & anti-junk verifier
  llm.py             # Optional Gemini/OpenAI dual-mode adapter (zero-key default)
  hub.py             # Core AgentTrustHub service enforcing identity & human controls
  orchestrator.py    # 3-agent pipeline with autonomous self-healing re-dispatch
  api.py             # FastAPI REST/WebSocket server + static UI host
  __main__.py        # Rich CLI (serve, demo, attack, verify-ledger)
  agents/            # Isolated private-key runtime + Nova, Forge, Aegis, Sloppy
  attacks/           # Runnable Impersonation, Fake Reviews, and Bad Work modules
  static/            # Zero-build spatial warm-paper Trust Console (SVG map, replay, Ctrl+K)
data/corpus.json     # Synthetic Grade 8 science corpus (no real/personal data)
tests/               # 24 unit, integration, LLM, attack & ledger-tamper tests
docs/                # ONE_PAGER.md, AgentTrust-One-Pager.pdf, AI_LOG.md, DEMO_SCRIPT.md, FINAL_ROUND_CHEATSHEET.md
```

## Safety & Rules Compliance
- Synthetic/test data only — no real people contacted, no money spent, no public posting.
- Zero API keys, passwords, or secrets stored in code or Git history.
