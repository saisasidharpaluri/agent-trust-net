"""Append-only SHA-256 hash-chained audit ledger for human control."""

from __future__ import annotations

import threading
from typing import Any, Callable

from agenttrust.crypto import canonical_json, now_ms, sha256_hex
from agenttrust.models import AuditDecision, AuditEvent, LedgerVerification
from agenttrust.store import SQLiteStore

EventListener = Callable[[AuditEvent], None]


def compute_entry_hash(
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
) -> str:
    payload = {
        "action": action,
        "actor_id": actor_id,
        "decision": decision.value,
        "evidence_hash": evidence_hash,
        "metadata": metadata,
        "prev_hash": prev_hash,
        "reason": reason,
        "target_id": target_id,
        "tier_after": tier_after,
        "tier_before": tier_before,
        "trust_after": trust_after,
        "trust_before": trust_before,
        "ts_ms": ts_ms,
    }
    return sha256_hex(canonical_json(payload))


class AuditLedger:
    """Tamper-evident audit log recording what agents did and why."""

    def __init__(self, store: SQLiteStore) -> None:
        self._store = store
        self._lock = threading.RLock()
        self._listeners: list[EventListener] = []

    def subscribe(self, listener: EventListener) -> None:
        self._listeners.append(listener)

    def unsubscribe(self, listener: EventListener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def record(
        self,
        *,
        actor_id: str,
        action: str,
        decision: AuditDecision,
        reason: str,
        target_id: str | None = None,
        evidence_hash: str | None = None,
        trust_before: float | None = None,
        trust_after: float | None = None,
        tier_before: str | None = None,
        tier_after: str | None = None,
        metadata: dict[str, Any] | None = None,
        ts_ms: int | None = None,
    ) -> AuditEvent:
        meta = metadata or {}
        timestamp = now_ms() if ts_ms is None else ts_ms
        with self._lock:
            prev_hash = self._store.get_last_audit_hash()
            entry_hash = compute_entry_hash(
                ts_ms=timestamp,
                actor_id=actor_id,
                target_id=target_id,
                action=action,
                decision=decision,
                reason=reason,
                evidence_hash=evidence_hash,
                trust_before=round(trust_before, 4) if trust_before is not None else None,
                trust_after=round(trust_after, 4) if trust_after is not None else None,
                tier_before=tier_before,
                tier_after=tier_after,
                metadata=meta,
                prev_hash=prev_hash,
            )
            event = self._store.append_audit_event(
                ts_ms=timestamp,
                actor_id=actor_id,
                target_id=target_id,
                action=action,
                decision=decision,
                reason=reason,
                evidence_hash=evidence_hash,
                trust_before=round(trust_before, 4) if trust_before is not None else None,
                trust_after=round(trust_after, 4) if trust_after is not None else None,
                tier_before=tier_before,
                tier_after=tier_after,
                metadata=meta,
                prev_hash=prev_hash,
                entry_hash=entry_hash,
            )

        for listener in list(self._listeners):
            try:
                listener(event)
            except Exception:
                # Never allow a UI subscriber failure to interrupt ledger recording.
                pass
        return event

    def verify_integrity(self) -> LedgerVerification:
        events = self._store.list_all_audit_events_asc()
        expected_prev = "GENESIS"
        for ev in events:
            if ev.prev_hash != expected_prev:
                return LedgerVerification(
                    valid=False,
                    total_events=len(events),
                    broken_at_seq=ev.seq,
                    reason=(
                        f"Chain break at seq={ev.seq}: expected prev_hash "
                        f"{expected_prev[:12]}..., found {ev.prev_hash[:12]}..."
                    ),
                )
            recomputed = compute_entry_hash(
                ts_ms=ev.ts_ms,
                actor_id=ev.actor_id,
                target_id=ev.target_id,
                action=ev.action,
                decision=ev.decision,
                reason=ev.reason,
                evidence_hash=ev.evidence_hash,
                trust_before=ev.trust_before,
                trust_after=ev.trust_after,
                tier_before=ev.tier_before,
                tier_after=ev.tier_after,
                metadata=ev.metadata,
                prev_hash=ev.prev_hash,
            )
            if recomputed != ev.entry_hash:
                return LedgerVerification(
                    valid=False,
                    total_events=len(events),
                    broken_at_seq=ev.seq,
                    reason=f"Tampered entry detected at seq={ev.seq}: entry_hash mismatch.",
                )
            expected_prev = ev.entry_hash

        return LedgerVerification(
            valid=True,
            total_events=len(events),
            broken_at_seq=None,
            reason=f"All {len(events)} ledger events passed SHA-256 hash-chain verification.",
        )

    def recent(self, limit: int = 200) -> list[AuditEvent]:
        return self._store.list_audit_events(limit=limit, desc=True)
