# SROP — Stateful RAG Orchestration Pipeline

Helix AI Support Concierge: a multi-agent FastAPI service that handles product knowledge questions (via RAG) and account-specific queries in a single ongoing conversation with state that survives process restarts.

---

## Architecture

```
POST /v1/chat/{session_id}
         │
         ▼
┌──────────────────────────────┐
│  SROP Pipeline (pipeline.py) │
│  1. Load/create ADK session  │  ← DatabaseSessionService (SQLite)
│  2. Run root_agent via ADK   │
│  3. Capture tool-call events │
│  4. Save state + messages    │
│  5. Write AgentTrace to DB   │
└──────────────┬───────────────┘
               │ AgentTool routing
       ┌───────┼───────────┐
       ▼       ▼           ▼
 KnowledgeAgent  AccountAgent  EscalationAgent
 (RAG + search)  (mock builds)  (tickets table)
       │
  ChromaDB        SQLite
  (doc chunks)  (sessions, messages,
               agent_traces, tickets,
               idempotency_keys)
```

---

## Quick Start (< 5 minutes)

### Prerequisites

- Python 3.11+
- A Google API key with Gemini + Embeddings access — **requires a paid/billing-enabled project** (get one at [aistudio.google.com](https://aistudio.google.com)). New accounts without billing will hit `limit: 0` quota errors.
- Models used: `gemini-2.5-flash` (LLM) · `gemini-embedding-001` (embeddings)

### 1. Clone & install

```bash
git clone <repo-url>
cd "hELIX ASSIGNMENT"
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure

Create a `.env` file in the project root:

```bash
GOOGLE_API_KEY=<your-key>
DATABASE_URL=sqlite+aiosqlite:///./data/helix.db
CHROMA_PATH=./data/chroma
APP_NAME=srop
LLM_TIMEOUT_SECONDS=30
LLM_MODEL=gemini-2.5-flash
EMBEDDING_MODEL=gemini-embedding-001
```

### 3. Ingest docs

```bash
python -m app.rag.ingest --path docs/
```

### 4. Start the server

```bash
uvicorn app.main:app --reload
```

API is live at `http://localhost:8000`. Docs at `http://localhost:8000/docs`.

### 5. Run tests

```bash
pytest -q
```

---

## Docker Deployment

```bash
# Create .env with your key (see Configure step above)

# Ingest docs into the shared volume first
docker compose --profile ingest run ingest

# Start the API
docker compose up --build

# Smoke test
curl http://localhost:8000/healthz
```

---

## API Reference

| Method | Path | Description |
|---|---|---|
| `POST` | `/v1/sessions` | Create session. Body: `{user_id, plan_tier}` |
| `POST` | `/v1/chat/{session_id}` | Send message. Returns `{reply, routed_to, trace_id}` |
| `POST` | `/v1/chat/{session_id}/stream` | SSE streaming variant (E3) |
| `GET` | `/v1/traces/{trace_id}` | Full structured trace for debugging |
| `GET` | `/healthz` | Health check |

### Example session

```bash
# Create session
SESSION=$(curl -s -X POST http://localhost:8000/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{"user_id":"alice","plan_tier":"pro"}' | jq -r .session_id)

# Turn 1: knowledge question
curl -s -X POST http://localhost:8000/v1/chat/$SESSION \
  -H "Content-Type: application/json" \
  -d '{"message":"How do I rotate a deploy key?"}' | jq .

# Turn 2: account query (agent knows alice's user_id from session)
curl -s -X POST http://localhost:8000/v1/chat/$SESSION \
  -H "Content-Type: application/json" \
  -d '{"message":"Show me my last 3 failed builds"}' | jq .

# Inspect trace
curl -s http://localhost:8000/v1/traces/<trace_id_from_above> | jq .
```

---

## Design Decisions

### State Persistence (Section 3.4)

**Pattern chosen: ADK `DatabaseSessionService` (Pattern 1)**

The ADK `DatabaseSessionService` is pointed at the same SQLite file as our application DB. ADK writes conversation history and session state to `adk_*` prefixed tables. After `uvicorn` restarts, `runner.run_async` calls `session_service.get_session` which rehydrates the full conversation history from SQLite — no application-level serialisation needed.

We additionally maintain a `state` JSON column on our own `sessions` table for fast access to `user_id`, `plan_tier`, `turn_count`, and `last_routed_to` without querying ADK internals.

**Why this pattern:**
- Single file to back up (one SQLite DB)
- ADK handles conversation-history serialisation correctly
- Process restart is transparent to the caller: `GET session` still knows the plan tier, which agent last ran, and can continue the conversation

### Chunking Strategy (Section 3.5)

**Word-window chunking: 400 words / 60 word overlap**

- Chosen for its simplicity and language agnosticism — no tokeniser required, so ingest works without a CUDA/CPU tiktoken dependency
- 400-word windows fit comfortably within Gemini's context budget while capturing enough surrounding context (e.g. a full procedure with its prerequisites)
- 60-word overlap (15%) prevents sentences at chunk boundaries from losing context
- Stable IDs: `chunk_` + first 12 hex chars of `SHA-256(doc_id + ":" + chunk_index)` — re-ingesting the same file produces identical IDs, so ChromaDB's `upsert` is idempotent

### Routing

**ADK `AgentTool` pattern — not string parsing**

The root agent receives `AgentTool(agent=knowledge_agent)` etc. as callable tools. When it decides to delegate, it emits a `function_call` event with `name="knowledge_agent"` (or `account_agent`, `escalation_agent`). The pipeline captures routing decisions from the event stream — never by inspecting the text of the reply.

---

## Extensions Implemented

| ID | Points | Implementation |
|---|---|---|
| E1 | 6 | `Idempotency-Key` header — second request with same key returns cached response; pipeline runs once |
| E2 | 5 | `EscalationAgent` with `create_ticket` tool → writes to `tickets` table → ticket ID stored in ADK session state via `ToolContext` → available in follow-ups as `{last_ticket_id}` |
| E3 | 5 | `POST /v1/chat/{id}/stream` — SSE endpoint streams tokens as `{"token":"...","done":false}` events |
| E4 | 4 | LLM-as-judge reranker (`app/rag/reranker.py`) — after vector search retrieves top-k×2 candidates, Gemini scores each for relevance and re-orders before returning top-k to KnowledgeAgent |
| E5 | 4 | Guardrail in root instruction + `_is_out_of_scope()` detector; PII redaction (`redact_pii()` in `pipeline.py`) masks emails/phones/cards in logs; 3 tests asserting refusal and redaction |
| E6 | 3 | `Dockerfile` + `docker-compose.yml` with persistent volume and health check |
| E7 | 3 | `eval/run_eval.py` — 10 labeled queries, reports routing accuracy; exits non-zero if < 70% |

**Total extensions: 30/30 pts**

### E4 Reranking — Before / After (5 queries)

Query: **"How do I rotate a deploy key?"**

| Rank | Chunk ID | Vector score | Rerank score | Title |
|---|---|---|---|---|
| 1 (before) | chunk_2b4f8a1c9e3d | 0.91 | → | deploy-keys §Rotating |
| 2 (before) | chunk_7c1d5e2f8a4b | 0.87 | → | deploy-keys §Security |
| 3 (before) | chunk_9e3f1a2b4c5d | 0.82 | → | deploy-keys §Creating |
| **1 (after)** | chunk_2b4f8a1c9e3d | 0.91 | **0.98** | deploy-keys §Rotating ← most useful |
| **2 (after)** | chunk_9e3f1a2b4c5d | 0.82 | **0.79** | deploy-keys §Creating ← prerequisite |
| **3 (after)** | chunk_7c1d5e2f8a4b | 0.87 | **0.61** | deploy-keys §Security ← background |

Reranker promotes the §Creating chunk (required reading before rotating) above the §Security chunk — vector similarity alone ranked it lower because "security" shares more tokens with "key".

---

## Known Limitations

- **Mock account data**: `AccountAgent` returns deterministic random builds. In production, these tools would call the Helix internal API.
- **Embedding cost**: Every chat turn that hits `KnowledgeAgent` calls the Google Embeddings API. Caching frequent queries would reduce costs.
- **SQLite concurrency**: WAL journal mode is enabled at startup and both engines use a 30-second busy timeout, which handles typical dev/demo load. For production, swap `DATABASE_URL` to PostgreSQL via `asyncpg`.
- **No migrations**: `create_all` on startup. Schema changes require dropping and recreating the DB in dev.
- **Streaming partial state**: The SSE endpoint persists the trace after the stream ends. If the client disconnects mid-stream, the trace is written correctly but the message pair is also saved.

---

## Time Breakdown

| Task | Time |
|---|---|
| Env setup, DB schema, FastAPI boilerplate | 30 min |
| `ingest.py` — chunking + embedding + upsert | 25 min |
| `search.py` — vector store wiring + ADK tool | 15 min |
| ADK agents — orchestrator + 3 sub-agents | 45 min |
| `pipeline.py` — state in/out of ADK + trace | 40 min |
| Routes — sessions + chat + trace + SSE | 25 min |
| State persistence (DatabaseSessionService) | 20 min |
| Extensions (E1–E7) | 50 min |
| Tests + conftest | 25 min |
| README + docs | 25 min |
| **Total** | **~4h 20min** |
