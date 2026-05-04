"""AccountAgent: handles account-specific queries (builds, status)."""

from __future__ import annotations

import random
from datetime import datetime, timezone

from google.adk.agents import LlmAgent

from app.agents._model import make_llm

# ── Mock data layer ────────────────────────────────────────────────────────────
# In production these would call the Helix internal API / database.

_BUILD_STATUSES = ["success", "failed", "cancelled", "timed_out"]

_ACCOUNT_PLANS = {
    "free": {"concurrent_builds": 1, "monthly_minutes": 2000, "used_minutes": 1450},
    "pro": {"concurrent_builds": 5, "monthly_minutes": 20000, "used_minutes": 8300},
    "enterprise": {"concurrent_builds": -1, "monthly_minutes": -1, "used_minutes": 31200},
}


def get_recent_builds(user_id: str, limit: int = 5) -> dict:
    """Return the most recent builds for a user.

    Args:
        user_id: The user's account ID.
        limit: Number of builds to return (1–20, default 5).

    Returns:
        Dict with a 'builds' list, each containing build_id, status,
        branch, commit_sha, duration_seconds, and created_at.
    """
    limit = max(1, min(int(limit), 20))
    rng = random.Random(user_id)  # deterministic per user_id for testability

    builds = []
    statuses = ["success", "failed", "success", "success", "failed", "cancelled"]
    for i in range(limit):
        status = statuses[i % len(statuses)]
        builds.append(
            {
                "build_id": f"build_{rng.randint(10000, 99999)}",
                "status": status,
                "branch": "main" if i % 3 == 0 else f"feature/update-{i}",
                "commit_sha": rng.randint(0, 0xFFFFFFFF).__format__("08x"),
                "duration_seconds": rng.randint(30, 600),
                "created_at": datetime.now(timezone.utc)
                .replace(hour=(10 + i) % 24)
                .isoformat(),
            }
        )
    return {"builds": builds, "total": limit}


def get_account_status(user_id: str) -> dict:
    """Return account status and resource usage for a user.

    Args:
        user_id: The user's account ID.

    Returns:
        Dict with plan_tier, build limits, and current usage.
    """
    # Derive plan from user_id suffix for demo reproducibility
    if user_id.endswith("_pro"):
        tier = "pro"
    elif user_id.endswith("_ent"):
        tier = "enterprise"
    else:
        tier = "free"

    plan = _ACCOUNT_PLANS.get(tier, _ACCOUNT_PLANS["free"])
    return {
        "user_id": user_id,
        "plan_tier": tier,
        "status": "active",
        "concurrent_builds": plan["concurrent_builds"],
        "monthly_minutes_limit": plan["monthly_minutes"],
        "monthly_minutes_used": plan["used_minutes"],
        "account_health": "good",
    }


# ── Agent definition ───────────────────────────────────────────────────────────

ACCOUNT_INSTRUCTION = """You are the Helix Account Agent — a specialist in account-specific data.

When a user asks about their builds, usage, or account status:
1. Call get_recent_builds or get_account_status with their user_id from the session context.
2. Present the results clearly and concisely.

The user's ID is available in the session as {user_id}.
Current plan tier: {plan_tier}.

Always use the user_id from the session — never ask the user to provide it again.
If the user asks for "failed builds", filter the results by status="failed" in your response.
"""

account_agent = LlmAgent(
    name="account_agent",
    model=make_llm(),
    instruction=ACCOUNT_INSTRUCTION,
    tools=[get_recent_builds, get_account_status],
    description="Answers account-specific questions: recent builds, usage, and account status.",
)
