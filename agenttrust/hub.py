"""Core AgentTrust hub coordinating identity, human control, discovery, trust, and ledger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agenttrust.agents.runtime import AgentRuntime
from agenttrust.agents.team import (
    AuthorAgent,
    ResearcherAgent,
    VerifierAgent,
    build_core_team,
    load_corpus,
)
from agenttrust.config import DEFAULT_CONFIG, AppConfig
from agenttrust.crypto import generate_keypair, now_ms, verify_envelope_crypto
from agenttrust.discovery import DiscoveryEngine
from agenttrust.ledger import AuditLedger
from agenttrust.llm import LLMBackend, LLMStatus, resolve_llm_backend
from agenttrust.models import (
    AgentProfile,
    AgentRegistration,
    AgentStatus,
    AuditDecision,
    DiscoveryDecision,
    DiscoveryQuery,
    EnvelopeVerificationResult,
    LedgerVerification,
    ReviewSubmission,
    SignedEnvelope,
    TrustPoint,
    TrustUpdateResult,
)
from agenttrust.store import SQLiteStore
from agenttrust.tiers import clip_permissions, compute_tier
from agenttrust.trust import TrustEngine


class AgentTrustHub:
    """Single source of truth for agent registry, security checks, and human control."""

    def __init__(
        self,
        config: AppConfig = DEFAULT_CONFIG,
        *,
        db_path: str | None = None,
        llm_mode: str | None = None,
        llm_backend: LLMBackend | None = None,
    ) -> None:
        self.config = config
        if llm_backend is not None:
            self.llm_backend: LLMBackend | None = llm_backend
            self.llm_status = LLMStatus(
                mode="llm",
                provider=llm_backend.provider,
                model=llm_backend.model,
                reason="Injected custom LLM backend.",
            )
        else:
            self.llm_backend, self.llm_status = resolve_llm_backend(llm_mode)

        resolved_db = db_path if db_path is not None else config.db_path
        self.store = SQLiteStore(resolved_db)
        self.ledger = AuditLedger(self.store)
        self._keyring_path: Path | None = (
            None if resolved_db == ":memory:" else Path(f"{resolved_db}.keys.json")
        )
        self._hub_priv_b64, self.hub_pub_b64 = generate_keypair()
        self.trust = TrustEngine(
            self.store,
            self.ledger,
            config.trust,
            self._hub_priv_b64,
            self.hub_pub_b64,
        )
        self.discovery = DiscoveryEngine(self.ledger, config.discovery)

        # Load synthetic corpus relative to repo root if needed
        corpus_file = Path(config.corpus_path)
        if not corpus_file.exists():
            corpus_file = Path(__file__).resolve().parent.parent / config.corpus_path
        self.topics, self.corpus_chunks = load_corpus(corpus_file)

        # Runtime registry for in-process demo & attack agents (holds isolated private keys)
        self.runtimes: dict[str, AgentRuntime] = {}
        self.nova: ResearcherAgent | None = None
        self.forge: AuthorAgent | None = None
        self.aegis: VerifierAgent | None = None

        # Preserve existing database state across restarts if matching local keyring exists.
        if not self._try_restore_existing_network():
            self.seed_core_network()

    def _rebuild_trust_engine(self) -> None:
        self.trust = TrustEngine(
            self.store,
            self.ledger,
            self.config.trust,
            self._hub_priv_b64,
            self.hub_pub_b64,
        )

    def _persist_local_keyring(self) -> None:
        """Persist simulated agent private keys separately from the hub SQLite DB (gitignored)."""
        if self._keyring_path is None:
            return
        agents_data: dict[str, dict[str, Any]] = {}
        for aid, rt in self.runtimes.items():
            agents_data[aid] = {
                "name": rt.name,
                "role": rt.role,
                "owner_id": rt.owner_id,
                "capabilities": rt.capabilities,
                "declared_permissions": rt.declared_permissions,
                "description": rt.description,
                "is_adversarial": rt.is_adversarial,
                "private_key_b64": rt._private_key_b64,
                "public_key_b64": rt.public_key_b64,
                "class": type(rt).__name__,
            }
        self._keyring_path.parent.mkdir(parents=True, exist_ok=True)
        self._keyring_path.write_text(
            json.dumps(
                {
                    "hub_private_key_b64": self._hub_priv_b64,
                    "hub_public_key_b64": self.hub_pub_b64,
                    "agents": agents_data,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def _try_restore_existing_network(self) -> bool:
        if self._keyring_path is None or not self._keyring_path.exists():
            return False
        existing_agents = self.store.list_agents()
        if not existing_agents:
            return False
        try:
            data = json.loads(self._keyring_path.read_text(encoding="utf-8"))
            self._hub_priv_b64 = data["hub_private_key_b64"]
            self.hub_pub_b64 = data["hub_public_key_b64"]
            self._rebuild_trust_engine()

            from agenttrust.agents.team import BadWorkAuthorAgent

            cls_map = {
                "ResearcherAgent": ResearcherAgent,
                "AuthorAgent": AuthorAgent,
                "VerifierAgent": VerifierAgent,
                "BadWorkAuthorAgent": BadWorkAuthorAgent,
                "AgentRuntime": AgentRuntime,
            }
            self.runtimes.clear()
            stored_ids = {a.agent_id for a in existing_agents}
            for aid, info in data.get("agents", {}).items():
                if aid not in stored_ids:
                    continue
                rt_cls = cls_map.get(info.get("class", "AgentRuntime"), AgentRuntime)
                rt = rt_cls(
                    name=info["name"],
                    role=info["role"],
                    owner_id=info["owner_id"],
                    capabilities=info["capabilities"],
                    declared_permissions=info["declared_permissions"],
                    description=info.get("description", ""),
                    is_adversarial=bool(info.get("is_adversarial", False)),
                )
                rt._private_key_b64 = info["private_key_b64"]
                rt.public_key_b64 = info["public_key_b64"]
                rt.agent_id = aid
                self.runtimes[aid] = rt
                if rt.name == "Nova" and isinstance(rt, ResearcherAgent):
                    self.nova = rt
                elif rt.name == "Forge" and isinstance(rt, AuthorAgent):
                    self.forge = rt
                elif rt.name == "Aegis" and isinstance(rt, VerifierAgent):
                    self.aegis = rt

            return bool(self.nova and self.forge and self.aegis)
        except Exception:
            return False

    def close(self) -> None:
        self.store.close()

    def is_emergency_stopped(self) -> bool:
        return self.store.get_state("emergency_stop", "false") == "true"

    def seed_core_network(self) -> None:
        """Reset state and seed the 3 honest agents for a clean reproducible session."""
        self.store.clear_all()
        self.store.set_state("emergency_stop", "false")
        self._hub_priv_b64, self.hub_pub_b64 = generate_keypair()
        self._rebuild_trust_engine()
        self.runtimes.clear()

        nova, forge, aegis = build_core_team()
        self.nova, self.forge, self.aegis = nova, forge, aegis
        for runtime in (nova, forge, aegis):
            self.register_runtime(runtime)

        self.ledger.record(
            actor_id=self.config.security.hub_id,
            action="system.seed",
            decision=AuditDecision.INFO,
            reason="Initialized AgentTrust hub with 3 verified agents: Nova (Researcher), Forge (Quiz Author), Aegis (Verifier).",
            metadata={"agents": [nova.name, forge.name, aegis.name]},
        )

    def register_runtime(self, runtime: AgentRuntime) -> AgentProfile:
        self.runtimes[runtime.agent_id] = runtime
        profile = self.register_agent(runtime.registration(), agent_id=runtime.agent_id)
        self._persist_local_keyring()
        return profile

    def register_agent(self, reg: AgentRegistration, *, agent_id: str | None = None) -> AgentProfile:
        from agenttrust.crypto import derive_agent_id

        aid = agent_id or derive_agent_id(reg.name, reg.public_key_b64)
        score = reg.initial_score if reg.initial_score is not None else self.config.trust.initial_score
        tier = compute_tier(score, self.config.trust)
        effective_perms = clip_permissions(reg.declared_permissions, tier)
        ts = now_ms()
        profile = AgentProfile(
            agent_id=aid,
            name=reg.name,
            role=reg.role,
            owner_id=reg.owner_id,
            public_key_b64=reg.public_key_b64,
            capabilities=reg.capabilities,
            declared_permissions=reg.declared_permissions,
            effective_permissions=effective_perms,
            description=reg.description,
            status=AgentStatus.ACTIVE,
            trust_score=round(score, 2),
            tier=tier,
            completed_tasks=reg.initial_completed_tasks,
            failed_tasks=0,
            active_load=0,
            is_adversarial=reg.is_adversarial,
            created_at_ms=ts,
            updated_at_ms=ts,
        )
        self.store.upsert_agent(profile)
        self.store.add_trust_point(
            TrustPoint(
                ts_ms=ts,
                agent_id=aid,
                agent_name=profile.name,
                trust_score=profile.trust_score,
                tier=profile.tier,
                event="registered",
            )
        )
        self.ledger.record(
            actor_id=self.config.security.hub_id,
            target_id=aid,
            action="agent.register",
            decision=AuditDecision.INFO,
            reason=f"Registered agent '{profile.name}' (owner={profile.owner_id}, tier={profile.tier.value}, trust={profile.trust_score:.1f}).",
            metadata={"capabilities": profile.capabilities, "adversarial": profile.is_adversarial},
        )
        return profile

    def verify_and_record_envelope(
        self,
        envelope: SignedEnvelope,
        *,
        log_success: bool = True,
        claimed_at_ms: int | None = None,
    ) -> EnvelopeVerificationResult:
        """Enforce global stop, agent status, freshness, replay protection, and Ed25519 signature."""
        if self.is_emergency_stopped():
            reason = "Global EMERGENCY STOP is active. All agent envelopes are blocked."
            self.ledger.record(
                actor_id=envelope.sender_id,
                action=envelope.action,
                decision=AuditDecision.DENY,
                reason=reason,
                evidence_hash=envelope.payload_sha256,
            )
            return EnvelopeVerificationResult(
                ok=False, reason=reason, error_code="EMERGENCY_STOP", sender_id=envelope.sender_id
            )

        sender = self.store.get_agent(envelope.sender_id)
        if not sender:
            reason = f"Rejected envelope: unknown sender_id '{envelope.sender_id}'."
            self.ledger.record(
                actor_id=envelope.sender_id,
                action=envelope.action,
                decision=AuditDecision.DENY,
                reason=reason,
                evidence_hash=envelope.payload_sha256,
            )
            return EnvelopeVerificationResult(
                ok=False, reason=reason, error_code="UNKNOWN_SENDER", sender_id=envelope.sender_id
            )

        if sender.status in (AgentStatus.KILLED, AgentStatus.PAUSED, AgentStatus.QUARANTINED):
            reason = f"Rejected envelope from {sender.name}: agent status is {sender.status.value}."
            self.ledger.record(
                actor_id=sender.agent_id,
                action=envelope.action,
                decision=AuditDecision.DENY,
                reason=reason,
                evidence_hash=envelope.payload_sha256,
            )
            return EnvelopeVerificationResult(
                ok=False, reason=reason, error_code=f"AGENT_{sender.status.value}", sender_id=sender.agent_id
            )

        # Freshness check
        ref_now = now_ms() if claimed_at_ms is None else claimed_at_ms
        if abs(ref_now - envelope.timestamp_ms) > self.config.security.max_clock_skew_ms:
            reason = (
                f"Rejected stale/future envelope claiming {sender.name}: "
                f"clock skew {abs(ref_now - envelope.timestamp_ms)}ms exceeds "
                f"{self.config.security.max_clock_skew_ms}ms window."
            )
            self.ledger.record(
                actor_id=sender.agent_id,
                action=envelope.action,
                decision=AuditDecision.DENY,
                reason=reason,
                evidence_hash=envelope.payload_sha256,
                metadata={"error_code": "STALE_TIMESTAMP"},
            )
            return EnvelopeVerificationResult(
                ok=False, reason=reason, error_code="STALE_TIMESTAMP", sender_id=sender.agent_id
            )

        # Ed25519 signature & payload SHA-256 digest check FIRST (so attackers can't burn a victim's nonce)
        ok, msg, code = verify_envelope_crypto(envelope, sender.public_key_b64)
        if not ok:
            self.ledger.record(
                actor_id=sender.agent_id,
                action=envelope.action,
                decision=AuditDecision.DENY,
                reason=f"SECURITY ALERT [{code}] on envelope claiming '{sender.name}': {msg}",
                evidence_hash=envelope.payload_sha256,
                metadata={"error_code": code, "nonce": envelope.nonce},
            )
            return EnvelopeVerificationResult(ok=False, reason=msg, error_code=code, sender_id=sender.agent_id)

        # Nonce replay check
        if not self.store.claim_nonce(sender.agent_id, envelope.nonce, ref_now):
            reason = f"Replay attack blocked: nonce '{envelope.nonce[:12]}...' already used for {sender.name}."
            self.ledger.record(
                actor_id=sender.agent_id,
                action=envelope.action,
                decision=AuditDecision.DENY,
                reason=reason,
                evidence_hash=envelope.payload_sha256,
                metadata={"error_code": "REPLAY_NONCE", "nonce": envelope.nonce},
            )
            return EnvelopeVerificationResult(
                ok=False, reason=reason, error_code="REPLAY_NONCE", sender_id=sender.agent_id
            )

        if log_success:
            self.ledger.record(
                actor_id=sender.agent_id,
                action=envelope.action,
                decision=AuditDecision.ALLOW,
                reason=f"Verified Ed25519 envelope from {sender.name} (fresh nonce & intact digest).",
                evidence_hash=envelope.payload_sha256,
            )
        return EnvelopeVerificationResult(ok=True, reason=msg, sender_id=sender.agent_id)

    def discover(self, query: DiscoveryQuery, *, requester_id: str = "did:hub:orchestrator") -> DiscoveryDecision:
        return self.discovery.discover(self.store.list_agents(), query, requester_id=requester_id)

    def submit_signed_review(self, envelope: SignedEnvelope) -> tuple[EnvelopeVerificationResult, TrustUpdateResult | None]:
        ver = self.verify_and_record_envelope(envelope, log_success=False)
        if not ver.ok:
            return ver, None
        sub = ReviewSubmission.model_validate(envelope.payload)
        if sub.reviewer_id != envelope.sender_id:
            res = EnvelopeVerificationResult(
                ok=False,
                reason="Envelope sender_id does not match review reviewer_id.",
                error_code="SENDER_MISMATCH",
                sender_id=envelope.sender_id,
            )
            self.ledger.record(
                actor_id=envelope.sender_id,
                action="review.submit",
                decision=AuditDecision.DENY,
                reason=res.reason,
            )
            return res, None
        reviewer = self.store.get_agent(sub.reviewer_id)
        reviewee = self.store.get_agent(sub.reviewee_id)
        if not reviewer or not reviewee:
            return ver, None
        update = self.trust.submit_review(sub, reviewer, reviewee)
        return ver, update

    # --- Human Control Actions ---
    def pause_agent(self, agent_id: str, note: str = "Paused by human operator.") -> AgentProfile:
        agent = self._require_agent(agent_id)
        if agent.status == AgentStatus.KILLED:
            raise ValueError("Cannot pause a permanently killed agent.")
        agent.status = AgentStatus.PAUSED
        agent.updated_at_ms = now_ms()
        self.store.upsert_agent(agent)
        self.ledger.record(
            actor_id="human:operator",
            target_id=agent.agent_id,
            action="human.pause",
            decision=AuditDecision.ESCALATE,
            reason=f"Human paused {agent.name}: {note}",
        )
        return agent

    def resume_agent(self, agent_id: str, note: str = "Resumed by human operator.") -> AgentProfile:
        agent = self._require_agent(agent_id)
        if agent.status == AgentStatus.KILLED:
            raise ValueError("Cannot resume a permanently killed agent.")
        if agent.status == AgentStatus.QUARANTINED:
            raise ValueError("Agent is quarantined — use clear-quarantine with review note.")
        agent.status = AgentStatus.PROBATION if agent.trust_score < self.config.trust.tier_standard_min else AgentStatus.ACTIVE
        agent.updated_at_ms = now_ms()
        self.store.upsert_agent(agent)
        self.ledger.record(
            actor_id="human:operator",
            target_id=agent.agent_id,
            action="human.resume",
            decision=AuditDecision.ALLOW,
            reason=f"Human resumed {agent.name}: {note}",
        )
        return agent

    def kill_agent(self, agent_id: str, note: str = "Kill switch triggered by human operator.") -> AgentProfile:
        agent = self._require_agent(agent_id)
        agent.status = AgentStatus.KILLED
        agent.effective_permissions = []
        agent.quarantine_reason = note
        agent.updated_at_ms = now_ms()
        self.store.upsert_agent(agent)
        self.ledger.record(
            actor_id="human:operator",
            target_id=agent.agent_id,
            action="human.kill_switch",
            decision=AuditDecision.DENY,
            reason=f"KILL SWITCH activated for {agent.name}: all permissions revoked permanently. {note}",
        )
        return agent

    def clear_quarantine(self, agent_id: str, note: str) -> AgentProfile:
        agent = self._require_agent(agent_id)
        if agent.status == AgentStatus.KILLED:
            raise ValueError("Cannot clear quarantine on a permanently killed agent.")
        score_before = agent.trust_score
        tier_before = agent.tier
        # Restore to lower-bound Probation so agent must earn full trust back safely
        target_score = max(agent.trust_score, self.config.trust.tier_probation_min + 5.0)
        new_tier = compute_tier(target_score, self.config.trust)
        agent.trust_score = round(target_score, 2)
        agent.tier = new_tier
        agent.effective_permissions = clip_permissions(agent.declared_permissions, new_tier)
        agent.status = AgentStatus.PROBATION if new_tier.value == "TIER_1_PROBATION" else AgentStatus.ACTIVE
        agent.quarantine_reason = f"Cleared to {agent.status.value} by human review: {note}"
        agent.updated_at_ms = now_ms()
        self.store.upsert_agent(agent)
        self.store.add_trust_point(
            TrustPoint(
                ts_ms=agent.updated_at_ms,
                agent_id=agent.agent_id,
                agent_name=agent.name,
                trust_score=agent.trust_score,
                tier=agent.tier,
                event="human_clear_quarantine",
            )
        )
        self.ledger.record(
            actor_id="human:operator",
            target_id=agent.agent_id,
            action="human.clear_quarantine",
            decision=AuditDecision.ALLOW,
            reason=f"Human cleared quarantine for {agent.name} into {agent.status.value} (note: {note}).",
            trust_before=score_before,
            trust_after=agent.trust_score,
            tier_before=tier_before.value,
            tier_after=agent.tier.value,
        )
        return agent

    def set_emergency_stop(self, enabled: bool, note: str = "") -> bool:
        self.store.set_state("emergency_stop", "true" if enabled else "false")
        self.ledger.record(
            actor_id="human:operator",
            action="human.emergency_stop",
            decision=AuditDecision.DENY if enabled else AuditDecision.ALLOW,
            reason=(
                f"GLOBAL EMERGENCY STOP ACTIVATED. All agent executions & envelopes halted. {note}"
                if enabled
                else f"Global emergency stop lifted by human operator. {note}"
            ),
        )
        return enabled

    def verify_ledger(self) -> LedgerVerification:
        return self.ledger.verify_integrity()

    def get_snapshot(self) -> dict[str, Any]:
        return {
            "emergency_stop": self.is_emergency_stopped(),
            "llm_status": {
                "mode": self.llm_status.mode,
                "provider": self.llm_status.provider,
                "model": self.llm_status.model,
                "reason": self.llm_status.reason,
            },
            "topics": [
                {"key": k, "title": v["title"], "grade": v["grade"]}
                for k, v in self.topics.items()
            ],
            "agents": [a.model_dump() for a in self.store.list_agents()],
            "ledger_integrity": self.verify_ledger().model_dump(),
            "recent_audit": [e.model_dump() for e in self.ledger.recent(limit=120)],
            "trust_history": [p.model_dump() for p in self.store.list_trust_history(limit=300)],
            "attack_reports": [r.model_dump() for r in self.store.list_attack_reports(limit=12)],
            "runs": self.store.list_runs(limit=8),
        }

    def _require_agent(self, agent_id: str) -> AgentProfile:
        agent = self.store.get_agent(agent_id)
        if not agent:
            raise KeyError(f"Unknown agent_id: {agent_id}")
        return agent
