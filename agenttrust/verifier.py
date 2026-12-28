"""Dual-layer verification gate for quiz artifacts.

Layer 1: Deterministic schema, uniqueness, and exact corpus citation lookup.
Layer 2: Semantic grounding & anti-junk checks performed by the auditor agent.
"""

from __future__ import annotations

import re
from typing import Any

from agenttrust.crypto import canonical_json, sha256_hex
from agenttrust.models import VerificationCheck, VerificationVerdict

JUNK_MARKERS = (
    "lorem ipsum",
    "todo",
    "tbd",
    "placeholder",
    "dummy text",
    "asdf",
    "fake answer",
    "n/a",
    "idk",
    "whatever",
)

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "are", "was",
    "were", "have", "has", "had", "not", "but", "what", "when", "where", "which",
    "who", "how", "why", "its", "their", "they", "them", "can", "will", "would",
    "about", "more", "some", "most", "also", "used", "using", "through", "between",
    "during", "such", "than", "then", "very", "only", "both", "each", "other",
}


def _keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z]{4,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def verify_quiz_bundle(
    quiz_bundle: dict[str, Any],
    corpus_chunks: dict[str, dict[str, str]],
    *,
    expected_count: int = 4,
    verifier_id: str | None = None,
) -> VerificationVerdict:
    """Validate an authored quiz pack against the synthetic source corpus."""
    checks: list[VerificationCheck] = []
    questions = quiz_bundle.get("questions")

    # --- Layer 1: Schema & structure ---
    valid_list = isinstance(questions, list) and len(questions) >= expected_count
    checks.append(
        VerificationCheck(
            name="question_count",
            layer="LAYER_1_SCHEMA",
            passed=valid_list,
            detail=(
                f"Found {len(questions) if isinstance(questions, list) else 0} questions "
                f"(expected >= {expected_count})."
            ),
        )
    )
    if not isinstance(questions, list) or len(questions) == 0:
        evidence = sha256_hex(canonical_json({"bundle": quiz_bundle, "checks": [c.model_dump() for c in checks]}))
        return VerificationVerdict(
            passed=False,
            quality_score=0.0,
            summary="Artifact rejected: missing or empty 'questions' array.",
            checks=checks,
            evidence_sha256=evidence,
            verifier_id=verifier_id,
        )

    # Unique prompts
    prompts = [str(q.get("prompt", "")).strip().lower() for q in questions]
    unique_prompts = len(set(prompts)) == len(prompts) and all(len(p) >= 12 for p in prompts)
    checks.append(
        VerificationCheck(
            name="unique_prompts",
            layer="LAYER_1_SCHEMA",
            passed=unique_prompts,
            detail="All question prompts are unique and descriptive." if unique_prompts else "Duplicate or too-short question prompts detected.",
        )
    )

    # Options & answer index
    options_ok = True
    bad_opt_detail: list[str] = []
    for idx, q in enumerate(questions, start=1):
        opts = q.get("options")
        ans_idx = q.get("answer_index")
        if not isinstance(opts, list) or len(opts) != 4:
            options_ok = False
            bad_opt_detail.append(f"Q{idx}: must have exactly 4 options")
            continue
        cleaned = [str(o).strip().lower() for o in opts]
        if any(not c for c in cleaned) or len(set(cleaned)) != 4:
            options_ok = False
            bad_opt_detail.append(f"Q{idx}: empty or duplicate distractor options")
        if not isinstance(ans_idx, int) or isinstance(ans_idx, bool) or not (0 <= ans_idx <= 3):
            options_ok = False
            bad_opt_detail.append(f"Q{idx}: invalid answer_index {ans_idx!r}")
    checks.append(
        VerificationCheck(
            name="options_and_answer_key",
            layer="LAYER_1_SCHEMA",
            passed=options_ok,
            detail="All questions have 4 distinct options and valid answer indices." if options_ok else "; ".join(bad_opt_detail),
        )
    )

    # Exact corpus citation lookup (anti-hallucination gate)
    citations_ok = True
    citation_issues: list[str] = []
    for idx, q in enumerate(questions, start=1):
        cid = str(q.get("citation_id", "")).strip()
        quote = str(q.get("cited_quote", "")).strip()
        chunk = corpus_chunks.get(cid)
        if not chunk:
            citations_ok = False
            citation_issues.append(f"Q{idx}: unknown citation_id '{cid}'")
        elif not quote or quote.lower() not in chunk["text"].lower():
            citations_ok = False
            citation_issues.append(f"Q{idx}: fabricated or altered quote not found in '{cid}'")
    checks.append(
        VerificationCheck(
            name="citation_grounding",
            layer="LAYER_1_SCHEMA",
            passed=citations_ok,
            detail="Every citation_id and quoted snippet matches the verified source corpus." if citations_ok else "; ".join(citation_issues),
        )
    )

    # --- Layer 2: Auditor semantic grounding & anti-junk checks ---
    junk_found: list[str] = []
    for idx, q in enumerate(questions, start=1):
        blob = " ".join(
            [
                str(q.get("prompt", "")),
                str(q.get("explanation", "")),
                " ".join(str(o) for o in (q.get("options") or [])),
            ]
        ).lower()
        hits = [m for m in JUNK_MARKERS if m in blob]
        if hits:
            junk_found.append(f"Q{idx}: contains placeholder/junk marker ({', '.join(hits)})")
    anti_junk_ok = len(junk_found) == 0
    checks.append(
        VerificationCheck(
            name="anti_junk_filter",
            layer="LAYER_2_AUDITOR",
            passed=anti_junk_ok,
            detail="No placeholder, filler, or junk markers detected." if anti_junk_ok else "; ".join(junk_found),
        )
    )

    # Grounding overlap between correct answer + explanation and cited chunk
    grounding_ok = True
    grounding_issues: list[str] = []
    for idx, q in enumerate(questions, start=1):
        cid = str(q.get("citation_id", "")).strip()
        chunk = corpus_chunks.get(cid)
        opts = q.get("options") or []
        ans_idx = q.get("answer_index")
        explanation = str(q.get("explanation", "")).strip()
        if not chunk or not isinstance(ans_idx, int) or not (0 <= ans_idx < len(opts)):
            grounding_ok = False
            grounding_issues.append(f"Q{idx}: cannot verify answer grounding without valid citation/answer")
            continue
        ans_kw = _keywords(str(opts[ans_idx]))
        exp_kw = _keywords(explanation)
        chunk_kw = _keywords(chunk["text"])
        if len(explanation) < 20:
            grounding_ok = False
            grounding_issues.append(f"Q{idx}: explanation too brief ({len(explanation)} chars)")
        elif len((ans_kw | exp_kw) & chunk_kw) < 2:
            grounding_ok = False
            grounding_issues.append(
                f"Q{idx}: answer/explanation lacks keyword grounding in cited passage '{cid}'"
            )
    checks.append(
        VerificationCheck(
            name="answer_explanation_grounding",
            layer="LAYER_2_AUDITOR",
            passed=grounding_ok,
            detail="Every answer key and explanation is grounded in its cited source passage." if grounding_ok else "; ".join(grounding_issues),
        )
    )

    explanations = [str(q.get("explanation", "")).strip().lower() for q in questions]
    unique_exp = len(set(explanations)) == len(explanations)
    checks.append(
        VerificationCheck(
            name="unique_explanations",
            layer="LAYER_2_AUDITOR",
            passed=unique_exp,
            detail="All explanations are distinct." if unique_exp else "Repeated copy-pasted explanations detected.",
        )
    )

    passed_count = sum(1 for c in checks if c.passed)
    quality_score = round(passed_count / len(checks), 3)
    all_passed = all(c.passed for c in checks)

    failed_names = [c.name for c in checks if not c.passed]
    summary = (
        f"VERIFIED PASS ({passed_count}/{len(checks)} checks, quality={quality_score:.2f})."
        if all_passed
        else f"VERIFIED FAIL ({passed_count}/{len(checks)} checks passed; failed: {', '.join(failed_names)})."
    )
    evidence_sha = sha256_hex(
        canonical_json({"bundle": quiz_bundle, "checks": [c.model_dump() for c in checks]})
    )
    return VerificationVerdict(
        passed=all_passed,
        quality_score=quality_score,
        summary=summary,
        checks=checks,
        evidence_sha256=evidence_sha,
        verifier_id=verifier_id,
    )
