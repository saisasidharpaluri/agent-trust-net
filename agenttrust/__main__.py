"""Command-line interface for running AgentTrust server, demos, and attacks."""

from __future__ import annotations

import argparse
import sys

import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agenttrust.api import create_app
from agenttrust.attacks import (
    run_bad_work_attack,
    run_fake_reviews_attack,
    run_impersonation_attack,
)
from agenttrust.hub import AgentTrustHub
from agenttrust.models import AttackReport
from agenttrust.orchestrator import run_collaborative_task

console = Console()


def _print_attack_report(report: AttackReport) -> None:
    color = {
        "BLOCKED": "green",
        "CAUGHT": "green",
        "MITIGATED": "yellow",
        "PARTIAL": "red",
    }.get(report.overall_outcome, "cyan")

    table = Table(title=report.title, show_lines=True, header_style="bold cyan")
    table.add_column("Vector", style="bold")
    table.add_column("Outcome", style=color)
    table.add_column("Defense Triggered")
    table.add_column("Detail")
    for att in report.attempts:
        table.add_row(att.vector, att.outcome, att.defense_triggered, att.detail)

    console.print(table)
    console.print(
        Panel(
            f"[bold]Overall:[/bold] [{color}]{report.overall_outcome}[/{color}]\n"
            f"[bold]Network response:[/bold] {report.network_response}\n"
            f"[bold]Honest limitations:[/bold] {report.honest_limitations}\n"
            f"[bold]Reputation summary:[/bold] {report.reputation_summary}",
            title=f"{report.actor} -> {report.target}",
            border_style=color,
        )
    )


def _cmd_serve(args: argparse.Namespace) -> None:
    hub = AgentTrustHub(db_path=args.db, llm_mode=args.llm_mode)
    app = create_app(hub)
    mode_label = (
        f"LLM ({hub.llm_status.provider}: {hub.llm_status.model})"
        if hub.llm_status.mode == "llm"
        else "Deterministic (zero-key default)"
    )
    console.print(
        Panel(
            f"[bold green]AgentTrust Console running[/bold green]\n"
            f"Dashboard: [link=http://{args.host}:{args.port}]http://{args.host}:{args.port}[/link]\n"
            f"API Docs:  [link=http://{args.host}:{args.port}/docs]http://{args.host}:{args.port}/docs[/link]\n"
            f"AI Mode:   {mode_label}\n"
            f"Database:  {args.db}",
            title="AgentTrust v0.1.0",
            border_style="cyan",
        )
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


def _cmd_demo(args: argparse.Namespace) -> None:
    hub = AgentTrustHub(db_path=args.db, llm_mode=args.llm_mode)
    try:
        result = run_collaborative_task(hub, topic_key=args.topic)
        team = result["team"]
        console.print(
            Panel(
                f"[bold green]Run {result['run_id']} COMPLETED[/bold green]\n"
                f"Topic: {result['topic_title']}\n"
                f"AI Mode: [yellow]{result.get('ai_mode', 'deterministic')}[/yellow]\n"
                f"Autonomous Team: [cyan]{team['researcher']}[/cyan] -> "
                f"[cyan]{team['author']}[/cyan] -> [cyan]{team['verifier']}[/cyan]\n"
                f"Self-healed: {result['self_healed']} | Duration: {result['duration_ms']} ms",
                title="3-Agent Collaborative Task",
                border_style="green",
            )
        )
        quiz = result["final_quiz"]
        if quiz:
            q_table = Table(title=quiz["title"], show_lines=True)
            q_table.add_column("#", width=4)
            q_table.add_column("Question")
            q_table.add_column("Answer")
            q_table.add_column("Citation")
            for q in quiz["questions"]:
                q_table.add_row(q["id"], q["prompt"], q["options"][q["answer_index"]], q["citation_id"])
            console.print(q_table)
        ledger_check = hub.verify_ledger()
        console.print(f"[bold]Ledger integrity:[/bold] {ledger_check.reason}")
    finally:
        hub.close()


def _cmd_attack(args: argparse.Namespace) -> None:
    hub = AgentTrustHub(db_path=args.db)
    try:
        targets = (
            ["impersonation", "fake-reviews", "bad-work"]
            if args.name == "all"
            else [args.name]
        )
        for name in targets:
            if name == "impersonation":
                _print_attack_report(run_impersonation_attack(hub))
            elif name == "fake-reviews":
                _print_attack_report(run_fake_reviews_attack(hub))
            elif name == "bad-work":
                _print_attack_report(run_bad_work_attack(hub, topic_key=args.topic))
        ledger_check = hub.verify_ledger()
        console.print(f"\n[bold]Ledger integrity:[/bold] {ledger_check.reason}")
    finally:
        hub.close()


def _cmd_verify_ledger(args: argparse.Namespace) -> None:
    hub = AgentTrustHub(db_path=args.db) if args.db == ":memory:" else _open_readonly_hub(args.db)
    try:
        res = hub.verify_ledger()
        color = "green" if res.valid else "red"
        console.print(f"[{color}]{'VALID' if res.valid else 'TAMPERED'}[/{color}]: {res.reason}")
        if not res.valid:
            sys.exit(1)
    finally:
        hub.close()


def _open_readonly_hub(db_path: str) -> AgentTrustHub:
    """Open an existing DB without wiping/reseeding its ledger."""
    from agenttrust.ledger import AuditLedger
    from agenttrust.store import SQLiteStore

    class _Minimal:
        def __init__(self) -> None:
            self.store = SQLiteStore(db_path)
            self.ledger = AuditLedger(self.store)

        def verify_ledger(self):
            return self.ledger.verify_integrity()

        def close(self) -> None:
            self.store.close()

    return _Minimal()  # type: ignore[return-value]


def main() -> None:
    parser = argparse.ArgumentParser(prog="agenttrust", description="AgentTrust CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Launch the FastAPI server and interactive web dashboard")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--db", default="agenttrust.db")
    p_serve.add_argument("--llm-mode", default=None, choices=["auto", "off", "deterministic", "gemini", "openai"])
    p_serve.set_defaults(func=_cmd_serve)

    p_demo = sub.add_parser("demo", help="Run the 3-agent collaborative quiz pipeline in terminal")
    p_demo.add_argument("--topic", default="photosynthesis", choices=["photosynthesis", "newtons_laws", "water_cycle", "circuits"])
    p_demo.add_argument("--db", default=":memory:")
    p_demo.add_argument("--llm-mode", default=None, choices=["auto", "off", "deterministic", "gemini", "openai"])
    p_demo.set_defaults(func=_cmd_demo)

    p_att = sub.add_parser("attack", help="Run one or all mandatory attack simulations")
    p_att.add_argument("name", choices=["impersonation", "fake-reviews", "bad-work", "all"])
    p_att.add_argument("--topic", default="photosynthesis", choices=["photosynthesis", "newtons_laws", "water_cycle", "circuits"])
    p_att.add_argument("--db", default=":memory:")
    p_att.set_defaults(func=_cmd_attack)

    p_ver = sub.add_parser("verify-ledger", help="Verify SHA-256 hash-chain integrity of audit ledger")
    p_ver.add_argument("--db", default="agenttrust.db")
    p_ver.set_defaults(func=_cmd_verify_ledger)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
