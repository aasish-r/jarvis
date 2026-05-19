# Codebase Structure

**Analysis Date:** 2026-05-19

## Directory Layout

```
jarvis/
├── backend/                  # Python FastAPI backend
│   ├── app/
│   │   ├── main.py           # FastAPI app entry, router registration, middleware
│   │   ├── config.py         # pydantic-settings (reads .env)
│   │   ├── core/             # Shared infrastructure
│   │   │   ├── auth/         # JWT auth (service, router, dependencies)
│   │   │   ├── inputs/       # InputSource CRUD (router, service, schemas)
│   │   │   ├── db.py         # Async SQLAlchemy engine + session factory
│   │   │   ├── logging.py    # Request-ID middleware + logging config
│   │   │   └── models.py     # Base, User, InputSource models
│   │   ├── domains/          # Vertical domain slices
│   │   │   ├── audit/        # AI audit logs
│   │   │   ├── comments/     # Task comments + GCS attachments
│   │   │   ├── events/       # Generic JSON events
│   │   │   ├── fitness/      # Workouts, exercise, calories, dashboard
│   │   │   ├── foods/        # Food item DB + USDA lookup
│   │   │   ├── goals/        # Goal tracking + progress
│   │   │   ├── journal/      # Daily journal entries
│   │   │   ├── mental/       # Focus, mood, meditation, energy
│   │   │   ├── nutrition/    # Meal logs + ingredients
│   │   │   ├── profiles/     # User profile (body metrics, preferences)
│   │   │   ├── settings/     # User settings + telegram linking
│   │   │   ├── sleep/        # Sleep/wake logs
│   │   │   ├── suggestions/  # AI-generated pending suggestions
│   │   │   ├── tasks/        # Task management (CRUD, board, scheduling)
│   │   │   ├── telegram/     # Telegram bot (webhook, inbound, outbound)
│   │   │   └── weekly_summaries/  # Weekly AI-generated summaries
│   │   ├── ai/              # AI/LLM layer
│   │   │   ├── llm.py       # LiteLLMClient abstraction
│   │   │   ├── extraction.py # ExtractionEngine orchestrator
│   │   │   ├── extractors/   # Domain-specific extractors (meal, generic)
│   │   │   ├── prompts.py    # Prompt templates
│   │   │   ├── schemas.py    # Extraction Pydantic schemas
│   │   │   ├── narration.py  # Daily narration generation
│   │   │   ├── insights.py   # Task insights computation
│   │   │   ├── week_planner.py   # AI week planning
│   │   │   ├── task_parser.py    # NLP task parsing
│   │   │   ├── goal_decomposer.py   # Goal → task decomposition
│   │   │   ├── goal_nudge_composer.py  # Goal nudge messages
│   │   │   ├── suggestion_judge.py    # AI suggestion quality check
│   │   │   ├── food_lookup.py   # USDA food API lookup
│   │   │   ├── tdee.py          # TDEE calculation
│   │   │   ├── unit_conversion.py  # Unit conversions
│   │   │   └── enrich.py       # Enrichment utilities
│   │   └── widgets/         # Companion rail widget fetchers
│   │       ├── router.py    # /api/widgets/* endpoints
│   │       ├── yesterday.py
│   │       ├── open_loops.py
│   │       ├── patterns.py
│   │       ├── body_today.py
│   │       ├── open_goals.py
│   │       ├── momentum.py
│   │       ├── streak.py
│   │       ├── week_question.py
│   │       ├── related_entry.py
│   │       ├── jarvis_memory.py
│   │       ├── task_backlog_peek.py
│   │       └── task_patterns.py
│   ├── alembic/             # Database migrations
│   │   ├── env.py
│   │   └── versions/       # Migration files
│   ├── tests/              # Backend test suite
│   │   ├── conftest.py     # Fixtures (db, user, token)
│   │   ├── ai/             # AI layer tests
│   │   ├── domains/        # Domain-specific tests
│   │   └── test_*.py       # Top-level test files
│   └── static/             # Built frontend (production SPA serving)
├── frontend/                # React/Vite/TypeScript SPA
│   ├── src/
│   │   ├── main.tsx         # React DOM root render
│   │   ├── App.tsx          # Routes, auth gate, providers
│   │   ├── pages/           # Route-level page components
│   │   │   ├── Today.tsx
│   │   │   ├── Journal.tsx
│   │   │   ├── Goals.tsx
│   │   │   ├── Tasks.tsx
│   │   │   ├── Fitness.tsx
│   │   │   ├── Progress.tsx
│   │   │   ├── WeeklySummary.tsx
│   │   │   ├── Settings.tsx
│   │   │   ├── Login.tsx
│   │   │   └── Register.tsx
│   │   ├── components/      # Shared UI components (~50 files)
│   │   │   ├── AppShell.tsx       # Layout: nav + main + companion rail
│   │   │   ├── TopNav.tsx         # Top navigation bar
│   │   │   ├── CompanionRail.tsx  # Right-side widget panel
│   │   │   ├── ProtectedRoute.tsx # Auth guard
│   │   │   ├── TaskBoard.tsx      # Kanban board
│   │   │   ├── TaskCard.tsx       # Task card rendering
│   │   │   └── ...               # Many more domain-specific components
│   │   ├── hooks/           # React hooks (data fetching + mutations)
│   │   │   ├── useAuth.ts
│   │   │   ├── useWeekTasks.ts
│   │   │   ├── useFitnessDashboard.ts
│   │   │   ├── useJournal.ts
│   │   │   └── ...              # ~25 hooks
│   │   ├── api/             # API client modules (one per domain)
│   │   │   ├── client.ts        # Axios instance + interceptors
│   │   │   ├── tasks.ts
│   │   │   ├── fitness.ts
│   │   │   ├── goals.ts
│   │   │   ├── journal.ts
│   │   │   └── ...
│   │   ├── widgets/         # Companion rail widget components
│   │   │   ├── registry.ts      # Widget catalog + page compatibility
│   │   │   ├── Yesterday.tsx
│   │   │   ├── OpenLoops.tsx
│   │   │   ├── Patterns.tsx
│   │   │   └── ...              # ~15 widget components
│   │   ├── stores/          # Zustand client state
│   │   │   └── tasksPageStore.ts
│   │   ├── lib/             # Utility functions
│   │   │   ├── queryClient.ts   # React Query config
│   │   │   ├── dates.ts
│   │   │   └── ...
│   │   ├── types/           # TypeScript type definitions
│   │   │   └── api.ts           # All API response/request types
│   │   └── __tests__/       # Test files
│   └── index.html           # Vite HTML entry
├── data/                    # SQLite database (auto-created)
│   └── jarvis.db
├── deploy/                  # Deployment infrastructure
│   ├── terraform/           # GCP infrastructure as code
│   ├── vm/                  # VM configuration (Caddy, systemd, docker-compose)
│   └── scripts/             # Deploy, backup, SSH scripts
├── docs/                    # Design docs, specs, plans
│   └── superpowers/
│       ├── specs/           # Feature specifications
│       └── plans/           # Implementation plans
├── Makefile                 # Project commands (dev, test, lint, deploy)
├── Dockerfile               # Production Docker build
├── docker-compose.yml       # Local/dev docker setup
└── CLAUDE.md                # AI assistant instructions
```

## Directory Purposes

**`backend/app/core/`:**
- Purpose: Shared infrastructure used by all domains
- Contains: Auth (JWT), DB engine/session, base models (User, InputSource), logging
- Key files: `db.py` (session factory), `models.py` (base ORM), `auth/dependencies.py` (FastAPI dependency)

**`backend/app/domains/`:**
- Purpose: Feature-specific vertical slices
- Contains: Each subdirectory owns models, service, router, schemas for one feature
- Key files: Each domain follows the same 4-file pattern

**`backend/app/ai/`:**
- Purpose: All AI/LLM functionality
- Contains: LLM client, extraction engine, specialized extractors, prompt templates, AI tools
- Key files: `llm.py` (never import litellm directly), `extraction.py` (orchestrator), `prompts.py`

**`backend/app/widgets/`:**
- Purpose: Companion rail data fetchers
- Contains: One Python file per widget + a router that mounts them all
- Key files: `router.py` (all widget endpoints), each `*.py` has a `fetch(db, user_id)` function

**`frontend/src/pages/`:**
- Purpose: Top-level route components (one per URL path)
- Contains: Page-level components that compose smaller components
- Key files: Mapped 1:1 with routes in `App.tsx`

**`frontend/src/components/`:**
- Purpose: Reusable UI components
- Contains: ~50 components from layout shells to domain-specific cards
- Key files: `AppShell.tsx` (3-panel layout), `CompanionRail.tsx`, `TaskBoard.tsx`

**`frontend/src/hooks/`:**
- Purpose: Data fetching and mutation logic (React Query wrappers)
- Contains: ~25 hooks, one per data concern
- Key files: `useAuth.ts`, `useWeekTasks.ts`, `useFitnessDashboard.ts`

**`frontend/src/api/`:**
- Purpose: HTTP API client modules
- Contains: One file per backend domain + shared Axios client
- Key files: `client.ts` (base config, JWT interceptor, 401 handler)

**`frontend/src/widgets/`:**
- Purpose: Companion rail widget UI components
- Contains: One TSX per widget + registry catalog
- Key files: `registry.ts` (defines all widgets, page compatibility, priority)

**`deploy/`:**
- Purpose: Production deployment to GCP VM
- Contains: Terraform (IaC), VM configs (Caddy, systemd), deploy scripts
- Key files: `terraform/compute.tf`, `vm/docker-compose.prod.yml`, `scripts/deploy.sh`

## Key File Locations

**Entry Points:**
- `backend/app/main.py`: FastAPI app creation, all router imports
- `frontend/src/main.tsx`: React DOM root
- `frontend/src/App.tsx`: Route definitions, auth gate

**Configuration:**
- `backend/app/config.py`: All settings (pydantic-settings reads `.env`)
- `frontend/vite.config.ts`: Vite build config
- `backend/alembic/env.py`: Migration runner config

**Core Logic:**
- `backend/app/ai/extraction.py`: AI extraction pipeline (triage + fan-out)
- `backend/app/ai/llm.py`: LLM abstraction (structured output, streaming)
- `backend/app/domains/tasks/service.py`: Task lifecycle (create, schedule, complete, defer)
- `backend/app/domains/telegram/inbound.py`: Telegram message processing

**Testing:**
- `backend/tests/conftest.py`: Test fixtures (in-memory DB, test user, auth)
- `frontend/src/__tests__/`: Frontend test directory

## Naming Conventions

**Files (Backend):**
- `models.py`: SQLAlchemy ORM models
- `service.py`: Business logic functions
- `router.py`: FastAPI route handlers
- `schemas.py`: Pydantic request/response schemas
- Domain directories: lowercase, plural when collection (e.g., `tasks`, `goals`, `events`)

**Files (Frontend):**
- Pages: PascalCase matching route name (`Tasks.tsx`, `Fitness.tsx`)
- Components: PascalCase (`TaskCard.tsx`, `CompanionRail.tsx`)
- Hooks: camelCase prefixed with `use` (`useWeekTasks.ts`, `useFitnessDashboard.ts`)
- API modules: lowercase kebab-case matching domain (`tasks.ts`, `weekly-summary.ts`)
- Widgets: PascalCase matching widget name (`OpenLoops.tsx`, `TaskPatterns.tsx`)

**Files (General):**
- Test files: `test_*.py` (backend), `*.test.tsx` (frontend)
- Config: lowercase with dots (`alembic.ini`, `pyproject.toml`, `tsconfig.json`)

**Directories:**
- Backend domains: `snake_case` (`weekly_summaries`, `telegram`)
- Frontend: `camelCase` or lowercase (`hooks`, `stores`, `widgets`)

## Where to Add New Code

**New Backend Domain:**
1. Create `backend/app/domains/<name>/` with `__init__.py`, `models.py`, `schemas.py`, `service.py`, `router.py`
2. Register router in `backend/app/main.py`
3. Generate migration: `alembic revision --autogenerate -m "add <name> domain"`
4. Add tests in `backend/tests/domains/test_<name>.py`

**New AI Feature:**
- Implementation: `backend/app/ai/<feature>.py`
- If it needs LLM calls, use `LiteLLMClient` from `backend/app/ai/llm.py`
- If it has structured output, add Pydantic models to `backend/app/ai/schemas.py` or a new file

**New Frontend Page:**
1. Create component in `frontend/src/pages/<Name>.tsx`
2. Add route in `frontend/src/App.tsx` (inside the ProtectedRoute layout group)
3. Add nav link in `frontend/src/components/TopNav.tsx`

**New Frontend Hook:**
- Create `frontend/src/hooks/use<Name>.ts`
- Use React Query for data fetching; return typed data + loading/error states

**New API Module (frontend):**
- Create `frontend/src/api/<name>.ts`
- Import and use the shared `api` client from `frontend/src/api/client.ts`

**New Widget:**
1. Backend: Create `backend/app/widgets/<name>.py` with `async def fetch(db, user_id) -> dict`
2. Backend: Register route in `backend/app/widgets/router.py`
3. Frontend: Create `frontend/src/widgets/<Name>.tsx`
4. Frontend: Add entry to `WIDGET_CATALOG` in `frontend/src/widgets/registry.ts`

**New Companion Rail Widget Component:**
- File: `frontend/src/widgets/<Name>.tsx`
- Must match widget `id` from `registry.ts` for auto-rendering

**Utilities:**
- Backend shared helpers: `backend/app/core/` (for cross-domain infra) or inline in relevant domain
- Frontend shared helpers: `frontend/src/lib/`
- Frontend types: `frontend/src/types/api.ts`

## Special Directories

**`data/`:**
- Purpose: SQLite database storage
- Generated: Yes (auto-created on first run)
- Committed: No (gitignored, only `data/.gitkeep` committed)

**`backend/static/`:**
- Purpose: Built frontend assets for production SPA serving
- Generated: Yes (by `npm run build` + copy)
- Committed: No (built during deploy)

**`backend/alembic/versions/`:**
- Purpose: Database migration scripts
- Generated: Yes (by `alembic revision --autogenerate`)
- Committed: Yes (migrations are version-controlled)

**`deploy/terraform/`:**
- Purpose: GCP infrastructure definitions
- Generated: No
- Committed: Yes (except `*.tfstate` and `terraform.tfvars`)

**`docs/superpowers/`:**
- Purpose: Feature specs and implementation plans
- Generated: No (written during design phases)
- Committed: Yes

**`.planning/`:**
- Purpose: Codebase analysis documents for AI-assisted development
- Generated: Yes (by GSD commands)
- Committed: Depends on project preference

---

*Structure analysis: 2026-05-19*
