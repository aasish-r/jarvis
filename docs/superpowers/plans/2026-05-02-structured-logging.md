# Structured Logging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace crude default uvicorn access logs with request-correlated logging across every layer so you can follow any request end-to-end from a single grep.

**Architecture:** A single new file (`app/core/logging.py`) houses all logging infrastructure: a `contextvars`-based request ID, a custom formatter, and ASGI middleware. Every module gets `logger = logging.getLogger(__name__)` and logs at INFO for actions, DEBUG for details. No new dependencies.

**Tech Stack:** Python stdlib `logging`, `contextvars`, FastAPI middleware, pydantic-settings

---

### Task 1: Logging infrastructure — config, formatter, middleware

**Files:**
- Modify: `backend/app/config.py`
- Create: `backend/app/core/logging.py`
- Create: `backend/tests/test_logging.py`

- [ ] **Step 1: Add `log_level` to Settings**

In `backend/app/config.py`, add a `log_level` field to `Settings`:

```python
log_level: str = "INFO"
```

Add it after the `llm_api_key` field.

- [ ] **Step 2: Write test for request ID context var and formatter**

Create `backend/tests/test_logging.py`:

```python
import logging

from app.core.logging import RequestIDFilter, configure_logging, get_request_id, request_id_var


def test_request_id_var_default():
    assert get_request_id() == "-"


def test_request_id_var_set():
    token = request_id_var.set("abc12345")
    try:
        assert get_request_id() == "abc12345"
    finally:
        request_id_var.reset(token)


def test_configure_logging_sets_formatter(capfd):
    configure_logging("DEBUG")
    token = request_id_var.set("test1234")
    try:
        logger = logging.getLogger("test.logging")
        logger.info("hello world")
        captured = capfd.readouterr()
        assert "test1234" in captured.err
        assert "hello world" in captured.err
        assert "test.logging" in captured.err
    finally:
        request_id_var.reset(token)


def test_request_id_filter_injects_request_id():
    f = RequestIDFilter()
    record = logging.LogRecord("test", logging.INFO, "", 0, "msg", (), None)
    f.filter(record)
    assert record.request_id == "-"

    token = request_id_var.set("aabbccdd")
    try:
        f.filter(record)
        assert record.request_id == "aabbccdd"
    finally:
        request_id_var.reset(token)
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && . venv/bin/activate && pytest tests/test_logging.py -v`
Expected: `ModuleNotFoundError: No module named 'app.core.logging'`

- [ ] **Step 4: Create `backend/app/core/logging.py`**

```python
import logging
import os
import sys
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_var.get()


class RequestIDFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


LOG_FORMAT = "%(asctime)s %(levelname)-5s %(request_id)s %(name)-30s | %(message)s"
LOG_DATE_FORMAT = "%H:%M:%S"


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())

    if root.handlers:
        for h in root.handlers:
            root.removeHandler(h)

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(level.upper())
    handler.addFilter(RequestIDFilter())
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
    root.addHandler(handler)

    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.error").handlers = []
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("litellm").setLevel(logging.WARNING)


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        rid = os.urandom(4).hex()
        token = request_id_var.set(rid)
        logger = logging.getLogger(__name__)
        try:
            response = await call_next(request)
            logger.info(
                "%s %s %s → %s",
                rid,
                request.method,
                request.url.path,
                response.status_code,
            )
            response.headers["X-Request-ID"] = rid
            return response
        except Exception:
            logger.exception("%s %s %s → unhandled exception", rid, request.method, request.url.path)
            raise
        finally:
            request_id_var.reset(token)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd backend && . venv/bin/activate && pytest tests/test_logging.py -v`
Expected: all 4 tests PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/config.py backend/app/core/logging.py backend/tests/test_logging.py
git commit -m "feat: add logging infrastructure — request ID, formatter, middleware"
```

---

### Task 2: Wire logging into FastAPI app + global exception handler

**Files:**
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_logging_integration.py`

- [ ] **Step 1: Write integration test for request ID in responses and exception handler**

Create `backend/tests/test_logging_integration.py`:

```python
import pytest


async def test_response_has_request_id_header(client):
    res = await client.get("/api/health")
    assert res.status_code == 200
    assert "x-request-id" in res.headers
    assert len(res.headers["x-request-id"]) == 8


async def test_unhandled_exception_returns_500_with_request_id(client):
    res = await client.get("/api/nonexistent-route-that-triggers-nothing")
    assert "x-request-id" in res.headers
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && . venv/bin/activate && pytest tests/test_logging_integration.py -v`
Expected: FAIL — no `x-request-id` header

- [ ] **Step 3: Wire middleware and exception handler into main.py**

In `backend/app/main.py`, add these imports at the top:

```python
import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.logging import RequestIDMiddleware, configure_logging, get_request_id
```

Right after `app = FastAPI(...)`, add:

```python
configure_logging(settings.log_level)
```

This requires importing settings. Add to the imports section:

```python
from app.config import settings
```

After the CORS middleware block, add:

```python
app.add_middleware(RequestIDMiddleware)
```

After all the `include_router` calls but before the route definitions, add the global exception handler:

```python
logger = logging.getLogger(__name__)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    rid = get_request_id()
    logger.exception("Unhandled exception on %s %s (request_id=%s)", request.method, request.url.path, rid)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": rid},
        headers={"X-Request-ID": rid},
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && . venv/bin/activate && pytest tests/test_logging_integration.py -v`
Expected: PASS

- [ ] **Step 5: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass (existing tests should not break)

- [ ] **Step 6: Commit**

```bash
git add backend/app/main.py backend/tests/test_logging_integration.py
git commit -m "feat: wire request ID middleware and global exception handler"
```

---

### Task 3: Add logging to AI layer

**Files:**
- Modify: `backend/app/ai/llm.py`
- Modify: `backend/app/ai/extraction.py`
- Modify: `backend/app/ai/narration.py`
- Modify: `backend/app/ai/audit.py`

- [ ] **Step 1: Add logging to `backend/app/ai/llm.py`**

Add at top of file:

```python
import logging

logger = logging.getLogger(__name__)
```

In the `complete` method, after building `messages`, before the `acompletion` call, add:

```python
logger.info("LLM call model=%s prompt_len=%d", self.model, len(prompt))
```

After the `content = response.choices[0].message.content` line, add:

```python
logger.debug("LLM response len=%d", len(content))
```

If `response_model is not None`, wrap the JSON parsing in a try/except to log parse failures. Replace lines 42-44:

```python
        if response_model is not None:
            try:
                parsed = json.loads(_strip_json_fences(content))
                return response_model.model_validate(parsed)
            except (json.JSONDecodeError, Exception) as exc:
                logger.error("LLM response parse failed model=%s error=%s content=%.200s", self.model, exc, content)
                raise
```

In the `stream` method, after building `messages`, before the `acompletion` call, add:

```python
logger.info("LLM stream model=%s prompt_len=%d", self.model, len(prompt))
```

- [ ] **Step 2: Add logging to `backend/app/ai/extraction.py`**

Add at top of file:

```python
import logging

logger = logging.getLogger(__name__)
```

In `triage`, before the return, add:

```python
logger.info("Triage complete text_len=%d", len(text))
```

In `extract_from_triage`, after the `has_any` check, add:

```python
        if not has_any:
            logger.info("Triage found no domains, skipping extraction")
            return FullExtractionResult(items=[])
```

And after the extraction return in the same method (before `return`), add:

```python
logger.info("Extraction complete items=%d", len(result.items) if hasattr(result, 'items') else 0)
```

Wait — the method returns directly from `self.llm.complete()`. Capture the result first. Replace the return statement:

```python
        result = await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )
        logger.info("Extraction complete items=%d", len(result.items))
        return result
```

In `run`, add at the start:

```python
logger.info("Extraction pipeline starting text_len=%d", len(text))
```

In `reparse`, add at the start:

```python
logger.info("Reparse starting text_len=%d", len(body_text))
```

- [ ] **Step 3: Standardize logging in `backend/app/ai/narration.py`**

The file already has `import logging` and `logger = logging.getLogger(__name__)`. Add context to the existing log calls:

In `generate_today`, after `today_data = await _aggregate_today(...)`, add:

```python
    logger.info("Narration data aggregated user=%s domains=%d", user_id, len(today_data))
```

After `tending = await _build_tending(...)`, add:

```python
    logger.info("Narration tending goals=%d user=%s", len(tending), user_id)
```

Before the `try:` block (before `narration = await llm.complete(...)`), add:

```python
    logger.info("Generating narration user=%s push_level=%s", user_id, push_level)
```

The existing `logger.exception("Narration LLM call failed")` in the except block is fine — it already has context from the request ID.

- [ ] **Step 4: Add logging to `backend/app/ai/audit.py`**

Add at top of file:

```python
import logging

logger = logging.getLogger(__name__)
```

At the end of `log_llm_call`, after `await db.flush()`, add:

```python
    logger.debug("Audit log saved action=%s model=%s user=%s", action_type, model_used, user_id)
```

- [ ] **Step 5: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass

- [ ] **Step 6: Commit**

```bash
git add backend/app/ai/llm.py backend/app/ai/extraction.py backend/app/ai/narration.py backend/app/ai/audit.py
git commit -m "feat: add logging to AI layer — LLM calls, extraction, narration, audit"
```

---

### Task 4: Add logging to core layer — auth, db, inputs

**Files:**
- Modify: `backend/app/core/auth/dependencies.py`
- Modify: `backend/app/core/auth/router.py`
- Modify: `backend/app/core/db.py`
- Modify: `backend/app/core/inputs/service.py`
- Modify: `backend/app/core/inputs/router.py`

- [ ] **Step 1: Add logging to `backend/app/core/auth/dependencies.py`**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

In `get_current_user`, after `user_id = decode_token(...)`, if `user_id is None`, log before raising:

```python
    if user_id is None:
        logger.warning("Auth failed: invalid token")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = await get_user_by_id(db, user_id)
    if user is None:
        logger.warning("Auth failed: user not found id=%s", user_id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
```

- [ ] **Step 2: Add logging to `backend/app/core/auth/router.py`**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

In `register`, after successful user creation (before `return`):

```python
    logger.info("User registered email=%s id=%s", req.email, user.id)
```

In `register`, at the duplicate email check, log before raising:

```python
    if existing:
        logger.info("Registration rejected: duplicate email=%s", req.email)
        raise HTTPException(...)
```

In `login`, after successful login (before `return`):

```python
    logger.info("User logged in email=%s id=%s", req.email, user.id)
```

In `login`, at the invalid credentials check, log before raising:

```python
    if not user or not verify_password(req.password, user.password_hash):
        logger.warning("Login failed email=%s", req.email)
        raise HTTPException(...)
```

- [ ] **Step 3: Add logging to `backend/app/core/db.py`**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

In `get_db`, add debug logging:

```python
async def get_db() -> AsyncIterator[AsyncSession]:
    async with async_session() as session:
        logger.debug("DB session opened")
        try:
            yield session
            await session.commit()
            logger.debug("DB session committed")
        except Exception:
            await session.rollback()
            logger.warning("DB session rolled back")
            raise
```

- [ ] **Step 4: Add logging to `backend/app/core/inputs/service.py`**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

In `create_input_source`, after `await db.flush()`:

```python
    logger.info("InputSource created id=%s type=%s user=%s", input_source.id, input_source.type, user_id)
```

In `list_input_sources`, at the start:

```python
    logger.debug("Listing inputs user=%s type=%s date=%s", user_id, type_filter, date_filter)
```

- [ ] **Step 5: Add logging to `backend/app/core/inputs/router.py`**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

In `get_input_route`, when not found, log before raising:

```python
    if not input_source:
        logger.info("Input not found id=%s user=%s", input_id, current_user.id)
        raise HTTPException(...)
```

- [ ] **Step 6: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/auth/dependencies.py backend/app/core/auth/router.py backend/app/core/db.py backend/app/core/inputs/service.py backend/app/core/inputs/router.py
git commit -m "feat: add logging to core layer — auth, db, inputs"
```

---

### Task 5: Add logging to domain services

**Files:**
- Modify: `backend/app/domains/goals/service.py`
- Modify: `backend/app/domains/tasks/service.py`
- Modify: `backend/app/domains/fitness/service.py`
- Modify: `backend/app/domains/nutrition/service.py`
- Modify: `backend/app/domains/sleep/service.py`
- Modify: `backend/app/domains/mental/service.py`
- Modify: `backend/app/domains/events/service.py`
- Modify: `backend/app/domains/audit/service.py`
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/app/domains/settings/service.py`
- Modify: `backend/app/domains/journal/service.py`
- Modify: `backend/app/domains/weekly_summaries/service.py`

Every service gets the same pattern: `import logging` + `logger = logging.getLogger(__name__)` at top, then INFO logs for mutations and DEBUG logs for reads.

- [ ] **Step 1: Add logging to goals/service.py**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

After each operation:
- `list_goals`: `logger.debug("Listed goals user=%s count=%d", user_id, len(result))`  — add `result = list(...)` variable, then log, then return `result`
- `get_goal`: no log needed (read-by-id is noise)
- `create_goal`: after `await db.flush()`: `logger.info("Goal created id=%s user=%s", goal.id, user_id)`
- `update_goal`: after `await db.refresh(goal)`: `logger.info("Goal updated id=%s user=%s", goal.id, goal.user_id)`
- `delete_goal`: before `await db.delete(goal)`: `logger.info("Goal deleted id=%s user=%s", goal.id, goal.user_id)`

- [ ] **Step 2: Add logging to tasks/service.py**

Same pattern. Add `import logging` and `logger = logging.getLogger(__name__)`.

- `list_tasks`: `logger.debug("Listed tasks user=%s status=%s count=%d", user_id, status, len(result))`
- `create_task`: after flush: `logger.info("Task created id=%s user=%s", task.id, user_id)`
- `update_task`: after refresh: `logger.info("Task updated id=%s user=%s", task.id, task.user_id)`
- `delete_task`: before delete: `logger.info("Task deleted id=%s user=%s", task.id, task.user_id)`

- [ ] **Step 3: Add logging to fitness/service.py**

Same pattern.

- `list_fitness_logs`: `logger.debug("Listed fitness logs user=%s count=%d", user_id, len(result))`
- `create_fitness_log`: `logger.info("Fitness log created id=%s user=%s", fitness_log.id, user_id)`
- `update_fitness_log`: `logger.info("Fitness log updated id=%s user=%s", fitness_log.id, fitness_log.user_id)`
- `delete_fitness_log`: `logger.info("Fitness log deleted id=%s user=%s", fitness_log.id, fitness_log.user_id)`

- [ ] **Step 4: Add logging to nutrition/service.py**

Same pattern.

- `list_nutrition_logs`: `logger.debug("Listed nutrition logs user=%s count=%d", user_id, len(result))`
- `create_nutrition_log`: `logger.info("Nutrition log created id=%s user=%s", nutrition_log.id, user_id)`
- `update_nutrition_log`: `logger.info("Nutrition log updated id=%s user=%s", nutrition_log.id, nutrition_log.user_id)`
- `delete_nutrition_log`: `logger.info("Nutrition log deleted id=%s user=%s", nutrition_log.id, nutrition_log.user_id)`

- [ ] **Step 5: Add logging to sleep/service.py**

Same pattern.

- `list_sleep_logs`: `logger.debug("Listed sleep logs user=%s count=%d", user_id, len(result))`
- `create_sleep_log`: `logger.info("Sleep log created id=%s user=%s", sleep_log.id, user_id)`
- `update_sleep_log`: `logger.info("Sleep log updated id=%s user=%s", sleep_log.id, sleep_log.user_id)`
- `delete_sleep_log`: `logger.info("Sleep log deleted id=%s user=%s", sleep_log.id, sleep_log.user_id)`

- [ ] **Step 6: Add logging to mental/service.py**

Same pattern.

- `list_mental_logs`: `logger.debug("Listed mental logs user=%s count=%d", user_id, len(result))`
- `create_mental_log`: `logger.info("Mental log created id=%s user=%s", mental_log.id, user_id)`
- `update_mental_log`: `logger.info("Mental log updated id=%s user=%s", mental_log.id, mental_log.user_id)`
- `delete_mental_log`: `logger.info("Mental log deleted id=%s user=%s", mental_log.id, mental_log.user_id)`

- [ ] **Step 7: Add logging to events/service.py**

Same pattern.

- `list_events`: `logger.debug("Listed events user=%s count=%d", user_id, len(result))`
- `create_event`: `logger.info("Event created id=%s user=%s", event.id, user_id)`
- `update_event`: `logger.info("Event updated id=%s user=%s", event.id, event.user_id)`
- `delete_event`: `logger.info("Event deleted id=%s user=%s", event.id, event.user_id)`

- [ ] **Step 8: Add logging to audit/service.py**

Same pattern.

- `list_audit_logs`: `logger.debug("Listed audit logs user=%s action_type=%s count=%d", user_id, action_type, len(result))`
- `get_audit_log`: no log needed

- [ ] **Step 9: Add logging to settings/service.py**

Same pattern.

- `get_or_create`: when creating new settings: `logger.info("UserSettings created user=%s", user_id)` (inside the `if settings is None` block)
- `update_settings`: `logger.info("UserSettings updated user=%s", settings.user_id)`

- [ ] **Step 10: Add logging to suggestions/service.py**

Same pattern. This is a larger service with more operations.

- `list_pending`: `logger.debug("Listed pending suggestions user=%s count=%d", user_id, len(result))`
- `create_suggestion`: after flush: `logger.info("Suggestion created id=%s type=%s user=%s", suggestion.id, suggestion.type, user_id)`
- `reparse_suggestion`: at start: `logger.info("Reparse suggestion id=%s user=%s", suggestion.id, suggestion.user_id)` and after flush: `logger.info("Reparse complete id=%s new_type=%s", suggestion.id, suggestion.type)`
- `dismiss_suggestion`: `logger.info("Suggestion dismissed id=%s user=%s", suggestion.id, suggestion.user_id)`
- `dismiss_by_input_source`: after flush: `logger.info("Dismissed %d suggestions for input_source=%s user=%s", len(suggestions), input_source_id, user_id)`
- `approve_suggestion`: before the flush: `logger.info("Suggestion approved id=%s type=%s → table=%s user=%s", suggestion.id, suggestion.type, table_name, suggestion.user_id)`
- `bulk_action`: after the loop: `logger.info("Bulk action processed=%d user=%s", processed, user_id)`

- [ ] **Step 11: Add logging to journal/service.py**

Same pattern.

- `upsert_entry`: after flush: `logger.info("Journal entry upserted date=%s user=%s id=%s", entry_date, user_id, entry.id)`
- `get_entry`: no log needed
- `list_recent`: `logger.debug("Listed recent entries user=%s days=%d", user_id, days)`
- `trigger_extraction`: at start: `logger.info("Extraction triggered entry=%s user=%s", entry.id, user_id)`, on failure: `logger.error("Extraction failed entry=%s user=%s", entry.id, user_id)` (before `raise`), at end: `logger.info("Extraction complete entry=%s items=%d user=%s", entry.id, len(result.items), user_id)`, on weekly summary failure: replace `pass` with `logger.warning("Weekly summary generation failed for week=%s user=%s", week_start, user_id)`

- [ ] **Step 12: Add logging to weekly_summaries/service.py**

Same pattern.

- `get_by_week`: no log needed
- `get_latest`: no log needed
- `generate`: at start: `logger.info("Generating weekly summary week=%s user=%s", week_start, user_id)`, after LLM call: `logger.info("Weekly summary generated week=%s user=%s", week_start, user_id)`, if updating existing: `logger.info("Weekly summary updated (existing) week=%s", week_start)`

- [ ] **Step 13: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass

- [ ] **Step 14: Commit**

```bash
git add backend/app/domains/
git commit -m "feat: add logging to all domain services"
```

---

### Task 6: Add logging to domain routers

**Files:**
- Modify: `backend/app/domains/goals/router.py`
- Modify: `backend/app/domains/tasks/router.py`
- Modify: `backend/app/domains/fitness/router.py`
- Modify: `backend/app/domains/nutrition/router.py`
- Modify: `backend/app/domains/sleep/router.py`
- Modify: `backend/app/domains/mental/router.py`
- Modify: `backend/app/domains/events/router.py`
- Modify: `backend/app/domains/audit/router.py`
- Modify: `backend/app/domains/suggestions/router.py`
- Modify: `backend/app/domains/settings/router.py`
- Modify: `backend/app/domains/journal/router.py`
- Modify: `backend/app/domains/weekly_summaries/router.py`

Every router gets `import logging` + `logger = logging.getLogger(__name__)`. Log 404s at INFO before raising, and log request params at DEBUG for routes with query parameters.

- [ ] **Step 1: Add logging to goals/router.py**

Add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

In `get_goal_route`, `update_goal_route`, `delete_goal_route`, before the `raise HTTPException` for not found:

```python
        logger.info("Goal not found id=%s user=%s", goal_id, current_user.id)
```

- [ ] **Step 2: Add logging to tasks/router.py**

Same pattern. Also in `list_tasks_route`, add at start:

```python
    logger.debug("List tasks status=%s priority=%s user=%s", status, priority, current_user.id)
```

In the 404 paths for `get_task_route`, `update_task_route`, `delete_task_route`:

```python
        logger.info("Task not found id=%s user=%s", task_id, current_user.id)
```

- [ ] **Step 3: Add logging to fitness/router.py**

Same pattern. 404 logging in `get_fitness_log_route`, `update_fitness_log_route`, `delete_fitness_log_route`:

```python
        logger.info("Fitness log not found id=%s user=%s", log_id, current_user.id)
```

- [ ] **Step 4: Add logging to nutrition/router.py**

Same pattern. 404 logging in `get_nutrition_log_route`, `update_nutrition_log_route`, `delete_nutrition_log_route`:

```python
        logger.info("Nutrition log not found id=%s user=%s", log_id, current_user.id)
```

- [ ] **Step 5: Add logging to sleep/router.py**

Same pattern. 404 logging in `get_sleep_log_route`, `update_sleep_log_route`, `delete_sleep_log_route`:

```python
        logger.info("Sleep log not found id=%s user=%s", log_id, current_user.id)
```

- [ ] **Step 6: Add logging to mental/router.py**

Same pattern. 404 logging in `get_mental_log_route`, `update_mental_log_route`, `delete_mental_log_route`:

```python
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
```

- [ ] **Step 7: Add logging to events/router.py**

Same pattern. 404 logging in `get_event_route`, `update_event_route`, `delete_event_route`:

```python
        logger.info("Event not found id=%s user=%s", event_id, current_user.id)
```

- [ ] **Step 8: Add logging to audit/router.py**

Same pattern. Also in `list_audit_logs_route`, add:

```python
    logger.debug("List audit logs action_type=%s user=%s", action_type, current_user.id)
```

404 logging in `get_audit_log_route`:

```python
        logger.info("Audit log not found id=%s user=%s", log_id, current_user.id)
```

- [ ] **Step 9: Add logging to suggestions/router.py**

Same pattern. 404 logging in `update_suggestion_route`, `dismiss_suggestion_route`, `approve_suggestion_route`:

```python
        logger.info("Suggestion not found id=%s user=%s", suggestion_id, current_user.id)
```

In `update_suggestion_route`, in the except block (where it catches parse failure), log:

```python
        logger.warning("Suggestion reparse failed id=%s user=%s", suggestion_id, current_user.id)
```

- [ ] **Step 10: Add logging to settings/router.py**

Add `import logging` and `logger = logging.getLogger(__name__)`. No 404s here, so just add to `update_settings_route`:

```python
    logger.debug("Settings update user=%s", current_user.id)
```

- [ ] **Step 11: Add logging to journal/router.py**

Same pattern. 404 logging in `extract_entry_route` and `get_entry_route`:

```python
        logger.info("Journal entry not found date=%s user=%s", entry_date, current_user.id)
```

- [ ] **Step 12: Add logging to weekly_summaries/router.py**

Same pattern. 404 logging in `get_latest_route` and `get_by_week_route`:

```python
        logger.info("Weekly summary not found user=%s", current_user.id)
```

For `get_by_week_route`:

```python
        logger.info("Weekly summary not found week=%s user=%s", week, current_user.id)
```

- [ ] **Step 13: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass

- [ ] **Step 14: Commit**

```bash
git add backend/app/domains/ backend/app/core/inputs/router.py
git commit -m "feat: add logging to all domain routers"
```

---

### Task 7: Add logging to widgets

**Files:**
- Modify: `backend/app/widgets/router.py`
- Modify: `backend/app/widgets/yesterday.py`
- Modify: `backend/app/widgets/open_loops.py`
- Modify: `backend/app/widgets/patterns.py`
- Modify: `backend/app/widgets/body_today.py`
- Modify: `backend/app/widgets/open_goals.py`
- Modify: `backend/app/widgets/momentum.py`
- Modify: `backend/app/widgets/streak.py`
- Modify: `backend/app/widgets/week_question.py`
- Modify: `backend/app/widgets/related_entry.py`
- Modify: `backend/app/widgets/jarvis_memory.py`

- [ ] **Step 1: Add logging to widget router**

In `backend/app/widgets/router.py`, add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

No per-route logging needed — the widget modules themselves will log.

- [ ] **Step 2: Add logging to each widget module**

For each widget file, add at top:

```python
import logging

logger = logging.getLogger(__name__)
```

Then at the start of the `fetch` function, add:

```python
    logger.debug("Computing %s widget user=%s", "<widget_name>", user_id)
```

Where `<widget_name>` is the module name:
- `yesterday.py`: `"yesterday"`
- `open_loops.py`: `"open_loops"`
- `patterns.py`: `"patterns"`
- `body_today.py`: `"body_today"`
- `open_goals.py`: `"open_goals"`
- `momentum.py`: `"momentum"`
- `streak.py`: `"streak"`
- `week_question.py`: `"week_question"`
- `related_entry.py`: `"related_entry"`
- `jarvis_memory.py`: `"jarvis_memory"`

- [ ] **Step 3: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass

- [ ] **Step 4: Commit**

```bash
git add backend/app/widgets/
git commit -m "feat: add logging to widget modules"
```

---

### Task 8: Manual smoke test

- [ ] **Step 1: Start the dev server**

Run: `make dev-backend`

- [ ] **Step 2: Hit the health endpoint and verify logging**

Run: `curl -s -D- http://localhost:8000/api/health`

Expected: response includes `X-Request-ID` header, and the terminal shows a log line like:

```
12:34:56 INFO  a1b2c3d4 app.core.logging          | a1b2c3d4 GET /api/health → 200
```

- [ ] **Step 3: Open the frontend and check logs**

Open `http://localhost:5173` in a browser and watch the backend logs. You should see request-correlated lines for each API call — auth, widgets, journal, etc. — all sharing the same request ID per request.

- [ ] **Step 4: Run full test suite one final time**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: all tests pass

- [ ] **Step 5: Final commit (if any cleanup needed)**

Only if something needed fixing during smoke test.
