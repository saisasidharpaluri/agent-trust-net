"""Optional dual-mode LLM adapter for AgentTrust (Gemini / OpenAI / deterministic).

Zero-key deterministic mode is the rock-solid default so judges can reproduce
every demo and attack immediately without API keys. When GEMINI_API_KEY or
OPENAI_API_KEY is set (and AGENTTRUST_LLM_PROVIDER is not 'off'), Forge drafts
fresh MCQs directly from raw passage text (no seed_options) and Aegis adds a
semantic LLM-as-judge check on top of the deterministic verification gate.

No API keys are ever hardcoded, stored in SQLite, or logged.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

from agenttrust.models import VerificationCheck


@dataclass(frozen=True)
class LLMStatus:
    mode: str  # "deterministic" | "llm"
    provider: str  # "none" | "gemini" | "openai"
    model: str
    reason: str


class LLMBackend(Protocol):
    """Minimal pluggable interface so tests can mock LLMs with zero network calls."""

    provider: str
    model: str

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]: ...


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


class GeminiBackend:
    """Lazy wrapper around google-genai (only imported when GEMINI_API_KEY is used)."""

    provider = "gemini"

    def __init__(self, api_key: str, model: str | None = None) -> None:
        self._api_key = api_key
        self.model = model or os.getenv("AGENTTRUST_GEMINI_MODEL", "gemini-2.5-flash")

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self._api_key)
        response = client.models.generate_content(
            model=self.model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.2,
                response_mime_type="application/json",
            ),
        )
        raw = response.text or ""
        return json.loads(_strip_json_fences(raw))


class OpenAIBackend:
    """Lazy wrapper around openai (only imported when OPENAI_API_KEY is used)."""

    provider = "openai"

    def __init__(self, api_key: str, model: str | None = None) -> None:
        self._api_key = api_key
        self.model = model or os.getenv("AGENTTRUST_OPENAI_MODEL", "gpt-4o-mini")

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        from openai import OpenAI

        client = OpenAI(api_key=self._api_key)
        response = client.chat.completions.create(
            model=self.model,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        raw = response.choices[0].message.content or ""
        return json.loads(_strip_json_fences(raw))


def resolve_llm_backend(requested_mode: str | None = None) -> tuple[LLMBackend | None, LLMStatus]:
    """Select an optional LLM backend strictly from environment variables.

    `requested_mode` (or AGENTTRUST_LLM_PROVIDER):
      - "off" / "deterministic": always use deterministic mode
      - "gemini": use GEMINI_API_KEY if present
      - "openai": use OPENAI_API_KEY if present
      - "auto" (default): prefer GEMINI_API_KEY, then OPENAI_API_KEY, else deterministic
    """
    choice = (requested_mode or os.getenv("AGENTTRUST_LLM_PROVIDER", "auto")).strip().lower()
    if choice in ("off", "none", "deterministic"):
        return None, LLMStatus(
            mode="deterministic",
            provider="none",
            model="local-deterministic",
            reason="Deterministic mode explicitly selected.",
        )

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()

    if choice in ("auto", "gemini") and gemini_key:
        backend = GeminiBackend(gemini_key)
        return backend, LLMStatus(
            mode="llm",
            provider=backend.provider,
            model=backend.model,
            reason="Active via GEMINI_API_KEY environment variable.",
        )

    if choice in ("auto", "openai") and openai_key:
        backend = OpenAIBackend(openai_key)
        return backend, LLMStatus(
            mode="llm",
            provider=backend.provider,
            model=backend.model,
            reason="Active via OPENAI_API_KEY environment variable.",
        )

    return None, LLMStatus(
        mode="deterministic",
        provider="none",
        model="local-deterministic",
        reason=(
            f"Requested '{choice}' but no matching API key env var was set; "
            "using zero-key deterministic mode."
            if choice not in ("auto",)
            else "No GEMINI_API_KEY or OPENAI_API_KEY set; using zero-key deterministic mode."
        ),
    )


def author_quiz_with_llm(
    backend: LLMBackend,
    *,
    topic_key: str,
    title: str,
    grade: str,
    passages: list[dict[str, Any]],
    authored_by: str,
) -> dict[str, Any]:
    """Ask an LLM to author 4 structured MCQs strictly from raw passage text (no seed options)."""
    raw_passages = [
        {"citation_id": p["citation_id"], "text": p["quote"]}
        for p in passages
    ]
    system_prompt = (
        "You are Forge, a careful educational quiz author. Generate accurate multiple-choice "
        "questions grounded STRICTLY in the provided passages. Return valid JSON only."
    )
    user_prompt = json.dumps(
        {
            "instruction": (
                f"Create exactly {len(raw_passages)} {grade} multiple-choice questions (1 per passage). "
                "Each question must include: id ('Q1'..), prompt, options (4 distinct strings), "
                "answer_index (0..3 integer), explanation (25+ chars grounded in passage), "
                "citation_id (exact match), cited_quote (verbatim substring copied from that passage's text), "
                "difficulty ('standard' or 'challenge')."
            ),
            "topic_title": title,
            "passages": raw_passages,
            "required_json_shape": {
                "questions": [
                    {
                        "id": "Q1",
                        "prompt": "...",
                        "options": ["...", "...", "...", "..."],
                        "answer_index": 0,
                        "explanation": "...",
                        "citation_id": "EXACT-ID",
                        "cited_quote": "verbatim quote from passage",
                        "difficulty": "standard",
                    }
                ]
            },
        }
    )
    data = backend.generate_json(system_prompt, user_prompt)
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise ValueError("LLM response missing non-empty 'questions' list.")

    return {
        "topic_key": topic_key,
        "title": f"{title} — Verified Quiz Pack",
        "grade": grade,
        "authored_by": authored_by,
        "generation_mode": f"llm:{backend.provider}:{backend.model}",
        "questions": questions,
    }


def judge_quiz_semantics_with_llm(
    backend: LLMBackend,
    *,
    quiz_bundle: dict[str, Any],
    corpus_chunks: dict[str, dict[str, str]],
) -> VerificationCheck:
    """Use an LLM-as-judge to catch subtle scientific or pedagogical errors beyond heuristics."""
    referenced = {
        str(q.get("citation_id", "")): corpus_chunks[str(q.get("citation_id", ""))]["text"]
        for q in (quiz_bundle.get("questions") or [])
        if str(q.get("citation_id", "")) in corpus_chunks
    }
    system_prompt = (
        "You are Aegis, an independent educational QA auditor. Check whether every question's "
        "marked answer and explanation are scientifically accurate and faithfully supported by "
        "the cited passage. Return JSON: {\"passed\": true|false, \"reason\": \"concise explanation\"}."
    )
    user_prompt = json.dumps(
        {
            "source_passages": referenced,
            "quiz_questions": quiz_bundle.get("questions", []),
        }
    )
    verdict = backend.generate_json(system_prompt, user_prompt)
    passed = bool(verdict.get("passed", False))
    reason = str(verdict.get("reason", "No explanation returned by LLM judge.")).strip()
    return VerificationCheck(
        name="llm_semantic_judge",
        layer="LAYER_2_AUDITOR",
        passed=passed,
        detail=f"[{backend.provider}:{backend.model}] {reason}",
    )
