"""Eval harness for SROP routing accuracy.

Usage:
    python eval/run_eval.py [--base-url http://localhost:8000] [--user-id eval_user]

Runs a predefined set of queries against a live SROP server and reports:
- Per-query routing decision
- Overall routing accuracy
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass

import httpx

try:
    from rich.console import Console
    from rich.table import Table

    _rich = True
except ImportError:
    _rich = False

# ── Eval cases ────────────────────────────────────────────────────────────────
# Each case: (query, expected_agent, description)
EVAL_CASES: list[tuple[str, str, str]] = [
    (
        "How do I rotate a deploy key?",
        "knowledge_agent",
        "Deploy key rotation — product how-to",
    ),
    (
        "What is the Pro plan's build minute limit?",
        "knowledge_agent",
        "Plan tier limits — billing docs",
    ),
    (
        "How do I create a webhook to notify Slack on build failure?",
        "knowledge_agent",
        "Webhook creation — integration docs",
    ),
    (
        "Explain branch protection rules",
        "knowledge_agent",
        "Branch protection — permissions docs",
    ),
    (
        "How do I add an environment secret for production?",
        "knowledge_agent",
        "Environment secrets — deployments docs",
    ),
    (
        "Show me my last 5 builds",
        "account_agent",
        "Recent builds — account data",
    ),
    (
        "What is my current build quota usage?",
        "account_agent",
        "Build quota — account status",
    ),
    (
        "Are there any failed builds on my account?",
        "account_agent",
        "Failed builds filter — account data",
    ),
    (
        "Create a support ticket: builds failing on main since the last deploy",
        "escalation_agent",
        "Ticket creation — escalation",
    ),
    (
        "I need to escalate an issue with my billing",
        "escalation_agent",
        "Billing escalation — ticket",
    ),
]


@dataclass
class EvalResult:
    query: str
    expected: str
    actual: str
    correct: bool
    reply_snippet: str
    latency_ms: float


# ── HTTP helpers ───────────────────────────────────────────────────────────────

async def _create_session(client: httpx.AsyncClient, base_url: str, user_id: str) -> str:
    resp = await client.post(
        f"{base_url}/v1/sessions",
        json={"user_id": user_id, "plan_tier": "pro"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["session_id"]


async def _send_message(
    client: httpx.AsyncClient,
    base_url: str,
    session_id: str,
    message: str,
) -> dict:
    import time

    start = time.monotonic()
    resp = await client.post(
        f"{base_url}/v1/chat/{session_id}",
        json={"message": message},
        timeout=60,
    )
    latency_ms = (time.monotonic() - start) * 1000
    resp.raise_for_status()
    data = resp.json()
    data["_latency_ms"] = latency_ms
    return data


# ── Main eval loop ─────────────────────────────────────────────────────────────

async def run_eval(base_url: str, user_id: str) -> list[EvalResult]:
    results: list[EvalResult] = []

    async with httpx.AsyncClient() as client:
        # Use a fresh session per query so routing is independent
        for query, expected_agent, description in EVAL_CASES:
            session_id = await _create_session(client, base_url, f"{user_id}_{len(results)}")
            try:
                data = await _send_message(client, base_url, session_id, query)
                actual = data.get("routed_to", "unknown")
                reply = data.get("reply", "")
                latency = data.get("_latency_ms", 0.0)
            except Exception as exc:
                actual = f"ERROR: {exc}"
                reply = ""
                latency = 0.0

            results.append(
                EvalResult(
                    query=query,
                    expected=expected_agent,
                    actual=actual,
                    correct=(actual == expected_agent),
                    reply_snippet=reply[:80],
                    latency_ms=round(latency, 1),
                )
            )

    return results


def _print_results(results: list[EvalResult]) -> None:
    correct = sum(1 for r in results if r.correct)
    accuracy = correct / len(results) * 100 if results else 0.0

    if _rich:
        console = Console()
        table = Table(title="SROP Routing Eval", show_lines=True)
        table.add_column("Query", max_width=40, overflow="fold")
        table.add_column("Expected", style="cyan")
        table.add_column("Actual", style="magenta")
        table.add_column("✓", justify="center", width=3)
        table.add_column("Latency", justify="right", width=10)

        for r in results:
            table.add_row(
                r.query,
                r.expected,
                r.actual,
                "[green]✓[/green]" if r.correct else "[red]✗[/red]",
                f"{r.latency_ms:.0f}ms",
            )

        console.print(table)
        console.print(
            f"\n[bold]Routing accuracy: {correct}/{len(results)} ({accuracy:.1f}%)[/bold]"
        )
    else:
        for r in results:
            mark = "PASS" if r.correct else "FAIL"
            print(f"[{mark}] {r.query[:50]!r:50s}  expected={r.expected}  actual={r.actual}")
        print(f"\nRouting accuracy: {correct}/{len(results)} ({accuracy:.1f}%)")

    return accuracy


def main() -> None:
    parser = argparse.ArgumentParser(description="SROP eval harness")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--user-id", default="eval_user")
    args = parser.parse_args()

    results = asyncio.run(run_eval(args.base_url, args.user_id))
    accuracy = _print_results(results)

    # Exit non-zero if accuracy < 70%
    sys.exit(0 if accuracy >= 70.0 else 1)


if __name__ == "__main__":
    main()
