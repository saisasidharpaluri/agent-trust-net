# Detailed AI Usage Log — AgentTrust

Honest record of AI-assisted engineering during Dumroo Hackathon 2026 (27–28 Dec 2026).

| Area | How AI Helped | Issues Caught / Changes Made |
| --- | --- | --- |
| **Architecture & Planning** | Proposed modular layout separating crypto, tiers, trust, discovery, verifier, hub, orchestrator, attacks, and API. | Narrowed bonus features from two ideas (tier circuit breaker + ledger) down to **one clear named bonus** (*Trust-Gated Capability Tiers & Auto-Quarantine Circuit Breaker*), treating the hash-chained ledger as part of core human control transparency. |
| **Cryptography (`crypto.py`, `hub.py`)** | Generated Ed25519 keygen, canonical JSON hashing, and `SignedEnvelope` verification. | Ordered **Ed25519 signature check strictly before `claim_nonce()`** so forged requests reusing a victim's nonce cannot DoS/burn the victim's real nonce. Added `test_nonce_replay_blocked_without_burning_victim_nonce_on_forge` to lock this invariant. |
| **Audit Ledger (`ledger.py`)** | Generated append-only SHA-256 hash chain and `verify_integrity()`. | Added explicit 4-decimal rounding for `trust_before`/`trust_after` prior to hashing to eliminate floating-point drift across SQLite persistence. |
| **Attacks (`attacks/`)** | Drafted runnable simulations for Impersonation, Fake Reviews, and Bad Work. | **Rejected** auto-slashing on spoofed invalid signatures (cannot cryptographically attribute bad sigs without creating a framing vulnerability). Kept **honest `+0.50` residual leak** in Fake Reviews instead of hiding it with arbitrary hard-blocking rules. |
| **CLI (`__main__.py`)** | Drafted Rich terminal tables and subcommands. | Removed leftover unused `DEFAULT_CONFIG` import (`_ = DEFAULT_CONFIG`) inside `_open_readonly_hub`. |
| **Frontend (`static/`)** | Built zero-build dark-mode HTML/CSS/JS dashboard with interactive SVG topology and trust-history chart. | Rejected React/Vite + CDN chart libraries so the dashboard runs offline in 1 command with zero build flakiness. Known minor trade-off: inline SVG chart end-labels can sit close when two agents finish with identical scores. |
| **Tests (`tests/`)** | Generated 17 unit, integration, attack, and SQLite ledger-tamper tests. | Verified 17/17 passing (`python -m pytest -v`, `0.95s`) plus full CLI smoke tests (`demo`, `attack all`) and `verify-ledger`. |
| **Final Round Readiness** | Centralized tunable weights/thresholds in `agenttrust/config.py`. | Keeps live final-round edits (e.g., changing slash penalties, tier thresholds, or discovery weights) isolated to one readable file. |
