"""SROP pipeline: load session state → run ADK → save state → write trace.

State persistence strategy: DatabaseSessionService (Pattern 1 from the guide).
ADK's DatabaseSessionService writes all session data (conversation history +
state dict) to SQLite.  After a process restart, `get_session` rehydrates
the session from the DB — conversation history and state are fully restored
without any extra application-level serialisation.

We additionally store a JSON `state` column on our own `sessions` table so
the REST API can expose plan_tier / turn_count without querying ADK internals.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field

from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService
from google.genai import types as genai_types
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import AgentTrace, Message, Session

log = logging.getLogger(__name__)

APP_NAME = settings.APP_NAME

# ── PII redaction (Extension E5) ─────────────────────────────────────────────
# Mask common PII patterns before writing user content to logs.

_PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"), "[CARD]"),
    (re.compile(r"\b(?:\+?\d[\d\s\-().]{7,}\d)\b"), "[PHONE]"),
    (re.compile(r"\b(?:ssn|social security)[:\s]*\d{3}-?\d{2}-?\d{4}\b", re.I), "[SSN]"),
    (re.compile(r"\b\d{9}\b"), "[ID_NUMBER]"),
]


def redact_pii(text: str) -> str:
    """Replace recognised PII patterns with safe placeholders before logging."""
    for pattern, placeholder in _PII_PATTERNS:
        text = pattern.sub(placeholder, text)
    return text

# ── ADK session service (persistent — survives restarts) ──────────────────────
# Shares the same SQLite file as our application DB so there is only one file
# to back up.  ADK creates its own tables (prefixed `adk_`) inside that DB.
_session_service: DatabaseSessionService | None = None
_runner: Runner | None = None


def get_runner() -> Runner:
    """Return the singleton ADK Runner, initialising it on first call."""
    global _runner, _session_service
    if _runner is None:
        from app.agents.orchestrator import root_agent

        _session_service = DatabaseSessionService(db_url=settings.DATABASE_URL)
        _runner = Runner(
            agent=root_agent,
            app_name=APP_NAME,
            session_service=_session_service,
        )
    return _runner


def get_session_service() -> DatabaseSessionService:
    get_runner()  # ensure initialised
    assert _session_service is not None
    return _session_service


# ── Result container ──────────────────────────────────────────────────────────

@dataclass
class PipelineResult:
    reply: str
    routed_to: str
    trace_id: str
    tool_calls: list[dict] = field(default_factory=list)
    retrieved_chunk_ids: list[str] = field(default_factory=list)
    latency_ms: float = 0.0


# ── ADK turn execution ────────────────────────────────────────────────────────

async def _run_adk_turn(
    adk_session_id: str,
    user_id: str,
    message: str,
) -> tuple[str, str, list[dict], list[str]]:
    """Execute one turn through the ADK runner.

    Returns (reply, routed_to, tool_calls, retrieved_chunk_ids).
    """
    runner = get_runner()
    reply = ""
    routed_to = "direct"
    tool_calls: list[dict] = []
    retrieved_chunk_ids: list[str] = []

    async for event in runner.run_async(
        user_id=user_id,
        session_id=adk_session_id,
        new_message=genai_types.Content(
            role="user",
            parts=[genai_types.Part(text=message)],
        ),
    ):
        content = getattr(event, "content", None)
        if content and content.parts:
            for part in content.parts:
                # Function call — routing decision or tool use
                fc = getattr(part, "function_call", None)
                if fc:
                    tc: dict = {
                        "tool_name": fc.name,
                        "args": dict(fc.args or {}),
                        "result": None,
                    }
                    tool_calls.append(tc)
                    if fc.name in ("knowledge_agent", "account_agent", "escalation_agent"):
                        routed_to = fc.name

                # Function response — capture result and chunk IDs
                fr = getattr(part, "function_response", None)
                if fr:
                    resp = fr.response or {}
                    resp_str = str(resp)
                    # Back-fill result into the matching pending tool call
                    for tc in reversed(tool_calls):
                        if tc["tool_name"] == fr.name and tc["result"] is None:
                            tc["result"] = resp_str[:2000]  # truncate for DB
                            break
                    # Extract chunk IDs from search_docs responses
                    if fr.name == "search_docs" and isinstance(resp, dict):
                        for hit in resp.get("results", []):
                            cid = hit.get("chunk_id")
                            if cid and cid not in retrieved_chunk_ids:
                                retrieved_chunk_ids.append(cid)

        if event.is_final_response() and content:
            reply = "".join(
                p.text
                for p in content.parts
                if hasattr(p, "text") and p.text
            )

    return reply, routed_to, tool_calls, retrieved_chunk_ids


# ── State helpers ─────────────────────────────────────────────────────────────

async def _ensure_adk_session(session: Session) -> str:
    """Return the ADK session ID, creating a new one if needed."""
    svc = get_session_service()

    if session.adk_session_id:
        # Attempt to retrieve existing session (works after restart via DB)
        try:
            existing = await svc.get_session(
                app_name=APP_NAME,
                user_id=str(session.user_id),
                session_id=session.adk_session_id,
            )
            if existing is not None:
                return session.adk_session_id
        except Exception:
            log.debug("ADK session %s not found; recreating", session.adk_session_id)

    # First turn or session was purged — create fresh
    initial_state = _build_state(session)
    new_adk = await svc.create_session(
        app_name=APP_NAME,
        user_id=str(session.user_id),
        state=initial_state,
    )
    return new_adk.id


def _build_state(session: Session) -> dict:
    return {
        "user_id": str(session.user_id),
        "plan_tier": str(session.plan_tier),
        "turn_count": str(session.turn_count),
        "last_routed_to": str((session.state or {}).get("last_routed_to", "none")),
    }


async def _update_adk_state(
    adk_session_id: str,
    session: Session,
    routed_to: str,
) -> None:
    """Refresh the ADK session state dict after a turn completes."""
    svc = get_session_service()
    try:
        adk_sess = await svc.get_session(
            app_name=APP_NAME,
            user_id=str(session.user_id),
            session_id=adk_session_id,
        )
        if adk_sess is not None:
            adk_sess.state.update(
                {
                    "user_id": str(session.user_id),
                    "plan_tier": str(session.plan_tier),
                    "turn_count": str(session.turn_count),
                    "last_routed_to": routed_to,
                }
            )
    except Exception:
        log.debug("Could not update ADK session state", exc_info=True)


# ── Public pipeline entry point ───────────────────────────────────────────────

async def run_pipeline(
    session: Session,
    user_message: str,
    db: AsyncSession,
) -> PipelineResult:
    """Execute one full SROP turn.

    1. Ensure ADK session exists (creates + hydrates from DB state on restart).
    2. Run the ADK orchestrator with the user message (with LLM timeout).
    3. Save user + assistant messages to `messages` table.
    4. Update session state in both our DB and the ADK session.
    5. Write an AgentTrace row and return the result.
    """
    start = time.monotonic()

    # ── 1. Ensure ADK session ────────────────────────────────────────────────
    adk_session_id = await _ensure_adk_session(session)
    if session.adk_session_id != adk_session_id:
        session.adk_session_id = adk_session_id
        # Do NOT flush here — flushing opens a write transaction that would be
        # held open across the entire ADK turn, conflicting with ADK's own
        # writes. The change is committed together with messages and trace below.

    # ── 2. Run ADK (with timeout) ────────────────────────────────────────────
    from app.api.exceptions import UpstreamTimeoutError

    try:
        reply, routed_to, tool_calls, retrieved_chunk_ids = await asyncio.wait_for(
            _run_adk_turn(adk_session_id, str(session.user_id), user_message),
            timeout=settings.LLM_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise UpstreamTimeoutError()

    latency_ms = (time.monotonic() - start) * 1000

    # ── 3. Persist messages ──────────────────────────────────────────────────
    log.debug("Turn complete: session=%s routed_to=%s msg=%s",
              session.id, routed_to, redact_pii(user_message[:120]))
    db.add(Message(session_id=session.id, role="user", content=user_message))
    db.add(Message(session_id=session.id, role="assistant", content=reply))

    # ── 4. Update session state ──────────────────────────────────────────────
    session.turn_count = (session.turn_count or 0) + 1
    session.state = {
        "user_id": str(session.user_id),
        "plan_tier": str(session.plan_tier),
        "turn_count": session.turn_count,
        "last_routed_to": routed_to,
    }

    # ── 5. Write trace ───────────────────────────────────────────────────────
    trace = AgentTrace(
        session_id=session.id,
        routed_to=routed_to,
        tool_calls=tool_calls,
        retrieved_chunk_ids=retrieved_chunk_ids,
        latency_ms=round(latency_ms, 2),
    )
    db.add(trace)
    await db.commit()
    await db.refresh(trace)

    # Update ADK session state (best-effort, don't block commit)
    asyncio.create_task(
        _update_adk_state(adk_session_id, session, routed_to)
    )

    return PipelineResult(
        reply=reply,
        routed_to=routed_to,
        trace_id=str(trace.id),
        tool_calls=tool_calls,
        retrieved_chunk_ids=retrieved_chunk_ids,
        latency_ms=round(latency_ms, 2),
    )
