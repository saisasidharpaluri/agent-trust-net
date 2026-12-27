# Demo Video Script (~2 min 30 sec)

Short, punchy walkthrough showing everything required by the judges.

### Setup before recording
```bash
python -m agenttrust serve --port 8000
```
Open `http://localhost:8000`, click **Reset Network** so you start cleanly with **Nova**, **Forge**, and **Aegis**.

---

### Scene 1 — Hook & Profiles (0:00 – 0:25)
- Show the **AgentTrust Console** dashboard.
- Point out the 3 honest agents in the SVG topology and right panel:
  - `Nova` (Researcher, `org:dumroo-edu-labs`, T2)
  - `Forge` (Quiz Author, `org:edtech-studio`, T2)
  - `Aegis` (Verifier/Auditor, `org:qa-council`, T3)
- Briefly explain: every agent has an isolated **Ed25519 keypair**, declared vs. **live effective permissions**, and a **SHA-256 hash-chained audit ledger**.

### Scene 2 — Autonomous Discovery & 3-Agent Teamwork (0:25 – 0:55)
- Pick **Photosynthesis & Plant Energy** and click **Run 3-Agent Task**.
- Show the **Teamwork & Quiz Pack** tab:
  - Expand **Discovery rationale** to prove partners were selected dynamically (not hardcoded), with candidate scores and rejection reasons.
  - Scroll the final 4-question verified quiz pack with exact verbatim corpus citations (`BIO-PS-01..04`).
  - Point out trust scores climbing slowly for `Nova`, `Forge`, and `Aegis`.

### Scene 3 — Attack 1: Impersonation (0:55 – 1:18)
- Click **1. Impersonation**.
- Switch to **Attack Results** tab: all 4 vectors (`forged_signature`, `replay_attack`, `payload_tampering`, `stale_timestamp`) are **BLOCKED**.
- Point out `Nova`'s trust stayed **72.0 → 72.0** (zero damage) and note the honest limitation (cannot frame an unknown spoofer without network-layer proof).

### Scene 4 — Attack 2: Fake Reviews / Sybil Ring (1:18 – 1:42)
- Click **2. Fake Reviews**.
- Highlight: 3 of 5 fake reviews **BLOCKED** (missing receipt + same-owner Sybils), 2 distinct-owner shell reviews damped to **+0.10** and **+0.40** (`COLLUSION_SUSPECT` flag).
- Explicitly call out the **honest partial leak**: `+20.0` attempted raw inflation reduced **97.5%** down to `+0.50` pts!

### Scene 5 — Attack 3: Bad Work + Bonus Circuit Breaker + Self-Heal (1:42 – 2:10)
- Click **3. Bad Work**.
- Show `Sloppy`'s card on the right: **red QUARANTINED badge**, score slashed **52.0 → 34.0 → 16.0**, and permissions visibly **crossed out / revoked (`[]`)**.
- Switch to **Teamwork & Quiz Pack**: highlight **SELF-HEALED** badge — the hub rejected `Sloppy` and autonomously re-dispatched authoring to `Forge`.

### Scene 6 — Human Control, Ledger Verify & CLI Close (2:10 – 2:30)
- Click **Audit Ledger ("What & Why")** and filter by `SLASH` / `DENY`.
- Click **Verify Ledger** (green `VALID` hash-chain banner).
- Click **EMERGENCY STOP** → show red banner halting the network → click **RESUME NETWORK**.
- Mention judges can reproduce everything from terminal with `python -m agenttrust attack all` and `python -m pytest -v`.
