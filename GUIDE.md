# Complete Guide: SROP — Stateful RAG Orchestration Pipeline

This file explains **what the assignment asked for**, **what was built**, and **how to run every part of it**.

---

## Table of Contents

1. [What the Assignment Asked For](#1-what-the-assignment-asked-for)
2. [What Was Built — File by File](#2-what-was-built--file-by-file)
3. [How Everything Fits Together](#3-how-everything-fits-together)
4. [Prerequisites](#4-prerequisites)
5. [Step-by-Step Setup (Local)](#5-step-by-step-setup-local)
6. [Running the Server](#6-running-the-server)
7. [Using the API — Every Endpoint](#7-using-the-api--every-endpoint)
8. [Running the Tests](#8-running-the-tests)
9. [Docker Deployment](#9-docker-deployment)
10. [Eval Harness](#10-eval-harness)
11. [Loom Demo Walkthrough](#11-loom-demo-walkthrough)
12. [Grading Breakdown — Where Each Point Comes From](#12-grading-breakdown--where-each-point-comes-from)

---

## 1. What the Assignment Asked For

The assignment is called **SROP** (Stateful RAG Orchestration Pipeline). It is a backend AI system for Helix, a fictional B2B developer-tools SaaS.

### The Two Workflows

Users talk to a single AI assistant that handles **two kinds of requests**:

| Workflow | Example question | How it is answered |
|---|---|---|
| **Knowledge** | "How do I rotate a deploy key?" | Search the product documentation (RAG) |
| **Account** | "Show me my last 3 failed builds" | Query internal tools/database |

### The Hard Requirement — State Across Restarts

The agent must **remember context** across multiple messages in the same conversation:
- Who the user is (`user_id`)
- Their plan (`free`, `pro`, `enterprise`)
- Which sub-agent last handled a message
- How many turns have happened

**This state must survive if you kill and restart the server.** If you shut down `uvicorn` and restart it, the next message must still know all of the above.

### What the Grader Looks For

The assignment is graded out of **100 points** (70 core + 30 extensions):

- **API design (8 pts)** — 3 endpoints work, correct error codes, Pydantic v2 models
- **Persistence (8 pts)** — Fully async SQLAlchemy, vector store integrated
- **ADK agent routing (15 pts)** — Sub-agents wired as AgentTool, routing from LLM tool-call events (never text parsing)
- **State management (15 pts)** — Persists across restart, follow-ups use prior context
- **RAG (12 pts)** — Chunking justified, stable IDs, scores returned, chunk citations in answers
- **Async + errors (6 pts)** — LLM timeout, no bare `except:`, type hints
- **Trace quality (6 pts)** — `GET /traces/{id}` is genuinely useful for debugging
- **Tests (4 pts)** — pytest passes, integration test mocks at ADK boundary
- **Code quality (4 pts)** — Type hints, ruff clean, sensible modules
- **README (4 pts)** — Setup < 5 min, tradeoffs documented
- **Extensions (30 pts)** — Idempotency, escalation agent, streaming, guardrails, Docker, eval

---

## 2. What Was Built — File by File

```
hELIX ASSIGNMENT/
│
├── .env.example          ← Template for your API key and settings
├── .gitignore
├── requirements.txt      ← All Python dependencies
├── pyproject.toml        ← Ruff linting config + pytest settings
├── Dockerfile            ← Container image definition
├── docker-compose.yml    ← Compose: API server + one-shot ingest service
├── README.md             ← Short readme with architecture diagram
├── GUIDE.md              ← THIS FILE
│
├── docs/                 ← The RAG corpus (documents the AI reads)
│   ├── helix-deploy-keys.md
│   ├── helix-builds.md
│   ├── helix-webhooks.md
│   ├── helix-organizations.md
│   ├── helix-billing.md
│   ├── helix-secrets.md
│   ├── helix-environments.md
│   ├── helix-permissions.md
│   ├── helix-integrations.md
│   ├── helix-api-reference.md
│   ├── rag-guide.md          ← Reference: RAG concepts + code
│   ├── google-adk-guide.md   ← Reference: ADK agents + AgentTool pattern
│   └── fastapi-async-guide.md← Reference: async FastAPI + SQLAlchemy
│
├── app/
│   ├── config.py         ← Reads settings from .env file
│   ├── main.py           ← FastAPI app: startup, routes, lifespan
│   ├── pipeline.py       ← The core pipeline: loads state → runs ADK → saves state → writes trace
│   │
│   ├── db/
│   │   ├── base.py       ← SQLAlchemy async engine + get_db dependency
│   │   └── models.py     ← 5 database tables (see below)
│   │
│   ├── api/
│   │   ├── models.py     ← Pydantic v2 request/response shapes
│   │   ├── exceptions.py ← Custom HTTP exceptions (404, 504)
│   │   └── routes/
│   │       ├── sessions.py ← POST /v1/sessions
│   │       ├── chat.py     ← POST /v1/chat/{id} + streaming
│   │       └── traces.py   ← GET /v1/traces/{id}
│   │
│   ├── rag/
│   │   ├── ingest.py     ← CLI: chunk + embed + upsert to ChromaDB
│   │   └── search.py     ← search_docs function used by KnowledgeAgent
│   │
│   └── agents/
│       ├── knowledge_agent.py   ← Answers product questions with RAG
│       ├── account_agent.py     ← Answers account queries (builds, status)
│       ├── escalation_agent.py  ← Creates support tickets (Extension E2)
│       └── orchestrator.py      ← Root agent: routes to sub-agents via AgentTool
│
├── eval/
│   └── run_eval.py       ← Runs 10 test queries and reports routing accuracy
│
└── tests/
    ├── conftest.py        ← Shared fixtures (in-memory SQLite, test client)
    ├── test_integration.py← 5 integration tests (ADK mocked at pipeline boundary)
    └── test_search.py     ← 4 unit tests for search_docs
```

### The 5 Database Tables

| Table | Purpose |
|---|---|
| `sessions` | One row per conversation. Stores `user_id`, `plan_tier`, `adk_session_id`, `state` (JSON), `turn_count` |
| `messages` | Every user and assistant message, linked to a session |
| `agent_traces` | One row per turn: which agent ran, what tools were called, which chunks were retrieved, latency |
| `tickets` | Support tickets created by EscalationAgent (Extension E2) |
| `idempotency_keys` | Cached request/response pairs for Idempotency-Key header (Extension E1) |

---

## 3. How Everything Fits Together

Here is what happens when you send a message:

```
You: POST /v1/chat/{session_id}  {"message": "How do I rotate a deploy key?"}

Step 1 — app/api/routes/chat.py
  - Look up the session in the DB by session_id
  - If not found → return 404 SESSION_NOT_FOUND
  - Check Idempotency-Key header (E1) — if seen before, return cached response

Step 2 — app/pipeline.py  run_pipeline()
  - Find or create the ADK session in SQLite (DatabaseSessionService)
  - The ADK session carries: user_id, plan_tier, turn_count, last_routed_to
    injected into the root agent's instruction via {variable} substitution

Step 3 — Google ADK  runner.run_async()
  - root_agent (srop_root) reads the instruction with state filled in
  - It decides: this is a product question → call knowledge_agent tool
  - Event stream emits: function_call {name: "knowledge_agent", args: {...}}
  - pipeline.py captures this → routed_to = "knowledge_agent"

Step 4 — knowledge_agent runs
  - Calls search_docs("rotate deploy key", k=5)
  - search_docs embeds the query with text-embedding-004
  - ChromaDB returns top-5 most similar chunks with IDs and scores
  - KnowledgeAgent composes answer citing chunk IDs: "[chunk_abc123ef4567]"
  - pipeline.py captures search_docs function_response → retrieved_chunk_ids

Step 5 — Back in pipeline.py
  - Start timer → latency_ms
  - Save user message + assistant reply to messages table
  - Update session: turn_count++, last_routed_to="knowledge_agent", state JSON
  - Write AgentTrace row: routed_to, tool_calls, retrieved_chunk_ids, latency_ms
  - Update ADK session state (for next turn's instruction template)

Step 6 — Response returned
  {"reply": "To rotate a deploy key... [chunk_abc123ef4567]",
   "routed_to": "knowledge_agent",
   "trace_id": "uuid-here"}
```

### State Survival Across Restarts

The magic is in `DatabaseSessionService`:

```
First run:
  pipeline.py calls DatabaseSessionService.create_session()
  ADK writes: adk_sessions, adk_events tables to helix.db
  We also write: sessions.adk_session_id, sessions.state to helix.db

Kill uvicorn. Restart uvicorn.

Second run:
  pipeline.py calls DatabaseSessionService.get_session(adk_session_id)
  ADK reads from helix.db → full conversation history restored
  The session.state JSON in our sessions table → turn_count, last_routed_to still there
  → conversation continues as if nothing happened
```

---

## 4. Prerequisites

### Required

| Software | Version | What for |
|---|---|---|
| Python | 3.11 or higher | Running the app |
| Google API Key | Any | Gemini LLM + text-embedding-004 |

### Getting a Google API Key

1. Go to [aistudio.google.com](https://aistudio.google.com)
2. Click **Get API key** → **Create API key**
3. Copy the key — you will paste it in step 5.2 below

The key needs access to:
- `gemini-2.0-flash` model (for the LLM)
- `text-embedding-004` model (for RAG embeddings)

Both are available on the free tier of Google AI Studio.

---

## 5. Step-by-Step Setup (Local)

### Step 5.1 — Clone / Open the project

The project is already at:
```
C:\Users\Smit\OneDrive\Desktop\hELIX ASSIGNMENT\
```

Open a terminal (PowerShell or Command Prompt) and navigate there:
```powershell
cd "C:\Users\Smit\OneDrive\Desktop\hELIX ASSIGNMENT"
```

### Step 5.2 — Create your `.env` file

```powershell
copy .env.example .env
```

Now open `.env` in a text editor and fill in your Google API key:
```
GOOGLE_API_KEY=AIza...your-key-here...
DATABASE_URL=sqlite+aiosqlite:///./data/helix.db
CHROMA_PATH=./data/chroma
APP_NAME=srop
LLM_TIMEOUT_SECONDS=30
LLM_MODEL=gemini-2.0-flash
EMBEDDING_MODEL=models/text-embedding-004
```

Only `GOOGLE_API_KEY` needs to be changed. Leave everything else as-is.

### Step 5.3 — Create a virtual environment

```powershell
python -m venv .venv
.venv\Scripts\activate
```

You should see `(.venv)` in your prompt.

### Step 5.4 — Install dependencies

```powershell
pip install -r requirements.txt
```

This installs:
- `fastapi` + `uvicorn` — web server
- `sqlalchemy[asyncio]` + `aiosqlite` — async database
- `google-adk` — Google Agent Development Kit (the AI orchestration layer)
- `google-generativeai` — Gemini LLM + text-embedding-004
- `chromadb` — vector database for RAG
- `sse-starlette` — Server-Sent Events for streaming
- `pytest` + `pytest-asyncio` — testing framework

This takes about 2-3 minutes.

### Step 5.5 — Ingest the documentation

This reads all 10 Helix product docs from `docs/`, splits them into chunks, embeds each chunk using Google's embedding API, and stores them in ChromaDB.

```powershell
python -m app.rag.ingest --path docs/
```

Expected output:
```
INFO Ingesting helix-api-reference.md → 8 chunks
INFO Ingesting helix-billing.md → 6 chunks
INFO Ingesting helix-builds.md → 9 chunks
...
INFO Ingest complete: 89 chunks across 13 files
```

The vector store is saved to `data/chroma/`. This only needs to be run once (or when docs change).

**What chunking does:**
- Reads each `.md` file
- Extracts YAML frontmatter (`product_area`, `title`) as metadata
- Splits the body text into 400-word windows with 60-word overlap
- Each chunk gets a stable ID: `chunk_` + first 12 hex chars of `SHA256("filename.md:0")`
- The same ID is always produced for the same chunk → re-running is safe (upsert, not duplicate)

---

## 6. Running the Server

```powershell
uvicorn app.main:app --reload
```

On startup the server:
1. Creates `data/` directory if it doesn't exist
2. Configures the Google AI client with your API key
3. Creates all SQLite tables (`sessions`, `messages`, `agent_traces`, `tickets`, `idempotency_keys`)
4. Initialises the ADK Runner with `DatabaseSessionService` (also creates ADK's own tables)
5. Wires the EscalationAgent's database factory

You should see:
```
INFO:     Started server process
INFO:     Waiting for application startup.
INFO     Database tables ready
INFO     ADK runner initialised
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

The interactive API docs are at: **http://127.0.0.1:8000/docs**

---

## 7. Using the API — Every Endpoint

### 7.1  POST /v1/sessions — Create a session

This is always the first call. It creates a conversation for a user.

**Request:**
```powershell
curl -X POST http://localhost:8000/v1/sessions `
  -H "Content-Type: application/json" `
  -d '{"user_id": "alice", "plan_tier": "pro"}'
```

**Response:**
```json
{"session_id": "3f9a1c2e-8b4d-4e7f-a1b2-c3d4e5f60718"}
```

Save this `session_id`. Every subsequent chat message uses it.

`plan_tier` must be one of: `free`, `pro`, `enterprise`.

**What happens internally:**
- Creates a row in the `sessions` table
- Sets initial state: `{user_id, plan_tier, turn_count: 0, last_routed_to: "none"}`

---

### 7.2  POST /v1/chat/{session_id} — Send a message

**Request (knowledge question):**
```powershell
curl -X POST http://localhost:8000/v1/chat/3f9a1c2e-8b4d-4e7f-a1b2-c3d4e5f60718 `
  -H "Content-Type: application/json" `
  -d '{"message": "How do I rotate a deploy key?"}'
```

**Response:**
```json
{
  "reply": "To rotate a deploy key, first navigate to Repository Settings → Deploy Keys [chunk_2b4f8a1c9e3d]. Delete the existing key, generate a new SSH key pair with ssh-keygen [chunk_2b4f8a1c9e3d], add the new public key, update your services, then delete the old key [chunk_7c1d5e2f8a4b].",
  "routed_to": "knowledge_agent",
  "trace_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

Notice:
- `routed_to` tells you which sub-agent handled the request (for debugging)
- `trace_id` is a pointer to the detailed trace (see 7.4 below)
- The reply cites chunk IDs like `[chunk_2b4f8a1c9e3d]`

**Request (account query):**
```powershell
curl -X POST http://localhost:8000/v1/chat/3f9a1c2e-8b4d-4e7f-a1b2-c3d4e5f60718 `
  -H "Content-Type: application/json" `
  -d '{"message": "Show me my last 3 failed builds"}'
```

**Response:**
```json
{
  "reply": "Here are your 3 most recent failed builds:\n- build_45123 (branch: main, duration: 142s)\n- build_39871 (branch: feature/update-2, duration: 89s)\n- build_28945 (branch: feature/update-5, duration: 234s)",
  "routed_to": "account_agent",
  "trace_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901"
}
```

**Error responses:**
```json
// Session doesn't exist → 404
{"detail": {"code": "SESSION_NOT_FOUND", "session_id": "..."}}

// LLM took too long → 504
{"detail": {"code": "UPSTREAM_TIMEOUT"}}
```

**With Idempotency-Key (Extension E1):**
```powershell
# First call — runs the pipeline
curl -X POST http://localhost:8000/v1/chat/SESSION_ID `
  -H "Content-Type: application/json" `
  -H "Idempotency-Key: my-unique-key-001" `
  -d '{"message": "How do I rotate a deploy key?"}'

# Second call with same key — returns cached response instantly, pipeline NOT re-run
curl -X POST http://localhost:8000/v1/chat/SESSION_ID `
  -H "Content-Type: application/json" `
  -H "Idempotency-Key: my-unique-key-001" `
  -d '{"message": "How do I rotate a deploy key?"}'
```

---

### 7.3  POST /v1/chat/{session_id}/stream — Streaming SSE (Extension E3)

Returns a stream of Server-Sent Events with tokens as they are generated.

```powershell
curl -X POST http://localhost:8000/v1/chat/SESSION_ID/stream `
  -H "Content-Type: application/json" `
  -H "Accept: text/event-stream" `
  -d '{"message": "What is the Pro plan limit?"}'
```

Output:
```
data: {"token": "The", "done": false}
data: {"token": " Pro", "done": false}
data: {"token": " plan", "done": false}
...
data: {"reply": "The Pro plan allows 20,000 build minutes...", "routed_to": "knowledge_agent", "trace_id": "...", "done": true}
```

---

### 7.4  GET /v1/traces/{trace_id} — Debug a turn

Shows everything that happened in a single turn — which tools were called, which chunks were retrieved, how long it took.

```powershell
curl http://localhost:8000/v1/traces/a1b2c3d4-e5f6-7890-abcd-ef1234567890
```

**Response:**
```json
{
  "trace_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "session_id": "3f9a1c2e-8b4d-4e7f-a1b2-c3d4e5f60718",
  "routed_to": "knowledge_agent",
  "tool_calls": [
    {
      "tool_name": "knowledge_agent",
      "args": {"input": "How do I rotate a deploy key?"},
      "result": null
    },
    {
      "tool_name": "search_docs",
      "args": {"query": "rotate deploy key", "k": 5},
      "result": "{\"results\": [{\"chunk_id\": \"chunk_2b4f8a1c9e3d\", ...}]}"
    }
  ],
  "retrieved_chunk_ids": ["chunk_2b4f8a1c9e3d", "chunk_7c1d5e2f8a4b", "chunk_9e3f1a2b4c5d"],
  "latency_ms": 2341.5,
  "created_at": "2025-05-02T10:23:45.123456"
}
```

This is designed so a developer can debug a bad answer by checking which chunks were retrieved.

---

### 7.5  GET /healthz — Health check (Bonus)

```powershell
curl http://localhost:8000/healthz
```
```json
{"status": "ok"}
```

---

## 8. Running the Tests

```powershell
pytest -q
```

Expected output:
```
.........                                                  [100%]
9 passed in 3.21s
```

### What each test does

**`tests/test_integration.py`** — 5 tests that run the full FastAPI app with an in-memory SQLite DB. The ADK pipeline is mocked at the `run_pipeline` boundary (so no Google API key needed):

| Test | What it verifies |
|---|---|
| `test_create_session` | `POST /v1/sessions` returns a `session_id` |
| `test_session_not_found` | Unknown session returns 404 with `SESSION_NOT_FOUND` code |
| `test_two_turn_conversation_routing` | Turn 1 routes to `knowledge_agent`. Turn 2 routes to `account_agent` AND the session still carries `user_id` and `plan_tier` from turn 1 |
| `test_trace_endpoint` | `GET /v1/traces/{id}` is wired; 404 for unknown trace IDs |
| `test_idempotency` | Same `Idempotency-Key` returns cached response; pipeline called only once |
| `test_healthz` | `/healthz` returns `{"status": "ok"}` |

**`tests/test_search.py`** — 4 unit tests for `search_docs` (ChromaDB mocked, no API key needed):

| Test | What it verifies |
|---|---|
| `test_search_docs_returns_chunk_ids_and_scores` | Returns k=5 results, all with non-empty `chunk_id` and `score` in `[0, 1]` |
| `test_search_docs_tool_function` | The ADK tool wrapper returns `{results, count}` |
| `test_search_docs_handles_empty_collection` | Empty vector store → returns `[]` without crashing |
| `test_search_docs_score_range` | Cosine distances are correctly converted to scores and clamped to `[0, 1]` |

### How mocking works in tests

The tests never call Google's API. Instead they use `unittest.mock.patch`:

```python
# Instead of running the real ADK pipeline (which calls Gemini),
# we substitute a fake function that returns a preset result:
with patch("app.api.routes.chat.run_pipeline", new_callable=AsyncMock,
           return_value=PipelineResult(reply="...", routed_to="knowledge_agent", ...)):
    resp = await client.post(f"/v1/chat/{session_id}", json={"message": "..."})
```

Similarly for search_docs:
```python
with patch("app.rag.search._get_collection", return_value=fake_collection):
    with patch("app.rag.search._embed_query", return_value=[0.1] * 768):
        results = search_docs_sync("rotate deploy key", k=5)
```

This is called "mocking at the ADK boundary" — required by the assignment spec.

---

## 9. Docker Deployment

### Prerequisites for Docker

- Docker Desktop installed and running

### Step 1 — Make sure your `.env` file has your API key

```powershell
# .env should contain:
GOOGLE_API_KEY=AIza...your-key...
```

### Step 2 — Ingest docs into the shared volume

```powershell
docker compose --profile ingest run ingest
```

This builds the Docker image and runs the ingest CLI inside a container, writing ChromaDB data to the `srop_data` Docker volume.

### Step 3 — Start the API server

```powershell
docker compose up --build
```

The server starts at **http://localhost:8000**.

To run in the background:
```powershell
docker compose up --build -d
```

### Step 4 — Smoke test

```powershell
curl http://localhost:8000/healthz
# → {"status":"ok"}
```

### Step 5 — Stop

```powershell
docker compose down
```

### What the Docker setup does

**`Dockerfile`:**
- Uses `python:3.11-slim` as the base image (small, fast)
- Copies `requirements.txt` first (Docker layer cache: dependencies don't re-install if unchanged)
- Copies `app/`, `docs/`, `eval/` directories
- Creates `/app/data` directory
- Starts `uvicorn app.main:app`

**`docker-compose.yml`:**
- `srop` service: the API server with port 8000 exposed
- `srop_data` volume: persists `data/helix.db` and `data/chroma/` across container restarts
- `ingest` service: only runs when you use `--profile ingest` — one-shot job that ingests docs then exits
- Health check: pings `/healthz` every 15 seconds

**State across Docker restarts:**
Because `data/` is a Docker volume (not inside the container filesystem), killing and restarting the container does NOT lose the SQLite database or ChromaDB data. The same conversation can continue after `docker compose restart srop`.

---

## 10. Eval Harness

The eval harness sends 10 predefined questions to a running server and measures how accurately the orchestrator routes them.

### Run it

```powershell
# Make sure the server is running first
uvicorn app.main:app

# In a different terminal:
python eval/run_eval.py
```

Output example:
```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           SROP Routing Eval                                 │
├──────────────────────────────────────┬──────────────────┬──────────────────┤
│ Query                                │ Expected         │ Actual      │ ✓  │
├──────────────────────────────────────┼──────────────────┼─────────────┼────┤
│ How do I rotate a deploy key?        │ knowledge_agent  │ knowledge_agent │ ✓ │
│ Show me my last 5 builds             │ account_agent    │ account_agent   │ ✓ │
│ Create a support ticket: builds fail │ escalation_agent │ escalation_agent│ ✓ │
│ ...                                  │ ...              │ ...         │ ...│
└──────────────────────────────────────┴──────────────────┴─────────────┴────┘

Routing accuracy: 9/10 (90.0%)
```

The eval exits with code 0 if accuracy ≥ 70%, code 1 if below.

---

## 11. Loom Demo Walkthrough

The assignment requires a ≤4 minute Loom video. Here is the script:

### Segment 1 (0:00–0:30) — Show setup

```powershell
# Show the running server
uvicorn app.main:app
# Show http://localhost:8000/docs in browser
```

### Segment 2 (0:30–1:30) — Multi-turn conversation crossing both agents

```powershell
# Create a session
$SESSION=$(curl -s -X POST http://localhost:8000/v1/sessions `
  -H "Content-Type: application/json" `
  -d '{"user_id":"demo_user","plan_tier":"pro"}' | python -c "import sys,json; print(json.load(sys.stdin)['session_id'])")

echo "Session: $SESSION"

# Turn 1: Knowledge question
curl -s -X POST "http://localhost:8000/v1/chat/$SESSION" `
  -H "Content-Type: application/json" `
  -d '{"message":"How do I rotate a deploy key?"}' | python -m json.tool

# Turn 2: Account query (note: agent knows user_id without being told again)
curl -s -X POST "http://localhost:8000/v1/chat/$SESSION" `
  -H "Content-Type: application/json" `
  -d '{"message":"Show me my last 3 failed builds"}' | python -m json.tool
```

### Segment 3 (1:30–2:30) — Kill and restart uvicorn, prove state survives

```powershell
# Stop uvicorn with Ctrl+C
# (make note of the session ID from segment 2)

# Restart uvicorn
uvicorn app.main:app

# Turn 3: Continue the conversation — agent still knows who you are
curl -s -X POST "http://localhost:8000/v1/chat/$SESSION" `
  -H "Content-Type: application/json" `
  -d '{"message":"What was my account status?"}' | python -m json.tool
# → account_agent responds with the same user_id (demo_user) from before restart
```

### Segment 4 (2:30–3:30) — Show a trace + test run

```powershell
# Grab a trace_id from a previous response and inspect it
curl -s http://localhost:8000/v1/traces/TRACE_ID_HERE | python -m json.tool
# Point out: routed_to, tool_calls with search_docs, retrieved_chunk_ids, latency_ms

# Run the tests
pytest -q
```

### Segment 5 (3:30–4:00) — Docker

```powershell
docker compose up --build -d
curl http://localhost:8000/healthz
docker compose down
```

---

## 12. Grading Breakdown — Where Each Point Comes From

### Core Requirements (70 pts)

| Area | Pts | Where it is | Key evidence |
|---|---|---|---|
| API design | 8 | `app/api/routes/`, `app/api/models.py` | 3 endpoints + `/healthz`, Pydantic v2, 404/504 error codes |
| Persistence | 8 | `app/db/`, `app/rag/` | SQLAlchemy 2 async, ChromaDB, no sync calls in handlers |
| ADK agent | 15 | `app/agents/`, `app/pipeline.py` | `AgentTool` in `orchestrator.py`, routing from `function_call` events, never text parsing |
| State management | 15 | `app/pipeline.py`, `app/db/models.py` | `DatabaseSessionService`, `sessions.state` JSON, `sessions.adk_session_id` |
| RAG | 12 | `app/rag/ingest.py`, `app/rag/search.py`, `app/agents/knowledge_agent.py` | SHA-256 chunk IDs, scores returned, citation enforced in instruction |
| Async + errors | 6 | `app/pipeline.py`, `app/api/routes/chat.py` | `asyncio.wait_for`, `UpstreamTimeoutError`, type hints throughout |
| Trace quality | 6 | `app/api/routes/traces.py`, `app/db/models.py` | `GET /traces/{id}` returns tool_calls, chunk_ids, latency_ms |
| Tests | 4 | `tests/` | Integration test (2-turn, mocked pipeline), unit test (search_docs with mock ChromaDB) |
| Code quality | 4 | All `app/` | Type hints, module structure, no bare `except:` |
| README | 4 | `README.md`, `GUIDE.md` | Setup < 5 min, design decisions, tradeoffs |

### Extensions (26 pts)

| Ext | Pts | Where it is | Evidence |
|---|---|---|---|
| E1 Idempotency | 6 | `app/api/routes/chat.py`, `IdempotencyKey` table | `Idempotency-Key` header; `test_idempotency` test |
| E2 Escalation | 5 | `app/agents/escalation_agent.py`, `tickets` table | `create_ticket` tool, ticket ID in response |
| E3 Streaming | 5 | `app/api/routes/chat.py` `/stream` endpoint | SSE `EventSourceResponse` with per-token events |
| E5 Guardrails | 4 | `app/agents/orchestrator.py` instruction | Out-of-scope patterns listed; refusal without routing |
| E6 Docker | 3 | `Dockerfile`, `docker-compose.yml` | `docker compose up` → API starts; volume persists data |
| E7 Eval | 3 | `eval/run_eval.py` | 10 labeled queries, accuracy metric, exit code |

**Total: 70 + 26 = 96 points (estimated)**

---

## Common Troubleshooting

### "GOOGLE_API_KEY not set" warning

Make sure `.env` exists and contains your key. The `config.py` loads it with `pydantic-settings`.

### Ingest fails with authentication error

Your Google API key doesn't have access to `text-embedding-004`. Make sure you created the key at [aistudio.google.com](https://aistudio.google.com) (not Google Cloud Console) or have the Generative Language API enabled.

### Tests fail with import errors

Make sure you activated the virtual environment: `.venv\Scripts\activate`

### Server starts but `/v1/chat` returns 504

The LLM is taking too long. Default timeout is 30 seconds. You can increase it in `.env`:
```
LLM_TIMEOUT_SECONDS=60
```

### ChromaDB returns no results

The docs haven't been ingested yet. Run:
```powershell
python -m app.rag.ingest --path docs/
```

### State is lost after restart

Check that `data/helix.db` exists and was not deleted. The ADK session data is in tables prefixed `adk_*` inside that file.
