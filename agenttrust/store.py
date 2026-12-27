"""Lightweight thread-safe SQLite store for AgentTrust."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from agenttrust.models import (
    AgentProfile,
    AgentStatus,
    AttackReport,
    AuditDecision,
    AuditEvent,
    TaskReceipt,
    TaskRecord,
    TrustPoint,
    TrustTier,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    public_key_b64 TEXT NOT NULL,
    capabilities_json TEXT NOT NULL,
    declared_permissions_json TEXT NOT NULL,
    effective_permissions_json TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    trust_score REAL NOT NULL,
    tier TEXT NOT NULL,
    completed_tasks INTEGER NOT NULL DEFAULT 0,
    failed_tasks INTEGER NOT NULL DEFAULT 0,
    active_load INTEGER NOT NULL DEFAULT 0,
    is_adversarial INTEGER NOT NULL DEFAULT 0,
    quarantine_reason TEXT,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS nonces (
    sender_id TEXT NOT NULL,
    nonce TEXT NOT NULL,
    seen_at_ms INTEGER NOT NULL,
    PRIMARY KEY (sender_id, nonce)
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    parent_run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    requester_id TEXT NOT NULL,
    assignee_id TEXT NOT NULL,
    required_capability TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    status TEXT NOT NULL,
    input_payload_json TEXT NOT NULL,
    output_payload_json TEXT,
    verdict_passed INTEGER,
    verdict_summary TEXT,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    requester_id TEXT NOT NULL,
    worker_id TEXT NOT NULL,
    outcome TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    issued_at_ms INTEGER NOT NULL,
    hub_signature_b64 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reviewer_id TEXT NOT NULL,
    reviewer_owner_id TEXT NOT NULL,
    reviewee_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    rating REAL NOT NULL,
    effective_weight REAL NOT NULL,
    flags_json TEXT NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    created_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS trust_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    agent_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    trust_score REAL NOT NULL,
    tier TEXT NOT NULL,
    event TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    actor_id TEXT NOT NULL,
    target_id TEXT,
    action TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    evidence_hash TEXT,
    trust_before REAL,
    trust_after REAL,
    tier_before TEXT,
    tier_after TEXT,
    metadata_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attack_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attack_name TEXT NOT NULL,
    report_json TEXT NOT NULL,
    executed_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at_ms INTEGER NOT NULL
);
"""


class SQLiteStore:
    """Thread-safe SQLite repository supporting file or ':memory:' backends."""

    def __init__(self, db_path: str = "agenttrust.db") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            if db_path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.executescript(SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def clear_all(self) -> None:
        with self._lock:
            for table in (
                "agents",
                "nonces",
                "tasks",
                "receipts",
                "reviews",
                "trust_history",
                "audit_log",
                "attack_reports",
                "runs",
                "system_state",
            ):
                self._conn.execute(f"DELETE FROM {table}")
            # Reset SQLite AUTOINCREMENT sequences for clean deterministic ledger seqs
            self._conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('audit_log','reviews','trust_history','attack_reports')")
            self._conn.commit()

    # --- System state ---
    def get_state(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM system_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_state(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO system_state (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._conn.commit()

    # --- Agents ---
    def upsert_agent(self, agent: AgentProfile) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO agents (
                    agent_id, name, role, owner_id, public_key_b64,
                    capabilities_json, declared_permissions_json, effective_permissions_json,
                    description, status, trust_score, tier, completed_tasks, failed_tasks,
                    active_load, is_adversarial, quarantine_reason, created_at_ms, updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    name=excluded.name,
                    role=excluded.role,
                    owner_id=excluded.owner_id,
                    public_key_b64=excluded.public_key_b64,
                    capabilities_json=excluded.capabilities_json,
                    declared_permissions_json=excluded.declared_permissions_json,
                    effective_permissions_json=excluded.effective_permissions_json,
                    description=excluded.description,
                    status=excluded.status,
                    trust_score=excluded.trust_score,
                    tier=excluded.tier,
                    completed_tasks=excluded.completed_tasks,
                    failed_tasks=excluded.failed_tasks,
                    active_load=excluded.active_load,
                    is_adversarial=excluded.is_adversarial,
                    quarantine_reason=excluded.quarantine_reason,
                    updated_at_ms=excluded.updated_at_ms
                """,
                (
                    agent.agent_id,
                    agent.name,
                    agent.role,
                    agent.owner_id,
                    agent.public_key_b64,
                    json.dumps(agent.capabilities),
                    json.dumps(agent.declared_permissions),
                    json.dumps(agent.effective_permissions),
                    agent.description,
                    agent.status.value,
                    agent.trust_score,
                    agent.tier.value,
                    agent.completed_tasks,
                    agent.failed_tasks,
                    agent.active_load,
                    int(agent.is_adversarial),
                    agent.quarantine_reason,
                    agent.created_at_ms,
                    agent.updated_at_ms,
                ),
            )
            self._conn.commit()

    def _row_to_agent(self, row: sqlite3.Row) -> AgentProfile:
        return AgentProfile(
            agent_id=row["agent_id"],
            name=row["name"],
            role=row["role"],
            owner_id=row["owner_id"],
            public_key_b64=row["public_key_b64"],
            capabilities=json.loads(row["capabilities_json"]),
            declared_permissions=json.loads(row["declared_permissions_json"]),
            effective_permissions=json.loads(row["effective_permissions_json"]),
            description=row["description"],
            status=AgentStatus(row["status"]),
            trust_score=float(row["trust_score"]),
            tier=TrustTier(row["tier"]),
            completed_tasks=int(row["completed_tasks"]),
            failed_tasks=int(row["failed_tasks"]),
            active_load=int(row["active_load"]),
            is_adversarial=bool(row["is_adversarial"]),
            quarantine_reason=row["quarantine_reason"],
            created_at_ms=int(row["created_at_ms"]),
            updated_at_ms=int(row["updated_at_ms"]),
        )

    def get_agent(self, agent_id: str) -> AgentProfile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
            return self._row_to_agent(row) if row else None

    def get_agent_by_name(self, name: str) -> AgentProfile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM agents WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
            return self._row_to_agent(row) if row else None

    def list_agents(self) -> list[AgentProfile]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM agents ORDER BY is_adversarial ASC, name ASC").fetchall()
            return [self._row_to_agent(r) for r in rows]

    # --- Nonce replay cache ---
    def claim_nonce(self, sender_id: str, nonce: str, seen_at_ms: int) -> bool:
        """Return True if nonce is fresh and stored, False if already seen."""
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO nonces (sender_id, nonce, seen_at_ms) VALUES (?, ?, ?)",
                    (sender_id, nonce, seen_at_ms),
                )
                self._conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    # --- Tasks & receipts ---
    def save_task(self, task: TaskRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO tasks (
                    task_id, parent_run_id, stage, requester_id, assignee_id,
                    required_capability, risk_level, status, input_payload_json,
                    output_payload_json, verdict_passed, verdict_summary,
                    created_at_ms, updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    assignee_id=excluded.assignee_id,
                    status=excluded.status,
                    output_payload_json=excluded.output_payload_json,
                    verdict_passed=excluded.verdict_passed,
                    verdict_summary=excluded.verdict_summary,
                    updated_at_ms=excluded.updated_at_ms
                """,
                (
                    task.task_id,
                    task.parent_run_id,
                    task.stage,
                    task.requester_id,
                    task.assignee_id,
                    task.required_capability,
                    task.risk_level.value,
                    task.status,
                    json.dumps(task.input_payload),
                    json.dumps(task.output_payload) if task.output_payload is not None else None,
                    None if task.verdict_passed is None else int(task.verdict_passed),
                    task.verdict_summary,
                    task.created_at_ms,
                    task.updated_at_ms,
                ),
            )
            self._conn.commit()

    def get_task(self, task_id: str) -> TaskRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                return None
            return TaskRecord(
                task_id=row["task_id"],
                parent_run_id=row["parent_run_id"],
                stage=row["stage"],
                requester_id=row["requester_id"],
                assignee_id=row["assignee_id"],
                required_capability=row["required_capability"],
                risk_level=row["risk_level"],
                status=row["status"],
                input_payload=json.loads(row["input_payload_json"]),
                output_payload=json.loads(row["output_payload_json"]) if row["output_payload_json"] else None,
                verdict_passed=None if row["verdict_passed"] is None else bool(row["verdict_passed"]),
                verdict_summary=row["verdict_summary"],
                created_at_ms=int(row["created_at_ms"]),
                updated_at_ms=int(row["updated_at_ms"]),
            )

    def save_receipt(self, receipt: TaskReceipt) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO receipts (
                    receipt_id, task_id, requester_id, worker_id, outcome,
                    artifact_sha256, issued_at_ms, hub_signature_b64
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    receipt.receipt_id,
                    receipt.task_id,
                    receipt.requester_id,
                    receipt.worker_id,
                    receipt.outcome,
                    receipt.artifact_sha256,
                    receipt.issued_at_ms,
                    receipt.hub_signature_b64,
                ),
            )
            self._conn.commit()

    def get_receipt_by_task(self, task_id: str) -> TaskReceipt | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM receipts WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                return None
            return TaskReceipt(
                receipt_id=row["receipt_id"],
                task_id=row["task_id"],
                requester_id=row["requester_id"],
                worker_id=row["worker_id"],
                outcome=row["outcome"],
                artifact_sha256=row["artifact_sha256"],
                issued_at_ms=int(row["issued_at_ms"]),
                hub_signature_b64=row["hub_signature_b64"],
            )

    # --- Reviews ---
    def save_review(
        self,
        *,
        reviewer_id: str,
        reviewer_owner_id: str,
        reviewee_id: str,
        task_id: str,
        rating: float,
        effective_weight: float,
        flags: list[str],
        comment: str,
        created_at_ms: int,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO reviews (
                    reviewer_id, reviewer_owner_id, reviewee_id, task_id,
                    rating, effective_weight, flags_json, comment, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reviewer_id,
                    reviewer_owner_id,
                    reviewee_id,
                    task_id,
                    rating,
                    effective_weight,
                    json.dumps(flags),
                    comment,
                    created_at_ms,
                ),
            )
            self._conn.commit()

    def has_owner_reviewed_recently(
        self, reviewer_owner_id: str, reviewee_id: str, since_ms: int
    ) -> bool:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(1) AS c FROM reviews
                WHERE reviewer_owner_id = ? AND reviewee_id = ? AND created_at_ms >= ?
                """,
                (reviewer_owner_id, reviewee_id, since_ms),
            ).fetchone()
            return bool(row and row["c"] > 0)

    def has_reverse_review_recently(
        self, reviewer_id: str, reviewee_id: str, since_ms: int
    ) -> bool:
        """Check if reviewee previously reviewed reviewer within window."""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(1) AS c FROM reviews
                WHERE reviewer_id = ? AND reviewee_id = ? AND created_at_ms >= ?
                """,
                (reviewee_id, reviewer_id, since_ms),
            ).fetchone()
            return bool(row and row["c"] > 0)

    def count_recent_reviews_for(self, reviewee_id: str, since_ms: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(1) AS c FROM reviews WHERE reviewee_id = ? AND created_at_ms >= ?",
                (reviewee_id, since_ms),
            ).fetchone()
            return int(row["c"]) if row else 0

    def has_review_for_task(self, reviewer_id: str, task_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(1) AS c FROM reviews WHERE reviewer_id = ? AND task_id = ?",
                (reviewer_id, task_id),
            ).fetchone()
            return bool(row and row["c"] > 0)

    # --- Trust history ---
    def add_trust_point(self, point: TrustPoint) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO trust_history (ts_ms, agent_id, agent_name, trust_score, tier, event)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    point.ts_ms,
                    point.agent_id,
                    point.agent_name,
                    point.trust_score,
                    point.tier.value,
                    point.event,
                ),
            )
            self._conn.commit()

    def list_trust_history(self, limit: int = 300) -> list[TrustPoint]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM trust_history ORDER BY id ASC LIMIT ?", (limit,)
            ).fetchall()
            return [
                TrustPoint(
                    ts_ms=int(r["ts_ms"]),
                    agent_id=r["agent_id"],
                    agent_name=r["agent_name"],
                    trust_score=float(r["trust_score"]),
                    tier=TrustTier(r["tier"]),
                    event=r["event"],
                )
                for r in rows
            ]

    # --- Audit ledger ---
    def get_last_audit_hash(self) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            return row["entry_hash"] if row else "GENESIS"

    def append_audit_event(
        self,
        *,
        ts_ms: int,
        actor_id: str,
        target_id: str | None,
        action: str,
        decision: AuditDecision,
        reason: str,
        evidence_hash: str | None,
        trust_before: float | None,
        trust_after: float | None,
        tier_before: str | None,
        tier_after: str | None,
        metadata: dict[str, Any],
        prev_hash: str,
        entry_hash: str,
    ) -> AuditEvent:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO audit_log (
                    ts_ms, actor_id, target_id, action, decision, reason,
                    evidence_hash, trust_before, trust_after, tier_before, tier_after,
                    metadata_json, prev_hash, entry_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts_ms,
                    actor_id,
                    target_id,
                    action,
                    decision.value,
                    reason,
                    evidence_hash,
                    trust_before,
                    trust_after,
                    tier_before,
                    tier_after,
                    json.dumps(metadata),
                    prev_hash,
                    entry_hash,
                ),
            )
            self._conn.commit()
            seq = int(cur.lastrowid)
        return AuditEvent(
            seq=seq,
            ts_ms=ts_ms,
            actor_id=actor_id,
            target_id=target_id,
            action=action,
            decision=decision,
            reason=reason,
            evidence_hash=evidence_hash,
            trust_before=trust_before,
            trust_after=trust_after,
            tier_before=tier_before,
            tier_after=tier_after,
            metadata=metadata,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )

    def _row_to_audit(self, row: sqlite3.Row) -> AuditEvent:
        return AuditEvent(
            seq=int(row["seq"]),
            ts_ms=int(row["ts_ms"]),
            actor_id=row["actor_id"],
            target_id=row["target_id"],
            action=row["action"],
            decision=AuditDecision(row["decision"]),
            reason=row["reason"],
            evidence_hash=row["evidence_hash"],
            trust_before=row["trust_before"],
            trust_after=row["trust_after"],
            tier_before=row["tier_before"],
            tier_after=row["tier_after"],
            metadata=json.loads(row["metadata_json"]),
            prev_hash=row["prev_hash"],
            entry_hash=row["entry_hash"],
        )

    def list_audit_events(self, limit: int = 200, desc: bool = True) -> list[AuditEvent]:
        order = "DESC" if desc else "ASC"
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM audit_log ORDER BY seq {order} LIMIT ?", (limit,)
            ).fetchall()
            return [self._row_to_audit(r) for r in rows]

    def list_all_audit_events_asc(self) -> list[AuditEvent]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM audit_log ORDER BY seq ASC").fetchall()
            return [self._row_to_audit(r) for r in rows]

    # --- Attack reports & runs ---
    def save_attack_report(self, report: AttackReport) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO attack_reports (attack_name, report_json, executed_at_ms) VALUES (?, ?, ?)",
                (report.attack_name, report.model_dump_json(), report.executed_at_ms),
            )
            self._conn.commit()

    def list_attack_reports(self, limit: int = 20) -> list[AttackReport]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT report_json FROM attack_reports ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [AttackReport.model_validate_json(r["report_json"]) for r in rows]

    def save_run(self, run_id: str, topic: str, status: str, result: dict[str, Any], created_at_ms: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO runs (run_id, topic, status, result_json, created_at_ms)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    result_json=excluded.result_json
                """,
                (run_id, topic, status, json.dumps(result), created_at_ms),
            )
            self._conn.commit()

    def list_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT run_id, topic, status, result_json, created_at_ms FROM runs ORDER BY created_at_ms DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {
                    "run_id": r["run_id"],
                    "topic": r["topic"],
                    "status": r["status"],
                    "result": json.loads(r["result_json"]),
                    "created_at_ms": int(r["created_at_ms"]),
                }
                for r in rows
            ]
