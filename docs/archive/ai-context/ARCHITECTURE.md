# Architecture (component reference)

System-level overview: [`docs/architecture.md`](../architecture.md). This file is the component/layer reference for agents working in the repo.

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| FastAPI App | Route registration, middleware, exception handlers, SPA fallback | `backend/app/main.py` |
| Auth | JWT auth, Bearer token dependency, user lookup | `backend/app/core/auth/` |
| Conversation | Conversations + messages persistence, turn SSE endpoint, approvals/undo | `backend/app/domains/conversation/` |
| Assistant | Hand-rolled agent loop (`stream_turn`), claim guard | `backend/app/ai/assistant.py` |
| Capabilities | Typed tool registry, deterministic routing, view allowlist | `backend/app/ai/capabilities/` |
| Trust spine | read/write/destructive execution, pending actions, undo, audit | `backend/app/ai/trust.py`, `backend/app/ai/audit.py` |
| Effects | Server-declared cache effects (collect + transport) | `backend/app/core/effects.py`, `backend/app/core/effects_middleware.py` |
| LiteLLMClient | LLM abstraction (complete, stream, structured parse, stream tool calls) | `backend/app/ai/llm.py` |
| DayPlanner | AI day-plan generation | `backend/app/ai/day_planner.py` |
| ExtractionEngine | Legacy text → structured items pipeline (Journal/Telegram only) | `backend/app/ai/extraction.py` |
| Widgets | Legacy Companion-Rail read-only fetchers | `backend/app/widgets/` |
| Telegram Bot | Webhook handler, linking, inbound/outbound messaging | `backend/app/domains/telegram/` |
| React App | SPA shell, routing, data fetching | `frontend/src/App.tsx` |
| API Client | Axios wrapper with JWT injection, 401 redirect, effect invalidation | `frontend/src/api/client.ts` |
| AppShell | Conversation rail + Side Panel (Workspace or Panel Set) | `frontend/src/components/AppShell.tsx` |
| Panel Set | The View Components shown for the current line of thought | `frontend/src/components/PanelSet.tsx` |
| View Component Registry | Catalog of View Components + their Pane/Workspace form | `frontend/src/viewComponents/registry.ts` |
| CompanionRail | Legacy right-side widget stack (being retired) | `frontend/src/components/CompanionRail.tsx` |

## Pattern Overview
- Vertical domain slices under `backend/app/domains/` (each owns models, service, router, schemas)
- Conversation-first: the Assistant calls typed Capabilities; the legacy extraction path serves Journal and Telegram only
- Server declares cache effects; the client owns query-key topology
- Single-user scoped queries (every DB query filters by `user_id`)
- Async throughout (asyncio, aiosqlite, async SQLAlchemy)
- Frontend uses React Query for server state, minimal client state (Zustand for the tasks page only)

## Layers

### Router Layer
- Purpose: HTTP request handling, input validation, response serialization
- Location: `backend/app/domains/*/router.py`, `backend/app/core/inputs/router.py`
- Rule: Routers are THIN — validate input, call service, return response

### Service Layer
- Purpose: All business logic, state transitions, DB operations
- Location: `backend/app/domains/*/service.py`
- Rule: Domains CAN READ each other's data but NEVER WRITE to another domain

### AI Layer
- Purpose: LLM-powered intelligence (assistant loop, capabilities, planning, extraction, insights)
- Location: `backend/app/ai/`
- Rule: All LLM calls go through `LiteLLMClient` — never import litellm directly

### Data Layer
- Purpose: Persistence, schema, migrations
- Location: `backend/app/core/db.py`, `backend/app/core/models.py`, `backend/app/domains/*/models.py`
- Rule: Request-scoped sessions; services call `flush()`, commit happens at request end

### Effects Layer
- Purpose: Collect per-request resource tokens and surface them to the client
- Location: `backend/app/core/effects.py`, `backend/app/core/effects_middleware.py`
- Rule: Write paths `emit_effect(...)` for every resource they stale; commit before responding

### Widget Layer (legacy)
- Purpose: Read-only fetchers for the retiring Companion Rail
- Location: `backend/app/widgets/`

### Frontend Layer
- Purpose: User interface
- Location: `frontend/src/`
- Rule: Hooks fetch data via React Query; one API module per backend domain

## Key Abstractions

| Abstraction | Purpose | Example |
|-------------|---------|---------|
| Domain Module | Self-contained vertical feature | `backend/app/domains/tasks/` |
| Capability | Typed action/query the Assistant can perform | `backend/app/ai/capabilities/planner.py` |
| Conversation / Message | Persistent assistant thread and its turns | `backend/app/domains/conversation/models.py` |
| PendingAction / AssistantAction | Approval-gated and undoable writes | `backend/app/domains/assistant_actions/models.py` |
| ViewReference | A View Component the Assistant rendered | `backend/app/ai/capabilities/contract.py` |
| Effect | Resource token declaring what a write staled | `backend/app/core/effects.py` |
| InputSource | Legacy text input record (Journal/Telegram) | `backend/app/core/models.py:InputSource` |
| Suggestion | AI-generated pending record from extraction | `backend/app/domains/suggestions/models.py` |

## Entry Points

| Entry Point | Location | Trigger |
|-------------|----------|---------|
| Backend API | `backend/app/main.py` | `uvicorn app.main:app --reload` |
| Conversation turn | `POST /api/conversation/turn` | User sends a message |
| Frontend SPA | `frontend/src/main.tsx` | `npm run dev` (port 5173) |
| Telegram Webhook | `backend/app/domains/telegram/router.py` | Telegram Bot API posts |
| Scheduler | `backend/app/core/scheduler.py` | Lifespan start (notifications, scheduled jobs) |
| Migrations | `backend/alembic/` | `alembic upgrade head` |

## Architectural Constraints
- **Threading:** Single-threaded asyncio event loop; all I/O is async
- **Global state:** Module-level engine + session factory in `db.py`, settings in `config.py`
- **Circular imports:** Avoided by domain isolation; AI layer uses late imports inside function bodies
- **User scoping:** Every query MUST include `user_id` filter — no admin or multi-tenant queries
- **Session lifecycle:** Request-scoped via `get_db()` dependency; services flush, teardown commits

## Anti-Patterns (do NOT do)
- Direct `import litellm` outside `llm.py`
- One domain writing to another domain's tables
- Raw DB access in routers (always go through service layer)
- Adding new input paths through `ExtractionEngine`/`input_sources` — use Capabilities

## Error Handling
- HTTPException in routers for 4xx errors
- Global handler catches unhandled exceptions → 500 with request_id
- LLM parse failures logged and re-raised
- Request IDs on all responses via `X-Request-ID` header
- Frontend 401 interceptor auto-redirects to `/login`
