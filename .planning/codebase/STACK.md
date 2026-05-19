# Technology Stack

**Analysis Date:** 2026-05-19

## Languages

**Primary:**
- Python 3.12 - Backend (FastAPI, AI services, domain logic)
- TypeScript ~6.0 - Frontend (React SPA)

**Secondary:**
- HCL (Terraform) - Infrastructure as code (`deploy/terraform/`)
- Bash - Deployment scripts (`deploy/scripts/`, `deploy/vm/`)
- YAML - CI/CD workflows, Docker Compose, cloud-init

## Runtime

**Environment:**
- Python 3.12 (specified in `backend/pyproject.toml` `requires-python = ">=3.12"`)
- Node.js 20 (specified in `Dockerfile` base image `node:20-slim`, CI `node-version: '20'`)

**Package Manager:**
- pip (backend) - via setuptools build system
- npm (frontend) - lockfile v3
- Lockfile: `frontend/package-lock.json` present; backend uses `pyproject.toml` with pip

## Frameworks

**Core:**
- FastAPI >=0.115.0 - Backend REST API (`backend/app/main.py`)
- React 19 - Frontend UI (`frontend/package.json`)
- Vite 8 - Frontend build/dev server (`frontend/vite.config.ts`)

**Testing:**
- pytest >=8.0.0 + pytest-asyncio - Backend tests (`backend/tests/`)
- Vitest 4.1 + React Testing Library - Frontend tests (`frontend/src/__tests__/`)

**Build/Dev:**
- Vite 8 - Frontend bundler with HMR (`frontend/vite.config.ts`)
- Ruff >=0.5.0 - Python linting + formatting (`backend/pyproject.toml`)
- ESLint 10 + Prettier - Frontend linting + formatting
- Docker (multi-stage build) - Production container (`Dockerfile`)

## Key Dependencies

**Critical:**
- `litellm` >=1.40.0 - LLM abstraction layer; all AI calls route through `backend/app/ai/llm.py`
- `sqlalchemy[asyncio]` >=2.0.0 - Async ORM for all database access
- `aiosqlite` >=0.20.0 - Async SQLite driver
- `pydantic` >=2.0.0 - Data validation and schema enforcement everywhere
- `pydantic-settings` >=2.0.0 - Configuration from env vars (`backend/app/config.py`)

**Infrastructure:**
- `uvicorn[standard]` >=0.30.0 - ASGI server
- `alembic` >=1.13.0 - Database migrations (`backend/alembic/`)
- `google-cloud-storage` >=2.18.0 - GCS for comment attachments (`backend/app/domains/comments/storage.py`)
- `httpx` >=0.27.0 - Async HTTP client (Telegram API, USDA API)
- `bcrypt` >=4.0.0 - Password hashing (`backend/app/core/auth/service.py`)
- `pyjwt` >=2.8.0 - JWT token creation/verification

**Frontend:**
- `axios` ^1.15.2 - HTTP client (`frontend/src/api/client.ts`)
- `@tanstack/react-query` ^5.100.9 - Server state management
- `react-router-dom` ^7.14.2 - Client-side routing
- `tailwindcss` ^4.2.4 - Utility-first CSS (via `@tailwindcss/vite` plugin)
- `@dnd-kit/core` ^6.3.1 - Drag and drop interactions
- `react-datepicker` ^9.1.0 - Date picker component

## Configuration

**Environment:**
- Configuration via `.env` file loaded by `pydantic-settings` (`backend/app/config.py`)
- `.env.example` present as template
- Key vars: `LLM_API_KEY`, `JWT_SECRET`, `LLM_MODEL`, `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `USDA_API_KEY`, `GCS_COMMENTS_BUCKET`
- Default LLM model: `deepseek/deepseek-chat`
- Supports per-task model overrides: `LLM_EXTRACTION_MODEL`, `LLM_PLANNING_MODEL`, `LLM_SIMPLE_MODEL`

**Build:**
- `backend/pyproject.toml` - Python project config, ruff settings, pytest config
- `frontend/vite.config.ts` - Vite with React plugin, Tailwind plugin, proxy to `:8000`
- `frontend/tsconfig.app.json` - Strict TypeScript, ES2023 target, bundler moduleResolution
- `Dockerfile` - Multi-stage: node:20-slim (frontend build) → python:3.12-slim (runtime)

## Platform Requirements

**Development:**
- Python 3.12+
- Node.js 20+
- `make setup` installs everything (creates venv, pip install, npm install)
- `make dev` runs backend (port 8000) + frontend (port 5173) concurrently

**Production:**
- GCP e2-micro VM (Ubuntu 22.04 LTS) with Caddy reverse proxy
- Docker container via `docker-compose.prod.yml`
- SQLite database on persistent disk mounted at `/mnt/data`
- Caddy handles HTTPS/TLS automatically (Let's Encrypt)
- Domain: `jarvis-assist.help`

---

*Stack analysis: 2026-05-19*
