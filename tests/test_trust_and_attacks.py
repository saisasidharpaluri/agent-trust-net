"""Tests for all 3 mandatory attack simulations and anti-Sybil defenses."""

from __future__ import annotations

from agenttrust.attacks import (
    run_bad_work_attack,
    run_fake_reviews_attack,
    run_impersonation_attack,
)
from agenttrust.hub import AgentTrustHub


def test_attack_impersonation_all_vectors_blocked(hub: AgentTrustHub) -> None:
    report = run_impersonation_attack(hub)
    assert report.overall_outcome == "BLOCKED"
    assert all(a.outcome == "BLOCKED" for a in report.attempts)
    assert report.reputation_summary["victim"]["delta"] == 0.0


def test_attack_fake_reviews_blocks_sybils_and_damps_wash_trading(hub: AgentTrustHub) -> None:
    report = run_fake_reviews_attack(hub)
    assert report.overall_outcome == "MITIGATED"
    by_vector = {a.vector: a for a in report.attempts}
    assert by_vector["unsolicited_no_receipt"].outcome == "BLOCKED"
    assert by_vector["same_owner_sybil_ring"].outcome == "BLOCKED"
    assert by_vector["second_same_owner_sockpuppet"].outcome == "BLOCKED"
    assert by_vector["distinct_owner_reciprocal_wash"].outcome == "MITIGATED"
    assert report.reputation_summary["attacker"]["delta"] < 1.5
    assert "partial leak" in report.honest_limitations.lower()


def test_attack_bad_work_slashes_quarantines_and_self_heals(hub: AgentTrustHub) -> None:
    report = run_bad_work_attack(hub, topic_key="photosynthesis")
    assert report.overall_outcome == "CAUGHT"
    attacker_stats = report.reputation_summary["attacker"]
    assert attacker_stats["delta"] <= -30.0
    assert attacker_stats["status_after"] == "QUARANTINED"
    assert attacker_stats["permissions_after"] == []
    assert report.reputation_summary["recovered_by"] == "Forge"
    assert report.reputation_summary["verified_by"] == "Aegis"
