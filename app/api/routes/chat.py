"""POST /v1/chat/{session_id} — synchronous and SSE streaming variants."""

from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.api.exceptions import SessionNotFoundError
from app.api.models import ChatRequest, ChatResponse
from app.db.base import get_db
from app.db.models import IdempotencyKey, Session
from app.pipeline import run_pipeline

log = logging.getLogger(__name__)
router = APIRouter()

DbDep = Annotated[AsyncSession, Depends(get_db)]


async def _get_session_or_404(session_id: str, db: AsyncSession) -> Session:
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if session is None:
        raise SessionNotFoundError(session_id)
    return session


# ── Idempotency helper (Extension E1) ─────────────────────────────────────────

async def _check_idempotency(
    key: str, session_id: str, db: AsyncSession
) -> ChatResponse | None:
    result = await db.execute(
        select(IdempotencyKey).where(
            IdempotencyKey.key == key, IdempotencyKey.session_id == session_id
        )
    )
    record = result.scalar_one_or_none()
    if record is None:
        return None
    data = json.loads(record.response_json)
    return ChatResponse(**data)


async def _store_idempotency(
    key: str, session_id: str, response: ChatResponse, db: AsyncSession
) -> None:
    record = IdempotencyKey(
        key=key,
        session_id=session_id,
        response_json=response.model_dump_json(),
    )
    db.add(record)
    await db.commit()


# ── Synchronous chat endpoint ──────────────────────────────────────────────────

@router.post("/chat/{session_id}", response_model=ChatResponse)
async def chat(
    session_id: str,
    body: ChatRequest,
    db: DbDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ChatResponse:
    """Send a message and receive a reply from the orchestrator."""
    session = await _get_session_or_404(session_id, db)

    # Idempotency check (E1)
    if idempotency_key:
        cached = await _check_idempotency(idempotency_key, session_id, db)
        if cached is not None:
            log.debug("Idempotency hit for key %s", idempotency_key)
            return cached

    result = await run_pipeline(session, body.message, db)
    response = ChatResponse(
        reply=result.reply,
        routed_to=result.routed_to,
        trace_id=result.trace_id,
    )

    if idempotency_key:
        await _store_idempotency(idempotency_key, session_id, response, db)

    return response


# ── SSE streaming endpoint (Extension E3) ─────────────────────────────────────

@router.post("/chat/{session_id}/stream")
async def chat_stream(
    session_id: str,
    body: ChatRequest,
    db: DbDep,
    request: Request,
) -> EventSourceResponse:
    """Stream the reply token-by-token as Server-Sent Events.

    Each event has the shape: {"token": "...", "done": false}
    Final event:              {"reply": "...", "routed_to": "...", "trace_id": "...", "done": true}
    """
    session = await _get_session_or_404(session_id, db)

    async def _generator():
        from google.adk.runners import Runner
        from google.genai import types as genai_types

        from app.pipeline import get_runner, _ensure_adk_session
        from app.config import settings
        import asyncio, time

        runner: Runner = get_runner()
        adk_session_id = await _ensure_adk_session(session)
        if session.adk_session_id != adk_session_id:
            session.adk_session_id = adk_session_id
            # Deferred: committed together with messages/trace after streaming.

        reply_parts: list[str] = []
        routed_to = "direct"
        tool_calls: list[dict] = []
        retrieved_chunk_ids: list[str] = []
        start = time.monotonic()

        async for event in runner.run_async(
            user_id=str(session.user_id),
            session_id=adk_session_id,
            new_message=genai_types.Content(
                role="user",
                parts=[genai_types.Part(text=body.message)],
            ),
        ):
            if await request.is_disconnected():
                break

            content = getattr(event, "content", None)
            if content and content.parts:
                for part in content.parts:
                    fc = getattr(part, "function_call", None)
                    if fc and fc.name in (
                        "knowledge_agent",
                        "account_agent",
                        "escalation_agent",
                    ):
                        routed_to = fc.name

                    if event.is_final_response():
                        text = getattr(part, "text", None)
                        if text:
                            reply_parts.append(text)
                            yield {"data": json.dumps({"token": text, "done": False})}

        reply = "".join(reply_parts)
        latency_ms = (time.monotonic() - start) * 1000

        # Persist after streaming completes
        from app.db.models import AgentTrace, Message
        db.add(Message(session_id=session.id, role="user", content=body.message))
        db.add(Message(session_id=session.id, role="assistant", content=reply))
        session.turn_count = (session.turn_count or 0) + 1
        session.state = {
            "user_id": str(session.user_id),
            "plan_tier": str(session.plan_tier),
            "turn_count": session.turn_count,
            "last_routed_to": routed_to,
        }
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

        yield {
            "data": json.dumps(
                {
                    "reply": reply,
                    "routed_to": routed_to,
                    "trace_id": str(trace.id),
                    "done": True,
                }
            )
        }

    return EventSourceResponse(_generator())
