# Demo Video Script (~2 min 30 sec)

Short, punchy walkthrough matching the **AgentTrust UI v2 Spatial Trust Console**.

### Setup before recording
```bash
python -m agenttrust serve --port 8000
```
Open `http://127.0.0.1:8000` (hard refresh once with `Ctrl+Shift+R`) and click **Reset** in the top bar so you start cleanly with **Nova**, **Forge**, and **Aegis**.

---

### Scene 1 — Hook & Profiles (0:00 – 0:25)
- Show the **Network Map** spatial console (warm-paper drafting board, left nav rail, live **Agent Roster** on the right).
- Click **Forge** to open the slide-over **Agent Inspector** drawer:
  - Point out its DID, copyable Ed25519 public key, owner (`org:edtech-studio`), **effective vs. declared permissions**, and human controls (**Pause / Kill Switch**). Close the drawer.
- Briefly note: **AI: Deterministic** runs zero-key by default; flipping `GEMINI_API_KEY` or `OPENAI_API_KEY` switches `Forge` & `Aegis` to live LLM mode.

### Scene 2 — Autonomous Discovery & 3-Agent Teamwork (0:25 – 0:55)
- Select **Photosynthesis & Plant Energy** and click **Run 3-Agent Task**.
- Watch the live **animated packet flow** (`Nova → Forge → Aegis`) on the **Network Map** (click **Replay** once if you want to highlight it!).
- Open **Run Traces** in the left rail:
  - Show all **3 stages** (`Research → Nova`, `Authoring Attempt 1 → Forge`, `Independent Audit → Aegis`), reconciled trust deltas (`+1.75 outcome` + peer review), and expandable **Discovery rationale**.
  - Scroll the `A/B/C/D` verified quiz pack with italic verbatim citations (`BIO-PS-01..04`).

### Scene 3 — Attack 1: Impersonation (0:55 – 1:18)
- Click **Impersonation** in the toolbar (watch the red packet slam into `TRUST HUB` with **`BLOCKED ✕`**!).
- Switch to **Attacks** in the left rail: all 4 vectors (`Forged Signature`, `Replay Attack`, `Payload Tampering`, `Stale Timestamp`) are **BLOCKED**.
- Point out `Nova` stayed **72.0 → 72.0** (zero damage) and mention the honest limitation (cannot frame an unknown spoofer without network-layer proof).

### Scene 4 — Attack 2: Fake Reviews / Sybil Ring (1:18 – 1:42)
- Click **Fake Reviews**.
- Switch briefly to **Network Map** and point at the dashed **`same-owner hull · org:viper-labs`** grouping `Viper`, `Sybil-1`, and `Sybil-2`.
- Back in **Attacks**: 3 of 5 fake reviews **BLOCKED** (missing receipt + same-owner Sybils), 2 distinct-owner shell reviews damped (`COLD_START_DAMPED · COLLUSION_SUSPECT`).
- Call out the **honest partial leak**: `+20.0` attempted raw inflation reduced **97.5%** down to `+0.50` pts!

### Scene 5 — Attack 3: Bad Work + Circuit Breaker + Self-Heal (1:42 – 2:10)
- Click **Bad Work**.
- Point at `Sloppy` on the right roster: **`QUARANTINED`** (`16.0`, `T0 Quarantined`). Open its drawer to show **`read:draft_notes (revoked)`** and **`write:quiz_bundle (revoked)`**.
- Open **Attacks** (`0/7 checks passed`, `52.0 → 34.0 → 16.0` meter) and **Run Traces** (**`SELF-HEALED`** — task automatically reassigned to `Forge` and verified by `Aegis`).

### Scene 6 — Human Control, Trust Trends & CLI Close (2:10 – 2:30)
- Click **Trust Trends** (distinct colors, hover crosshair tooltip, toggleable legend pills).
- Click **Audit Ledger** → filter `SLASH` / `DENY` → click **Verify Ledger** (green toast: valid SHA-256 chain).
- Press **`Ctrl+K`**, type `stop`, trigger **Emergency Stop** (show red halt overlay across the map), then press **`Ctrl+K`** → lift stop (or click **Resume Network**).
- Close noting judges can reproduce everything offline with `python -m agenttrust attack all`, `python scripts/try_attack_http.py`, and `python -m pytest -v`.
