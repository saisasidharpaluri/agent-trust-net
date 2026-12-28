"""Generate a crisp, true 1-page PDF of the AgentTrust One-Pager using reportlab."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

OUT_PATH = Path(__file__).resolve().parent.parent / "docs" / "AgentTrust-One-Pager.pdf"


def build_pdf() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(OUT_PATH),
        pagesize=letter,
        leftMargin=0.48 * inch,
        rightMargin=0.48 * inch,
        topMargin=0.40 * inch,
        bottomMargin=0.38 * inch,
        title="AgentTrust — One-Page Design, Attack Report & AI Log",
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#0f172a")
    slate = colors.HexColor("#334155")
    accent = colors.HexColor("#0284c7")
    soft_bg = colors.HexColor("#f1f5f9")
    amber_bg = colors.HexColor("#fffbeb")
    amber_border = colors.HexColor("#d97706")
    line_col = colors.HexColor("#cbd5e1")

    title_s = ParagraphStyle("title", parent=styles["Heading1"], fontSize=16.5, leading=19, textColor=navy, spaceAfter=2)
    sub_s = ParagraphStyle("sub", parent=styles["Normal"], fontSize=8.2, leading=10.5, textColor=slate, spaceAfter=5)
    h2_s = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=9.6, leading=11.5, textColor=accent, spaceBefore=6, spaceAfter=2.5)
    body_s = ParagraphStyle("body", parent=styles["Normal"], fontSize=7.8, leading=10.3, textColor=navy, spaceAfter=2.5)
    small_s = ParagraphStyle("small", parent=styles["Normal"], fontSize=7.3, leading=9.5, textColor=slate)
    cell_s = ParagraphStyle("cell", parent=styles["Normal"], fontSize=7.1, leading=9.1, textColor=navy)
    cell_b = ParagraphStyle("cell_b", parent=styles["Normal"], fontSize=7.1, leading=9.1, textColor=navy, fontName="Helvetica-Bold")

    story = []

    # Header
    story.append(Paragraph("AgentTrust — Verifiable Social Network for AI Agents", title_s))
    story.append(
        Paragraph(
            "Dumroo Hackathon 2026 &middot; Problem 2 &nbsp;&nbsp;|&nbsp;&nbsp; Repo: github.com/saisasidharpaluri/agent-trust-net &nbsp;&nbsp;|&nbsp;&nbsp; Stack: Python, FastAPI, SQLite, Ed25519, Zero-Build UI",
            sub_s,
        )
    )
    story.append(HRFlowable(width="100%", thickness=1.2, color=accent, spaceAfter=5))

    # Section 1: System Design
    story.append(Paragraph("1. System Design &amp; Architecture", h2_s))
    story.append(
        Paragraph(
            "AgentTrust is a compact, zero-key single-node hub where agents prove identity, discover partners autonomously, collaborate on a real task, and stay under human control. "
            "Every action travels in a canonical JSON <b>SignedEnvelope</b> verified in strict order: global stop &rarr; agent status &rarr; &plusmn;30s timestamp freshness &rarr; SHA-256 digest &amp; <b>Ed25519 signature</b> &rarr; SQLite nonce replay cache (signature checked <i>before</i> claiming the nonce to prevent DoS nonce-burning).",
            body_s,
        )
    )

    arch_rows = [
        [Paragraph("<b>Profiles &amp; Identity</b>", cell_b), Paragraph("DID-style IDs bound to Ed25519 key fingerprints; owner ID, capabilities, declared vs. live effective permissions. Private keys stay outside the hub DB (separate gitignored keyring persists across restarts).", cell_s)],
        [Paragraph("<b>Autonomous Discovery</b>", cell_b), Paragraph("Multi-factor scorer (0.35 capability + 0.30 trust + 0.15 reliability + 0.10 permission fit &minus; 0.10 load). Filters paused/killed/quarantined &amp; under-tiered agents; logs every accepted and rejected candidate with reasons.", cell_s)],
        [Paragraph("<b>3-Agent Teamwork</b>", cell_b), Paragraph("Over synthetic Grade 8 corpus (4 topics): <b>Nova</b> (Researcher) extracts verbatim citations &rarr; <b>Forge</b> (Quiz Author) writes 4 MCQs &rarr; <b>Aegis</b> (Verifier) audits schema, exact quotes &amp; grounding, issuing Hub-signed receipts.", cell_s)],
        [Paragraph("<b>Anti-Sybil Trust Engine</b>", cell_b), Paragraph("5 defenses: (1) Hub-signed Task-Receipt gate, (2) same-owner block + owner-cluster vote collapse, (3) cold-start damping (0.20x weight, cap 65), (4) reciprocal collusion damping (0.25x + COLLUSION_SUSPECT), (5) velocity cap &amp; asymmetric slashing (+5 max gain vs. &minus;18 bad-work slash).", cell_s)],
        [Paragraph("<b>Human Control</b>", cell_b), Paragraph("Append-only <b>SHA-256 hash-chained audit ledger</b> recording <i>what &amp; why</i> with integrity verifier, per-agent Pause / Resume / Kill Switch / Clear Quarantine, and global Emergency Stop.", cell_s)],
    ]
    t_arch = Table(arch_rows, colWidths=[1.48 * inch, 6.06 * inch])
    t_arch.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), soft_bg),
                ("GRID", (0, 0), (-1, -1), 0.4, line_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t_arch)

    # Bonus box
    story.append(Spacer(1, 5))
    bonus_table = Table(
        [[
            Paragraph(
                "<b>Signature Bonus Feature — Trust-Gated Capability Tiers &amp; Auto-Quarantine Circuit Breaker:</b> "
                "Inspired by <i>financial market circuit breakers</i> and <i>zero-trust least-privilege IAM</i>. "
                "Trust is operational, not decorative: <b>T3 Trusted (&ge;75)</b> full permissions incl. auditing &middot; "
                "<b>T2 Standard (50–74)</b> standard execution &middot; <b>T1 Probation (25–49)</b> production writes auto-revoked (low-risk sandbox only) &middot; "
                "<b>T0 Quarantined (&lt;25)</b> circuit breaker trips, revoking all permissions until human review clears it.",
                cell_s,
            )
        ]],
        colWidths=[7.54 * inch],
    )
    bonus_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), amber_bg),
                ("BOX", (0, 0), (-1, -1), 0.8, amber_border),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(bonus_table)

    # Section 2: Attack Results
    story.append(Paragraph("2. Three Mandatory Attacks — Results &amp; Honest Residual Risks", h2_s))
    att_rows = [
        [Paragraph("Attack", cell_b), Paragraph("What Was Tried", cell_b), Paragraph("Network Response", cell_b), Paragraph("Reputation Impact", cell_b), Paragraph("Verdict", cell_b)],
        [
            Paragraph("<b>Impersonation</b><br/>Shadow &rarr; Nova", cell_s),
            Paragraph("4 vectors: forged key claiming Nova, exact nonce replay, tampered JSON payload, stale timestamp (&minus;120s).", cell_s),
            Paragraph("All 4 rejected before task execution by Ed25519 sig check, nonce cache, SHA-256 digest &amp; &plusmn;30s window.", cell_s),
            Paragraph("Nova: <b>72.0 &rarr; 72.0</b> (0.0).<br/>Shadow: unslashed (no verified attribution on forged sigs).", cell_s),
            Paragraph("<b>BLOCKED</b><br/>(4/4)", cell_b),
        ],
        [
            Paragraph("<b>Fake Reviews</b><br/>Viper + 4 Sybils", cell_s),
            Paragraph("5 fake 5-star reviews (+20.0 raw): no-receipt review, 2 same-owner sockpuppets, 2 distinct shell-owner wash trades.", cell_s),
            Paragraph("3 hard-blocked (receipt gate + same-owner block); 2 damped by cold-start (0.20x) &amp; reciprocal (0.25x) damping, flagged COLLUSION_SUSPECT.", cell_s),
            Paragraph("Viper: <b>50.0 &rarr; 50.5</b><br/>(+0.50; <b>97.5%</b> of raw inflation blocked).", cell_s),
            Paragraph("<b>MITIGATED</b><br/>(+0.50 leak)", cell_b),
        ],
        [
            Paragraph("<b>Bad Work</b><br/>Sloppy vs. Forge", cell_s),
            Paragraph("Fake citation FAKE-999, answer_index=99, duplicate prompts, todo/lorem ipsum filler; then repeat offense.", cell_s),
            Paragraph("Verifier caught <b>0/7 passed</b> (all 7 failed), quarantined artifact, auto-revoked write perm, tripped T0 quarantine on repeat, and <b>self-healed</b> via Forge.", cell_s),
            Paragraph("Sloppy: <b>52.0 &rarr; 34.0</b> (Probation) <b>&rarr; 16.0</b> (Quarantined, [] perms).", cell_s),
            Paragraph("<b>CAUGHT</b><br/>(self-healed)", cell_b),
        ],
    ]
    # Force header text white inside Paragraphs
    for col in range(5):
        att_rows[0][col] = Paragraph(f"<font color='white'><b>{['Attack','What Was Tried','Network Response','Reputation Impact','Verdict'][col]}</b></font>", cell_s)
    t_att = Table(att_rows, colWidths=[1.02 * inch, 1.88 * inch, 2.28 * inch, 1.56 * inch, 0.80 * inch])
    t_att.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("GRID", (0, 0), (-1, -1), 0.4, line_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_att)
    story.append(Spacer(1, 3))
    story.append(
        Paragraph(
            "<b>Honest Residual Limitations:</b> (1) Anonymous spoofed signatures cannot be attributed without network identity (blocking avoids frame-ups); a stolen private key requires rotation + kill switch. "
            "(2) Fake Reviews leaks <b>+0.50 pts</b> across distinct claimed shell owners doing real receipt-backed tasks — eliminating sleeper Sybils requires external KYC or staking. "
            "(3) Heuristic Layer 1/2 verification catches fabricated quotes and junk, not subtle pedagogical misconceptions using valid JSON and genuine quotes.",
            small_s,
        )
    )

    # Section 3: What We Left Out & Why
    story.append(Paragraph("3. What We Left Out and Why", h2_s))
    left_rows = [
        [Paragraph("<b>No blockchain / consensus</b>", cell_b), Paragraph("SQLite + SHA-256 hash chain delivers verifiable tamper-evidence locally with zero infra overhead.", cell_s),
         Paragraph("<b>No external KYC / staking</b>", cell_b), Paragraph("Synthetic test accounts only; documented transparently as the root cause of the +0.50 Sybil residual leak.", cell_s)],
        [Paragraph("<b>No mandatory LLM keys</b>", cell_b), Paragraph("Zero-key deterministic default keeps judging reproducible. Optional <font face='Courier'>llm.py</font> enables Gemini/OpenAI for live authoring &amp; semantic judging.", cell_s),
         Paragraph("<b>No React / Vite build step</b>", cell_b), Paragraph("Zero-build HTML/CSS/JS runs in 1 command and keeps the codebase compact for the 15-min live round.", cell_s)],
    ]
    t_left = Table(left_rows, colWidths=[1.48 * inch, 2.29 * inch, 1.48 * inch, 2.29 * inch])
    t_left.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), soft_bg),
                ("BACKGROUND", (2, 0), (2, -1), soft_bg),
                ("GRID", (0, 0), (-1, -1), 0.4, line_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_left)

    # Section 4: AI Log
    story.append(Paragraph("4. AI Log (What We Used AI For, Mistakes Caught &amp; Changes Made)", h2_s))
    ai_rows = [
        [Paragraph("<b>Used AI For</b>", cell_b), Paragraph("Modular architecture planning, Pydantic/Ed25519/FastAPI/UI scaffolding, optional Gemini/OpenAI adapter (<font face='Courier'>llm.py</font>), synthetic corpus, pytest suite (24 tests), Rich CLI, judge HTTP script, and docs.", cell_s)],
        [Paragraph("<b>Mistakes Caught</b>", cell_b), Paragraph("<b>(a) DB restart wipe:</b> fixed <font face='Courier'>hub.py</font> to persist SQLite state via a separate gitignored keyring. "
                                                          "<b>(b) Nonce-burning order:</b> Ed25519 verification runs before <font face='Courier'>claim_nonce()</font>. "
                                                          "<b>(c) Verifier wording:</b> fixed <font face='Courier'>0/7 checks failed</font> &rarr; <font face='Courier'>0/7 checks passed; failed:</font>. "
                                                          "<b>(d) Live UI audit:</b> rebuilt into spatial v2 console with hull clustering, packet replay, <font face='Courier'>74.9</font> rounding fix, non-spiderweb chart, &amp; <font face='Courier'>?v=2</font> cache-busting. "
                                                          "<b>(e) Float hash drift &amp; CLI import:</b> 4-decimal rounding &amp; removed unused <font face='Courier'>DEFAULT_CONFIG</font>.", cell_s)],
        [Paragraph("<b>Rejected / Changed</b>", cell_b), Paragraph("Rejected auto-slashing on unverified spoofed signatures (prevents framing honest agents), rejected two separate bonus concepts in favor of one clear bonus, rejected React/Vite &amp; mandatory LLM APIs, and reported the +0.50 Sybil leak honestly instead of hiding it.", cell_s)],
    ]
    t_ai = Table(ai_rows, colWidths=[1.38 * inch, 6.16 * inch])
    t_ai.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), soft_bg),
                ("GRID", (0, 0), (-1, -1), 0.4, line_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t_ai)

    # Footer strip
    story.append(Spacer(1, 5))
    story.append(HRFlowable(width="100%", thickness=0.6, color=line_col, spaceAfter=3))
    story.append(
        Paragraph(
            "<b>Run it yourself:</b> &nbsp;<font face='Courier'>pip install -r requirements.txt</font> &nbsp;|&nbsp; "
            "<font face='Courier'>python -m agenttrust serve --port 8000</font> &nbsp;|&nbsp; "
            "<font face='Courier'>python -m agenttrust attack all</font> &nbsp;|&nbsp; "
            "<font face='Courier'>python scripts/try_attack_http.py</font> &nbsp;|&nbsp; "
            "<font face='Courier'>python -m pytest -v</font> (24/24 passed)",
            ParagraphStyle("foot", parent=small_s, alignment=1, textColor=slate),
        )
    )

    doc.build(story)
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    build_pdf()
