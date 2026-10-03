# Code Conventions

## Naming Patterns

### Python (Backend)
- Snake_case for all files: `service.py`, `router.py`, `schemas.py`, `models.py`
- Domain modules at `backend/app/domains/<domain_name>/`
- Test files: `test_<feature>.py` or `test_<domain>.py`
- Multi-word models: `weight_models.py`, `events_models.py`, `pending_actions_models.py`
- Functions: `list_tasks`, `create_task`, `update_task`
- Service CRUD pattern: `list_*`, `get_*`, `create_*`, `update_*`, `delete_*`
- Private helpers: `_with_comment_counts`, `_hydrate_rows`, `_strip_json_fences`
- Router endpoints: `<verb>_<entity>_route` (e.g., `list_tasks_route`)
- Variables: snake_case (`user_id`, `task_id`, `auth_headers`)

### TypeScript (Frontend)
- PascalCase for components: `TaskCard.tsx`, `FitnessCaptureBox.tsx`
- camelCase for hooks: `useWeekTasks.ts`, `useCapture.ts`
- camelCase for utilities: `queryClient.ts`, `mealSections.ts`
- camelCase for API modules: `tasks.ts`, `fitness.ts`, `client.ts`
- camelCase for stores: `tasksPageStore.ts`
- Hooks prefixed with `use`: `useWeekTasks`, `useCapture`, `useFitnessDashboard`
- API functions match HTTP: `listWeekTasks`, `createTask`, `scheduleTask`
- Event handlers: `handleCheck`, `onSubmit`, `onUpdate`
- Variables: camelCase (`weekStart`, `queryClient`, `isLoading`)

### Types & Schemas
- PascalCase for all types: `Task`, `BoardTasks`, `FitnessDashboard`
- Response suffix: `CaptureResponse`, `PlanWeekResponse`
- Request suffix: `CaptureRequest`, `PatchMealRequest`
- Pydantic: `TaskCreate`, `TaskUpdate`, `TaskResponse` (Create/Update/Response triplet)
- `model_config = {"from_attributes": True}` on all response schemas
- SQLAlchemy models: PascalCase singular (`Task`, `User`, `NutritionLog`)
- Table names: plural snake_case (`tasks`, `users`, `nutrition_logs`)

## Code Style

### Python
- Formatter/linter: `ruff`
- Line length: 100 characters
- Target: Python 3.12+
- Rules: E, F, I, N, UP, B, SIM
- Ignored: B008 (Depends() defaults), N812 (lowercase date alias)
- Config: `backend/pyproject.toml`

### TypeScript
- Linter: `eslint` (flat config)
- Formatter: `prettier`
- Type checking: `tsc -b` (strict mode, no `any`)
- Config: `frontend/eslint.config.js`

## Import Organization
- Backend: Absolute from package root — `from app.core.models import Base`
- Frontend: Relative paths only — `../api/client`, `../../hooks/useCapture`

## Logging
- Format: `%(asctime)s %(levelname)-5s %(request_id)s %(name)-30s | %(message)s`
- Dual output: stderr (terminal) + `data/logs/jarvis.log` (rotating, 5MB × 3 backups)
- Request ID injected via ContextVar and middleware
- Noisy loggers silenced: uvicorn.access, sqlalchemy.engine, httpcore, httpx, litellm
- Module-level logger: `logger = logging.getLogger(__name__)`
- Service operations at INFO, query results at DEBUG, LLM calls at INFO, errors at ERROR
- Log file readable by AI tools: `python scripts/validate/logs.py --since 5m --errors-only`

## Function Design

### Backend
- `db: AsyncSession` always first positional arg in service functions
- `user_id: str` always second for user-scoped queries
- Additional filters as keyword args: `status: str | None = None`
- Pydantic models for request bodies: `req: TaskCreate`
- Services return domain models; routers convert to response schemas
- Optional returns for get-by-id: `Task | None`

### Frontend
- Hooks accept primitive arguments (strings, dates): `useWeekTasks(weekStart: string)`
- Components use typed Props interfaces
- API functions accept domain-specific payloads

## Module Design
- No `__init__.py` barrel files for domains — import directly from module
- Named exports for components and hooks
- Default export only for API client instance
- No barrel/index files

## Domain Module Pattern (Backend)

| File | Responsibility |
|------|---------------|
| `models.py` | SQLAlchemy ORM models |
| `schemas.py` | Pydantic request/response schemas |
| `service.py` | All business logic, DB queries |
| `router.py` | FastAPI routes — thin, calls service |

Optional extras: `capture.py` (AI ingestion), `charts.py` (aggregation), `dashboard.py` (composite reads)

## Frontend State Management
- Server state: `@tanstack/react-query` via shared `queryClient`
- Query keys: `["weekTasks", weekStart]`, `["fitness", date]`, `["suggestions"]`
- Stale time: 30 seconds, retry: 1 attempt
- Client state: `useSyncExternalStore` for tasks page DnD/modal (`src/stores/tasksPageStore.ts`)

## API Client Pattern
- JWT stored in `localStorage` as `jarvis_token`
- Auto-attached via axios interceptor
- Base URL: `/api` (proxied to backend in dev)

## AI/LLM Conventions
- All LLM calls through `backend/app/ai/llm.py` `LiteLLMClient`
- Never import `litellm` directly outside `llm.py`
- Response parsing strips JSON fences before Pydantic validation
- Every AI action logged to `ai_audit_logs` table
- AI-generated records start as `status: "pending_review"` until user confirms
