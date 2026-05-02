---
product_area: reference
title: FastAPI Async Guide
---

# FastAPI Async Guide

Reference for building async FastAPI services with SQLAlchemy 2.x and Pydantic v2.

## Async SQLAlchemy Setup

```python
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

engine = create_async_engine(
    "sqlite+aiosqlite:///./app.db",
    echo=False,
)

async_session_factory = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        yield session
```

## Table Definitions

```python
from sqlalchemy import String, Text, DateTime, Integer, func
from sqlalchemy.orm import Mapped, mapped_column
import uuid

class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    plan_tier: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

## Startup / Shutdown with Lifespan

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()

app = FastAPI(lifespan=lifespan)
```

## Pydantic v2 Request/Response Models

```python
from pydantic import BaseModel, Field, UUID4

class CreateSessionRequest(BaseModel):
    user_id: str = Field(..., min_length=1)
    plan_tier: str = Field(..., pattern="^(free|pro|enterprise)$")

class CreateSessionResponse(BaseModel):
    session_id: str

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4096)

class ChatResponse(BaseModel):
    reply: str
    routed_to: str
    trace_id: str
```

## Dependency Injection

```python
from fastapi import Depends
from typing import Annotated

DbDep = Annotated[AsyncSession, Depends(get_db)]

@app.post("/v1/sessions")
async def create_session(body: CreateSessionRequest, db: DbDep) -> CreateSessionResponse:
    ...
```

## Async Database Queries

```python
from sqlalchemy import select

# SELECT with filter
result = await db.execute(select(Session).where(Session.id == session_id))
session = result.scalar_one_or_none()

# INSERT
db.add(new_session)
await db.commit()
await db.refresh(new_session)
```

## Custom HTTP Exceptions

```python
from fastapi import HTTPException

class SessionNotFoundError(HTTPException):
    def __init__(self, session_id: str):
        super().__init__(
            status_code=404,
            detail={"code": "SESSION_NOT_FOUND", "session_id": session_id},
        )

class UpstreamTimeoutError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=504,
            detail={"code": "UPSTREAM_TIMEOUT"},
        )
```

## Wrapping Blocking Calls

Never call blocking I/O (file I/O, sync DB drivers) in async handlers. Use `asyncio.to_thread`:

```python
import asyncio

result = await asyncio.to_thread(blocking_function, arg1, arg2)
```

## Timeout Pattern

```python
import asyncio

try:
    result = await asyncio.wait_for(some_coroutine(), timeout=30.0)
except asyncio.TimeoutError:
    raise UpstreamTimeoutError()
```

## SSE (Server-Sent Events)

```python
from sse_starlette.sse import EventSourceResponse

async def event_generator():
    async for chunk in streaming_llm_call():
        yield {"data": chunk}
    yield {"data": "[DONE]"}

@app.post("/v1/chat/{session_id}/stream")
async def chat_stream(session_id: str):
    return EventSourceResponse(event_generator())
```
