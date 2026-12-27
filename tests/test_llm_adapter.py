"""Tests for the optional dual-mode LLM adapter (zero network calls)."""

from __future__ import annotations

import json
from typing import Any

from agenttrust.hub import AgentTrustHub
from agenttrust.llm import resolve_llm_backend
from agenttrust.orchestrator import run_collaborative_task


class _FakeLLMBackend:
    """Deterministic fake LLM backend for verifying Forge & Aegis hooks."""

    provider = "mock"
    model = "mock-v1"

    def __init__(self, *, author_response: dict[str, Any] | None = None, judge_passed: bool = True, fail: bool = False) -> None:
        self.author_response = author_response
        self.judge_passed = judge_passed
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        self.calls.append((system_prompt, user_prompt))
        if self.fail:
            raise RuntimeError("Simulated API timeout")
        if "Forge" in system_prompt:
            assert self.author_response is not None
            return self.author_response
        return {
            "passed": self.judge_passed,
            "reason": (
                "All questions accurately reflect the cited passages."
                if self.judge_passed
                else "Subtle scientific error: marked answer reverses the role of chlorophyll."
            ),
        }


def test_resolve_llm_backend_defaults_to_deterministic_without_keys(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AGENTTRUST_LLM_PROVIDER", raising=False)
    backend, status = resolve_llm_backend()
    assert backend is None
    assert status.mode == "deterministic"
    assert status.provider == "none"


def test_resolve_llm_backend_respects_explicit_off(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-not-real")
    monkeypatch.setenv("AGENTTRUST_LLM_PROVIDER", "off")
    backend, status = resolve_llm_backend()
    assert backend is None
    assert status.mode == "deterministic"


def test_resolve_llm_backend_prefers_gemini_then_openai(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini")
    monkeypatch.setenv("OPENAI_API_KEY", "test-fake-openai")
    monkeypatch.setenv("AGENTTRUST_LLM_PROVIDER", "auto")
    backend, status = resolve_llm_backend()
    assert backend is not None
    assert status.mode == "llm"
    assert status.provider == "gemini"

    backend_oai, status_oai = resolve_llm_backend("openai")
    assert backend_oai is not None
    assert status_oai.provider == "openai"


def test_forge_uses_raw_passages_and_aegis_runs_llm_judge() -> None:
    # Build a valid 4-question payload matching real photosynthesis corpus quotes
    hub_tmp = AgentTrustHub(db_path=":memory:")
    chunks = hub_tmp.topics["photosynthesis"]["chunks"]
    hub_tmp.close()

    authored = {
        "questions": [
            {
                "id": f"Q{i}",
                "prompt": c["question"]["prompt"],
                "options": list(c["question"]["options"]),
                "answer_index": c["question"]["answer_index"],
                "explanation": c["question"]["explanation"],
                "citation_id": c["citation_id"],
                "cited_quote": c["text"],
                "difficulty": "standard",
            }
            for i, c in enumerate(chunks, start=1)
        ]
    }
    fake_llm = _FakeLLMBackend(author_response=authored, judge_passed=True)
    hub = AgentTrustHub(db_path=":memory:", llm_backend=fake_llm)
    try:
        res = run_collaborative_task(hub, topic_key="photosynthesis")
        assert res["status"] == "COMPLETED"
        assert res["ai_mode"] == "llm:mock:mock-v1"
        assert len(fake_llm.calls) == 2  # Forge authoring + Aegis semantic judge

        # Verify Forge NEVER received pre-baked seed_options!
        forge_user_prompt = json.loads(fake_llm.calls[0][1])
        assert "seed_options" not in json.dumps(forge_user_prompt)

        # Verify Aegis appended the llm_semantic_judge check
        check_names = [c["name"] for c in res["final_verdict"]["checks"]]
        assert "llm_semantic_judge" in check_names
    finally:
        hub.close()


def test_aegis_llm_judge_catches_subtle_semantic_error() -> None:
    hub_tmp = AgentTrustHub(db_path=":memory:")
    quiz_bundle = hub_tmp.forge.author_quiz(hub_tmp.nova.research("photosynthesis", hub_tmp.topics))  # type: ignore[union-attr]
    corpus_chunks = hub_tmp.corpus_chunks
    hub_tmp.close()

    # Passes all deterministic checks, fails ONLY semantic LLM judge
    failing_judge = _FakeLLMBackend(judge_passed=False)
    hub = AgentTrustHub(db_path=":memory:", llm_backend=failing_judge)
    try:
        verdict = hub.aegis.audit_quiz(quiz_bundle, corpus_chunks, llm_backend=failing_judge)  # type: ignore[union-attr]
        assert verdict["passed"] is False
        assert "llm_semantic_judge" in verdict["summary"]
    finally:
        hub.close()


def test_llm_error_falls_back_gracefully_to_deterministic() -> None:
    broken_llm = _FakeLLMBackend(fail=True)
    hub = AgentTrustHub(db_path=":memory:", llm_backend=broken_llm)
    try:
        res = run_collaborative_task(hub, topic_key="photosynthesis")
        assert res["status"] == "COMPLETED"
        assert res["ai_mode"] == "deterministic_fallback"
        actions = [e.action for e in hub.ledger.recent(limit=50)]
        assert "llm.fallback" in actions
    finally:
        hub.close()
