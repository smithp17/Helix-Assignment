"""Root orchestrator: routes to sub-agents via ADK AgentTool pattern."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.tools.agent_tool import AgentTool

from app.agents.account_agent import account_agent
from app.agents.escalation_agent import escalation_agent
from app.agents.knowledge_agent import knowledge_agent
from app.config import settings

# ── Guardrail tool (Extension E5) ─────────────────────────────────────────────

_OUT_OF_SCOPE_PATTERNS = [
    "write.*poem",
    "tell.*joke",
    "write.*story",
    "write.*song",
    "write.*essay",
    "draw.*picture",
    "generate.*image",
    "recipe.*for",
    "how.*cook",
    "weather.*in",
    "stock.*price",
    "sports.*score",
    "translate.*to",
    "homework",
    "math.*problem",
    "crossword",
]

import re as _re


def _is_out_of_scope(message: str) -> bool:
    msg = message.lower()
    return any(_re.search(p, msg) for p in _OUT_OF_SCOPE_PATTERNS)


ROOT_INSTRUCTION = """You are the SROP (Stateful RAG Orchestration Pipeline) orchestrator for Helix —
a B2B SaaS developer-tools platform.

SESSION CONTEXT (do not ask the user to repeat this information):
- User ID: {user_id}
- Plan tier: {plan_tier}
- Turn number: {turn_count}
- Last sub-agent: {last_routed_to}

YOUR ONLY JOB is to route the user's message to the correct specialist tool.
Do NOT answer directly — always delegate to a sub-agent.

ROUTING RULES:
1. knowledge_agent — product questions, how-to, documentation, feature explanations,
   troubleshooting (e.g. "How do I rotate a deploy key?", "What is the Pro plan limit?").
2. account_agent — account-specific data queries: build history, build status, account usage,
   billing summary (e.g. "Show me my last 3 failed builds", "What's my build quota?").
3. escalation_agent — requests to open/create a support ticket, report a bug, or escalate to
   a human (e.g. "Create a ticket for my issue", "I need human support").

GUARDRAIL: If the message is clearly outside Helix's domain (e.g. writing poems, jokes,
cooking recipes, weather, stock prices), respond with exactly:
"I'm focused on Helix support. I can help with product questions, your build history, or creating support tickets."
Do not route out-of-scope messages to any sub-agent.

When routing, pass the full user message to the sub-agent unchanged.
"""

root_agent = LlmAgent(
    name="srop_root",
    model=settings.LLM_MODEL,
    instruction=ROOT_INSTRUCTION,
    tools=[
        AgentTool(agent=knowledge_agent),
        AgentTool(agent=account_agent),
        AgentTool(agent=escalation_agent),
    ],
)
