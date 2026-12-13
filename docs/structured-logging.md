# Structured Logging for Debugging

**Date:** 2026-05-02
**Goal:** Replace crude default uvicorn access logs with request-correlated logging across every layer, so you can follow any request end-to-end from a single grep.

## Approach

Python stdlib logging with a request ID middleware. No new dependencies. Natural upgrade path to structlog/JSON later.

## 1. Request ID Middleware

New file: `backend/app/core/logging.py`

- Generate an 8-char hex request ID for every incoming request
- Store in a `contextvars.ContextVar` so any logger in the call stack can access it
- Add `X-Request-ID` response header
- Log one summary line per request: `REQUEST_ID METHOD /path → STATUS`
- Pure ASGI middleware, never `BaseHTTPMiddleware`: its cancel scope cut off SQLite writes when a client left a stream and left the database locked (#570; see `docs/architecture.md`)

## 2. Logging Configuration

`configure_logging()` function in `backend/app/core/logging.py`, called at app startup:

- Custom `logging.Formatter` that prepends: `timestamp | level | request_id | logger_name`
- Root log level driven by `LOG_LEVEL` env var (default `INFO`)
- Quiet noisy third-party loggers (uvicorn.access, sqlalchemy.engine) to `WARNING`
- Disable uvicorn's default access log formatting (our middleware replaces it)

Example output:
```
12:34:56 INFO  a1b2c3d4 app.ai.llm         | LLM call to anthropic/claude-haiku-5-5
12:34:57 INFO  a1b2c3d4 app.ai.narration    | Generating narration for user 7
12:34:57 ERROR a1b2c3d4 app.ai.narration    | LLM call failed, using fallback
Traceback (most recent call last):
  ...
12:34:57 INFO  a1b2c3d4 app.core.logging    | a1b2c3d4 GET /api/narration/today → 200
```

## 3. Where Loggers Are Added

Every layer gets `logger = logging.getLogger(__name__)`:

### AI Layer
- **`app/ai/llm.py`** — Log every LLM call (model, prompt length), log errors on failure
- **`app/ai/narration.py`** — Log data aggregation steps, LLM call, fallback usage (standardize existing logging)
- **`app/ai/extraction_pipeline.py` / `app/ai/extraction_items.py`** — Log extraction attempts, typed-validation drops, failures

### Core
- **`app/core/auth/dependencies.py`** — Log auth failures (invalid/expired token)
- **`app/core/db.py`** — DEBUG-level session creation/teardown

### Every Domain Service
- `goals/service.py`, `tasks/service.py`, `fitness/service.py`, `nutrition/service.py`, `sleep/service.py`, `mental/service.py`, `events/service.py`, `audit/service.py`, `suggestions/service.py`, `settings/service.py`, `journal/service.py`, `weekly_summaries/service.py`
- Log each CRUD operation: action, user, entity ID. E.g. `Goal created id=abc user=7`

### Every Router
- DEBUG-level incoming request param logging
- Log notable decisions (404s, validation issues)

### Widgets
- Log which widgets are computed, any data-fetch issues

### Global Exception Handler
- `@app.exception_handler(Exception)` in main.py
- Log unhandled exceptions with full traceback and request ID
- Return clean 500 JSON response

## 4. File Changes

### New files
- `backend/app/core/logging.py` — configure_logging(), RequestIDMiddleware, custom formatter, context var

### Modified files
- `backend/app/config.py` — Add `log_level: str = "INFO"`
- `backend/app/main.py` — Call configure_logging(), register middleware, add exception handler
- `backend/app/ai/llm.py`
- `backend/app/ai/narration.py`
- `backend/app/ai/extraction_pipeline.py`
- `backend/app/core/auth/dependencies.py`
- `backend/app/core/db.py`
- Every `service.py` in `app/domains/*/`
- Every `router.py` in `app/domains/*/`
- `backend/app/widgets/` modules

### Not changed
- Makefile (uvicorn invocation unchanged)
- Frontend
- Tests (inherit config, no test-specific logging added)

## 5. Design Principle

Reading the INFO log tells you the full story of what the system did for any request. DEBUG gives gory details (query params, payload shapes). Every line from the same request shares a request ID so you can grep for it.

## Future (Not In Scope)

- Observability: request timing, LLM token usage, endpoint performance metrics
- Structured JSON output (structlog migration)
- Log shipping to external collectors
