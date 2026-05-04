"""FastAPI application entry point."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import google.generativeai as genai
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.models import HealthResponse
from app.api.routes import chat, sessions, traces
from app.config import settings
from app.db.base import Base, engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──────────────────────────────────────────────────────────────
    # Ensure data/ directory exists
    Path("data").mkdir(exist_ok=True)

    # Configure Google AI
    if settings.GOOGLE_API_KEY:
        genai.configure(api_key=settings.GOOGLE_API_KEY)
    else:
        log.warning("GOOGLE_API_KEY not set — LLM calls will fail")

    # Create application DB tables
    async with engine.begin() as conn:
        # Drop the legacy `sessions` table if it was created with our old app
        # schema (before we renamed to app_sessions).  ADK owns the `sessions`
        # table now; keeping a stale copy with the wrong schema breaks inserts.
        result = await conn.execute(text("PRAGMA table_info(sessions)"))
        cols = {row[1] for row in result}
        if cols and "app_name" not in cols:
            await conn.execute(text("DROP TABLE IF EXISTS sessions"))
            log.info("Dropped legacy sessions table (schema mismatch)")

        await conn.run_sync(Base.metadata.create_all)
    log.info("Database tables ready")

    # Initialise the ADK Runner (also creates ADK tables in SQLite)
    from app.pipeline import get_runner
    get_runner()
    log.info("ADK runner initialised")

    # Wire EscalationAgent's DB session factory
    from app.agents.escalation_agent import set_db_session_factory
    from app.db.base import async_session_factory
    set_db_session_factory(async_session_factory)

    yield

    # ── Shutdown ─────────────────────────────────────────────────────────────
    await engine.dispose()
    log.info("Database engine disposed")


app = FastAPI(
    title="SROP — Stateful RAG Orchestration Pipeline",
    description="Helix AI Support Concierge: RAG knowledge + account queries in one conversation.",
    version="1.0.0",
    lifespan=lifespan,
)

# ── Routes ────────────────────────────────────────────────────────────────────
app.include_router(sessions.router, prefix="/v1")
app.include_router(chat.router, prefix="/v1")
app.include_router(traces.router, prefix="/v1")


@app.get("/healthz", response_model=HealthResponse, tags=["ops"])
async def healthz() -> HealthResponse:
    return HealthResponse(status="ok")
