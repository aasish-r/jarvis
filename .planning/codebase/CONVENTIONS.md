# Coding Conventions

**Analysis Date:** 2026-05-19

## Naming Patterns

**Files (Backend):**
- Snake_case for all Python files: `service.py`, `router.py`, `schemas.py`, `models.py`
- Domain modules live at `backend/app/domains/<domain_name>/`
- Test files named `test_<feature>.py` or `test_<domain>.py`
- Multi-word models: `weight_models.py`, `events_models.py`, `pending_actions_models.py`

**Files (Frontend):**
- PascalCase for React component files: `TaskCard.tsx`, `FitnessCaptureBox.tsx`
- camelCase for hook files: `useWeekTasks.ts`, `useCapture.ts`
- camelCase for utility/lib files: `queryClient.ts`, `mealSections.ts`
- camelCase for API module files: `tasks.ts`, `fitness.ts`, `client.ts`
- camelCase for store files: `tasksPageStore.ts`

**Functions (Backend):**
- Snake_case: `list_tasks`, `create_task`, `update_task`
- Service functions follow CRUD prefix pattern: `list_*`, `get_*`, `create_*`, `update_*`, `delete_*`
- Private helpers prefixed with `_`: `_with_comment_counts`, `_hydrate_rows`, `_strip_json_fences`
- Router endpoints: `<verb>_<entity>_route` (e.g., `list_tasks_route`, `create_task_route`)

**Functions (Frontend):**
- camelCase: `listWeekTasks`, `postCapture`, `useCapture`
- Hooks prefixed with `use`: `useWeekTasks`, `useCapture`, `useFitnessDashboard`
- API functions match HTTP semantics: `listWeekTasks`, `createTask`, `scheduleTask`
- Event handlers: `handleCheck`, `onSubmit`, `onUpdate`

**Variables:**
- Backend: snake_case (`user_id`, `task_id`, `auth_headers`)
- Frontend: camelCase (`weekStart`, `queryClient`, `isLoading`)

**Types/Interfaces (Frontend):**
- PascalCase for all types: `Task`, `BoardTasks`, `FitnessDashboard`
- Suffix `Response` for API responses: `CaptureResponse`, `PlanWeekResponse`
- Suffix `Request` for API inputs: `CaptureRequest`, `PatchMealRequest`

**Pydantic Schemas (Backend):**
- PascalCase, matching purpose: `TaskCreate`, `TaskUpdate`, `TaskResponse`
- Create/Update/Response triplet per entity
- `model_config = {"from_attributes": True}` on all response schemas

**SQLAlchemy Models (Backend):**
- PascalCase singular: `Task`, `User`, `NutritionLog`, `FitnessLog`
- Table names are plural snake_case: `tasks`, `users`, `nutrition_logs`

## Code Style

**Formatting (Backend):**
- Tool: `ruff format`
- Line length: 100 characters
- Target: Python 3.12+
- Run: `ruff format .`

**Formatting (Frontend):**
- Tool: `prettier`
- Run: `npm run format`

**Linting (Backend):**
- Tool: `ruff check`
- Rules selected: E (pycodestyle errors), F (pyflakes), I (isort), N (naming), UP (pyupgrade), B (bugbear), SIM (simplify)
- Ignored: B008 (Depends() in arg defaults), N812 (lowercase alias for date import)
- Test files ignore E501 (line length)
- Config: `backend/pyproject.toml` `[tool.ruff]`

**Linting (Frontend):**
- Tool: `eslint` with flat config
- Extends: `@eslint/js` recommended, `typescript-eslint` recommended, `react-hooks` recommended, `react-refresh` vite plugin
- Config: `frontend/eslint.config.js`
- Run: `npm run lint`
- Type checking: `tsc -b` (strict mode, no `any`)

## Import Organization

**Backend (enforced by ruff `I` rule):**
1. Standard library (`import logging`, `from datetime import ...`)
2. Third-party (`from fastapi import ...`, `from sqlalchemy ...`)
3. Local app (`from app.core.db import ...`, `from app.domains.tasks.service import ...`)

**Frontend (no explicit sort enforced):**
1. External packages (`@tanstack/react-query`, `react-router-dom`, `axios`)
2. Local API modules (`../api/tasks`)
3. Local types (`../types/api`)
4. Local components/hooks

**Path Aliases:**
- Backend: Absolute from package root — `from app.core.models import Base`
- Frontend: Relative paths only — `../api/client`, `../../hooks/useCapture`

## Error Handling

**Backend Patterns:**

Router-level HTTP exceptions:
```python
task = await get_task(db, current_user.id, task_id)
if not task:
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
```

Structured error responses (for domain-specific errors):
```python
raise HTTPException(
    status_code=422,
    detail={"error": "validation_error", "message": "..."}
)
```

Global exception handler at `backend/app/main.py`:
```python
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    rid = get_request_id()
    logger.exception("Unhandled exception on %s %s (request_id=%s)", ...)
    return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": rid})
```

LLM call failures are caught and logged:
```python
except (json.JSONDecodeError, Exception) as exc:
    logger.error("LLM response parse failed model=%s error=%s content=%.200s", ...)
    raise
```

**Frontend Patterns:**

API client auto-redirects on 401 (except auth endpoints):
```typescript
if (error.response?.status === 401 && !isAuthEndpoint) {
    localStorage.removeItem("jarvis_token");
    window.location.href = "/login";
}
```

Errors in domain-specific API types:
```typescript
export interface ApiError {
  error: "profile_incomplete" | "weight_log_conflict" | "food_not_found" | "extraction_failed" | ...;
  message: string;
  details?: Record<string, unknown>;
}
```

## Logging

**Framework:** Python `logging` module (stdlib)

**Configuration:** `backend/app/core/logging.py`
- Format: `%(asctime)s %(levelname)-5s %(request_id)s %(name)-30s | %(message)s`
- Request ID injected via ContextVar and middleware
- Noisy loggers silenced: uvicorn.access, sqlalchemy.engine, httpcore, httpx, litellm

**Patterns:**
- Module-level logger: `logger = logging.getLogger(__name__)`
- Service operations at INFO: `logger.info("Task created id=%s user=%s", task.id, user_id)`
- Query results at DEBUG: `logger.debug("Listed tasks user=%s status=%s count=%d", ...)`
- LLM calls at INFO: `logger.info("LLM call model=%s prompt_len=%d", ...)`
- Errors at ERROR: `logger.error("LLM response parse failed ...")`
- Unhandled exceptions at EXCEPTION: `logger.exception("Unhandled exception ...")`

**Frontend:** No structured logging — uses browser console implicitly.

## Comments

**When to Comment (Backend):**
- Non-obvious query logic or workarounds (see `conftest.py` header comment)
- Why something is excluded from linting: `# noqa: F401`
- Explain non-column attributes: `# Populated dynamically by service.py for response serialization. Not a column.`

**When to Comment (Frontend):**
- Complex interaction behavior: `// dnd-kit filters out drags before firing click...`
- Test setup rationale: `// jsdom doesn't implement window.confirm; default it to true...`

**JSDoc/TSDoc:** Not used. Types are self-documenting via TypeScript interfaces.

**Docstrings (Backend):** Used sparingly for test functions to explain intent, not for every function.

## Function Design

**Size:** Functions are focused and small — typically 5-30 lines. Service functions are single-responsibility.

**Parameters (Backend):**
- `db: AsyncSession` always first positional arg in service functions
- `user_id: str` always second for user-scoped queries
- Additional filters as keyword arguments: `status: str | None = None`
- Pydantic models for request bodies: `req: TaskCreate`

**Return Values (Backend):**
- Service functions return domain models: `Task`, `list[Task]`
- Routers convert to response schemas: `TaskResponse.model_validate(task)`
- Optional returns for get-by-id: `Task | None`

**Parameters (Frontend):**
- Hooks accept primitive arguments (strings, dates): `useWeekTasks(weekStart: string)`
- Components use typed Props interfaces
- API functions accept domain-specific payloads

## Module Design

**Exports (Backend):**
- No `__init__.py` barrel files for domains — import directly from module
- Each file exports its own symbols: `from app.domains.tasks.service import list_tasks`

**Exports (Frontend):**
- Named exports for components: `export function TaskCard(...) {}`
- Named exports for hooks: `export function useWeekTasks(...) {}`
- Default export only for API client instance: `export default api`
- No barrel/index files

## Domain Module Pattern (Backend)

Every domain in `backend/app/domains/` follows this structure:

| File | Responsibility |
|------|---------------|
| `models.py` | SQLAlchemy ORM models |
| `schemas.py` | Pydantic request/response schemas |
| `service.py` | All business logic, DB queries |
| `router.py` | FastAPI routes — thin, calls service |

Additional files when needed:
- `capture.py` — AI-driven text ingestion (fitness, journal)
- `charts.py` — Data aggregation for visualizations
- `dashboard.py` — Composite read operations

**Key Rule:** Routers are THIN — they validate input, call service, convert to response schema. No business logic in routers.

## Data Access Patterns

**Always scope by user_id:**
```python
query = select(Task).where(Task.user_id == user_id)
```

**Use SQLAlchemy `select()` (2.0 style):**
```python
result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
task = result.scalar_one_or_none()
```

**Flush for in-request visibility, no explicit commit:**
```python
db.add(task)
await db.flush()
await db.refresh(task)
```

## Frontend State Management

- Server state: `@tanstack/react-query` via shared `queryClient`
- Query keys: string arrays like `["weekTasks", weekStart]`, `["fitness", date]`, `["suggestions"]`
- Stale time: 30 seconds default
- Retry: 1 attempt
- One external store: `useSyncExternalStore` for cross-component DnD/modal coordination (`src/stores/tasksPageStore.ts`)

## API Client Pattern (Frontend)

All API calls go through `src/api/client.ts`:
```typescript
import api from "./client";

export async function listWeekTasks(date: string): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/week", { params: { date } });
  return res.data;
}
```

- JWT stored in `localStorage` as `jarvis_token`
- Auto-attached via axios interceptor
- Base URL: `/api` (proxied to backend in dev)

## AI/LLM Conventions

- All LLM calls go through `backend/app/ai/llm.py` `LiteLLMClient`
- Never import `litellm` directly outside `llm.py`
- Response parsing strips JSON fences before Pydantic validation
- Every AI action logged to `ai_audit_logs` table
- AI-generated records start as `status: "pending_review"` until user confirms

---

*Convention analysis: 2026-05-19*
