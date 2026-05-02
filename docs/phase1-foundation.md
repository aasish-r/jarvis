# Phase 1: Foundation

## Goal
Project scaffolding, auth, DB schema (all domains), LLM abstraction, API skeleton, React shell, Makefile, CLAUDE.md files, Docker (prod only).

## Components
| Component | Description | Status |
|-----------|-------------|--------|
| Project structure | Monorepo: `backend/` (FastAPI) + `frontend/` (React/Vite) + Makefile + .env.example | `done` |
| CLAUDE.md files | Root + backend + frontend — full AI agent onboarding docs | `done` |
| Linting/formatting | ruff (Python) + eslint/prettier (TS) — pre-configured | `done` |
| Auth system | Email + password (bcrypt), JWT, register/login/logout | `done` |
| Database schema | All 11 tables (Alembic migrations), user-scoped | `done` |
| LLM abstraction | LiteLLMClient, provider-agnostic, env-driven config | `done` |
| API skeleton | FastAPI routes, middleware (auth, user-scoping), error handling | `done` |
| React shell | App shell with auth pages, routing, Tailwind v4 (custom design system, not Shadcn) | `done` |
| Tests | pytest (backend) + vitest (frontend) — wired up and passing | `done` |
| Docker (prod) | Single Dockerfile for production, docker-compose.yml | `done` |

## Spec
[Foundation Design Spec](superpowers/specs/2026-04-29-foundation-design.md)

## Open Questions
- All resolved during design
