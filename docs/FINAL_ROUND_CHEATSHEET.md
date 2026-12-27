# Final-Round 15-Minute Live Call Cheatsheet

Quick map so you can explain the code confidently and make a clean live edit in under 60 seconds.

## Where Every Common Change Lives

| If a judge asks you to change… | Open file | Exact spot |
| --- | --- | --- |
| Trust tier thresholds (e.g. Probation `< 35`, Trusted `>= 80`) | [config.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/config.py) | `TrustConfig.tier_*_min` |
| Bad-work penalty / slow-climb reward | [config.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/config.py) | `bad_work_slash`, `max_positive_delta` |
| Cold-start / Sybil collusion damping | [config.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/config.py) | `cold_start_review_weight`, `reciprocal_damping` |
| Discovery ranking weights (e.g. prioritize reliability over trust) | [config.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/config.py) | `DiscoveryConfig` |
| Envelope clock-skew freshness window (e.g. ±30s → ±10s) | [config.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/config.py) | `SecurityConfig.max_clock_skew_ms` |
| What permissions Probation revokes | [tiers.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/tiers.py) | `clip_permissions()` |
| Add a new anti-Sybil review defense rule | [trust.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/trust.py) | `TrustEngine.submit_review()` |
| Add a new bad-work verification check | [verifier.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/verifier.py) | `verify_quiz_bundle()` |
| Envelope verification order (sig check before nonce claim!) | [hub.py](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/agenttrust/hub.py) | `verify_and_record_envelope()` |
| Add a new quiz topic | [corpus.json](file:///e:/Coding/Projects,%20built%20by%20me/AgentTrust%20%20-%20Dumroo%20ai/data/corpus.json) | Add key under `"topics"` |

## 30-Second Story Arc for Judges
1. **Problem:** Multi-agent networks break if agents can spoof identities, farm fake reviews, or deliver junk quietly.
2. **Core idea:** Cryptographic identity (`Ed25519` + freshness + nonce) + autonomous discovery + anti-Sybil reputation + **operational trust** (our bonus: Trust-Gated Capability Tiers & Auto-Quarantine Circuit Breaker).
3. **Why it's hard to cheat:** 5 defenses on reviews (`receipt gate`, `same-owner block`, `owner-cluster cap`, `cold-start 0.20x`, `reciprocal 0.25x`), fast-fall asymmetric slashing (`-18` vs `+5`), and signature verification *before* nonce claiming.
4. **Honesty wins:** Point directly at the `+0.50` residual Sybil leak and why we didn't slash anonymous spoofed signatures (prevents frame-up attacks).

## Live Verify After Any Edit
```bash
python -m pytest -v
```
Runs all **18 tests in < 1 second**.
