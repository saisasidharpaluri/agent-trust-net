"""Bonus Feature: Trust-Gated Capability Tiers & Auto-Quarantine Circuit Breaker.

Origin idea: Financial market circuit breakers & zero-trust least-privilege IAM.
Instead of treating trust as a passive badge, an agent's live trust score
actively governs which permissions it holds and which task risk levels it may
execute. Dropping below thresholds automatically shrinks permissions (Probation)
or suspends the agent pending human review (Quarantine).
"""

from __future__ import annotations

from agenttrust.config import TrustConfig
from agenttrust.models import AgentProfile, AgentStatus, RiskLevel, TrustTier

HIGH_RISK_PREFIXES = ("write:audit_verdict", "verify:", "approve:", "delegate:")


def compute_tier(score: float, cfg: TrustConfig) -> TrustTier:
    if score >= cfg.tier_trusted_min:
        return TrustTier.TIER_3_TRUSTED
    if score >= cfg.tier_standard_min:
        return TrustTier.TIER_2_STANDARD
    if score >= cfg.tier_probation_min:
        return TrustTier.TIER_1_PROBATION
    return TrustTier.TIER_0_QUARANTINED


def is_high_risk_permission(permission: str) -> bool:
    return any(permission.startswith(prefix) for prefix in HIGH_RISK_PREFIXES)


def clip_permissions(declared_permissions: list[str], tier: TrustTier) -> list[str]:
    """Compute live effective permissions from declared permissions and current tier."""
    if tier == TrustTier.TIER_0_QUARANTINED:
        return []
    if tier == TrustTier.TIER_1_PROBATION:
        # Read-only + sandboxed draft only; all production writes & approvals revoked.
        return [p for p in declared_permissions if p.startswith("read:") or p == "write:sandbox_draft"]
    if tier == TrustTier.TIER_2_STANDARD:
        return [p for p in declared_permissions if not is_high_risk_permission(p)]
    return list(declared_permissions)


def tier_allows_risk(tier: TrustTier, risk_level: RiskLevel) -> bool:
    if tier == TrustTier.TIER_0_QUARANTINED:
        return False
    if tier == TrustTier.TIER_1_PROBATION:
        return risk_level == RiskLevel.LOW
    if tier == TrustTier.TIER_2_STANDARD:
        return risk_level in (RiskLevel.LOW, RiskLevel.STANDARD)
    return True


def apply_tier_circuit_breaker(
    agent: AgentProfile,
    new_score: float,
    cfg: TrustConfig,
    *,
    violation_reason: str | None = None,
) -> tuple[AgentProfile, list[str]]:
    """Update agent score, recompute tier, clip permissions, and trip circuit breaker if needed.

    Returns (updated_agent, revoked_permissions).
    """
    prev_perms = set(agent.effective_permissions)
    bounded = max(cfg.min_score, min(cfg.max_score, round(new_score, 2)))
    new_tier = compute_tier(bounded, cfg)
    new_effective = clip_permissions(agent.declared_permissions, new_tier)
    revoked = sorted(prev_perms - set(new_effective))

    agent.trust_score = bounded
    agent.tier = new_tier
    agent.effective_permissions = new_effective

    # Never resurrect a permanently killed or human-paused agent automatically.
    if agent.status not in (AgentStatus.KILLED, AgentStatus.PAUSED):
        if new_tier == TrustTier.TIER_0_QUARANTINED:
            agent.status = AgentStatus.QUARANTINED
            agent.quarantine_reason = (
                violation_reason
                or f"Circuit breaker tripped: trust score dropped to {bounded:.1f} (< {cfg.tier_probation_min})."
            )
        elif new_tier == TrustTier.TIER_1_PROBATION:
            agent.status = AgentStatus.PROBATION
            agent.quarantine_reason = (
                violation_reason
                or f"Probation enforced: trust score {bounded:.1f} revoked production write permissions."
            )
        else:
            agent.status = AgentStatus.ACTIVE
            agent.quarantine_reason = None

    return agent, revoked
