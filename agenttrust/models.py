"""Core Pydantic v2 data models for AgentTrust."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AgentStatus(str, Enum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    PROBATION = "PROBATION"
    QUARANTINED = "QUARANTINED"
    KILLED = "KILLED"


class TrustTier(str, Enum):
    TIER_0_QUARANTINED = "TIER_0_QUARANTINED"
    TIER_1_PROBATION = "TIER_1_PROBATION"
    TIER_2_STANDARD = "TIER_2_STANDARD"
    TIER_3_TRUSTED = "TIER_3_TRUSTED"


class RiskLevel(str, Enum):
    LOW = "LOW"
    STANDARD = "STANDARD"
    HIGH = "HIGH"


class AuditDecision(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    SLASH = "SLASH"
    ESCALATE = "ESCALATE"
    INFO = "INFO"


class AgentRegistration(BaseModel):
    name: str
    role: str
    owner_id: str
    public_key_b64: str
    capabilities: list[str]
    declared_permissions: list[str]
    description: str = ""
    is_adversarial: bool = False
    initial_score: float | None = None
    initial_completed_tasks: int = 0


class AgentProfile(BaseModel):
    agent_id: str
    name: str
    role: str
    owner_id: str
    public_key_b64: str
    capabilities: list[str]
    declared_permissions: list[str]
    effective_permissions: list[str]
    description: str = ""
    status: AgentStatus = AgentStatus.ACTIVE
    trust_score: float = 50.0
    tier: TrustTier = TrustTier.TIER_2_STANDARD
    completed_tasks: int = 0
    failed_tasks: int = 0
    active_load: int = 0
    is_adversarial: bool = False
    quarantine_reason: str | None = None
    created_at_ms: int
    updated_at_ms: int

    @property
    def reliability_rate(self) -> float:
        total = self.completed_tasks + self.failed_tasks
        if total == 0:
            return 0.5  # Neutral prior for new agents
        return self.completed_tasks / total


class SignedEnvelope(BaseModel):
    sender_id: str
    action: str
    payload: dict[str, Any]
    payload_sha256: str
    timestamp_ms: int
    nonce: str
    signature_b64: str


class EnvelopeVerificationResult(BaseModel):
    ok: bool
    reason: str
    error_code: str | None = None
    sender_id: str


class DiscoveryQuery(BaseModel):
    required_capability: str
    min_trust: float = 0.0
    required_permissions: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.STANDARD
    exclude_ids: list[str] = Field(default_factory=list)


class DiscoveryCandidate(BaseModel):
    agent_id: str
    name: str
    owner_id: str
    trust_score: float
    tier: TrustTier
    status: AgentStatus
    eligible: bool
    rejection_reason: str | None = None
    score: float = 0.0
    breakdown: dict[str, float] = Field(default_factory=dict)


class DiscoveryDecision(BaseModel):
    query: DiscoveryQuery
    selected_agent_id: str | None
    selected_name: str | None
    candidates: list[DiscoveryCandidate]
    reason: str
    decided_at_ms: int


class TaskRecord(BaseModel):
    task_id: str
    parent_run_id: str
    stage: str
    requester_id: str
    assignee_id: str
    required_capability: str
    risk_level: RiskLevel = RiskLevel.STANDARD
    status: str  # ASSIGNED | SUBMITTED | VERIFIED | FAILED | REASSIGNED
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_payload: dict[str, Any] | None = None
    verdict_passed: bool | None = None
    verdict_summary: str | None = None
    created_at_ms: int
    updated_at_ms: int


class TaskReceipt(BaseModel):
    receipt_id: str
    task_id: str
    requester_id: str
    worker_id: str
    outcome: str  # VERIFIED | FAILED
    artifact_sha256: str
    issued_at_ms: int
    hub_signature_b64: str


class ReviewSubmission(BaseModel):
    reviewer_id: str
    reviewee_id: str
    task_id: str
    rating: float = Field(ge=1.0, le=5.0)
    comment: str = ""
    receipt: TaskReceipt | None = None


class TrustUpdateResult(BaseModel):
    accepted: bool
    reason: str
    flags: list[str] = Field(default_factory=list)
    effective_weight: float = 0.0
    score_before: float
    score_after: float
    delta: float
    tier_before: TrustTier
    tier_after: TrustTier
    status_before: AgentStatus
    status_after: AgentStatus
    revoked_permissions: list[str] = Field(default_factory=list)


class VerificationCheck(BaseModel):
    name: str
    layer: str  # LAYER_1_SCHEMA | LAYER_2_AUDITOR
    passed: bool
    detail: str


class VerificationVerdict(BaseModel):
    passed: bool
    quality_score: float = Field(ge=0.0, le=1.0)
    summary: str
    checks: list[VerificationCheck]
    evidence_sha256: str
    verifier_id: str | None = None


class AuditEvent(BaseModel):
    seq: int
    ts_ms: int
    actor_id: str
    target_id: str | None = None
    action: str
    decision: AuditDecision
    reason: str
    evidence_hash: str | None = None
    trust_before: float | None = None
    trust_after: float | None = None
    tier_before: str | None = None
    tier_after: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str
    entry_hash: str


class LedgerVerification(BaseModel):
    valid: bool
    total_events: int
    broken_at_seq: int | None = None
    reason: str


class TrustPoint(BaseModel):
    ts_ms: int
    agent_id: str
    agent_name: str
    trust_score: float
    tier: TrustTier
    event: str


class AttackAttempt(BaseModel):
    vector: str
    description: str
    outcome: str  # BLOCKED | MITIGATED | CAUGHT | BYPASSED
    defense_triggered: str
    detail: str
    http_like_status: int


class AttackReport(BaseModel):
    attack_name: str
    title: str
    actor: str
    target: str
    attempts: list[AttackAttempt]
    reputation_summary: dict[str, Any]
    overall_outcome: str  # BLOCKED | MITIGATED | CAUGHT | PARTIAL
    network_response: str
    honest_limitations: str
    executed_at_ms: int
