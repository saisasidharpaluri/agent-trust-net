"""Centralized configuration for AgentTrust.

Keeping all weights, windows, and thresholds here makes the network easy
to tune and explain (including live changes during final-round demos).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TrustConfig:
    # Reputation bounds & starting value
    min_score: float = 0.0
    max_score: float = 100.0
    initial_score: float = 50.0

    # Cold-start Sybil damping for newly registered accounts
    cold_start_task_threshold: int = 3
    cold_start_review_weight: float = 0.20
    cold_start_score_cap: float = 65.0

    # Collusion & velocity controls
    reciprocal_window_ms: int = 60 * 60 * 1000  # 1 hour
    reciprocal_damping: float = 0.25
    pairwise_cooldown_ms: int = 60 * 1000  # 1 min in demo mode (prevents spam)
    burst_review_limit: int = 4
    burst_window_ms: int = 60 * 1000

    # Reward / slash magnitudes (asymmetric: fast fall, slow climb)
    max_positive_delta: float = 5.0
    bad_work_slash: float = 18.0
    impersonation_slash: float = 10.0

    # Trust-Gated Capability Tiers (Bonus feature)
    tier_trusted_min: float = 75.0
    tier_standard_min: float = 50.0
    tier_probation_min: float = 25.0


@dataclass(frozen=True)
class DiscoveryConfig:
    # Must sum roughly cleanly; load is a penalty.
    weight_capability: float = 0.35
    weight_trust: float = 0.30
    weight_reliability: float = 0.15
    weight_permission_fit: float = 0.10
    penalty_load: float = 0.10


@dataclass(frozen=True)
class SecurityConfig:
    # Signed envelope timestamp freshness window
    max_clock_skew_ms: int = 30_000  # +-30 seconds
    # Hub signing key label
    hub_id: str = "did:hub:agenttrust-core"


@dataclass(frozen=True)
class AppConfig:
    trust: TrustConfig = field(default_factory=TrustConfig)
    discovery: DiscoveryConfig = field(default_factory=DiscoveryConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    db_path: str = "agenttrust.db"
    corpus_path: str = "data/corpus.json"


DEFAULT_CONFIG = AppConfig()
