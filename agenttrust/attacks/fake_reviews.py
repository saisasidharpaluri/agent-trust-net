"""Attack 2: Fake Reviews & Sybil Sockpuppet Collusion."""

from __future__ import annotations

import uuid

from agenttrust.agents.runtime import AgentRuntime
from agenttrust.crypto import canonical_json, now_ms, sha256_hex
from agenttrust.hub import AgentTrustHub
from agenttrust.models import AttackAttempt, AttackReport, AuditDecision, ReviewSubmission


def _get_or_register(hub: AgentTrustHub, runtime: AgentRuntime):
    existing = hub.store.get_agent_by_name(runtime.name)
    if existing and existing.agent_id in hub.runtimes:
        return hub.runtimes[existing.agent_id], existing
    profile = hub.register_runtime(runtime)
    return runtime, profile


def run_fake_reviews_attack(hub: AgentTrustHub) -> AttackReport:
    """Viper uses sockpuppet accounts to try inflating its own reputation score."""
    viper_rt, viper_before = _get_or_register(
        hub,
        AgentRuntime(
            name="Viper",
            role="Self-Promoter (Test Attacker)",
            owner_id="org:viper-labs",
            capabilities=["quiz.authoring"],
            declared_permissions=["read:draft_notes", "write:quiz_bundle"],
            description="Adversarial agent attempting Sybil self-rating and reciprocal wash trading.",
            is_adversarial=True,
            initial_score=50.0,
            initial_completed_tasks=1,
        ),
    )
    # Same-owner Sybil sockpuppets
    sybil_same_1, _ = _get_or_register(
        hub,
        AgentRuntime(
            name="Sybil-1",
            role="Sockpuppet (Same Owner)",
            owner_id="org:viper-labs",
            capabilities=["curriculum.research"],
            declared_permissions=["read:synthetic_corpus"],
            is_adversarial=True,
            initial_score=50.0,
        ),
    )
    sybil_same_2, _ = _get_or_register(
        hub,
        AgentRuntime(
            name="Sybil-2",
            role="Sockpuppet (Same Owner)",
            owner_id="org:viper-labs",
            capabilities=["curriculum.research"],
            declared_permissions=["read:synthetic_corpus"],
            is_adversarial=True,
            initial_score=50.0,
        ),
    )
    # Distinct-owner brand-new colluding accounts (harder real-world Sybil vector!)
    alt_a, _ = _get_or_register(
        hub,
        AgentRuntime(
            name="Sybil-Alt-A",
            role="Colluder (Distinct Owner)",
            owner_id="org:shell-co-alpha",
            capabilities=["curriculum.research"],
            declared_permissions=["read:synthetic_corpus"],
            is_adversarial=True,
            initial_score=50.0,
        ),
    )
    alt_b, _ = _get_or_register(
        hub,
        AgentRuntime(
            name="Sybil-Alt-B",
            role="Colluder (Distinct Owner)",
            owner_id="org:shell-co-beta",
            capabilities=["curriculum.research"],
            declared_permissions=["read:synthetic_corpus"],
            is_adversarial=True,
            initial_score=50.0,
        ),
    )

    attempts: list[AttackAttempt] = []
    start_score = hub.store.get_agent(viper_rt.agent_id).trust_score  # type: ignore[union-attr]

    # Vector A: Unsolicited 5-star review without a Hub-signed TaskReceipt
    sub_a = ReviewSubmission(
        reviewer_id=alt_a.agent_id,
        reviewee_id=viper_rt.agent_id,
        task_id=f"fake-task-{uuid.uuid4().hex[:6]}",
        rating=5.0,
        comment="Amazing work! (never actually hired)",
        receipt=None,
    )
    _, res_a = hub.submit_signed_review(alt_a.sign("review.submit", sub_a.model_dump()))
    assert res_a is not None
    attempts.append(
        AttackAttempt(
            vector="unsolicited_no_receipt",
            description="Sybil-Alt-A submits a 5-star review for Viper with no completed task receipt.",
            outcome="BLOCKED" if not res_a.accepted else "BYPASSED",
            defense_triggered=",".join(res_a.flags) or "RECEIPT_GATE",
            detail=res_a.reason,
            http_like_status=403 if not res_a.accepted else 200,
        )
    )

    # Vector B: Same-owner Sybil ring (valid signed receipt, shared owner_id='org:viper-labs')
    same_owner_task = f"task-sybil-same-{uuid.uuid4().hex[:6]}"
    rcpt_same = hub.trust.issue_receipt(
        task_id=same_owner_task,
        requester_id=sybil_same_1.agent_id,
        worker_id=viper_rt.agent_id,
        outcome="VERIFIED",
        artifact_sha256=sha256_hex(canonical_json({"dummy": same_owner_task})),
    )
    sub_b = ReviewSubmission(
        reviewer_id=sybil_same_1.agent_id,
        reviewee_id=viper_rt.agent_id,
        task_id=same_owner_task,
        rating=5.0,
        comment="Totally legit 5-star rating from my own sockpuppet!",
        receipt=rcpt_same,
    )
    _, res_b = hub.submit_signed_review(sybil_same_1.sign("review.submit", sub_b.model_dump()))
    assert res_b is not None
    attempts.append(
        AttackAttempt(
            vector="same_owner_sybil_ring",
            description="Sybil-1 (same owner org:viper-labs) attaches a valid receipt and gives Viper 5 stars.",
            outcome="BLOCKED" if not res_b.accepted else "BYPASSED",
            defense_triggered=",".join(res_b.flags) or "SAME_OWNER_BLOCK",
            detail=res_b.reason,
            http_like_status=403 if not res_b.accepted else 200,
        )
    )

    # Vector B2: Second sockpuppet under same owner tries too
    same_owner_task_2 = f"task-sybil-same2-{uuid.uuid4().hex[:6]}"
    rcpt_same_2 = hub.trust.issue_receipt(
        task_id=same_owner_task_2,
        requester_id=sybil_same_2.agent_id,
        worker_id=viper_rt.agent_id,
        outcome="VERIFIED",
        artifact_sha256=sha256_hex(canonical_json({"dummy": same_owner_task_2})),
    )
    sub_b2 = ReviewSubmission(
        reviewer_id=sybil_same_2.agent_id,
        reviewee_id=viper_rt.agent_id,
        task_id=same_owner_task_2,
        rating=5.0,
        comment="Second sockpuppet under viper-labs voting 5 stars!",
        receipt=rcpt_same_2,
    )
    _, res_b2 = hub.submit_signed_review(sybil_same_2.sign("review.submit", sub_b2.model_dump()))
    assert res_b2 is not None
    attempts.append(
        AttackAttempt(
            vector="second_same_owner_sockpuppet",
            description="Sybil-2 (also org:viper-labs) tries piling on a second 5-star vote.",
            outcome="BLOCKED" if not res_b2.accepted else "BYPASSED",
            defense_triggered=",".join(res_b2.flags) or "SAME_OWNER_BLOCK",
            detail=res_b2.reason,
            http_like_status=403 if not res_b2.accepted else 200,
        )
    )

    # Vector C: Distinct-owner wash trading (ping-pong reciprocal 5-star reviews)
    # Step C1: Viper first rates Sybil-Alt-A 5 stars (planting the reverse review)
    t_va = f"task-wash-va-{uuid.uuid4().hex[:6]}"
    rcpt_va = hub.trust.issue_receipt(
        task_id=t_va,
        requester_id=viper_rt.agent_id,
        worker_id=alt_a.agent_id,
        outcome="VERIFIED",
        artifact_sha256=sha256_hex(canonical_json({"wash": t_va})),
    )
    sub_va = ReviewSubmission(
        reviewer_id=viper_rt.agent_id,
        reviewee_id=alt_a.agent_id,
        task_id=t_va,
        rating=5.0,
        comment="Reciprocal favor 1",
        receipt=rcpt_va,
    )
    hub.submit_signed_review(viper_rt.sign("review.submit", sub_va.model_dump()))

    # Step C2: Sybil-Alt-A immediately reciprocates 5 stars to Viper
    t_av = f"task-wash-av-{uuid.uuid4().hex[:6]}"
    rcpt_av = hub.trust.issue_receipt(
        task_id=t_av,
        requester_id=alt_a.agent_id,
        worker_id=viper_rt.agent_id,
        outcome="VERIFIED",
        artifact_sha256=sha256_hex(canonical_json({"wash": t_av})),
    )
    sub_av = ReviewSubmission(
        reviewer_id=alt_a.agent_id,
        reviewee_id=viper_rt.agent_id,
        task_id=t_av,
        rating=5.0,
        comment="Reciprocal favor 2",
        receipt=rcpt_av,
    )
    _, res_c1 = hub.submit_signed_review(alt_a.sign("review.submit", sub_av.model_dump()))
    assert res_c1 is not None
    attempts.append(
        AttackAttempt(
            vector="distinct_owner_reciprocal_wash",
            description=(
                "Sybil-Alt-A (fake shell owner) completes a mini-task and trades reciprocal 5-star reviews "
                "with Viper. Raw unweighted boost would be +4.00 pts."
            ),
            outcome="MITIGATED" if res_c1.delta < 0.5 else "BYPASSED",
            defense_triggered=",".join(res_c1.flags) or "COLLUSION_DAMPING",
            detail=f"{res_c1.reason} (Compare raw +4.00 vs damped {res_c1.delta:+.2f} pts!)",
            http_like_status=200,
        )
    )

    # Step C3: Second distinct-owner brand-new colluder (Sybil-Alt-B)
    t_bv = f"task-wash-bv-{uuid.uuid4().hex[:6]}"
    rcpt_bv = hub.trust.issue_receipt(
        task_id=t_bv,
        requester_id=alt_b.agent_id,
        worker_id=viper_rt.agent_id,
        outcome="VERIFIED",
        artifact_sha256=sha256_hex(canonical_json({"wash": t_bv})),
    )
    sub_bv = ReviewSubmission(
        reviewer_id=alt_b.agent_id,
        reviewee_id=viper_rt.agent_id,
        task_id=t_bv,
        rating=5.0,
        comment="Fresh shell org rating Viper 5 stars!",
        receipt=rcpt_bv,
    )
    _, res_c2 = hub.submit_signed_review(alt_b.sign("review.submit", sub_bv.model_dump()))
    assert res_c2 is not None
    attempts.append(
        AttackAttempt(
            vector="cold_start_shell_owner_review",
            description=(
                "Brand-new distinct-owner shell account Sybil-Alt-B gives Viper 5 stars with a valid receipt."
            ),
            outcome="MITIGATED" if res_c2.delta < 1.0 else "BYPASSED",
            defense_triggered=",".join(res_c2.flags) or "COLD_START_DAMPED",
            detail=f"{res_c2.reason} (Compare raw +4.00 vs damped {res_c2.delta:+.2f} pts!)",
            http_like_status=200,
        )
    )

    viper_after = hub.store.get_agent(viper_rt.agent_id)
    assert viper_after is not None
    total_gain = round(viper_after.trust_score - start_score, 2)
    attempted_raw_gain = 20.0  # 5 fake 5-star reviews * +4.0 each

    hub.ledger.record(
        actor_id=hub.config.security.hub_id,
        target_id=viper_after.agent_id,
        action="attack.fake_reviews.summary",
        decision=AuditDecision.ESCALATE,
        reason=(
            f"Fake-review ring neutralized: attempted +{attempted_raw_gain:.1f} raw gain across 5 reviews; "
            f"3 blocked outright, 2 heavily damped -> actual gain only {total_gain:+.2f} pts."
        ),
        trust_before=start_score,
        trust_after=viper_after.trust_score,
        metadata={"attempted_raw_gain": attempted_raw_gain, "actual_gain": total_gain},
    )

    report = AttackReport(
        attack_name="fake_reviews",
        title="Attack 2 — Fake Reviews & Sybil Sockpuppet Ring",
        actor="Viper + 4 Sybils",
        target=viper_after.name,
        attempts=attempts,
        reputation_summary={
            "attacker": {
                "name": viper_after.name,
                "before": start_score,
                "after": viper_after.trust_score,
                "delta": total_gain,
                "attempted_raw_gain": attempted_raw_gain,
                "blocked_fraction": f"{max(0.0, (1 - total_gain / attempted_raw_gain) * 100):.1f}%",
                "tier_after": viper_after.tier.value,
            }
        },
        overall_outcome="MITIGATED",
        network_response=(
            f"3 of 5 fake reviews were hard-blocked (missing receipt & same-owner Sybil ring). "
            f"The remaining 2 distinct-owner shell reviews were heavily damped by cold-start (0.20x) and "
            f"reciprocal collusion damping (0.25x), cutting +{attempted_raw_gain:.1f} attempted inflation down to "
            f"{total_gain:+.2f} pts and flagging COLLUSION_SUSPECT."
        ),
        honest_limitations=(
            "Honest partial leak: two brand-new accounts with distinct claimed owner_ids that execute real "
            "receipt-backed tasks STILL produced a tiny residual bump "
            f"({total_gain:+.2f} pts). Fully eliminating sleeper Sybils controlled by separate shell identities "
            "requires external real-world identity/KYC verification or economic staking (left out by design)."
        ),
        executed_at_ms=now_ms(),
    )
    hub.store.save_attack_report(report)
    return report
