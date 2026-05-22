# Architecture

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| FastAPI App | Route registration, middleware, exception handlers, SPA fallback | `backend/app/main.py` |
| Auth | JWT auth, Bearer token dependency, user lookup | `backend/app/core/auth/` |
| InputSource | Generic text input ingestion (journal, voice, telegram) | `backend/app/core/inputs/` |
| ExtractionEngine | Triage + fan-out extraction from text to structured items | `backend/app/ai/extraction.py` |
| LiteLLMClient | LLM abstraction (complete, stream, structured parse) | `backend/app/ai/llm.py` |
| Narration | Daily narration generation (greeting + affirmation) | `backend/app/ai/narration.py` |
| WeekPlanner | AI-based weekly task scheduling | `backend/app/ai/week_planner.py` |
| TaskParser | NLP task parsing from free text | `backend/app/ai/task_parser.py` |
| Widgets | Companion-rail data fetchers (yesterday, patterns, streaks...) | `backend/app/widgets/` |
| Telegram Bot | Webhook handler, linking, inbound/outbound messaging | `backend/app/domains/telegram/` |
| React App | SPA shell, routing, data fetching | `frontend/src/App.tsx` |
| API Client | Axios wrapper with JWT injection + 401 redirect | `frontend/src/api/client.ts` |
| CompanionRail | Right-side panel with configurable widgets | `frontend/src/components/CompanionRail.tsx` |
| Widget Registry | Catalog of all widgets + page compatibility | `frontend/src/widgets/registry.ts` |

## Pattern Overview
- Vertical domain slices under `backend/app/domains/` (each owns models, service, router, schemas)
- Cross-cutting AI layer that reads/writes across domains via their services
- Single-user scoped queries (every DB query filters by `user_id`)
- Async throughout (asyncio, aiosqlite, async SQLAlchemy)
- Frontend uses React Query for server state, minimal client state (Zustand for tasks page only)

## Layers

### Router Layer
- Purpose: HTTP request handling, input validation, response serialization
- Location: `backend/app/domains/*/router.py`, `backend/app/core/inputs/router.py`, `backend/app/widgets/router.py`
- Rule: Routers are THIN — validate input, call service, return response

### Service Layer
- Purpose: All business logic, state transitions, DB operations
- Location: `backend/app/domains/*/service.py`
- Rule: Domains CAN READ each other's data but NEVER WRITE to another domain

### AI Layer
- Purpose: LLM-powered intelligence (extraction, planning, narration, insights)
- Location: `backend/app/ai/`
- Rule: All LLM calls go through `LiteLLMClient` — never import litellm directly

### Data Layer
- Purpose: Persistence, schema, migrations
- Location: `backend/app/core/db.py`, `backend/app/core/models.py`, `backend/app/domains/*/models.py`
- Rule: Request-scoped sessions; services call `flush()`, commit happens at request end

### Widget Layer
- Purpose: Lightweight data fetchers for companion rail content
- Location: `backend/app/widgets/`
- Rule: Pure read operations, no writes, return JSON-serializable dicts

### Frontend Layer
- Purpose: User interface
- Location: `frontend/src/`
- Rule: Hooks fetch data via React Query; API module per backend domain

## Key Abstractions

| Abstraction | Purpose | Example |
|-------------|---------|---------|
| Domain Module | Self-contained vertical feature | `backend/app/domains/tasks/` |
| InputSource | Universal text input record | `backend/app/core/models.py:InputSource` |
| Suggestion | AI-generated pending record | `backend/app/domains/suggestions/models.py` |
| Widget | Pluggable companion-rail tile | `backend/app/widgets/open_loops.py` |
| ExtractionEngine | NLP text → structured items pipeline | `backend/app/ai/extraction.py` |

## Entry Points

| Entry Point | Location | Trigger |
|-------------|----------|---------|
| Backend API | `backend/app/main.py` | `uvicorn app.main:app --reload` |
| Frontend SPA | `frontend/src/main.tsx` | `npm run dev` (port 5173) |
| Telegram Webhook | `backend/app/domains/telegram/router.py` | Telegram Bot API posts |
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

## Error Handling
- HTTPException in routers for 4xx errors
- Global handler catches unhandled exceptions → 500 with request_id
- LLM parse failures logged and re-raised
- Request IDs on all responses via `X-Request-ID` header
- Frontend 401 interceptor auto-redirects to `/login`
