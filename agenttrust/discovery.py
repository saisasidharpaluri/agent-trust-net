"""Autonomous partner discovery engine with logged rationale."""

from __future__ import annotations

from agenttrust.config import DiscoveryConfig
from agenttrust.crypto import now_ms
from agenttrust.ledger import AuditLedger
from agenttrust.models import (
    AgentProfile,
    AgentStatus,
    AuditDecision,
    DiscoveryCandidate,
    DiscoveryDecision,
    DiscoveryQuery,
)
from agenttrust.tiers import tier_allows_risk


class DiscoveryEngine:
    """Selects the best eligible agent for a task without human routing."""

    def __init__(self, ledger: AuditLedger, cfg: DiscoveryConfig) -> None:
        self._ledger = ledger
        self._cfg = cfg

    def discover(
        self,
        agents: list[AgentProfile],
        query: DiscoveryQuery,
        *,
        requester_id: str = "did:hub:orchestrator",
    ) -> DiscoveryDecision:
        candidates: list[DiscoveryCandidate] = []
        eligible_pool: list[DiscoveryCandidate] = []
        exclude = set(query.exclude_ids)
        required_perms = set(query.required_permissions)

        for agent in agents:
            reason = self._check_eligibility(agent, query, exclude, required_perms)
            if reason is not None:
                candidates.append(
                    DiscoveryCandidate(
                        agent_id=agent.agent_id,
                        name=agent.name,
                        owner_id=agent.owner_id,
                        trust_score=agent.trust_score,
                        tier=agent.tier,
                        status=agent.status,
                        eligible=False,
                        rejection_reason=reason,
                    )
                )
                continue

            cap_match = 1.0 if query.required_capability in agent.capabilities else 0.0
            trust_norm = agent.trust_score / 100.0
            reliability = agent.reliability_rate
            perm_fit = (
                1.0
                if not agent.effective_permissions
                else min(1.0, len(required_perms) / max(1, len(agent.effective_permissions)) + 0.5)
            )
            load_penalty = min(1.0, agent.active_load / 3.0)

            score = round(
                self._cfg.weight_capability * cap_match
                + self._cfg.weight_trust * trust_norm
                + self._cfg.weight_reliability * reliability
                + self._cfg.weight_permission_fit * perm_fit
                - self._cfg.penalty_load * load_penalty,
                4,
            )
            cand = DiscoveryCandidate(
                agent_id=agent.agent_id,
                name=agent.name,
                owner_id=agent.owner_id,
                trust_score=agent.trust_score,
                tier=agent.tier,
                status=agent.status,
                eligible=True,
                score=score,
                breakdown={
                    "capability": round(self._cfg.weight_capability * cap_match, 4),
                    "trust": round(self._cfg.weight_trust * trust_norm, 4),
                    "reliability": round(self._cfg.weight_reliability * reliability, 4),
                    "permission_fit": round(self._cfg.weight_permission_fit * perm_fit, 4),
                    "load_penalty": round(-self._cfg.penalty_load * load_penalty, 4),
                },
            )
            candidates.append(cand)
            eligible_pool.append(cand)

        eligible_pool.sort(key=lambda c: (-c.score, -c.trust_score, c.name))
        selected = eligible_pool[0] if eligible_pool else None

        if selected:
            reason_text = (
                f"Selected {selected.name} (score={selected.score:.3f}, trust={selected.trust_score:.1f}, "
                f"tier={selected.tier.value}) for '{query.required_capability}' "
                f"from {len(eligible_pool)}/{len(candidates)} eligible candidates."
            )
            decision_type = AuditDecision.ALLOW
        else:
            reason_text = (
                f"No eligible agent found for '{query.required_capability}' "
                f"(min_trust={query.min_trust}, risk={query.risk_level.value})."
            )
            decision_type = AuditDecision.DENY

        decision = DiscoveryDecision(
            query=query,
            selected_agent_id=selected.agent_id if selected else None,
            selected_name=selected.name if selected else None,
            candidates=candidates,
            reason=reason_text,
            decided_at_ms=now_ms(),
        )
        self._ledger.record(
            actor_id=requester_id,
            target_id=selected.agent_id if selected else None,
            action="discovery.select",
            decision=decision_type,
            reason=reason_text,
            metadata={
                "capability": query.required_capability,
                "risk_level": query.risk_level.value,
                "eligible_count": len(eligible_pool),
                "rejected": [
                    {"name": c.name, "reason": c.rejection_reason}
                    for c in candidates
                    if not c.eligible
                ],
                "scores": [
                    {"name": c.name, "score": c.score, "breakdown": c.breakdown}
                    for c in eligible_pool
                ],
            },
        )
        return decision

    def _check_eligibility(
        self,
        agent: AgentProfile,
        query: DiscoveryQuery,
        exclude: set[str],
        required_perms: set[str],
    ) -> str | None:
        if agent.agent_id in exclude:
            return "Explicitly excluded (e.g., failed prior attempt or conflict of interest)."
        if agent.status == AgentStatus.KILLED:
            return "Agent is permanently KILLED by human control."
        if agent.status == AgentStatus.PAUSED:
            return "Agent is PAUSED by human control."
        if agent.status == AgentStatus.QUARANTINED:
            return "Agent is QUARANTINED by trust circuit breaker."
        if query.required_capability not in agent.capabilities:
            return f"Missing required capability '{query.required_capability}'."
        if not tier_allows_risk(agent.tier, query.risk_level):
            return (
                f"Trust tier {agent.tier.value} does not permit "
                f"{query.risk_level.value}-risk tasks."
            )
        if agent.trust_score < query.min_trust:
            return f"Trust score {agent.trust_score:.1f} below minimum {query.min_trust:.1f}."
        missing_perms = required_perms - set(agent.effective_permissions)
        if missing_perms:
            return f"Missing effective permissions: {', '.join(sorted(missing_perms))}."
        return None
