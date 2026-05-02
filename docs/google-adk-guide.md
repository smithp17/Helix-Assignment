---
product_area: reference
title: Google ADK Guide
---

# Google ADK Guide

Reference for building multi-agent pipelines with the `google-adk` package.

## Installation

```bash
pip install google-adk>=1.0.0
```

Set `GOOGLE_API_KEY` or `GEMINI_API_KEY` in the environment.

## Core Concepts

- **LlmAgent**: An agent backed by a Gemini LLM. Has an instruction, model, and list of tools.
- **AgentTool**: Wraps another agent as a callable tool for the root agent.
- **Runner**: Executes an agent for a user turn.
- **SessionService**: Stores conversation history and state across turns.

## Basic Agent

```python
from google.adk.agents import LlmAgent

def greet(name: str) -> str:
    """Greet a user by name."""
    return f"Hello, {name}!"

agent = LlmAgent(
    name="greeter",
    model="gemini-2.0-flash",
    instruction="You are a helpful greeter. Use the greet tool.",
    tools=[greet],
)
```

## AgentTool Pattern (Sub-agent Routing)

The root agent routes to specialists by treating each sub-agent as a tool:

```python
from google.adk.agents import LlmAgent
from google.adk.tools.agent_tool import AgentTool

knowledge_agent = LlmAgent(
    name="knowledge_agent",
    model="gemini-2.0-flash",
    instruction="Answer product questions using search_docs.",
    tools=[search_docs],
)

account_agent = LlmAgent(
    name="account_agent",
    model="gemini-2.0-flash",
    instruction="Answer account queries using get_recent_builds, get_account_status.",
    tools=[get_recent_builds, get_account_status],
)

root_agent = LlmAgent(
    name="srop_root",
    model="gemini-2.0-flash",
    instruction="""Route to the correct specialist:
- knowledge_agent: product questions, how-to, documentation
- account_agent: builds, account status, usage data

Current context: user={user_id} plan={plan_tier}""",
    tools=[
        AgentTool(agent=knowledge_agent),
        AgentTool(agent=account_agent),
    ],
)
```

When `root_agent` decides to call `knowledge_agent`, it emits a `function_call` event with `name="knowledge_agent"`. This is how routing decisions are captured — **not** by parsing the text reply.

## Runner and Session Service

```python
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

session_service = InMemorySessionService()

runner = Runner(
    agent=root_agent,
    app_name="srop",
    session_service=session_service,
)
```

## Session State Persistence Patterns

### Pattern 1: DatabaseSessionService (recommended)

```python
from google.adk.sessions import DatabaseSessionService

session_service = DatabaseSessionService(
    db_url="sqlite+aiosqlite:///./data/helix.db"
)
# ADK manages all session history and state in SQLite automatically.
# Sessions survive process restarts by loading from the DB.
```

### Pattern 2: InMemorySessionService + Manual Save/Restore

```python
# Before each turn:
session = await session_service.get_session(app_name, user_id, session_id)
if session is None:
    # Rebuild from DB state after restart
    session = await session_service.create_session(
        app_name=app_name, user_id=user_id,
        state=load_state_from_db(session_id),
    )

# After each turn:
updated = await session_service.get_session(app_name, user_id, session_id)
save_state_to_db(session_id, updated.state)
```

### Pattern 3: Per-turn State Injection via Instructions

Store state in your DB; inject it into agent instructions on each turn using template variables. ADK substitutes `{variable_name}` in instructions from `session.state`.

## Running a Turn (async)

```python
from google.genai import types as genai_types

async def run_turn(user_id: str, session_id: str, message: str) -> dict:
    reply = ""
    routed_to = "direct"
    tool_calls = []

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=genai_types.Content(
            role="user",
            parts=[genai_types.Part(text=message)],
        ),
    ):
        # Capture function calls (routing decisions and tool usage)
        if event.content and event.content.parts:
            for part in event.content.parts:
                if hasattr(part, "function_call") and part.function_call:
                    fc = part.function_call
                    tool_calls.append({
                        "tool_name": fc.name,
                        "args": dict(fc.args or {}),
                        "result": None,
                    })
                    if fc.name in ("knowledge_agent", "account_agent", "escalation_agent"):
                        routed_to = fc.name

                elif hasattr(part, "function_response") and part.function_response:
                    fr = part.function_response
                    for tc in reversed(tool_calls):
                        if tc["tool_name"] == fr.name and tc["result"] is None:
                            tc["result"] = str(fr.response)
                            break

        if event.is_final_response() and event.content:
            reply = "".join(
                p.text for p in event.content.parts
                if hasattr(p, "text") and p.text
            )

    return {"reply": reply, "routed_to": routed_to, "tool_calls": tool_calls}
```

## Accessing Session State in Tools

Tool functions can receive `tool_context` to read/write session state:

```python
from google.adk.tools.tool_context import ToolContext

def my_tool(query: str, tool_context: ToolContext) -> str:
    user_id = tool_context.state.get("user_id")
    tool_context.state["last_query"] = query
    return f"Processing for {user_id}"
```

## State Template Substitution

LlmAgent instructions support `{variable}` placeholders filled from session state:

```python
instruction = "User: {user_id} | Plan: {plan_tier} | Last agent: {last_routed_to}"
# ADK replaces these at runtime from session.state
```
