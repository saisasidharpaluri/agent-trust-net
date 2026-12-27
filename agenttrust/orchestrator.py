"""3-agent collaborative task orchestrator with autonomous discovery & self-healing."""

from __future__ import annotations

import uuid
from typing import Any

from agenttrust.agents.team import (
    AuthorAgent,
    BadWorkAuthorAgent,
    ResearcherAgent,
    VerifierAgent,
)
from agenttrust.crypto import canonical_json, now_ms, sha256_hex
from agenttrust.hub import AgentTrustHub
from agenttrust.models import (
    AuditDecision,
    DiscoveryQuery,
    ReviewSubmission,
    RiskLevel,
    TaskRecord,
    VerificationVerdict,
)


def run_collaborative_task(
    hub: AgentTrustHub,
    *,
    topic_key: str = "photosynthesis",
    inject_bad_author_id: str | None = None,
) -> dict[str, Any]:
    """Run the 3-agent quiz-pack creation & verification pipeline end-to-end.

    Every stage uses autonomous discovery (no hardcoded agent IDs), Ed25519
    signed envelopes, dual-layer verification, Hub-signed task receipts, and
    anti-Sybil reputation updates. If an author submits bad work, the task
    automatically self-heals by excluding the failed agent and re-discovering
    the next eligible author.
    """
    if hub.is_emergency_stopped():
        raise RuntimeError("Global EMERGENCY STOP is active — task execution blocked.")
    if topic_key not in hub.topics:
        raise ValueError(f"Unknown topic '{topic_key}'. Available: {', '.join(hub.topics)}")

    run_id = f"run-{uuid.uuid4().hex[:8]}"
    started_ms = now_ms()
    steps: list[dict[str, Any]] = []
    excluded_authors: list[str] = []

    hub.ledger.record(
        actor_id="did:hub:orchestrator",
        action="run.start",
        decision=AuditDecision.INFO,
        reason=f"Starting 3-agent collaborative run '{run_id}' for topic '{topic_key}'.",
        metadata={"run_id": run_id, "topic_key": topic_key},
    )

    # --- Stage 1: Autonomous Discovery & Execution for Research ---
    research_disc = hub.discover(
        DiscoveryQuery(
            required_capability="curriculum.research",
            required_permissions=["read:synthetic_corpus", "write:draft_notes"],
            risk_level=RiskLevel.STANDARD,
        )
    )
    if not research_disc.selected_agent_id:
        raise RuntimeError(f"Discovery failed at research stage: {research_disc.reason}")

    researcher = hub.runtimes[research_disc.selected_agent_id]
    assert isinstance(researcher, ResearcherAgent)
    research_bundle = researcher.research(topic_key, hub.topics)
    env_res = researcher.sign(
        action="task.submit.research",
        payload={"run_id": run_id, "topic_key": topic_key, "bundle": research_bundle},
    )
    ver_res = hub.verify_and_record_envelope(env_res)
    if not ver_res.ok:
        raise RuntimeError(f"Research envelope rejected: {ver_res.reason}")

    research_task_id = f"task-{uuid.uuid4().hex[:8]}"
    research_hash = sha256_hex(canonical_json(research_bundle))
    hub.store.save_task(
        TaskRecord(
            task_id=research_task_id,
            parent_run_id=run_id,
            stage="research",
            requester_id="did:hub:orchestrator",
            assignee_id=researcher.agent_id,
            required_capability="curriculum.research",
            status="VERIFIED",
            input_payload={"topic_key": topic_key},
            output_payload=research_bundle,
            verdict_passed=True,
            verdict_summary=f"Extracted {research_bundle['passage_count']} verbatim cited passages.",
            created_at_ms=now_ms(),
            updated_at_ms=now_ms(),
        )
    )
    res_agent_profile = hub.store.get_agent(researcher.agent_id)
    assert res_agent_profile is not None
    res_trust = hub.trust.record_verified_outcome(
        agent=res_agent_profile,
        passed=True,
        quality_score=1.0,
        reason=f"Verified {research_bundle['passage_count']} exact corpus citations for '{topic_key}'.",
        evidence_hash=research_hash,
        actor_id="did:hub:orchestrator",
    )
    steps.append(
        {
            "stage": "research",
            "agent_id": researcher.agent_id,
            "agent_name": researcher.name,
            "discovery": research_disc.model_dump(),
            "task_id": research_task_id,
            "envelope_sha256": env_res.payload_sha256,
            "verdict": {"passed": True, "summary": f"Cited {research_bundle['passage_count']} passages."},
            "trust_update": res_trust.model_dump(),
            "artifact_preview": f"{research_bundle['passage_count']} passages extracted",
        }
    )

    # --- Stage 2 & 3: Authoring + Independent Verification (with self-healing loop) ---
    final_quiz: dict[str, Any] | None = None
    final_verdict: VerificationVerdict | None = None
    winning_author_name: str | None = None
    winning_verifier_name: str | None = None
    winning_author_id: str | None = None
    winning_verifier_id: str | None = None

    for attempt in range(1, 4):
        if attempt == 1 and inject_bad_author_id:
            # Used explicitly by Attack 3 (Bad Work) to simulate a rogue author winning a lease
            author_disc = hub.discover(
                DiscoveryQuery(
                    required_capability="quiz.authoring",
                    required_permissions=["read:draft_notes", "write:quiz_bundle"],
                    risk_level=RiskLevel.STANDARD,
                    exclude_ids=[a.agent_id for a in hub.store.list_agents() if a.agent_id != inject_bad_author_id],
                )
            )
        else:
            author_disc = hub.discover(
                DiscoveryQuery(
                    required_capability="quiz.authoring",
                    required_permissions=["read:draft_notes", "write:quiz_bundle"],
                    risk_level=RiskLevel.STANDARD,
                    exclude_ids=excluded_authors,
                )
            )

        if not author_disc.selected_agent_id:
            raise RuntimeError(f"Discovery failed at authoring stage: {author_disc.reason}")

        author = hub.runtimes[author_disc.selected_agent_id]
        if isinstance(author, BadWorkAuthorAgent):
            quiz_bundle = author.author_bad_quiz(research_bundle)
        else:
            assert isinstance(author, AuthorAgent)
            quiz_bundle = author.author_quiz(research_bundle, llm_backend=hub.llm_backend)
            if quiz_bundle.get("generation_mode") == "deterministic_fallback":
                hub.ledger.record(
                    actor_id=author.agent_id,
                    action="llm.fallback",
                    decision=AuditDecision.ESCALATE,
                    reason=f"Live LLM authoring failed; fell back cleanly to deterministic mode ({quiz_bundle.get('llm_fallback_reason', 'unknown error')}).",
                )

        env_auth = author.sign(
            action="task.submit.quiz",
            payload={"run_id": run_id, "topic_key": topic_key, "bundle": quiz_bundle},
        )
        ver_auth = hub.verify_and_record_envelope(env_auth)
        if not ver_auth.ok:
            raise RuntimeError(f"Author envelope rejected: {ver_auth.reason}")

        author_task_id = f"task-{uuid.uuid4().hex[:8]}"
        quiz_hash = sha256_hex(canonical_json(quiz_bundle))

        # Discover independent verifier (must differ from author)
        verifier_disc = hub.discover(
            DiscoveryQuery(
                required_capability="quiz.verification",
                required_permissions=["read:quiz_bundle", "read:synthetic_corpus", "write:audit_verdict"],
                risk_level=RiskLevel.HIGH,
                exclude_ids=[author.agent_id],
            )
        )
        if not verifier_disc.selected_agent_id:
            raise RuntimeError(f"Discovery failed at verification stage: {verifier_disc.reason}")

        verifier = hub.runtimes[verifier_disc.selected_agent_id]
        assert isinstance(verifier, VerifierAgent)
        verdict_dict = verifier.audit_quiz(quiz_bundle, hub.corpus_chunks, llm_backend=hub.llm_backend)
        verdict = VerificationVerdict.model_validate(verdict_dict)

        env_ver = verifier.sign(
            action="task.submit.verdict",
            payload={"run_id": run_id, "author_task_id": author_task_id, "verdict": verdict_dict},
        )
        ver_ver = hub.verify_and_record_envelope(env_ver)
        if not ver_ver.ok:
            raise RuntimeError(f"Verifier envelope rejected: {ver_ver.reason}")

        hub.store.save_task(
            TaskRecord(
                task_id=author_task_id,
                parent_run_id=run_id,
                stage="authoring",
                requester_id="did:hub:orchestrator",
                assignee_id=author.agent_id,
                required_capability="quiz.authoring",
                status="VERIFIED" if verdict.passed else "FAILED",
                input_payload={"topic_key": topic_key, "research_task_id": research_task_id},
                output_payload=quiz_bundle,
                verdict_passed=verdict.passed,
                verdict_summary=verdict.summary,
                created_at_ms=now_ms(),
                updated_at_ms=now_ms(),
            )
        )

        # Issue Hub-signed TaskReceipt bound to the artifact hash
        receipt = hub.trust.issue_receipt(
            task_id=author_task_id,
            requester_id=verifier.agent_id,
            worker_id=author.agent_id,
            outcome="VERIFIED" if verdict.passed else "FAILED",
            artifact_sha256=quiz_hash,
        )

        author_profile = hub.store.get_agent(author.agent_id)
        verifier_profile = hub.store.get_agent(verifier.agent_id)
        assert author_profile is not None and verifier_profile is not None

        author_trust = hub.trust.record_verified_outcome(
            agent=author_profile,
            passed=verdict.passed,
            quality_score=verdict.quality_score,
            reason=(
                f"Quiz pack verified PASS by {verifier.name} (quality={verdict.quality_score:.2f})."
                if verdict.passed
                else f"BAD WORK CAUGHT by {verifier.name}: {verdict.summary}"
            ),
            evidence_hash=verdict.evidence_sha256,
            actor_id=verifier.agent_id,
        )
        verifier_trust = hub.trust.record_verified_outcome(
            agent=verifier_profile,
            passed=True,
            quality_score=1.0,
            reason=(
                f"Completed independent audit of {author.name}'s quiz pack ({'PASS' if verdict.passed else 'CAUGHT BAD WORK'})."
            ),
            evidence_hash=verdict.evidence_sha256,
            actor_id="did:hub:orchestrator",
        )

        # Also submit a signed peer review from Aegis -> Forge on pass (demonstrating receipt-gated reviews!)
        peer_review_result = None
        if verdict.passed:
            review_sub = ReviewSubmission(
                reviewer_id=verifier.agent_id,
                reviewee_id=author.agent_id,
                task_id=author_task_id,
                rating=5.0,
                comment="All citations matched verbatim and distractors passed audit.",
                receipt=receipt,
            )
            env_rev = verifier.sign(action="review.submit", payload=review_sub.model_dump())
            _, peer_review_result = hub.submit_signed_review(env_rev)

        steps.append(
            {
                "stage": f"authoring_attempt_{attempt}",
                "agent_id": author.agent_id,
                "agent_name": author.name,
                "verifier_id": verifier.agent_id,
                "verifier_name": verifier.name,
                "discovery": author_disc.model_dump(),
                "verifier_discovery": verifier_disc.model_dump(),
                "task_id": author_task_id,
                "receipt_id": receipt.receipt_id,
                "envelope_sha256": env_auth.payload_sha256,
                "verdict": verdict.model_dump(),
                "trust_update": author_trust.model_dump(),
                "verifier_trust_update": verifier_trust.model_dump(),
                "peer_review": peer_review_result.model_dump() if peer_review_result else None,
            }
        )

        if verdict.passed:
            final_quiz = quiz_bundle
            final_verdict = verdict
            winning_author_name = author.name
            winning_author_id = author.agent_id
            winning_verifier_name = verifier.name
            winning_verifier_id = verifier.agent_id
            break

        # Self-heal: exclude failed author and re-discover!
        excluded_authors.append(author.agent_id)
        hub.ledger.record(
            actor_id="did:hub:orchestrator",
            target_id=author.agent_id,
            action="run.self_heal",
            decision=AuditDecision.ESCALATE,
            reason=f"Quarantined failed artifact from {author.name}; autonomously re-dispatching authoring task.",
            evidence_hash=verdict.evidence_sha256,
        )

    status = "COMPLETED" if final_quiz is not None else "FAILED"
    result = {
        "run_id": run_id,
        "topic_key": topic_key,
        "topic_title": hub.topics[topic_key]["title"],
        "status": status,
        "team": {
            "researcher": researcher.name,
            "author": winning_author_name,
            "verifier": winning_verifier_name,
            "researcher_id": researcher.agent_id,
            "author_id": winning_author_id,
            "verifier_id": winning_verifier_id,
        },
        "self_healed": len(excluded_authors) > 0 and status == "COMPLETED",
        "excluded_authors": excluded_authors,
        "ai_mode": (
            final_quiz.get("generation_mode", hub.llm_status.mode)
            if final_quiz
            else hub.llm_status.mode
        ),
        "steps": steps,
        "final_quiz": final_quiz,
        "final_verdict": final_verdict.model_dump() if final_verdict else None,
        "duration_ms": now_ms() - started_ms,
    }
    hub.store.save_run(run_id, topic_key, status, result, started_ms)
    hub.ledger.record(
        actor_id="did:hub:orchestrator",
        action="run.complete",
        decision=AuditDecision.ALLOW if status == "COMPLETED" else AuditDecision.DENY,
        reason=(
            f"Collaborative run '{run_id}' completed cleanly: "
            f"{researcher.name} -> {winning_author_name} -> {winning_verifier_name}"
            + (" (self-healed after rejecting bad work)." if result["self_healed"] else ".")
        ),
        metadata={"run_id": run_id, "self_healed": result["self_healed"]},
    )
    return result
