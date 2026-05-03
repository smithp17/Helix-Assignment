"""EscalationAgent: creates support tickets (Extension E2).

E2 requirement: ticket_id is stored in ADK session state after creation so
follow-up turns can reference it via {last_ticket_id} in agent instructions.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from google.adk.agents import LlmAgent
from google.adk.tools.tool_context import ToolContext

from app.config import settings

log = logging.getLogger(__name__)

# Module-level db session factory injected at startup to avoid circular imports.
# Set by app/main.py after DB is initialised.
_db_session_factory = None  # type: ignore[assignment]


def set_db_session_factory(factory) -> None:  # type: ignore[type-arg]
    global _db_session_factory
    _db_session_factory = factory


def create_ticket(
    user_id: str,
    summary: str,
    priority: str = "medium",
    tool_context: ToolContext | None = None,
) -> dict:
    """Create a support ticket and return the ticket ID.

    Args:
        user_id: The user requesting support.
        summary: Brief description of the issue.
        priority: One of 'low', 'medium', 'high', 'critical' (default 'medium').
        tool_context: ADK tool context — used to persist ticket_id in session state.

    Returns:
        Dict with ticket_id, status, and created_at.
    """
    valid_priorities = {"low", "medium", "high", "critical"}
    if priority not in valid_priorities:
        priority = "medium"

    ticket_id = _write_ticket_sync(user_id, summary, priority)

    # Store ticket_id in ADK session state (E2 requirement) so follow-up turns
    # can reference {last_ticket_id} without the user repeating themselves.
    if tool_context is not None:
        try:
            tool_context.state["last_ticket_id"] = ticket_id
            tool_context.state["last_ticket_priority"] = priority
        except Exception:
            log.debug("Could not write ticket_id to session state", exc_info=True)

    return {
        "ticket_id": ticket_id,
        "status": "open",
        "priority": priority,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "message": f"Ticket {ticket_id} created. Our support team will respond within 24 hours.",
    }


def _write_ticket_sync(user_id: str, summary: str, priority: str) -> str:
    """Write a Ticket row to the DB, returning the new ticket ID."""
    import uuid

    from app.db.models import Ticket

    ticket_id = str(uuid.uuid4())

    if _db_session_factory is None:
        # Tests or misconfigured — return a fake ID
        log.warning("No DB session factory set; ticket not persisted")
        return ticket_id

    async def _write() -> None:
        async with _db_session_factory() as db:
            ticket = Ticket(
                id=ticket_id,
                session_id="unknown",
                user_id=user_id,
                summary=summary,
                priority=priority,
            )
            db.add(ticket)
            await db.commit()

    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # Schedule coroutine without blocking — ticket write is best-effort
            loop.create_task(_write())
        else:
            loop.run_until_complete(_write())
    except Exception:
        log.exception("Failed to persist ticket to DB")

    return ticket_id


# ── Agent definition ───────────────────────────────────────────────────────────

ESCALATION_INSTRUCTION = """You are the Helix Escalation Agent — you create support tickets for issues
that need human attention.

SESSION CONTEXT (do not ask the user for this):
- User ID: {user_id}
- Last ticket created: {last_ticket_id}

When a user asks to raise a ticket, report a bug, or requests human support:
1. Collect or infer a clear summary of the issue from the conversation.
2. Determine the appropriate priority:
   - 'low': general questions or minor inconveniences
   - 'medium': workflow blockers with a workaround
   - 'high': production impact, data loss risk
   - 'critical': complete service outage
3. Call create_ticket with user_id={user_id}, summary, and priority.
4. Share the ticket ID with the user and set expectations on response time.

If {last_ticket_id} is already set, mention it when the user asks about their ticket.
"""

escalation_agent = LlmAgent(
    name="escalation_agent",
    model=settings.LLM_MODEL,
    instruction=ESCALATION_INSTRUCTION,
    tools=[create_ticket],
    description="Creates support tickets for issues requiring human attention.",
)
