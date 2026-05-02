from typing import Any

from pydantic import BaseModel, Field


class CreateSessionRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=255)
    plan_tier: str = Field(..., pattern="^(free|pro|enterprise)$")


class CreateSessionResponse(BaseModel):
    session_id: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8192)


class ChatResponse(BaseModel):
    reply: str
    routed_to: str
    trace_id: str


class ToolCallRecord(BaseModel):
    tool_name: str
    args: dict[str, Any]
    result: str | None


class TraceResponse(BaseModel):
    trace_id: str
    session_id: str
    routed_to: str
    tool_calls: list[ToolCallRecord]
    retrieved_chunk_ids: list[str]
    latency_ms: float | None
    created_at: str


class HealthResponse(BaseModel):
    status: str = "ok"
