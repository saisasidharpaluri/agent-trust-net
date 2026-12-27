"""Tests for 3-agent collaboration, human controls, API endpoints, and ledger tamper detection."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agenttrust.api import create_app
from agenttrust.hub import AgentTrustHub
from agenttrust.orchestrator import run_collaborative_task


def test_three_agent_collaborative_task_all_topics(hub: AgentTrustHub) -> None:
    for topic in ("photosynthesis", "newtons_laws", "water_cycle", "circuits"):
        res = run_collaborative_task(hub, topic_key=topic)
        assert res["status"] == "COMPLETED"
        assert res["team"]["researcher"] == "Nova"
        assert res["team"]["author"] == "Forge"
        assert res["team"]["verifier"] == "Aegis"
        assert res["final_verdict"]["passed"] is True
        assert len(res["final_quiz"]["questions"]) == 4

    assert hub.verify_ledger().valid is True


def test_emergency_stop_halts_tasks_and_envelopes(hub: AgentTrustHub) -> None:
    assert hub.nova is not None
    hub.set_emergency_stop(True, note="Unit test stop")
    with pytest.raises(RuntimeError):
        run_collaborative_task(hub, topic_key="photosynthesis")

    env = hub.nova.sign(action="task.ping", payload={"test": 1})
    ver = hub.verify_and_record_envelope(env)
    assert ver.ok is False
    assert ver.error_code == "EMERGENCY_STOP"

    hub.set_emergency_stop(False, note="Resume after test")
    ver2 = hub.verify_and_record_envelope(env)
    assert ver2.ok is True


def test_ledger_detects_direct_database_tampering(hub: AgentTrustHub) -> None:
    run_collaborative_task(hub, topic_key="photosynthesis")
    assert hub.verify_ledger().valid is True

    # Tamper with an existing audit row directly in SQLite
    with hub.store._lock:
        hub.store._conn.execute("UPDATE audit_log SET reason = 'TAMPERED BY ATTACKER' WHERE seq = 2")
        hub.store._conn.commit()

    check = hub.verify_ledger()
    assert check.valid is False
    assert check.broken_at_seq == 2


def test_fastapi_endpoints_end_to_end(hub: AgentTrustHub) -> None:
    client = TestClient(create_app(hub))

    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200

    run_res = client.post("/api/tasks/run", json={"topic_key": "photosynthesis"})
    assert run_res.status_code == 200
    assert run_res.json()["run"]["status"] == "COMPLETED"

    for name in ("impersonation", "fake-reviews", "bad-work"):
        att_res = client.post(f"/api/attacks/{name}", json={"topic_key": "photosynthesis"})
        assert att_res.status_code == 200
        assert len(att_res.json()["reports"]) == 1

    verify_res = client.get("/api/ledger/verify")
    assert verify_res.status_code == 200
    assert verify_res.json()["valid"] is True


def test_file_backed_hub_persists_state_and_keys_across_restart(tmp_path) -> None:
    db_file = str(tmp_path / "persist.db")
    hub1 = AgentTrustHub(db_path=db_file)
    run_collaborative_task(hub1, topic_key="photosynthesis")
    nova_score_before = hub1.store.get_agent_by_name("Nova").trust_score  # type: ignore[union-attr]
    events_before = hub1.verify_ledger().total_events
    hub1.close()

    # Re-open a brand-new hub instance on the same DB file
    hub2 = AgentTrustHub(db_path=db_file)
    try:
        assert hub2.store.get_agent_by_name("Nova").trust_score == nova_score_before  # type: ignore[union-attr]
        assert hub2.verify_ledger().total_events == events_before
        assert hub2.verify_ledger().valid is True
        # Signing with restored Nova private key must still match stored public key!
        res = run_collaborative_task(hub2, topic_key="newtons_laws")
        assert res["status"] == "COMPLETED"
        assert hub2.verify_ledger().valid is True
    finally:
        hub2.close()
