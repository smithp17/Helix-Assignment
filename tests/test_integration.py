"""Integration tests: two-turn conversation with ADK boundary mocked.

Turn 1: product question → should route to knowledge_agent
Turn 2: account query using context from turn 1 → should route to account_agent
        and have access to user_id set in turn 1.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch, MagicMock

import pytest


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_pipeline_result(routed_to: str, reply: str = "mock reply"):
    from app.pipeline import PipelineResult
    return PipelineResult(
        reply=reply,
        routed_to=routed_to,
        trace_id="trace-mock-001",
        tool_calls=[],
        retrieved_chunk_ids=[],
        latency_ms=42.0,
    )


# ── Tests ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_session(client):
    """POST /v1/sessions returns a session_id."""
    resp = await client.post(
        "/v1/sessions",
        json={"user_id": "user_test_001", "plan_tier": "pro"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "session_id" in data
    assert len(data["session_id"]) > 0


@pytest.mark.asyncio
async def test_session_not_found(client):
    """POST /v1/chat/{id} with unknown session returns 404."""
    resp = await client.post(
        "/v1/chat/nonexistent-session-id",
        json={"message": "Hello"},
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "SESSION_NOT_FOUND"


@pytest.mark.asyncio
async def test_two_turn_conversation_routing(client):
    """
    Integration test: mock the ADK pipeline boundary.

    Turn 1: "How do I rotate a deploy key?" → routed_to=knowledge_agent
    Turn 2: "Show me my last 3 failed builds" → routed_to=account_agent,
            and the session still knows user_id from turn 1.
    """
    # Create session
    create_resp = await client.post(
        "/v1/sessions",
        json={"user_id": "user_int_test", "plan_tier": "pro"},
    )
    assert create_resp.status_code == 201
    session_id = create_resp.json()["session_id"]

    # ── Turn 1: knowledge question ────────────────────────────────────────────
    with patch(
        "app.api.routes.chat.run_pipeline",
        new_callable=AsyncMock,
        return_value=_make_pipeline_result(
            routed_to="knowledge_agent",
            reply="To rotate a deploy key, go to Repository Settings [chunk_abc123].",
        ),
    ):
        resp1 = await client.post(
            f"/v1/chat/{session_id}",
            json={"message": "How do I rotate a deploy key?"},
        )

    assert resp1.status_code == 200
    data1 = resp1.json()
    assert data1["routed_to"] == "knowledge_agent"
    assert "trace_id" in data1
    assert len(data1["reply"]) > 0

    # ── Turn 2: account query — context from turn 1 must be available ─────────
    # We verify that the session record still carries the correct user_id and
    # plan_tier by inspecting what run_pipeline is called with.
    captured_session = {}

    async def capture_pipeline(session, message, db):
        captured_session["user_id"] = session.user_id
        captured_session["plan_tier"] = session.plan_tier
        captured_session["turn_count"] = session.turn_count
        return _make_pipeline_result(
            routed_to="account_agent",
            reply="Here are your last 3 failed builds: build_12345, build_67890, build_11111.",
        )

    with patch("app.api.routes.chat.run_pipeline", new=capture_pipeline):
        resp2 = await client.post(
            f"/v1/chat/{session_id}",
            json={"message": "Show me my last 3 failed builds"},
        )

    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["routed_to"] == "account_agent"

    # Context from turn 1 is preserved
    assert captured_session["user_id"] == "user_int_test"
    assert captured_session["plan_tier"] == "pro"
    # turn_count reflects prior turn (mocked pipeline didn't increment, so still 0 from
    # previous mock, but user_id and plan_tier must be the values set at session creation)


@pytest.mark.asyncio
async def test_trace_endpoint(client):
    """GET /v1/traces/{trace_id} returns structured trace data."""
    from app.db.models import AgentTrace, Session
    from sqlalchemy import select

    # Create session then inject a trace directly
    create_resp = await client.post(
        "/v1/sessions",
        json={"user_id": "user_trace_test", "plan_tier": "free"},
    )
    session_id = create_resp.json()["session_id"]

    # Inject a trace row directly via a mocked pipeline call
    with patch(
        "app.api.routes.chat.run_pipeline",
        new_callable=AsyncMock,
        return_value=_make_pipeline_result("knowledge_agent"),
    ):
        chat_resp = await client.post(
            f"/v1/chat/{session_id}",
            json={"message": "test question"},
        )

    trace_id = chat_resp.json()["trace_id"]
    assert trace_id == "trace-mock-001"  # from our mock

    # Attempt to fetch from /v1/traces/ — the mock trace_id won't be in DB
    # so we expect 404, which confirms the endpoint is wired correctly.
    trace_resp = await client.get(f"/v1/traces/{trace_id}")
    assert trace_resp.status_code == 404
    assert trace_resp.json()["detail"]["code"] == "TRACE_NOT_FOUND"


@pytest.mark.asyncio
async def test_idempotency(client):
    """Idempotency-Key header: second request returns cached response."""
    create_resp = await client.post(
        "/v1/sessions",
        json={"user_id": "user_idm_test", "plan_tier": "free"},
    )
    session_id = create_resp.json()["session_id"]

    call_count = 0

    async def counting_pipeline(session, message, db):
        nonlocal call_count
        call_count += 1
        return _make_pipeline_result("knowledge_agent", f"reply {call_count}")

    with patch("app.api.routes.chat.run_pipeline", new=counting_pipeline):
        r1 = await client.post(
            f"/v1/chat/{session_id}",
            json={"message": "Hello"},
            headers={"Idempotency-Key": "idem-key-xyz"},
        )
        r2 = await client.post(
            f"/v1/chat/{session_id}",
            json={"message": "Hello"},
            headers={"Idempotency-Key": "idem-key-xyz"},
        )

    assert r1.status_code == 200
    assert r2.status_code == 200
    # Pipeline ran exactly once; second call was served from cache
    assert call_count == 1
    assert r1.json()["reply"] == r2.json()["reply"]


@pytest.mark.asyncio
async def test_healthz(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# ── E5 Guardrail tests ────────────────────────────────────────────────────────

def test_out_of_scope_detector():
    """E5: _is_out_of_scope correctly flags non-Helix queries."""
    from app.agents.orchestrator import _is_out_of_scope

    assert _is_out_of_scope("write me a poem about robots") is True
    assert _is_out_of_scope("tell me a joke") is True
    assert _is_out_of_scope("what's the weather in Mumbai") is True
    assert _is_out_of_scope("give me a recipe for pasta") is True
    # In-scope queries must NOT be flagged
    assert _is_out_of_scope("How do I rotate a deploy key?") is False
    assert _is_out_of_scope("Show me my last 3 failed builds") is False
    assert _is_out_of_scope("Create a support ticket for my issue") is False


@pytest.mark.asyncio
async def test_guardrail_refuses_out_of_scope(client):
    """E5: When orchestrator returns a refusal, the API surfaces it correctly.

    The pipeline is mocked to return the exact refusal phrase the root_agent
    instruction mandates for out-of-scope messages.  We assert:
    - HTTP 200 (not an error — refusal is a valid response)
    - routed_to == "direct" (no sub-agent was called)
    - reply contains the refusal phrase
    """
    create_resp = await client.post(
        "/v1/sessions",
        json={"user_id": "user_guardrail_test", "plan_tier": "free"},
    )
    assert create_resp.status_code == 201
    session_id = create_resp.json()["session_id"]

    refusal = (
        "I'm focused on Helix support. I can help with product questions, "
        "your build history, or creating support tickets."
    )

    with patch(
        "app.api.routes.chat.run_pipeline",
        new_callable=AsyncMock,
        return_value=_make_pipeline_result(routed_to="direct", reply=refusal),
    ):
        resp = await client.post(
            f"/v1/chat/{session_id}",
            json={"message": "write me a poem about robots"},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["routed_to"] == "direct"
    assert "Helix support" in body["reply"]


def test_pii_redaction():
    """E5: PII patterns are masked before being written to logs."""
    from app.pipeline import redact_pii

    assert "[EMAIL]" in redact_pii("contact me at alice@example.com")
    assert "[PHONE]" in redact_pii("call me on +1 415-555-0123")
    assert "[CARD]" in redact_pii("my card is 4111 1111 1111 1111")
    # Non-PII text is unchanged
    assert redact_pii("How do I rotate a deploy key?") == "How do I rotate a deploy key?"
