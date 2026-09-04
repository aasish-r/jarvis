# Foundation Design Spec

**Date:** 2026-04-29
**Phase:** 1 — Foundation
**Goal:** Project scaffolding, auth, full DB schema, LLM abstraction, API skeleton, React shell, Docker setup.

---

## 1. Project Structure

Monorepo with `backend/` and `frontend/` in one repo.

```
jarvis/
├── CLAUDE.md                    # root-level: architecture, quick start, key patterns
├── Makefile                     # AI-friendly command interface
├── .env.example                 # required env vars
├── .gitignore
├── backend/
│   ├── CLAUDE.md                # backend conventions, how to add domains
│   ├── app/
│   │   ├── main.py              # FastAPI app entry
│   │   ├── config.py            # Settings (pydantic-settings, reads .env)
│   │   ├── core/                # shared infrastructure
│   │   │   ├── auth/
│   │   │   │   ├── router.py    # /api/auth/register, login, me
│   │   │   │   ├── service.py   # bcrypt, JWT logic
│   │   │   │   └── dependencies.py  # get_current_user dependency
│   │   │   ├── models.py        # base model class, shared models (users, input_sources)
│   │   │   └── db.py            # SQLAlchemy engine, session
│   │   ├── domains/             # each domain owns its models, service, router
│   │   │   ├── goals/
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py   # Pydantic request/response
│   │   │   ├── tasks/
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py
│   │   │   ├── fitness/         # physical fitness
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py
│   │   │   ├── nutrition/
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py
│   │   │   ├── sleep/
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py
│   │   │   ├── mental/          # mental fitness
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py
│   │   │   ├── events/          # generic events
│   │   │   │   ├── models.py
│   │   │   │   ├── service.py
│   │   │   │   ├── router.py
│   │   │   │   └── schemas.py
│   │   │   └── audit/           # AI audit logs
│   │   │       ├── models.py
│   │   │       ├── service.py
│   │   │       ├── router.py
│   │   │       └── schemas.py
│   │   └── ai/                  # AI layer — sits above all domains
│   │       ├── llm.py           # LiteLLM abstraction
│   │       ├── extraction.py    # AI Extraction Engine (reads/writes all domains)
│   │       ├── insights.py      # Cross-domain pattern detection (future)
│   │       └── schemas.py       # Pydantic output models for LLM
│   ├── tests/
│   │   ├── conftest.py          # fixtures: DB session, test user, auth token
│   │   ├── test_auth.py
│   │   └── domains/             # mirrors domain structure
│   ├── alembic/                 # DB migrations
│   ├── pyproject.toml           # deps + ruff config
│   └── Dockerfile               # production only
├── frontend/
│   ├── CLAUDE.md                # frontend conventions, component patterns
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api/
│   │   │   └── client.ts        # API client with JWT
│   │   ├── hooks/
│   │   │   └── useAuth.ts
│   │   ├── layouts/
│   │   │   └── AppLayout.tsx    # 3-panel: nav + main + review sidebar
│   │   ├── pages/
│   │   │   ├── Login.tsx
│   │   │   ├── Register.tsx
│   │   │   ├── Dashboard.tsx    # placeholder
│   │   │   ├── Journal.tsx      # placeholder
│   │   │   └── Goals.tsx        # placeholder
│   │   ├── components/
│   │   │   └── ProtectedRoute.tsx
│   │   └── __tests__/
│   ├── package.json
│   ├── vite.config.ts
│   ├── .eslintrc.js
│   └── tailwind.config.js
├── data/                        # SQLite DB lives here (gitignored)
└── docs/                        # design docs, specs, tracking
```

### Domain Rules
- Each domain owns its **models, service, router, and schemas** — self-contained
- Domains **can read** each other's data (for cross-domain insights)
- Domains **never write** to each other directly — all writes go through the domain's own service
- The **AI layer** (`app/ai/`) sits above all domains and can read/write across them via their services
- Adding a new domain (e.g., finance, learning) = new folder in `domains/` + new tables + teach extraction engine

---

## 2. Database Schema (11 tables)

All tables scoped by `user_id`. All AI-generated records have `status` (pending_review → confirmed) for act-then-confirm flow.

### users
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| email | string, unique | |
| password_hash | string | bcrypt |
| name | string | |
| date_of_birth | date, nullable | |
| gender | string, nullable | |
| height_cm | float, nullable | |
| profile | JSON, nullable | extensible personal details |
| preferences | JSON | journaling mode, push level (1-5), timezone |
| created_at | datetime | |
| updated_at | datetime | |

### input_sources
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| type | enum | journal, telegram, chat, voice |
| content | text | raw input |
| date | date | |
| extraction_status | enum | pending, processing, completed, failed |
| metadata | JSON, nullable | channel-specific: journal → { mode }, telegram → { chat_id, message_id } |
| received_at | datetime | |
| created_at | datetime | |
| updated_at | datetime | |

### goals
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| name | string | |
| description | text | |
| category | string | fitness, career, personal, financial, etc. |
| target_value | float, nullable | 42.2 (km), 70 (kg) |
| target_unit | string, nullable | km, kg, hours, count |
| current_value | float | |
| deadline | date, nullable | |
| status | enum | active, completed, paused, abandoned |
| finished_at | datetime, nullable | |
| created_at | datetime | |
| updated_at | datetime | |

### tasks
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| goal_id | FK → goals, nullable | |
| title | string | |
| description | text, nullable | |
| priority | int (1-5), default 3 | AI-inferred, user-overridable |
| status | enum | pending_review, active, completed, cancelled |
| due_date | date, nullable | |
| ai_reasoning | text, nullable | why AI set this priority |
| created_at | datetime | |
| updated_at | datetime | |

### physical_fitness_logs
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| date | date | |
| log_type | enum | workout, weight, body_measurement |
| exercise_name | string, nullable | "chest press", "pull up", "5k run" |
| duration_minutes | int, nullable | |
| value | float, nullable | 50, 1, 25.5 |
| unit | string, nullable | kg, reps, minutes, km |
| is_pr | bool, default false | auto-detected or manual |
| body_weight_kg | float, nullable | |
| notes | text, nullable | |
| status | enum | pending_review, confirmed |
| created_at | datetime | |
| updated_at | datetime | |

### nutrition_logs
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| date | date | |
| meal_type | enum | breakfast, lunch, dinner, snack |
| description | text | |
| calories | int, nullable | |
| water_ml | int, nullable | |
| is_cheat_meal | bool, default false | |
| notes | text, nullable | |
| status | enum | pending_review, confirmed |
| created_at | datetime | |
| updated_at | datetime | |

### sleep_logs
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| date | date | |
| bed_time | time, nullable | |
| wake_time | time, nullable | |
| quality_score | int (1-5), nullable | |
| nap_minutes | int, nullable | |
| notes | text, nullable | |
| status | enum | pending_review, confirmed |
| created_at | datetime | |
| updated_at | datetime | |

### mental_fitness_logs
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| date | date | |
| session_type | enum | deep_work, meditation, breathing, journaling_reflection |
| duration_minutes | int, nullable | |
| mood_score | int (1-5), nullable | |
| energy_level | int (1-5), nullable | |
| distraction_count | int, nullable | |
| flow_state | bool, nullable | |
| emotional_notes | text, nullable | |
| status | enum | pending_review, confirmed |
| created_at | datetime | |
| updated_at | datetime | |

### generic_events
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| date | date | |
| event_type | enum | social, errand, learning, financial, other |
| category | string, nullable | |
| title | string | |
| data | JSON | flexible payload |
| status | enum | pending_review, confirmed |
| created_at | datetime | |
| updated_at | datetime | |

### ai_audit_logs
| Column | Type | Notes |
|--------|------|-------|
| id | UUID, PK | |
| user_id | FK → users | |
| source_id | FK → input_sources, nullable | |
| action_type | enum | extraction, goal_update, task_created, plan_generated |
| input_summary | text | truncated source text |
| output_data | JSON | what the AI produced |
| user_decision | enum, nullable | confirmed, edited, rejected (null if autonomous) |
| user_edits | JSON, nullable | what the user changed |
| model_used | string | "deepseek-chat", "llama-3", etc. |
| created_at | datetime | |
| updated_at | datetime | |

---

## 3. Auth Flow

- **Register:** POST /api/auth/register → bcrypt hash → create user → return JWT
- **Login:** POST /api/auth/login → verify hash → return JWT
- **Me:** GET /api/auth/me → return user profile
- **Update:** PATCH /api/auth/me → update profile/preferences

JWT in `Authorization: Bearer <token>` header. Token contains `user_id` + expiry (30 days). `get_current_user` FastAPI dependency extracts user_id and scopes all queries.

---

## 4. LLM Abstraction Layer

```python
class LLMClient:
    async def complete(prompt, response_model=None) → str | BaseModel
    async def stream(prompt) → AsyncIterator[str]
```

Implementation: `LiteLLMClient` wrapping LiteLLM library. Config via env vars:

```
LLM_MODEL=deepseek/deepseek-chat           # default
LLM_EXTRACTION_MODEL=deepseek/deepseek-chat # for journal parsing
LLM_PLANNING_MODEL=deepseek/deepseek-chat   # for daily planner (Phase 3)
LLM_SIMPLE_MODEL=ollama/llama3              # for simple tasks (later)
LLM_API_KEY=sk-...
```

Structured outputs via Pydantic `response_model`. No frameworks (LangChain/LangGraph) — each AI "agent" is a service class. Revisit in Phase 4 if coaches need orchestration.

---

## 5. API Routes

All routes prefixed with `/api`. All protected routes use `get_current_user` dependency.

### Auth
- POST /api/auth/register
- POST /api/auth/login
- GET /api/auth/me
- PATCH /api/auth/me

### Goals
- GET /api/goals
- POST /api/goals
- GET /api/goals/{id}
- PATCH /api/goals/{id}
- DELETE /api/goals/{id}

### Tasks
- GET /api/tasks (filterable by status, priority)
- POST /api/tasks
- GET /api/tasks/{id}
- PATCH /api/tasks/{id}
- DELETE /api/tasks/{id}

### Input Sources
- GET /api/inputs (filterable by type, date)
- POST /api/inputs — creates input, triggers AI extraction synchronously, returns extractions
- GET /api/inputs/{id}
- GET /api/inputs/{id}/extractions

### Domain Logs (same pattern for: physical-fitness, nutrition, sleep, mental-fitness)
- GET /api/{domain}/logs (filterable by date range)
- POST /api/{domain}/logs — manual entry
- PATCH /api/{domain}/{id} — update / confirm / reject
- GET /api/{domain}/stats — aggregated stats for dashboard

### Generic Events
- GET /api/events
- POST /api/events
- PATCH /api/events/{id}
- DELETE /api/events/{id}

### AI Review
- GET /api/review/pending — all pending_review items across all domain tables
- PATCH /api/review/bulk — confirm/reject/edit multiple items at once

### Audit Log
- GET /api/audit (filterable)

### Key flow: Journal save → AI extraction
POST /api/inputs returns synchronously with extractions:
```json
{
  "input": { "id": "...", "content": "...", "extraction_status": "completed" },
  "extractions": {
    "tasks": [{ "title": "call electrician", "priority": 3 }],
    "physical_fitness": [{ "exercise_name": "gym", "duration_minutes": 60 }],
    "nutrition": [{ "description": "pizza", "is_cheat_meal": true }],
    "mental_fitness": [{ "mood_score": 3, "energy_level": 2 }],
    "generic_events": [{ "title": "met Rahul for coffee", "event_type": "social" }]
  }
}
```
Extracted items are created with `status: pending_review`. User confirms via PATCH /api/review/bulk.

---

## 6. Frontend Shell

**Stack:** React (Vite) + Tailwind CSS + Shadcn/ui
**UI Design:** paper.design for mockups before building

**Layout:** Three-panel structure
```
┌──────────────────────────────────────────────────────┐
│  Top Bar (Jarvis + user name + logout)               │
├────────┬───────────────────────────┬─────────────────┤
│  Nav   │     Main Content          │  Review         │
│  Bar   │                           │  Sidebar        │
│        │                           │  (AI extractions│
│  - Dash│  (journal, goals,         │   pending       │
│  - Jour│   dashboard, tasks)       │   confirmation) │
│  - Goal│                           │                 │
│  - Task│                           │                 │
├────────┴───────────────────────────┴─────────────────┤
```

Phase 1 builds: auth pages (login/register), layout shell, routing, protected routes, placeholder pages.

---

## 7. Local Development (no Docker)

Local dev runs natively — no Docker, no containers. AI agents and developers use the Makefile as the command interface.

### Makefile

```makefile
# Root-level Makefile — the only interface an AI agent needs
setup:           # install all deps (backend venv + frontend node_modules)
dev:             # run backend + frontend concurrently with hot reload
dev-backend:     # run backend only (uvicorn, port 8000)
dev-frontend:    # run frontend only (vite, port 5173)
test:            # run all tests (backend pytest + frontend vitest)
test-backend:    # backend tests only
test-frontend:   # frontend tests only
lint:            # lint + format check (ruff + eslint/prettier)
format:          # auto-format all code
db-migrate:      # run alembic migrations
db-reset:        # drop and recreate DB (dev only)
docker-build:    # build production Docker image
docker-run:      # run production image locally
```

### .env.example

```
# Copy to .env and fill in values
DATABASE_URL=sqlite:///data/jarvis.db
LLM_MODEL=deepseek/deepseek-chat
LLM_API_KEY=
JWT_SECRET=change-me-to-a-random-string
```

### Linting/Formatting

- **Python:** ruff (lint + format) — fast, replaces black + isort + flake8
- **TypeScript:** eslint + prettier
- Pre-configured in `pyproject.toml` and `.eslintrc.js`

---

## 8. Docker (production only)

**Production:** Single container
- Dockerfile builds React, serves static files from FastAPI
- SQLite persisted via volume mount
- Deployed to GCP Cloud Run with persistent volume

---

## 9. CLAUDE.md Files

Three-level CLAUDE.md hierarchy for AI agent productivity.

### jarvis/CLAUDE.md (root)

```markdown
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

## Environment
- Copy .env.example to .env
- Required: LLM_API_KEY, JWT_SECRET
- Database auto-created on first run

## Testing
- Backend: pytest (backend/tests/)
- Frontend: vitest (frontend/src/__tests__/)
- Run: make test

## Useful Commands
    make dev            # start everything
    make test           # all tests
    make lint           # check code style
    make format         # auto-fix formatting
    make db-migrate     # run pending migrations
    make db-reset       # wipe DB and recreate (dev only)
```

### backend/CLAUDE.md

```markdown
# Jarvis Backend

## Running
    cd backend && source venv/bin/activate
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
    # or from root: make dev-backend

## Architecture
    app/
      core/           Shared infra: auth, DB, base models
      domains/        Each domain owns models, service, router, schemas
        goals/
        tasks/
        fitness/
        nutrition/
        sleep/
        mental/
        events/
        audit/
      ai/             AI layer — sits above all domains

## Adding a New Domain
1. Create folder in app/domains/<name>/
2. Add models.py (SQLAlchemy), schemas.py (Pydantic), service.py, router.py
3. Register router in app/main.py
4. Generate migration: alembic revision --autogenerate -m "add <name> domain"
5. Run migration: alembic upgrade head (or: make db-migrate)
6. Add tests in tests/domains/test_<name>.py

## Domain Rules
- Each domain owns its models, service, router, schemas
- Domains CAN READ each other's data (for insights)
- Domains NEVER WRITE to each other — all writes through own service
- AI layer (app/ai/) reads/writes across domains via their services

## Conventions
- Models: SQLAlchemy declarative, UUID primary keys, always include user_id
- Routers: thin — validate input, call service, return response
- Services: all business logic lives here
- Pydantic schemas for request/response (not SQLAlchemy models directly)
- Async everywhere — use async def for routes and services
- Config via pydantic-settings (app/config.py reads .env)

## AI Services
- All LLM calls through app/ai/llm.py (LiteLLMClient)
- Extraction schemas in app/ai/schemas.py (Pydantic models)
- Never import litellm directly — use the abstraction

## Testing
    pytest                    # run all
    pytest tests/test_auth.py # run specific
    pytest -x                 # stop on first failure
- Use fixtures for DB session, test user, auth token
- Tests use in-memory SQLite (sqlite:///:memory:)

## Style
- Formatter/linter: ruff
- Config in pyproject.toml
- Run: ruff check . && ruff format .
```

### frontend/CLAUDE.md

```markdown
# Jarvis Frontend

## Running
    cd frontend && npm run dev
    # or from root: make dev-frontend
    # Opens on http://localhost:5173

## Stack
- React 18 + TypeScript
- Vite (build tool)
- Tailwind CSS (utility classes)
- Shadcn/ui (component library — components in src/components/ui/)
- React Router (routing)

## Adding a New Page
1. Create page component in src/pages/
2. Add route in App.tsx
3. Add nav link in layouts/AppLayout.tsx

## Conventions
- Functional components only, no class components
- Hooks for state and side effects
- API calls go through src/api/client.ts (handles JWT, base URL)
- TypeScript strict mode — no any, no implicit types
- Tailwind for all styling — no CSS files, no inline styles

## Testing
    npm test                  # run all
    npm test -- --run         # run once (no watch)
- Vitest + React Testing Library
- Test files: src/__tests__/ or co-located as *.test.tsx

## Style
- ESLint + Prettier
- Run: npm run lint && npm run format
```
