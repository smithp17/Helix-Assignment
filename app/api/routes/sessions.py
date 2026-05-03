from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.models import CreateSessionRequest, CreateSessionResponse
from app.db.base import get_db
from app.db.models import Session

router = APIRouter()

DbDep = Annotated[AsyncSession, Depends(get_db)]


@router.post("/sessions", response_model=CreateSessionResponse, status_code=201)
async def create_session(body: CreateSessionRequest, db: DbDep) -> CreateSessionResponse:
    """Create a new support session for a user."""
    session = Session(
        user_id=body.user_id,
        plan_tier=body.plan_tier,
        state={
            "user_id": body.user_id,
            "plan_tier": body.plan_tier,
            "turn_count": 0,
            "last_routed_to": "none",
            "last_ticket_id": "none",   # updated by EscalationAgent via ToolContext
        },
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return CreateSessionResponse(session_id=session.id)
