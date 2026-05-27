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
    scripts/
      validate/       CLI helpers for post-change validation (auth, db, logs, detect_changes)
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

## Reference Docs

Detailed documentation split by concern — read these when you need deeper context:

| Doc | Contents | When to read |
|-----|----------|--------------|
| [TESTING.md](docs/ai-context/TESTING.md) | Unit tests + `/validate` system (CLI tools, flow registry, subagent architecture) | Before validating changes, writing tests, or debugging test failures |
| [CONVENTIONS.md](docs/ai-context/CONVENTIONS.md) | Naming, code style, module design, function signatures, state management | Before writing new code or reviewing patterns |
| [ARCHITECTURE.md](docs/ai-context/ARCHITECTURE.md) | Components, layers, abstractions, entry points, constraints, anti-patterns | Before modifying cross-cutting concerns or adding new domains |
| [STACK.md](docs/ai-context/STACK.md) | Languages, frameworks, dependencies, configuration, platform | Before adding dependencies or changing infrastructure |

## Project

Project context lives in [docs/superpowers/project/PROJECT.md](docs/superpowers/project/PROJECT.md). Backlog in [docs/superpowers/project/BACKLOG.md](docs/superpowers/project/BACKLOG.md). New phase work uses `superpowers:brainstorming` → `superpowers:writing-plans` → `superpowers:subagent-driven-development`.

## Project Skills

- **`/validate`** — Post-change validation. Auto-detects affected flows from git diff, dispatches parallel subagents to verify API, UI, and DB/log state. Full docs: [TESTING.md](docs/ai-context/TESTING.md)
- **Sketch findings for jarvis** (design decisions, CSS patterns, visual direction for `/guidelines` page, `/planner` page, AI proposal UI, and backlogged AI prompt entry) → `Skill("sketch-findings-jarvis")`
