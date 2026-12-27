"""Anti-gaming reputation engine with signed receipts and Sybil defenses."""

from __future__ import annotations

import uuid

from agenttrust.config import TrustConfig
from agenttrust.crypto import canonical_json, now_ms, sign_bytes, verify_bytes
from agenttrust.ledger import AuditLedger
from agenttrust.models import (
    AgentProfile,
    AuditDecision,
    ReviewSubmission,
    TaskReceipt,
    TrustPoint,
    TrustUpdateResult,
)
from agenttrust.store import SQLiteStore
from agenttrust.tiers import apply_tier_circuit_breaker


def _receipt_signing_bytes(
    *,
    receipt_id: str,
    task_id: str,
    requester_id: str,
    worker_id: str,
    outcome: str,
    artifact_sha256: str,
    issued_at_ms: int,
) -> bytes:
    return canonical_json(
        {
            "artifact_sha256": artifact_sha256,
            "issued_at_ms": issued_at_ms,
            "outcome": outcome,
            "receipt_id": receipt_id,
            "requester_id": requester_id,
            "task_id": task_id,
            "worker_id": worker_id,
        }
    )


class TrustEngine:
    """Computes reputation updates while resisting Sybil, collusion, and wash trading."""

    def __init__(
        self,
        store: SQLiteStore,
        ledger: AuditLedger,
        cfg: TrustConfig,
        hub_priv_key_b64: str,
        hub_pub_key_b64: str,
    ) -> None:
        self._store = store
        self._ledger = ledger
        self._cfg = cfg
        self._hub_priv = hub_priv_key_b64
        self._hub_pub = hub_pub_key_b64

    def issue_receipt(
        self,
        *,
        task_id: str,
        requester_id: str,
        worker_id: str,
        outcome: str,
        artifact_sha256: str,
    ) -> TaskReceipt:
        receipt_id = f"rcpt-{uuid.uuid4().hex[:12]}"
        ts = now_ms()
        msg = _receipt_signing_bytes(
            receipt_id=receipt_id,
            task_id=task_id,
            requester_id=requester_id,
            worker_id=worker_id,
            outcome=outcome,
            artifact_sha256=artifact_sha256,
            issued_at_ms=ts,
        )
        sig = sign_bytes(msg, self._hub_priv)
        receipt = TaskReceipt(
            receipt_id=receipt_id,
            task_id=task_id,
            requester_id=requester_id,
            worker_id=worker_id,
            outcome=outcome,
            artifact_sha256=artifact_sha256,
            issued_at_ms=ts,
            hub_signature_b64=sig,
        )
        self._store.save_receipt(receipt)
        return receipt

    def verify_receipt(self, receipt: TaskReceipt) -> bool:
        msg = _receipt_signing_bytes(
            receipt_id=receipt.receipt_id,
            task_id=receipt.task_id,
            requester_id=receipt.requester_id,
            worker_id=receipt.worker_id,
            outcome=receipt.outcome,
            artifact_sha256=receipt.artifact_sha256,
            issued_at_ms=receipt.issued_at_ms,
        )
        return verify_bytes(msg, receipt.hub_signature_b64, self._hub_pub)

    def record_verified_outcome(
        self,
        *,
        agent: AgentProfile,
        passed: bool,
        quality_score: float,
        reason: str,
        evidence_hash: str,
        actor_id: str,
    ) -> TrustUpdateResult:
        """Apply direct outcome-based trust reward (slow climb) or slash (fast fall)."""
        score_before = agent.trust_score
        tier_before = agent.tier
        status_before = agent.status

        if passed:
            # Diminishing returns as score approaches 100
            headroom = (self._cfg.max_score - score_before) / self._cfg.max_score
            delta = round(self._cfg.max_positive_delta * (0.4 + 0.6 * quality_score) * max(0.35, headroom), 2)
            agent.completed_tasks += 1
            violation_reason = None
            decision = AuditDecision.ALLOW
        else:
            delta = -round(self._cfg.bad_work_slash, 2)
            agent.failed_tasks += 1
            violation_reason = reason
            decision = AuditDecision.SLASH

        new_score = score_before + delta
        agent, revoked = apply_tier_circuit_breaker(
            agent, new_score, self._cfg, violation_reason=violation_reason
        )
        agent.updated_at_ms = now_ms()
        self._store.upsert_agent(agent)
        self._store.add_trust_point(
            TrustPoint(
                ts_ms=agent.updated_at_ms,
                agent_id=agent.agent_id,
                agent_name=agent.name,
                trust_score=agent.trust_score,
                tier=agent.tier,
                event="task_verified" if passed else "bad_work_slash",
            )
        )

        detail = reason
        if revoked:
            detail += f" | Circuit breaker revoked permissions: {', '.join(revoked)}."
        if agent.tier != tier_before:
            detail += f" | Tier transition: {tier_before.value} -> {agent.tier.value}."

        self._ledger.record(
            actor_id=actor_id,
            target_id=agent.agent_id,
            action="trust.outcome_update",
            decision=decision,
            reason=detail,
            evidence_hash=evidence_hash,
            trust_before=score_before,
            trust_after=agent.trust_score,
            tier_before=tier_before.value,
            tier_after=agent.tier.value,
            metadata={"passed": passed, "quality_score": quality_score, "revoked_permissions": revoked},
        )
        return TrustUpdateResult(
            accepted=True,
            reason=detail,
            flags=["BAD_WORK_SLASH"] if not passed else [],
            effective_weight=1.0,
            score_before=score_before,
            score_after=agent.trust_score,
            delta=round(agent.trust_score - score_before, 2),
            tier_before=tier_before,
            tier_after=agent.tier,
            status_before=status_before,
            status_after=agent.status,
            revoked_permissions=revoked,
        )

    def submit_review(
        self,
        submission: ReviewSubmission,
        reviewer: AgentProfile,
        reviewee: AgentProfile,
    ) -> TrustUpdateResult:
        """Evaluate a peer review through 5 layered anti-gaming defenses."""
        ts = now_ms()
        score_before = reviewee.trust_score
        tier_before = reviewee.tier
        status_before = reviewee.status
        flags: list[str] = []

        def reject(code: str, msg: str) -> TrustUpdateResult:
            self._ledger.record(
                actor_id=reviewer.agent_id,
                target_id=reviewee.agent_id,
                action="review.submit",
                decision=AuditDecision.DENY,
                reason=msg,
                trust_before=score_before,
                trust_after=score_before,
                tier_before=tier_before.value,
                tier_after=tier_before.value,
                metadata={"flag": code, "task_id": submission.task_id, "rating": submission.rating},
            )
            return TrustUpdateResult(
                accepted=False,
                reason=msg,
                flags=[code],
                effective_weight=0.0,
                score_before=score_before,
                score_after=score_before,
                delta=0.0,
                tier_before=tier_before,
                tier_after=tier_before,
                status_before=status_before,
                status_after=status_before,
            )

        # Defense 1: Signed Task-Receipt Gate (no drive-by reviews)
        if submission.receipt is None:
            return reject(
                "MISSING_RECEIPT",
                "Review blocked: no Hub-signed TaskReceipt attached (unsolicited reviews are disallowed).",
            )
        rcpt = submission.receipt
        if not self.verify_receipt(rcpt):
            return reject(
                "INVALID_RECEIPT_SIG",
                "Review blocked: TaskReceipt failed Hub Ed25519 signature verification.",
            )
        if (
            rcpt.task_id != submission.task_id
            or rcpt.requester_id != reviewer.agent_id
            or rcpt.worker_id != reviewee.agent_id
        ):
            return reject(
                "RECEIPT_MISMATCH",
                "Review blocked: TaskReceipt does not match (reviewer, reviewee, task_id).",
            )

        # Defense 1b: Duplicate review for the same task
        if self._store.has_review_for_task(reviewer.agent_id, submission.task_id):
            return reject("DUPLICATE_TASK_REVIEW", "Review blocked: reviewer already rated this task.")

        # Defense 2a: Self-review or same-owner self-dealing block
        if reviewer.agent_id == reviewee.agent_id:
            return reject("SELF_REVIEW", "Review blocked: agents cannot review themselves.")
        if reviewer.owner_id == reviewee.owner_id:
            return reject(
                "SAME_OWNER_BLOCK",
                f"Review blocked: reviewer and reviewee share owner '{reviewer.owner_id}' (Sybil self-dealing).",
            )

        # Defense 2b: Owner-cluster collapse (multiple sockpuppets under same owner)
        if self._store.has_owner_reviewed_recently(
            reviewer.owner_id,
            reviewee.agent_id,
            ts - self._cfg.pairwise_cooldown_ms,
        ):
            return reject(
                "OWNER_CLUSTER_CAP",
                f"Review blocked: owner cluster '{reviewer.owner_id}' already submitted a counted vote within cooldown window.",
            )

        # Defense 3: Reviewer trust weighting + cold-start maturity damping
        weight = max(0.1, reviewer.trust_score / 100.0)
        if reviewer.completed_tasks < self._cfg.cold_start_task_threshold:
            weight *= self._cfg.cold_start_review_weight
            flags.append("COLD_START_DAMPED")

        # Defense 4: Reciprocal collusion damping (A <-> B wash trading)
        if self._store.has_reverse_review_recently(
            reviewer.agent_id,
            reviewee.agent_id,
            ts - self._cfg.reciprocal_window_ms,
        ):
            weight *= self._cfg.reciprocal_damping
            flags.append("COLLUSION_SUSPECT")

        # Defense 5: Burst velocity damping
        recent_count = self._store.count_recent_reviews_for(
            reviewee.agent_id, ts - self._cfg.burst_window_ms
        )
        if recent_count >= self._cfg.burst_review_limit:
            weight *= 0.25
            flags.append("VELOCITY_BURST")

        # Map rating 1..5 to raw delta [-4.0 .. +4.0], neutral at 3.0
        raw_delta = (submission.rating - 3.0) * 2.0
        effective_delta = round(raw_delta * weight, 2)

        # Prevent brand-new reviewees from rocketing past the cold-start cap via peer reviews
        target_score = score_before + effective_delta
        if (
            effective_delta > 0
            and reviewee.completed_tasks < self._cfg.cold_start_task_threshold
            and target_score > self._cfg.cold_start_score_cap
        ):
            target_score = max(score_before, self._cfg.cold_start_score_cap)
            flags.append("COLD_START_CAP")

        reviewee, revoked = apply_tier_circuit_breaker(reviewee, target_score, self._cfg)
        reviewee.updated_at_ms = ts
        self._store.upsert_agent(reviewee)
        self._store.save_review(
            reviewer_id=reviewer.agent_id,
            reviewer_owner_id=reviewer.owner_id,
            reviewee_id=reviewee.agent_id,
            task_id=submission.task_id,
            rating=submission.rating,
            effective_weight=round(weight, 4),
            flags=flags,
            comment=submission.comment,
            created_at_ms=ts,
        )
        actual_delta = round(reviewee.trust_score - score_before, 2)
        self._store.add_trust_point(
            TrustPoint(
                ts_ms=ts,
                agent_id=reviewee.agent_id,
                agent_name=reviewee.name,
                trust_score=reviewee.trust_score,
                tier=reviewee.tier,
                event="peer_review" if not flags else f"peer_review:{flags[0].lower()}",
            )
        )

        decision = AuditDecision.ESCALATE if "COLLUSION_SUSPECT" in flags or "VELOCITY_BURST" in flags else AuditDecision.ALLOW
        flag_str = f" [flags: {', '.join(flags)}]" if flags else ""
        reason = (
            f"Accepted rating {submission.rating:.1f}/5 from {reviewer.name} "
            f"(owner={reviewer.owner_id}) with effective weight {weight:.3f} -> "
            f"delta {actual_delta:+.2f}{flag_str}."
        )
        self._ledger.record(
            actor_id=reviewer.agent_id,
            target_id=reviewee.agent_id,
            action="review.submit",
            decision=decision,
            reason=reason,
            evidence_hash=rcpt.artifact_sha256,
            trust_before=score_before,
            trust_after=reviewee.trust_score,
            tier_before=tier_before.value,
            tier_after=reviewee.tier.value,
            metadata={"rating": submission.rating, "weight": round(weight, 4), "flags": flags},
        )
        return TrustUpdateResult(
            accepted=True,
            reason=reason,
            flags=flags,
            effective_weight=round(weight, 4),
            score_before=score_before,
            score_after=reviewee.trust_score,
            delta=actual_delta,
            tier_before=tier_before,
            tier_after=reviewee.tier,
            status_before=status_before,
            status_after=reviewee.status,
            revoked_permissions=revoked,
        )

    def penalize_security_violation(
        self,
        *,
        attacker: AgentProfile,
        action: str,
        reason: str,
        evidence_hash: str | None = None,
    ) -> TrustUpdateResult:
        score_before = attacker.trust_score
        tier_before = attacker.tier
        status_before = attacker.status
        attacker, revoked = apply_tier_circuit_breaker(
            attacker,
            score_before - self._cfg.impersonation_slash,
            self._cfg,
            violation_reason=reason,
        )
        attacker.updated_at_ms = now_ms()
        self._store.upsert_agent(attacker)
        self._store.add_trust_point(
            TrustPoint(
                ts_ms=attacker.updated_at_ms,
                agent_id=attacker.agent_id,
                agent_name=attacker.name,
                trust_score=attacker.trust_score,
                tier=attacker.tier,
                event="security_violation",
            )
        )
        self._ledger.record(
            actor_id=attacker.agent_id,
            target_id=attacker.agent_id,
            action=action,
            decision=AuditDecision.SLASH,
            reason=reason,
            evidence_hash=evidence_hash,
            trust_before=score_before,
            trust_after=attacker.trust_score,
            tier_before=tier_before.value,
            tier_after=attacker.tier.value,
            metadata={"revoked_permissions": revoked},
        )
        return TrustUpdateResult(
            accepted=True,
            reason=reason,
            flags=["SECURITY_VIOLATION"],
            effective_weight=1.0,
            score_before=score_before,
            score_after=attacker.trust_score,
            delta=round(attacker.trust_score - score_before, 2),
            tier_before=tier_before,
            tier_after=attacker.tier,
            status_before=status_before,
            status_after=attacker.status,
            revoked_permissions=revoked,
        )
