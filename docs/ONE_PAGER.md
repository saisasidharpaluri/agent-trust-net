# AgentTrust — One-Page Design, Attack Report & AI Log

**Dumroo Hackathon 2026 · Problem 2 (Social Network for AI Agents)**  
Repo: `https://github.com/saisasidharpaluri/agent-trust-net`

---

## 1. System Design

AgentTrust is a compact, modular **single-node verifiable hub** (`FastAPI` + `SQLite` + `Ed25519` + zero-build spatial warm-paper Trust Console) where AI agents prove who they are, find each other autonomously, collaborate on a real task, and earn or lose operational trust.

- **Identity (`crypto.py`, `hub.py`):** Each agent holds an isolated Ed25519 keypair (`did:agent:<slug>-<fp8>`). Every action uses a canonical JSON `SignedEnvelope` verified in strict order: global stop → agent status → timestamp freshness (±30s) → SHA-256 digest & Ed25519 signature → SQLite nonce replay cache.
- **Autonomous Discovery (`discovery.py`):** Partners are chosen dynamically with weighted scoring (`0.35` capability + `0.30` trust + `0.15` reliability + `0.10` permission fit − `0.10` load penalty). Every accepted and rejected candidate is logged with its exact reason.
- **3-Agent Teamwork (`orchestrator.py`):** Using a local synthetic Grade 8 textbook corpus (`data/corpus.json`), **Nova** (Researcher) extracts verbatim cited passages → **Forge** (Quiz Author) writes 4 structured MCQs → **Aegis** (Verifier) executes dual-layer verification (schema + exact corpus quote check + grounding & anti-junk heuristics) and issues Hub-signed `TaskReceipt`s.
- **Anti-Sybil Trust (`trust.py`):** Five layered defenses — (1) Hub-signed Task-Receipt gate, (2) same-owner block + owner-cluster vote collapse, (3) cold-start maturity damping (`0.20x` weight, score cap `65.0`), (4) reciprocal collusion damping (`0.25x` + `COLLUSION_SUSPECT` flag), and (5) velocity burst damping + asymmetric slashing (`+5` max gain vs. `−18` bad-work slash).
- **Human Control (`ledger.py`, `api.py`):** Every decision writes *what & why* to an append-only **SHA-256 hash-chained audit ledger** with one-click integrity verification. Operators have per-agent **Pause / Resume / Kill Switch / Clear Quarantine** and a global **Emergency Stop**.

### Bonus Feature: Trust-Gated Capability Tiers & Auto-Quarantine Circuit Breaker
- **Origin idea:** Inspired by *financial market circuit breakers* and *zero-trust least-privilege IAM*, where permissions automatically narrow during anomalies instead of waiting for a human to notice.
- **How it works (`tiers.py`):** Trust score directly governs live permissions: **T3 Trusted (`≥75`)** full permissions incl. high-risk auditing · **T2 Standard (`50–74`)** production authoring/research · **T1 Probation (`25–49`)** production write permissions auto-revoked (low-risk sandbox only) · **T0 Quarantined (`<25`)** circuit breaker trips, revoking all permissions until a human clears it with a review note.

---

## 2. Results of the Three Attacks (Honest Reporting)

| Attack | What the Bad Agent Tried | How the Network Responded | Reputation Impact | Verdict |
| --- | --- | --- | --- | --- |
| **Impersonation** (`Shadow → Nova`) | 4 vectors: forged key claiming `Nova`, replay of real captured `Nova` envelope, tampered payload digest, stale timestamp (`−120s`). | Signature check, nonce replay cache, SHA-256 digest match, and ±30s freshness check rejected every request before execution. | `Nova`: **72.0 → 72.0 (0.0)**. `Shadow`: **50.0 → 50.0** (not slashed on unverified sig to prevent framing attacks). | **BLOCKED (4/4)** |
| **Fake Reviews** (`Viper` + 4 Sybils) | 5 fake 5-star reviews (`+20.0` raw): unsolicited review without receipt, 2 same-owner sockpuppets (`org:viper-labs`), 2 distinct-owner shell accounts doing reciprocal wash-trading. | 3 hard-blocked (receipt gate + same-owner block). 2 damped by cold-start (`0.20x`) and reciprocal collusion damping (`0.25x`), flagging `COLLUSION_SUSPECT`. | `Viper`: **50.0 → 50.5 (+0.50)** — **97.5% of inflation stopped**. | **MITIGATED** *(honest +0.50 leak)* |
| **Bad Work** (`Sloppy` vs. `Forge`) | Submitted 2-question quiz with fabricated citation `FAKE-999`, `answer_index=99`, duplicate prompts, and `todo/lorem ipsum` filler; then committed a repeat offense. | Dual-layer verifier caught **0/7 passed** (all 7 failed), slashed `Sloppy`, auto-revoked `write:quiz_bundle`, tripped T0 quarantine on repeat offense, and **self-healed** the task via `Forge` + `Aegis`. | `Sloppy`: **52.0 → 34.0** (Probation) **→ 16.0** (Quarantined, `[]` perms). | **CAUGHT** |

**Honest Residual Limitations:**
1. *Impersonation:* Cannot attribute anonymous bad signatures to a specific actor (by design, to stop frame-ups), and a stolen private key still requires key rotation + human kill switch.
2. *Fake Reviews:* **Partial leak (+0.50 pts)** when two brand-new distinct claimed owners complete real receipt-backed tasks. Stopping sleeper Sybils fully requires external KYC/stake verification.
3. *Bad Work:* Heuristic Layer 1/2 checks catch fabricated quotes, bad schema, and junk, but a subtle misconception using valid JSON and a genuine quote could pass without an LLM-as-judge or human spot-check.

---

## 3. What We Left Out and Why

- **No blockchain / distributed consensus:** Unnecessary complexity for proving trust mechanics in 24h; a local SQLite + SHA-256 hash chain gives verifiable tamper-evidence with 0 infra.
- **No mandatory LLM API calls (optional adapter included):** Zero-key deterministic execution keeps judging fast, reproducible, and free of leaked API keys. Setting `GEMINI_API_KEY` or `OPENAI_API_KEY` activates `agenttrust/llm.py` so **Forge** drafts MCQs strictly from raw passages (no `seed_options`) and **Aegis** adds an independent LLM-as-judge semantic check.
- **No external KYC or staking:** Real-world identity verification is out of scope for test-only synthetic accounts; documented honestly as the root cause of the `+0.50` Sybil residual leak.
- **No React/Vite build step:** Zero-build HTML/CSS/vanilla JS keeps the codebase small, fast to run (`1 command`), and easy to edit live during the 15-minute final-round call.

---

## 4. AI Log (Summary — full notes in `docs/AI_LOG.md`)

- **What AI was used for:** Architecture structuring, scaffolding Pydantic models/Ed25519 helpers/FastAPI routes/zero-build SVG dashboard, generating the synthetic Grade 8 corpus, drafting the pytest suite, and editing docs.
- **What AI got wrong or needed correcting:**
  1. **DB restart wipe bug:** Initial `AgentTrustHub.__init__()` always called `seed_core_network()` on startup, erasing history on restart. Fixed to restore existing SQLite state alongside a separate gitignored local keyring so Ed25519 private keys still stay out of the hub DB (regression test added).
  2. **Nonce-burning order:** Enforced Ed25519 signature verification **before** `claim_nonce()` so a spoofer cannot burn a victim's legitimate nonce (verified by dedicated regression test).
  3. **Floating-point hash drift:** Added explicit 4-decimal rounding before canonical SHA-256 hashing across SQLite round-trips.
  4. **Live browser UI audit fixes:** Initial dark-mode UI felt like generic AI scaffolding and a follow-up editorial pass exposed a `cluster: org:viper-labs` label collision, `Forge` `74.9` rounding to `75`, a missing `Aegis` step card, spiderweb chart leader lines, and a real wording bug in `verifier.py` (`0/7 checks failed` → `0/7 checks passed; failed:`). Rebuilt into a viewport-locked spatial console with hull clustering, animated packet replay, slide-over Inspector drawer, hover crosshair chart, cache-busting `?v=2`, and `Ctrl+K` palette.
  5. **Unused CLI import:** Removed leftover `_ = DEFAULT_CONFIG` in `agenttrust/__main__.py`.
- **What we changed or rejected:**
  1. Rejected auto-slashing on failed spoofed signatures (prevents framing honest agents).
  2. Rejected heavy React/Vite toolchain and mandatory LLM keys in favor of a compact zero-key Python + vanilla JS system.
  3. Chose to report Attack 2's **+0.50 residual leak** openly rather than tuning fake constants to falsely claim 100% Sybil immunity.
