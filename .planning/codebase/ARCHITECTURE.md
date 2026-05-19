<!-- refreshed: 2026-05-19 -->
# Architecture

**Analysis Date:** 2026-05-19

## System Overview

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                       Frontend (React SPA)                               │
│  `frontend/src/`                                                         │
│  Pages → Hooks → API Client → /api/* endpoints                          │
├────────────────────────┬────────────────────────────────────────────────┤
│   Telegram Webhook     │             REST API Layer                      │
│  `/webhook/telegram`   │  `backend/app/domains/*/router.py`             │
│  `backend/app/domains/ │  `backend/app/widgets/router.py`               │
│   telegram/router.py`  │  `backend/app/core/inputs/router.py`           │
└───────────┬────────────┴───────────────────┬────────────────────────────┘
            │                                │
            ▼                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         Service Layer                                     │
│       `backend/app/domains/*/service.py`                                  │
│       `backend/app/core/inputs/service.py`                                │
│       (All business logic: CRUD, state transitions, validations)          │
└───────────┬─────────────────────────────────────────────────────────────┘
            │
            ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                        AI Layer                                           │
│  `backend/app/ai/`                                                        │
│  ExtractionEngine, Narration, Insights, WeekPlanner, TaskParser           │
│  LLM abstraction: `backend/app/ai/llm.py` (LiteLLMClient)                │
└───────────┬─────────────────────────────────────────────────────────────┘
            │
            ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                      Data Layer (SQLAlchemy + SQLite)                     │
│  `backend/app/core/db.py` (async engine + session factory)                │
│  `backend/app/core/models.py` (User, InputSource)                         │
│  `backend/app/domains/*/models.py` (domain-specific tables)               │
│  Migrations: `backend/alembic/`                                           │
│  Storage: `data/jarvis.db`                                                │
└─────────────────────────────────────────────────────────────────────────┘
```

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

**Overall:** Domain-driven layered architecture with AI orchestration layer

**Key Characteristics:**
- Vertical domain slices under `backend/app/domains/` (each owns models, service, router, schemas)
- Cross-cutting AI layer that reads/writes across domains via their services
- Single-user scoped queries (every DB query filters by `user_id`)
- Async throughout (asyncio, aiosqlite, async SQLAlchemy)
- Frontend uses React Query for server state, minimal client state (Zustand for tasks page only)

## Layers

**Router Layer:**
- Purpose: HTTP request handling, input validation, response serialization
- Location: `backend/app/domains/*/router.py`, `backend/app/core/inputs/router.py`, `backend/app/widgets/router.py`
- Contains: FastAPI route definitions, Pydantic schema instantiation
- Depends on: Service layer, Auth dependency
- Used by: HTTP clients (React SPA, Telegram webhook)
- Rule: Routers are THIN -- validate input, call service, return response

**Service Layer:**
- Purpose: All business logic, state transitions, DB operations
- Location: `backend/app/domains/*/service.py`
- Contains: CRUD functions, workflow logic (schedule, complete, defer tasks)
- Depends on: SQLAlchemy models, DB session
- Used by: Routers, AI layer
- Rule: Domains CAN READ each other's data but NEVER WRITE to another domain

**AI Layer:**
- Purpose: LLM-powered intelligence (extraction, planning, narration, insights)
- Location: `backend/app/ai/`
- Contains: LLM client, extraction engine, prompt templates, response schemas
- Depends on: Domain services (for reading context), LiteLLM
- Used by: Routers (directly), Telegram inbound processing
- Rule: All LLM calls go through `LiteLLMClient` -- never import litellm directly

**Data Layer:**
- Purpose: Persistence, schema, migrations
- Location: `backend/app/core/db.py`, `backend/app/core/models.py`, `backend/app/domains/*/models.py`
- Contains: SQLAlchemy ORM models, engine config, session factory
- Depends on: aiosqlite, SQLAlchemy
- Used by: Service layer
- Rule: Request-scoped sessions; services call `flush()`, commit happens at request end

**Widget Layer:**
- Purpose: Lightweight data fetchers for companion rail content
- Location: `backend/app/widgets/`
- Contains: One file per widget, each with a `fetch(db, user_id)` function
- Depends on: Domain models (read-only)
- Used by: Widget router
- Rule: Pure read operations, no writes, return JSON-serializable dicts

**Frontend Presentation Layer:**
- Purpose: User interface
- Location: `frontend/src/`
- Contains: Pages, components, hooks, API client, stores
- Depends on: Backend REST API
- Rule: Hooks fetch data via React Query; API module per backend domain

## Data Flow

### Primary Request Path (Journal Entry + Extraction)

1. User writes journal text in frontend → `POST /api/journal` (`frontend/src/api/journal.ts`)
2. Journal router validates, calls service → `backend/app/domains/journal/router.py`
3. Journal service creates InputSource record → `backend/app/domains/journal/service.py`
4. Frontend calls `POST /api/inputs/{id}/extract` → `backend/app/core/inputs/router.py`
5. Extraction engine triages text (LLM call) → `backend/app/ai/extraction.py:triage()`
6. Fan-out to domain-specific extractors → `backend/app/ai/extractors/meal.py`, `backend/app/ai/extractors/generic.py`
7. Extracted items returned as suggestions → stored via `backend/app/domains/suggestions/service.py`
8. User approves/dismisses suggestions → domain records created

### Telegram Inbound Path

1. Telegram sends webhook → `POST /webhook/telegram` (`backend/app/domains/telegram/router.py`)
2. Webhook validates secret, parses TelegramUpdate → `_handle_message()`
3. Looks up user via chat_id in UserSettings → `backend/app/domains/settings/models.py`
4. Processes message: `backend/app/domains/telegram/inbound.py:process_message()`
5. Creates InputSource, runs extraction, auto-commits confirmed items
6. Sends confirmation/nudge back via Telegram API → `backend/app/domains/telegram/client.py`

### Widget Data Path

1. Frontend `CompanionRail` renders widgets based on user settings + page context
2. Each widget component calls `GET /api/widgets/{widget-id}` → `backend/app/widgets/router.py`
3. Router delegates to widget fetcher (e.g., `backend/app/widgets/open_loops.py:fetch()`)
4. Fetcher queries relevant domain tables, returns summary JSON
5. Frontend widget component renders the data

**State Management:**
- Server state: React Query (`@tanstack/react-query`) with 30s staleTime
- Client state: Zustand store for tasks page DnD (`frontend/src/stores/tasksPageStore.ts`)
- Auth state: `useAuth` hook with localStorage token persistence

## Key Abstractions

**Domain Slice (backend):**
- Purpose: Self-contained vertical feature
- Examples: `backend/app/domains/tasks/`, `backend/app/domains/fitness/`, `backend/app/domains/nutrition/`
- Pattern: Each contains `models.py`, `service.py`, `router.py`, `schemas.py`

**InputSource:**
- Purpose: Universal text input record (journal, telegram, voice)
- Examples: `backend/app/core/models.py:InputSource`
- Pattern: Text is stored first, then extracted asynchronously into domain-specific records

**Suggestion:**
- Purpose: AI-generated pending record awaiting user approval
- Examples: `backend/app/domains/suggestions/models.py`
- Pattern: Status lifecycle: `pending` → `approved`/`dismissed`; approval creates real domain record

**Widget:**
- Purpose: Pluggable companion-rail content tile
- Examples: `backend/app/widgets/open_loops.py`, `frontend/src/widgets/OpenLoops.tsx`
- Pattern: Backend fetcher + frontend renderer, user-configurable via settings

**ExtractionEngine:**
- Purpose: NLP pipeline that converts free text into structured domain items
- Examples: `backend/app/ai/extraction.py`
- Pattern: Triage (classify domains) → fan-out to specialized extractors → merge results

## Entry Points

**Backend Server:**
- Location: `backend/app/main.py`
- Triggers: `uvicorn app.main:app --reload`
- Responsibilities: FastAPI app creation, router registration, middleware, SPA serving

**Frontend App:**
- Location: `frontend/src/main.tsx` → `frontend/src/App.tsx`
- Triggers: `npm run dev` (Vite dev server on port 5173)
- Responsibilities: React root render, routing, auth gate, query client

**Telegram Webhook:**
- Location: `backend/app/domains/telegram/router.py` at `/webhook/telegram`
- Triggers: Telegram Bot API posts updates
- Responsibilities: Message routing, extraction, auto-commit, reply handling

**Database Migrations:**
- Location: `backend/alembic/`
- Triggers: `alembic upgrade head` or `make db-migrate`
- Responsibilities: Schema evolution

## Architectural Constraints

- **Threading:** Single-threaded asyncio event loop (uvicorn); no worker threads. All I/O (DB, HTTP) is async.
- **Global state:** `backend/app/core/db.py` has module-level `engine` and `async_session` factory (singleton pattern). `backend/app/config.py` has module-level `settings` instance.
- **Circular imports:** Avoided by domain isolation. AI layer uses late imports (e.g., `from app.ai.active_tasks_context import ...` inside function body in `backend/app/ai/extraction.py`).
- **User scoping:** Every query MUST include `user_id` filter. No admin endpoints or multi-tenant queries exist.
- **Session lifecycle:** Request-scoped via FastAPI dependency `get_db()`. Services call `flush()` to materialize writes; final `commit()` happens in the dependency teardown.

## Anti-Patterns

### Direct LiteLLM Import

**What happens:** Importing `litellm` directly instead of using `LiteLLMClient`
**Why it's wrong:** Bypasses timeout config, logging, structured parsing, and model config
**Do this instead:** Use `LiteLLMClient` from `backend/app/ai/llm.py` (see usage in `backend/app/domains/tasks/router.py:115-116`)

### Cross-Domain Writes

**What happens:** One domain's service writing to another domain's tables
**Why it's wrong:** Breaks domain ownership, creates hidden coupling, makes testing harder
**Do this instead:** Each domain only writes via its own service. The AI layer orchestrates cross-domain writes by calling each domain's service individually.

### Raw DB Access in Routers

**What happens:** Writing SQL or ORM queries directly inside router functions
**Why it's wrong:** Routers should be thin; logic belongs in services for testability
**Do this instead:** Call the relevant service function (see pattern in `backend/app/domains/tasks/router.py`)

## Error Handling

**Strategy:** Exception-based with FastAPI exception handlers

**Patterns:**
- HTTPException raised in routers for 4xx errors (not found, unauthorized)
- Unhandled exceptions caught by global handler → 500 with request_id (`backend/app/main.py:80-90`)
- LLM parse failures logged and re-raised (`backend/app/ai/llm.py:58-65`)
- Request IDs attached to all responses via `X-Request-ID` header
- Frontend 401 interceptor auto-redirects to `/login` (`frontend/src/api/client.ts:19-30`)

## Cross-Cutting Concerns

**Logging:** Structured Python logging with request_id context var (`backend/app/core/logging.py`). Format: `HH:MM:SS LEVEL request_id module | message`. Third-party loggers suppressed (sqlalchemy, litellm, uvicorn access).

**Validation:** Pydantic schemas for request/response on backend (`schemas.py` per domain). TypeScript types on frontend (`frontend/src/types/api.ts`).

**Authentication:** JWT Bearer token via `HTTPBearer` dependency. Token decoded in `backend/app/core/auth/dependencies.py`. Frontend stores token in `localStorage` under key `jarvis_token`.

**Configuration:** pydantic-settings reads `.env` file (`backend/app/config.py`). Module-level singleton `settings`. Multiple LLM model slots (extraction, planning, simple).

---

*Architecture analysis: 2026-05-19*
