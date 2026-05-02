from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.exceptions import TraceNotFoundError
from app.api.models import ToolCallRecord, TraceResponse
from app.db.base import get_db
from app.db.models import AgentTrace

router = APIRouter()

DbDep = Annotated[AsyncSession, Depends(get_db)]


@router.get("/traces/{trace_id}", response_model=TraceResponse)
async def get_trace(trace_id: str, db: DbDep) -> TraceResponse:
    """Return structured trace data for a single turn — useful for debugging."""
    result = await db.execute(select(AgentTrace).where(AgentTrace.id == trace_id))
    trace = result.scalar_one_or_none()
    if trace is None:
        raise TraceNotFoundError(trace_id)

    tool_calls = [
        ToolCallRecord(
            tool_name=tc.get("tool_name", ""),
            args=tc.get("args", {}),
            result=tc.get("result"),
        )
        for tc in (trace.tool_calls or [])
    ]

    return TraceResponse(
        trace_id=str(trace.id),
        session_id=str(trace.session_id),
        routed_to=trace.routed_to,
        tool_calls=tool_calls,
        retrieved_chunk_ids=trace.retrieved_chunk_ids or [],
        latency_ms=trace.latency_ms,
        created_at=trace.created_at.isoformat() if trace.created_at else "",
    )
