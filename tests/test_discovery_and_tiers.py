"""Tests for autonomous discovery and trust-gated capability tiers (bonus feature)."""

from __future__ import annotations

from agenttrust.config import DEFAULT_CONFIG
from agenttrust.hub import AgentTrustHub
from agenttrust.models import AgentStatus, DiscoveryQuery, RiskLevel, TrustTier
from agenttrust.tiers import apply_tier_circuit_breaker, clip_permissions, compute_tier


def test_discovery_selects_highest_scoring_eligible_agent(hub: AgentTrustHub) -> None:
    decision = hub.discover(
        DiscoveryQuery(
            required_capability="quiz.verification",
            required_permissions=["read:quiz_bundle", "read:synthetic_corpus", "write:audit_verdict"],
            risk_level=RiskLevel.HIGH,
        )
    )
    assert decision.selected_name == "Aegis"
    rejected_names = {c.name for c in decision.candidates if not c.eligible}
    assert {"Nova", "Forge"}.issubset(rejected_names)


def test_discovery_excludes_paused_and_killed_agents(hub: AgentTrustHub) -> None:
    assert hub.forge is not None
    hub.pause_agent(hub.forge.agent_id, note="Maintenance pause")
    decision = hub.discover(
        DiscoveryQuery(
            required_capability="quiz.authoring",
            required_permissions=["write:quiz_bundle"],
            risk_level=RiskLevel.STANDARD,
        )
    )
    assert decision.selected_agent_id is None
    forge_cand = next(c for c in decision.candidates if c.name == "Forge")
    assert forge_cand.eligible is False
    assert "PAUSED" in (forge_cand.rejection_reason or "")


def test_tier_circuit_breaker_clips_permissions_and_quarantines(hub: AgentTrustHub) -> None:
    assert hub.forge is not None
    profile = hub.store.get_agent(hub.forge.agent_id)
    assert profile is not None
    assert "write:quiz_bundle" in profile.effective_permissions

    # Drop into PROBATION (25..49) -> production write revoked
    profile, revoked_1 = apply_tier_circuit_breaker(profile, 34.0, DEFAULT_CONFIG.trust)
    assert profile.tier == TrustTier.TIER_1_PROBATION
    assert profile.status == AgentStatus.PROBATION
    assert "write:quiz_bundle" in revoked_1
    assert "write:quiz_bundle" not in profile.effective_permissions

    # Drop below 25 -> QUARANTINED (all permissions revoked)
    profile, revoked_2 = apply_tier_circuit_breaker(profile, 14.0, DEFAULT_CONFIG.trust)
    assert profile.tier == TrustTier.TIER_0_QUARANTINED
    assert profile.status == AgentStatus.QUARANTINED
    assert profile.effective_permissions == []
    assert "read:draft_notes" in revoked_2


def test_tier_permission_clipping_blocks_high_risk_below_tier_3() -> None:
    declared = ["read:quiz_bundle", "read:synthetic_corpus", "write:audit_verdict"]
    assert compute_tier(60.0, DEFAULT_CONFIG.trust) == TrustTier.TIER_2_STANDARD
    clipped = clip_permissions(declared, TrustTier.TIER_2_STANDARD)
    assert "write:audit_verdict" not in clipped
    assert "read:quiz_bundle" in clipped


def test_human_clear_quarantine_restores_to_probation(hub: AgentTrustHub) -> None:
    assert hub.forge is not None
    profile = hub.store.get_agent(hub.forge.agent_id)
    assert profile is not None
    profile, _ = apply_tier_circuit_breaker(profile, 10.0, DEFAULT_CONFIG.trust)
    hub.store.upsert_agent(profile)

    restored = hub.clear_quarantine(profile.agent_id, note="Reviewed and approved for sandbox.")
    assert restored.status == AgentStatus.PROBATION
    assert restored.tier == TrustTier.TIER_1_PROBATION
    assert restored.trust_score >= DEFAULT_CONFIG.trust.tier_probation_min
