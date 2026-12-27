"""Tests for Ed25519 envelope signing, tampering, freshness, and nonce replay."""

from __future__ import annotations

from agenttrust.agents.runtime import AgentRuntime
from agenttrust.crypto import now_ms
from agenttrust.hub import AgentTrustHub


def test_valid_signed_envelope_passes(hub: AgentTrustHub) -> None:
    assert hub.nova is not None
    env = hub.nova.sign(action="task.ping", payload={"hello": "world"})
    res = hub.verify_and_record_envelope(env)
    assert res.ok is True
    assert res.error_code is None


def test_forged_signature_blocked(hub: AgentTrustHub) -> None:
    assert hub.nova is not None
    impostor = AgentRuntime(
        name="Mallory",
        role="Attacker",
        owner_id="org:evil",
        capabilities=["curriculum.research"],
        declared_permissions=["read:synthetic_corpus"],
        is_adversarial=True,
    )
    hub.register_runtime(impostor)

    forged = impostor.sign(
        action="task.ping",
        payload={"evil": True},
        claimed_sender_id=hub.nova.agent_id,
    )
    res = hub.verify_and_record_envelope(forged)
    assert res.ok is False
    assert res.error_code == "SIGNATURE_INVALID"


def test_payload_tampering_blocked(hub: AgentTrustHub) -> None:
    assert hub.nova is not None
    env = hub.nova.sign(action="task.submit", payload={"score": 100})
    tampered = env.model_copy(update={"payload": {"score": 0}})
    res = hub.verify_and_record_envelope(tampered)
    assert res.ok is False
    assert res.error_code == "PAYLOAD_TAMPERED"


def test_nonce_replay_blocked_without_burning_victim_nonce_on_forge(hub: AgentTrustHub) -> None:
    assert hub.nova is not None
    env = hub.nova.sign(action="task.ping", payload={"seq": 1})

    # Forger tries to submit a fake envelope reusing Nova's nonce FIRST
    impostor = AgentRuntime(
        name="ReplayTroll",
        role="Attacker",
        owner_id="org:evil",
        capabilities=["curriculum.research"],
        declared_permissions=["read:synthetic_corpus"],
        is_adversarial=True,
    )
    hub.register_runtime(impostor)
    forged_same_nonce = impostor.sign(
        action="task.ping",
        payload={"seq": 999},
        claimed_sender_id=hub.nova.agent_id,
        nonce=env.nonce,
    )
    bad_res = hub.verify_and_record_envelope(forged_same_nonce)
    assert bad_res.ok is False
    assert bad_res.error_code == "SIGNATURE_INVALID"

    # Real Nova envelope with that nonce MUST still pass
    first = hub.verify_and_record_envelope(env)
    assert first.ok is True

    # Exact replay of real envelope MUST fail
    replay = hub.verify_and_record_envelope(env)
    assert replay.ok is False
    assert replay.error_code == "REPLAY_NONCE"


def test_stale_timestamp_blocked(hub: AgentTrustHub) -> None:
    assert hub.nova is not None
    stale = hub.nova.sign(
        action="task.ping",
        payload={"old": True},
        timestamp_ms=now_ms() - 60_000,
    )
    res = hub.verify_and_record_envelope(stale)
    assert res.ok is False
    assert res.error_code == "STALE_TIMESTAMP"
