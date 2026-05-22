# Technology Stack

## Languages
- Python 3.12 — Backend (FastAPI, AI services, domain logic)
- TypeScript ~6.0 — Frontend (React SPA)
- HCL (Terraform) — Infrastructure as code (`deploy/terraform/`)
- Bash — Deployment scripts (`deploy/scripts/`, `deploy/vm/`)

## Runtime
- Python 3.12 (`backend/pyproject.toml` requires-python >= 3.12)
- Node.js 20 (`Dockerfile` base image, CI `node-version: '20'`)
- pip (backend) via setuptools
- npm (frontend) with lockfile v3

## Frameworks
- FastAPI >=0.115.0 — Backend REST API
- React 19 — Frontend UI
- Vite 8 — Frontend build/dev server + HMR
- pytest >=8.0.0 + pytest-asyncio — Backend tests
- Vitest 4.1 + React Testing Library — Frontend tests
- Ruff >=0.5.0 — Python linting + formatting
- ESLint 10 + Prettier — Frontend linting + formatting
- Docker (multi-stage build) — Production container

## Key Dependencies

### Backend
- `litellm` >=1.40.0 — LLM abstraction (all calls via `backend/app/ai/llm.py`)
- `sqlalchemy[asyncio]` >=2.0.0 — Async ORM
- `aiosqlite` >=0.20.0 — Async SQLite driver
- `pydantic` >=2.0.0 — Validation everywhere
- `pydantic-settings` >=2.0.0 — Config from env vars
- `uvicorn[standard]` >=0.30.0 — ASGI server
- `alembic` >=1.13.0 — Database migrations
- `httpx` >=0.27.0 — Async HTTP client (Telegram, USDA)
- `bcrypt` >=4.0.0 — Password hashing
- `pyjwt` >=2.8.0 — JWT tokens
- `google-cloud-storage` >=2.18.0 — Comment attachments

### Frontend
- `axios` ^1.15.2 — HTTP client
- `@tanstack/react-query` ^5.100.9 — Server state management
- `react-router-dom` ^7.14.2 — Client-side routing
- `tailwindcss` ^4.2.4 — Utility-first CSS
- `@dnd-kit/core` ^6.3.1 — Drag and drop
- `react-datepicker` ^9.1.0 — Date picker

## Configuration
- `.env` file loaded by pydantic-settings (`backend/app/config.py`)
- Key vars: `LLM_API_KEY`, `JWT_SECRET`, `LLM_MODEL`, `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `USDA_API_KEY`, `GCS_COMMENTS_BUCKET`
- Default LLM: `deepseek/deepseek-chat`
- Per-task model overrides: `LLM_EXTRACTION_MODEL`, `LLM_PLANNING_MODEL`, `LLM_SIMPLE_MODEL`

## Platform
- GCP e2-micro VM (Ubuntu 22.04 LTS) with Caddy reverse proxy
- Docker container via `docker-compose.prod.yml`
- SQLite on persistent disk at `/mnt/data`
- Caddy handles HTTPS/TLS (Let's Encrypt)
- Domain: `jarvis-assist.help`
