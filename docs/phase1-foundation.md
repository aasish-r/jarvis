# Phase 1: Foundation

## Goal
Project scaffolding, auth, DB schema (all domains), LLM abstraction, API skeleton, React shell, Makefile, CLAUDE.md files, Docker (prod only).

## Components
| Component | Description | Status |
|-----------|-------------|--------|
| Project structure | Monorepo: `backend/` (FastAPI) + `frontend/` (React/Vite) + Makefile + .env.example | `not started` |
| CLAUDE.md files | Root + backend + frontend — full AI agent onboarding docs | `not started` |
| Linting/formatting | ruff (Python) + eslint/prettier (TS) — pre-configured | `not started` |
| Auth system | Email + password (bcrypt), JWT, register/login/logout | `not started` |
| Database schema | All 11 tables (Alembic migrations), user-scoped | `not started` |
| LLM abstraction | LiteLLMClient, provider-agnostic, env-driven config | `not started` |
| API skeleton | FastAPI routes, middleware (auth, user-scoping), error handling | `not started` |
| React shell | App shell with auth pages, 3-panel layout, routing, Tailwind + Shadcn/ui | `not started` |
| Tests | pytest (backend) + vitest (frontend) — wired up and passing on empty project | `not started` |
| Docker (prod) | Single Dockerfile for production, docker-compose.yml | `not started` |

## Spec
[Foundation Design Spec](superpowers/specs/2026-04-29-foundation-design.md)

## Open Questions
- All resolved during design
