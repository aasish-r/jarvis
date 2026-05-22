# Jarvis — AI Life Coach

## Quick Start
    make setup    # one-time: install all dependencies
    make dev      # run backend (8000) + frontend (5173) with hot reload
    make test     # run all tests

## Architecture
- Backend: Python/FastAPI (backend/)
- Frontend: React/Vite/TypeScript (frontend/)
- Database: SQLite via SQLAlchemy (data/jarvis.db)
- AI: LiteLLM abstraction (backend/app/ai/)

## Project Structure
    backend/          Python FastAPI backend
      app/
        core/         Shared infra: auth, DB engine, base models (users, input_sources)
        domains/      Each domain owns models, service, router, schemas
          goals/      Goal tracking
          tasks/      Task management (1-5 priority)
          fitness/    Physical fitness (workouts, weight, PRs)
          nutrition/  Meals, water, diet tracking
          sleep/      Sleep/wake times, quality
          mental/     Focus, mood, meditation, energy
          events/     Generic events (JSON payload)
          audit/      AI audit logs
        ai/           LLM abstraction + extraction engine (sits above all domains)
        config.py     Settings from env vars
    frontend/         React/Vite/TypeScript frontend
      src/
        pages/        Route-level page components
        components/   Shared UI components
        layouts/      App layout (3-panel)
        hooks/        React hooks
        api/          API client
    docs/             Design docs, specs, tracking

## Key Patterns
- All DB records scoped by user_id — never query without it
- AI-generated records have status: pending_review → confirmed
- Routers call services, services call DB — no raw DB in routers
- Every AI action logged to ai_audit_logs
- LLM calls go through app/ai/llm.py — never call LiteLLM directly
- Telegram bot: webhook at /webhook/telegram, auto-commits extractions, mirrors bell outbound
- Telegram config: TELEGRAM_BOT_TOKEN + TELEGRAM_BOT_USERNAME + TELEGRAM_WEBHOOK_SECRET in .env

## Environment
- Copy .env.example to .env
- Required: LLM_API_KEY, JWT_SECRET
- Database auto-created on first run

## Testing
- Backend: pytest (backend/tests/)
- Frontend: vitest (frontend/src/__tests__/)
- Run: make test

## Post-Change Validation (`/validate`)

An AI-native validation system that verifies the app works *as a user experiences it* after code changes. Unlike unit tests (which verify code contracts), `/validate` exercises real user flows end-to-end: login, navigate, click, verify DB state, check for log errors.

### When to Validate

| Situation | Action |
|-----------|--------|
| Changed a service function | `/validate` (auto-detects affected flows) |
| Changed frontend component | `/validate` (checks UI renders + API still works) |
| After a migration | `/validate --all` (schema changes can affect anything) |
| Post-deploy smoke test | `/validate --prod` |
| Specific concern | `/validate --flows tasks,nutrition` |

### Quick Reference

```bash
# Auto-detect what changed and validate those flows
/validate

# Validate specific flows
/validate --flows auth,tasks

# Validate everything (slow but thorough)
/validate --all

# Validate production after deploy
/validate --prod
```

### Validation Tools (for direct use outside /validate)

These CLI helpers are available for ad-hoc checks during development:

```bash
# Get a JWT token for the test user
python scripts/validate/auth.py              # local
python scripts/validate/auth.py --prod       # production

# Query DB with user-scoping (JSON output)
python scripts/validate/db.py tasks --user-email aasish@test.com --limit 5
python scripts/validate/db.py --list         # show all tables + aliases
python scripts/validate/db.py meals --count  # row count

# Search/filter application logs
python scripts/validate/logs.py --since 5m --errors-only
python scripts/validate/logs.py --request-id abc123f
python scripts/validate/logs.py --grep "nutrition" --tail 20 --json

# Detect which flows are affected by current changes
python scripts/validate/detect_changes.py --json
python scripts/validate/detect_changes.py --ref main
```

### How Change Detection Works

1. `git diff` identifies changed files
2. For Python/TypeScript: LSP traces call hierarchy up to router endpoints
3. Router endpoints mapped to flows via `scripts/validate/flows.json`
4. Fallback: file-path heuristics (e.g., `backend/app/domains/tasks/` → tasks flow)
5. Global-impact files (`main.py`, `config.py`, `App.tsx`, `client.ts`, migrations) trigger all flows

### Flow Registry

Defined in `scripts/validate/flows.json`. Each flow specifies:
- `files` — source paths that belong to this flow (for change detection)
- `endpoints` — API routes to validate
- `ui_paths` — frontend routes to visit in browser
- `checks.api` — API assertions (status codes, response shapes)
- `checks.ui` — UI assertions (renders, interactions, no console errors)
- `checks.state` — DB/log assertions (records created, no errors)

Current flows: auth, tasks, capture, nutrition, fitness, wellbeing, telegram, journal, goals, widgets, settings

### Subagent Architecture

`/validate` dispatches up to 3 parallel subagents per affected flow:

| Agent | Tools Used | Checks |
|-------|-----------|--------|
| API agent | `curl` via Bash | Endpoint status codes, response shapes, CRUD round-trips |
| UI agent | chrome-devtools MCP | Page renders, no console errors, no failed network requests, interactions work |
| State agent | `db.py` + `logs.py` | Expected DB records exist, no ERROR/CRITICAL in logs during validation window |

### Prerequisites

- **Dev server**: `make dev` must be running (for local validation)
- **Chrome remote debugging** (for UI checks only): `open -a "Google Chrome" --args --remote-debugging-port=9222`
- **Test credentials**: `.env.test.local` must exist with `JARVIS_TEST_EMAIL` and `JARVIS_TEST_PASSWORD`
- **Logs**: Application writes to `data/logs/jarvis.log` (auto-created on first request)

UI validation degrades gracefully — if Chrome isn't available, UI checks are skipped and API + state checks still run.

### Interpreting Results

- **All pass**: One-line summary with counts
- **Failure**: Shows which flow failed, which check, relevant log lines, screenshot path (if UI), and DB state
- **Errors in logs**: Even if API returned 200, log errors during the validation window are flagged — they may indicate swallowed exceptions

### Extending with New Flows

When adding a new domain:
1. Add entry to `scripts/validate/flows.json` with files, endpoints, ui_paths, and checks
2. The `/validate` skill auto-discovers it — no other changes needed

### Test User

All validation runs as a **dedicated test user** (creds in `.env.test.local`). This isolates validation data from your real account. The test user is:
- Created automatically on first `/validate` run if it doesn't exist
- Used for all API calls and browser login
- Its data can be freely created/mutated without cleanup

## Useful Commands
    make dev            # start everything
    make test           # all tests
    make lint           # check code style
    make format         # auto-fix formatting
    make db-migrate     # run pending migrations
    make db-reset       # wipe DB and recreate (dev only)

## Pre-commit
- ALWAYS run `make lint` before every commit. CI runs `ruff check .`, `ruff format --check .`, and `eslint src/` — any failure blocks the deploy. Run `make format` first to auto-fix what's fixable, then `make lint` to confirm all files are clean.

## Deployment
- Production URL: `make url`
- Deploy: push to main (CI will deploy) or `make deploy` locally
- Logs: `make logs`
- Shell: `make ssh`
- Backup now: `make db-backup`
- Full design: `docs/superpowers/specs/2026-05-06-deployment-design.md`
- Full plan (what was implemented): `docs/superpowers/plans/2026-05-06-deployment.md`

<!-- GSD:project-start source:PROJECT.md -->
## Project

**Transparent Calorie Computation Editor**

A feature for Jarvis's nutrition tracking that replaces the flat calorie edit form with a full ingredient-level computation editor. Users can see how each meal's calories were calculated (qty × unit → grams × kcal/100g), fix any step in the chain, and optionally save corrections (both calorie density and unit-to-gram conversions) to their personal food library for future use.

**Core Value:** When a calorie calculation is wrong, the user can see exactly *why* it's wrong and fix the specific thing that's off — not just override the final number.

### Constraints

- **Tech stack**: Must use existing SQLAlchemy models, FastAPI services, React/Tailwind frontend
- **Data model**: Unit conversions must be per-user (scoped by user_id like all other data)
- **AI integration**: Extraction engine must check user's saved conversions before LLM fallback
<!-- GSD:project-end -->

<!-- GSD:stack-start source:codebase/STACK.md -->
## Technology Stack

## Languages
- Python 3.12 - Backend (FastAPI, AI services, domain logic)
- TypeScript ~6.0 - Frontend (React SPA)
- HCL (Terraform) - Infrastructure as code (`deploy/terraform/`)
- Bash - Deployment scripts (`deploy/scripts/`, `deploy/vm/`)
- YAML - CI/CD workflows, Docker Compose, cloud-init
## Runtime
- Python 3.12 (specified in `backend/pyproject.toml` `requires-python = ">=3.12"`)
- Node.js 20 (specified in `Dockerfile` base image `node:20-slim`, CI `node-version: '20'`)
- pip (backend) - via setuptools build system
- npm (frontend) - lockfile v3
- Lockfile: `frontend/package-lock.json` present; backend uses `pyproject.toml` with pip
## Frameworks
- FastAPI >=0.115.0 - Backend REST API (`backend/app/main.py`)
- React 19 - Frontend UI (`frontend/package.json`)
- Vite 8 - Frontend build/dev server (`frontend/vite.config.ts`)
- pytest >=8.0.0 + pytest-asyncio - Backend tests (`backend/tests/`)
- Vitest 4.1 + React Testing Library - Frontend tests (`frontend/src/__tests__/`)
- Vite 8 - Frontend bundler with HMR (`frontend/vite.config.ts`)
- Ruff >=0.5.0 - Python linting + formatting (`backend/pyproject.toml`)
- ESLint 10 + Prettier - Frontend linting + formatting
- Docker (multi-stage build) - Production container (`Dockerfile`)
## Key Dependencies
- `litellm` >=1.40.0 - LLM abstraction layer; all AI calls route through `backend/app/ai/llm.py`
- `sqlalchemy[asyncio]` >=2.0.0 - Async ORM for all database access
- `aiosqlite` >=0.20.0 - Async SQLite driver
- `pydantic` >=2.0.0 - Data validation and schema enforcement everywhere
- `pydantic-settings` >=2.0.0 - Configuration from env vars (`backend/app/config.py`)
- `uvicorn[standard]` >=0.30.0 - ASGI server
- `alembic` >=1.13.0 - Database migrations (`backend/alembic/`)
- `google-cloud-storage` >=2.18.0 - GCS for comment attachments (`backend/app/domains/comments/storage.py`)
- `httpx` >=0.27.0 - Async HTTP client (Telegram API, USDA API)
- `bcrypt` >=4.0.0 - Password hashing (`backend/app/core/auth/service.py`)
- `pyjwt` >=2.8.0 - JWT token creation/verification
- `axios` ^1.15.2 - HTTP client (`frontend/src/api/client.ts`)
- `@tanstack/react-query` ^5.100.9 - Server state management
- `react-router-dom` ^7.14.2 - Client-side routing
- `tailwindcss` ^4.2.4 - Utility-first CSS (via `@tailwindcss/vite` plugin)
- `@dnd-kit/core` ^6.3.1 - Drag and drop interactions
- `react-datepicker` ^9.1.0 - Date picker component
## Configuration
- Configuration via `.env` file loaded by `pydantic-settings` (`backend/app/config.py`)
- `.env.example` present as template
- Key vars: `LLM_API_KEY`, `JWT_SECRET`, `LLM_MODEL`, `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `USDA_API_KEY`, `GCS_COMMENTS_BUCKET`
- Default LLM model: `deepseek/deepseek-chat`
- Supports per-task model overrides: `LLM_EXTRACTION_MODEL`, `LLM_PLANNING_MODEL`, `LLM_SIMPLE_MODEL`
- `backend/pyproject.toml` - Python project config, ruff settings, pytest config
- `frontend/vite.config.ts` - Vite with React plugin, Tailwind plugin, proxy to `:8000`
- `frontend/tsconfig.app.json` - Strict TypeScript, ES2023 target, bundler moduleResolution
- `Dockerfile` - Multi-stage: node:20-slim (frontend build) → python:3.12-slim (runtime)
## Platform Requirements
- Python 3.12+
- Node.js 20+
- `make setup` installs everything (creates venv, pip install, npm install)
- `make dev` runs backend (port 8000) + frontend (port 5173) concurrently
- GCP e2-micro VM (Ubuntu 22.04 LTS) with Caddy reverse proxy
- Docker container via `docker-compose.prod.yml`
- SQLite database on persistent disk mounted at `/mnt/data`
- Caddy handles HTTPS/TLS automatically (Let's Encrypt)
- Domain: `jarvis-assist.help`
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->
## Conventions

## Naming Patterns
- Snake_case for all Python files: `service.py`, `router.py`, `schemas.py`, `models.py`
- Domain modules live at `backend/app/domains/<domain_name>/`
- Test files named `test_<feature>.py` or `test_<domain>.py`
- Multi-word models: `weight_models.py`, `events_models.py`, `pending_actions_models.py`
- PascalCase for React component files: `TaskCard.tsx`, `FitnessCaptureBox.tsx`
- camelCase for hook files: `useWeekTasks.ts`, `useCapture.ts`
- camelCase for utility/lib files: `queryClient.ts`, `mealSections.ts`
- camelCase for API module files: `tasks.ts`, `fitness.ts`, `client.ts`
- camelCase for store files: `tasksPageStore.ts`
- Snake_case: `list_tasks`, `create_task`, `update_task`
- Service functions follow CRUD prefix pattern: `list_*`, `get_*`, `create_*`, `update_*`, `delete_*`
- Private helpers prefixed with `_`: `_with_comment_counts`, `_hydrate_rows`, `_strip_json_fences`
- Router endpoints: `<verb>_<entity>_route` (e.g., `list_tasks_route`, `create_task_route`)
- camelCase: `listWeekTasks`, `postCapture`, `useCapture`
- Hooks prefixed with `use`: `useWeekTasks`, `useCapture`, `useFitnessDashboard`
- API functions match HTTP semantics: `listWeekTasks`, `createTask`, `scheduleTask`
- Event handlers: `handleCheck`, `onSubmit`, `onUpdate`
- Backend: snake_case (`user_id`, `task_id`, `auth_headers`)
- Frontend: camelCase (`weekStart`, `queryClient`, `isLoading`)
- PascalCase for all types: `Task`, `BoardTasks`, `FitnessDashboard`
- Suffix `Response` for API responses: `CaptureResponse`, `PlanWeekResponse`
- Suffix `Request` for API inputs: `CaptureRequest`, `PatchMealRequest`
- PascalCase, matching purpose: `TaskCreate`, `TaskUpdate`, `TaskResponse`
- Create/Update/Response triplet per entity
- `model_config = {"from_attributes": True}` on all response schemas
- PascalCase singular: `Task`, `User`, `NutritionLog`, `FitnessLog`
- Table names are plural snake_case: `tasks`, `users`, `nutrition_logs`
## Code Style
- Tool: `ruff format`
- Line length: 100 characters
- Target: Python 3.12+
- Run: `ruff format .`
- Tool: `prettier`
- Run: `npm run format`
- Tool: `ruff check`
- Rules selected: E (pycodestyle errors), F (pyflakes), I (isort), N (naming), UP (pyupgrade), B (bugbear), SIM (simplify)
- Ignored: B008 (Depends() in arg defaults), N812 (lowercase alias for date import)
- Test files ignore E501 (line length)
- Config: `backend/pyproject.toml` `[tool.ruff]`
- Tool: `eslint` with flat config
- Extends: `@eslint/js` recommended, `typescript-eslint` recommended, `react-hooks` recommended, `react-refresh` vite plugin
- Config: `frontend/eslint.config.js`
- Run: `npm run lint`
- Type checking: `tsc -b` (strict mode, no `any`)
## Import Organization
- Backend: Absolute from package root — `from app.core.models import Base`
- Frontend: Relative paths only — `../api/client`, `../../hooks/useCapture`
## Error Handling
## Logging
- Format: `%(asctime)s %(levelname)-5s %(request_id)s %(name)-30s | %(message)s`
- Dual output: stderr (terminal) + `data/logs/jarvis.log` (rotating, 5MB × 3 backups)
- Request ID injected via ContextVar and middleware
- Noisy loggers silenced: uvicorn.access, sqlalchemy.engine, httpcore, httpx, litellm
- Module-level logger: `logger = logging.getLogger(__name__)`
- Service operations at INFO: `logger.info("Task created id=%s user=%s", task.id, user_id)`
- Query results at DEBUG: `logger.debug("Listed tasks user=%s status=%s count=%d", ...)`
- LLM calls at INFO: `logger.info("LLM call model=%s prompt_len=%d", ...)`
- Errors at ERROR: `logger.error("LLM response parse failed ...")`
- Unhandled exceptions at EXCEPTION: `logger.exception("Unhandled exception ...")`
- Log file readable by AI tools: `python scripts/validate/logs.py --since 5m --errors-only`
## Comments
- Non-obvious query logic or workarounds (see `conftest.py` header comment)
- Why something is excluded from linting: `# noqa: F401`
- Explain non-column attributes: `# Populated dynamically by service.py for response serialization. Not a column.`
- Complex interaction behavior: `// dnd-kit filters out drags before firing click...`
- Test setup rationale: `// jsdom doesn't implement window.confirm; default it to true...`
## Function Design
- `db: AsyncSession` always first positional arg in service functions
- `user_id: str` always second for user-scoped queries
- Additional filters as keyword arguments: `status: str | None = None`
- Pydantic models for request bodies: `req: TaskCreate`
- Service functions return domain models: `Task`, `list[Task]`
- Routers convert to response schemas: `TaskResponse.model_validate(task)`
- Optional returns for get-by-id: `Task | None`
- Hooks accept primitive arguments (strings, dates): `useWeekTasks(weekStart: string)`
- Components use typed Props interfaces
- API functions accept domain-specific payloads
## Module Design
- No `__init__.py` barrel files for domains — import directly from module
- Each file exports its own symbols: `from app.domains.tasks.service import list_tasks`
- Named exports for components: `export function TaskCard(...) {}`
- Named exports for hooks: `export function useWeekTasks(...) {}`
- Default export only for API client instance: `export default api`
- No barrel/index files
## Domain Module Pattern (Backend)
| File | Responsibility |
|------|---------------|
| `models.py` | SQLAlchemy ORM models |
| `schemas.py` | Pydantic request/response schemas |
| `service.py` | All business logic, DB queries |
| `router.py` | FastAPI routes — thin, calls service |
- `capture.py` — AI-driven text ingestion (fitness, journal)
- `charts.py` — Data aggregation for visualizations
- `dashboard.py` — Composite read operations
## Data Access Patterns
## Frontend State Management
- Server state: `@tanstack/react-query` via shared `queryClient`
- Query keys: string arrays like `["weekTasks", weekStart]`, `["fitness", date]`, `["suggestions"]`
- Stale time: 30 seconds default
- Retry: 1 attempt
- One external store: `useSyncExternalStore` for cross-component DnD/modal coordination (`src/stores/tasksPageStore.ts`)
## API Client Pattern (Frontend)
- JWT stored in `localStorage` as `jarvis_token`
- Auto-attached via axios interceptor
- Base URL: `/api` (proxied to backend in dev)
## AI/LLM Conventions
- All LLM calls go through `backend/app/ai/llm.py` `LiteLLMClient`
- Never import `litellm` directly outside `llm.py`
- Response parsing strips JSON fences before Pydantic validation
- Every AI action logged to `ai_audit_logs` table
- AI-generated records start as `status: "pending_review"` until user confirms
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->
## Architecture

## System Overview
```text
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
- Vertical domain slices under `backend/app/domains/` (each owns models, service, router, schemas)
- Cross-cutting AI layer that reads/writes across domains via their services
- Single-user scoped queries (every DB query filters by `user_id`)
- Async throughout (asyncio, aiosqlite, async SQLAlchemy)
- Frontend uses React Query for server state, minimal client state (Zustand for tasks page only)
## Layers
- Purpose: HTTP request handling, input validation, response serialization
- Location: `backend/app/domains/*/router.py`, `backend/app/core/inputs/router.py`, `backend/app/widgets/router.py`
- Contains: FastAPI route definitions, Pydantic schema instantiation
- Depends on: Service layer, Auth dependency
- Used by: HTTP clients (React SPA, Telegram webhook)
- Rule: Routers are THIN -- validate input, call service, return response
- Purpose: All business logic, state transitions, DB operations
- Location: `backend/app/domains/*/service.py`
- Contains: CRUD functions, workflow logic (schedule, complete, defer tasks)
- Depends on: SQLAlchemy models, DB session
- Used by: Routers, AI layer
- Rule: Domains CAN READ each other's data but NEVER WRITE to another domain
- Purpose: LLM-powered intelligence (extraction, planning, narration, insights)
- Location: `backend/app/ai/`
- Contains: LLM client, extraction engine, prompt templates, response schemas
- Depends on: Domain services (for reading context), LiteLLM
- Used by: Routers (directly), Telegram inbound processing
- Rule: All LLM calls go through `LiteLLMClient` -- never import litellm directly
- Purpose: Persistence, schema, migrations
- Location: `backend/app/core/db.py`, `backend/app/core/models.py`, `backend/app/domains/*/models.py`
- Contains: SQLAlchemy ORM models, engine config, session factory
- Depends on: aiosqlite, SQLAlchemy
- Used by: Service layer
- Rule: Request-scoped sessions; services call `flush()`, commit happens at request end
- Purpose: Lightweight data fetchers for companion rail content
- Location: `backend/app/widgets/`
- Contains: One file per widget, each with a `fetch(db, user_id)` function
- Depends on: Domain models (read-only)
- Used by: Widget router
- Rule: Pure read operations, no writes, return JSON-serializable dicts
- Purpose: User interface
- Location: `frontend/src/`
- Contains: Pages, components, hooks, API client, stores
- Depends on: Backend REST API
- Rule: Hooks fetch data via React Query; API module per backend domain
## Data Flow
### Primary Request Path (Journal Entry + Extraction)
### Telegram Inbound Path
### Widget Data Path
- Server state: React Query (`@tanstack/react-query`) with 30s staleTime
- Client state: Zustand store for tasks page DnD (`frontend/src/stores/tasksPageStore.ts`)
- Auth state: `useAuth` hook with localStorage token persistence
## Key Abstractions
- Purpose: Self-contained vertical feature
- Examples: `backend/app/domains/tasks/`, `backend/app/domains/fitness/`, `backend/app/domains/nutrition/`
- Pattern: Each contains `models.py`, `service.py`, `router.py`, `schemas.py`
- Purpose: Universal text input record (journal, telegram, voice)
- Examples: `backend/app/core/models.py:InputSource`
- Pattern: Text is stored first, then extracted asynchronously into domain-specific records
- Purpose: AI-generated pending record awaiting user approval
- Examples: `backend/app/domains/suggestions/models.py`
- Pattern: Status lifecycle: `pending` → `approved`/`dismissed`; approval creates real domain record
- Purpose: Pluggable companion-rail content tile
- Examples: `backend/app/widgets/open_loops.py`, `frontend/src/widgets/OpenLoops.tsx`
- Pattern: Backend fetcher + frontend renderer, user-configurable via settings
- Purpose: NLP pipeline that converts free text into structured domain items
- Examples: `backend/app/ai/extraction.py`
- Pattern: Triage (classify domains) → fan-out to specialized extractors → merge results
## Entry Points
- Location: `backend/app/main.py`
- Triggers: `uvicorn app.main:app --reload`
- Responsibilities: FastAPI app creation, router registration, middleware, SPA serving
- Location: `frontend/src/main.tsx` → `frontend/src/App.tsx`
- Triggers: `npm run dev` (Vite dev server on port 5173)
- Responsibilities: React root render, routing, auth gate, query client
- Location: `backend/app/domains/telegram/router.py` at `/webhook/telegram`
- Triggers: Telegram Bot API posts updates
- Responsibilities: Message routing, extraction, auto-commit, reply handling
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
### Cross-Domain Writes
### Raw DB Access in Routers
## Error Handling
- HTTPException raised in routers for 4xx errors (not found, unauthorized)
- Unhandled exceptions caught by global handler → 500 with request_id (`backend/app/main.py:80-90`)
- LLM parse failures logged and re-raised (`backend/app/ai/llm.py:58-65`)
- Request IDs attached to all responses via `X-Request-ID` header
- Frontend 401 interceptor auto-redirects to `/login` (`frontend/src/api/client.ts:19-30`)
## Cross-Cutting Concerns
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->
## Project Skills

- **`/validate`** — Post-change validation. Auto-detects affected flows from git diff, dispatches parallel subagents to verify API, UI, and DB/log state. See "Post-Change Validation" section above.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->
## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->
## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
