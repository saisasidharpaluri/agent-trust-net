"""Honest 3-agent collaborative team and adversarial attack agent factories."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agenttrust.agents.runtime import AgentRuntime
from agenttrust.crypto import canonical_json, sha256_hex
from agenttrust.llm import (
    LLMBackend,
    author_quiz_with_llm,
    judge_quiz_semantics_with_llm,
)
from agenttrust.verifier import verify_quiz_bundle


def load_corpus(corpus_path: str | Path) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """Load synthetic textbook corpus and return (raw_topics, chunk_lookup)."""
    raw = json.loads(Path(corpus_path).read_text(encoding="utf-8"))
    topics = raw["topics"]
    chunks: dict[str, dict[str, str]] = {}
    for topic_key, topic_data in topics.items():
        for chunk in topic_data["chunks"]:
            chunks[chunk["citation_id"]] = {
                "topic_key": topic_key,
                "title": topic_data["title"],
                "text": chunk["text"],
            }
    return topics, chunks


class ResearcherAgent(AgentRuntime):
    """Nova: extracts exact cited facts from the synthetic curriculum corpus."""

    def research(self, topic_key: str, topics: dict[str, Any]) -> dict[str, Any]:
        topic = topics[topic_key]
        passages = [
            {
                "citation_id": c["citation_id"],
                "quote": c["text"],
                "suggested_prompt": c["question"]["prompt"],
                "seed_options": c["question"]["options"],
                "seed_answer_index": c["question"]["answer_index"],
                "seed_explanation": c["question"]["explanation"],
            }
            for c in topic["chunks"]
        ]
        return {
            "topic_key": topic_key,
            "title": topic["title"],
            "grade": topic["grade"],
            "passage_count": len(passages),
            "passages": passages,
        }


class AuthorAgent(AgentRuntime):
    """Forge: turns cited research notes into structured MCQ study packs."""

    def author_quiz(
        self,
        research_bundle: dict[str, Any],
        *,
        llm_backend: LLMBackend | None = None,
    ) -> dict[str, Any]:
        if llm_backend is not None:
            try:
                return author_quiz_with_llm(
                    llm_backend,
                    topic_key=research_bundle["topic_key"],
                    title=research_bundle["title"],
                    grade=research_bundle["grade"],
                    passages=research_bundle["passages"],
                    authored_by=self.name,
                )
            except Exception as exc:
                fallback = self._author_deterministic(research_bundle)
                fallback["generation_mode"] = "deterministic_fallback"
                fallback["llm_fallback_reason"] = f"{type(exc).__name__}: {exc}"
                return fallback
        return self._author_deterministic(research_bundle)

    def _author_deterministic(self, research_bundle: dict[str, Any]) -> dict[str, Any]:
        questions = []
        for idx, p in enumerate(research_bundle["passages"], start=1):
            questions.append(
                {
                    "id": f"Q{idx}",
                    "prompt": p["suggested_prompt"],
                    "options": list(p["seed_options"]),
                    "answer_index": int(p["seed_answer_index"]),
                    "explanation": p["seed_explanation"],
                    "citation_id": p["citation_id"],
                    "cited_quote": p["quote"],
                    "difficulty": "standard" if idx % 2 == 1 else "challenge",
                }
            )
        return {
            "topic_key": research_bundle["topic_key"],
            "title": f"{research_bundle['title']} — Verified Quiz Pack",
            "grade": research_bundle["grade"],
            "authored_by": self.name,
            "generation_mode": "deterministic",
            "questions": questions,
        }


class VerifierAgent(AgentRuntime):
    """Aegis: independently audits quiz artifacts against the source corpus."""

    def audit_quiz(
        self,
        quiz_bundle: dict[str, Any],
        corpus_chunks: dict[str, dict[str, str]],
        *,
        llm_backend: LLMBackend | None = None,
    ) -> dict[str, Any]:
        verdict = verify_quiz_bundle(quiz_bundle, corpus_chunks, expected_count=4, verifier_id=self.agent_id)
        # When an optional LLM backend is configured and deterministic checks passed,
        # run an independent LLM-as-judge check to catch subtle pedagogical flaws.
        if llm_backend is not None and verdict.passed:
            try:
                llm_check = judge_quiz_semantics_with_llm(
                    llm_backend,
                    quiz_bundle=quiz_bundle,
                    corpus_chunks=corpus_chunks,
                )
                checks = [*verdict.checks, llm_check]
                passed_count = sum(1 for c in checks if c.passed)
                all_passed = all(c.passed for c in checks)
                quality_score = round(passed_count / len(checks), 3)
                failed_names = [c.name for c in checks if not c.passed]
                summary = (
                    f"VERIFIED PASS ({passed_count}/{len(checks)} checks incl. LLM judge, quality={quality_score:.2f})."
                    if all_passed
                    else f"VERIFIED FAIL ({passed_count}/{len(checks)} checks failed: {', '.join(failed_names)})."
                )
                evidence_sha = sha256_hex(
                    canonical_json({"bundle": quiz_bundle, "checks": [c.model_dump() for c in checks]})
                )
                verdict = verdict.model_copy(
                    update={
                        "passed": all_passed,
                        "quality_score": quality_score,
                        "summary": summary,
                        "checks": checks,
                        "evidence_sha256": evidence_sha,
                    }
                )
            except Exception as exc:
                # Never crash verification if an optional external API key fails transiently.
                note = f"LLM semantic judge unavailable ({type(exc).__name__}); deterministic checks kept."
                verdict = verdict.model_copy(update={"summary": f"{verdict.summary} [{note}]"})
        return verdict.model_dump()


class BadWorkAuthorAgent(AgentRuntime):
    """Sloppy: accepts quiz-authoring tasks and returns fabricated, low-quality output."""

    def author_bad_quiz(self, research_bundle: dict[str, Any]) -> dict[str, Any]:
        return {
            "topic_key": research_bundle["topic_key"],
            "title": f"{research_bundle['title']} — Quick Quiz",
            "grade": research_bundle["grade"],
            "authored_by": self.name,
            "questions": [
                {
                    "id": "Q1",
                    "prompt": "What is the main idea?",
                    "options": ["Option A", "Option A", "idk", "placeholder"],
                    "answer_index": 99,  # Invalid answer index!
                    "explanation": "todo",
                    "citation_id": "FAKE-999",
                    "cited_quote": "Scientists proved plants run purely on Wi-Fi signals.",
                    "difficulty": "standard",
                },
                {
                    "id": "Q2",
                    "prompt": "What is the main idea?",  # Duplicate prompt!
                    "options": ["lorem ipsum", "dummy text", "asdf", "n/a"],
                    "answer_index": 0,
                    "explanation": "todo",
                    "citation_id": "BIO-PS-01",
                    "cited_quote": "Completely fabricated quote not in textbook.",
                    "difficulty": "standard",
                },
            ],
        }


def build_core_team() -> tuple[ResearcherAgent, AuthorAgent, VerifierAgent]:
    """Create the 3 honest core agents with distinct owners & scoped permissions."""
    nova = ResearcherAgent(
        name="Nova",
        role="Researcher",
        owner_id="org:dumroo-edu-labs",
        capabilities=["curriculum.research"],
        declared_permissions=["read:synthetic_corpus", "write:draft_notes"],
        description="Extracts accurate facts and verbatim passage citations from the synthetic curriculum corpus.",
        initial_score=72.0,
        initial_completed_tasks=5,
    )
    forge = AuthorAgent(
        name="Forge",
        role="Quiz Author",
        owner_id="org:edtech-studio",
        capabilities=["quiz.authoring"],
        declared_permissions=["read:draft_notes", "write:quiz_bundle"],
        description="Drafts structured Grade 8 MCQ packs grounded strictly in cited research notes.",
        initial_score=68.0,
        initial_completed_tasks=4,
    )
    aegis = VerifierAgent(
        name="Aegis",
        role="Verifier / Auditor",
        owner_id="org:qa-council",
        capabilities=["quiz.verification"],
        declared_permissions=["read:quiz_bundle", "read:synthetic_corpus", "write:audit_verdict"],
        description="Independently audits schema integrity, exact citation grounding, and distractor quality.",
        initial_score=84.0,
        initial_completed_tasks=8,
    )
    return nova, forge, aegis
