# Codebase Concerns

**Analysis Date:** 2026-05-19

## Tech Debt

**Suggestions service is a God module (647 lines, 29 functions):**
- Issue: `backend/app/domains/suggestions/service.py` owns materialization for all domain types (task, fitness, nutrition, sleep, mental, events, goal_progress, weight, meal_skip). It imports models from 7 other domains and acts as a cross-domain orchestrator rather than a domain service.
- Files: `backend/app/domains/suggestions/service.py`
- Impact: Every new extraction type requires modifying this file. High coupling makes refactoring any domain model risky. Merge conflicts when multiple features touch materialization.
- Fix approach: Extract `MATERIALIZE_MAP` and individual `_materialize_*` functions into a `backend/app/domains/suggestions/materializers/` package, one file per domain. The service retains orchestration (approve/dismiss/bulk_action) but delegates materialization.

**Telegram domain is oversized and tightly coupled:**
- Issue: The telegram domain has 18 files and imports from 6 other domains (suggestions, tasks, journal, settings, nutrition, goals). The router alone is 427 lines with multiple deeply nested async paths. The telegram domain WRITES to other domains (tasks, suggestions, journal) — violating the project's stated rule "Domains NEVER WRITE to each other."
- Files: `backend/app/domains/telegram/router.py`, `backend/app/domains/telegram/inbound.py`
- Impact: Telegram is the highest-risk area for regressions. Any change to task actions, suggestions, or nutrition can break the Telegram path. Testing requires complex mocking of multiple domains.
- Fix approach: Refactor telegram into an integration layer (like `app/ai/`) that sits above domains. Extract the 300-line `_handle_message` flow into smaller composable functions. Move domain writes to go through domain services rather than direct model manipulation.

**Hardcoded `date.today()` throughout materializers (19 occurrences):**
- Issue: Most materialization functions use `date.today()` for the record date instead of using a date from the extraction payload. This means approving a stale suggestion (e.g., one from yesterday) records it as today's data.
- Files: `backend/app/domains/suggestions/service.py` (lines 205, 237, 261, 305, 321, 338, 357, 376, 391)
- Impact: Data integrity issue. If a user approves a pending meal suggestion from yesterday, it shows up as today's meal. Misleads calorie tracking and fitness dashboards.
- Fix approach: Each materializer should prefer the date from `parsed_data` (e.g., `_parse_date(parsed.get("date")) or date.today()`). Some materializers already do this (weight, meal_skip) — make the pattern consistent.

**Seed foods file is 3,493 lines of inline data:**
- Issue: `backend/app/domains/fitness/seed_foods.py` contains a massive Python list literal used for migration seeding. This bloats the codebase and slows IDE indexing.
- Files: `backend/app/domains/fitness/seed_foods.py`
- Impact: Slow linting, import overhead on every test run that touches fitness, poor git blame history.
- Fix approach: Move to a JSON or CSV file in a `data/` directory, loaded at migration time only.

**No pagination on list endpoints:**
- Issue: Multiple service functions (`list_nutrition_logs`, `list_fitness_logs`, `list_events`, `list_mental_logs`, `list_sleep_logs`, `list_goals`) return ALL records for a user without pagination or date bounds.
- Files: `backend/app/domains/nutrition/service.py:16`, `backend/app/domains/fitness/service.py:13`, `backend/app/domains/events/service.py:11`, `backend/app/domains/mental/service.py:11`, `backend/app/domains/sleep/service.py:11`
- Impact: As users accumulate data over months, these endpoints will degrade. Already a concern for the weekly summaries route which calls `list_tasks(db, current_user.id)` with no filter.
- Fix approach: Add `since_date` / `limit` parameters to all list services. Frontend already filters by date in most views, so backend should do this filtering.

## Known Bugs

**CORS only allows localhost:5173 in production:**
- Symptoms: The production deployment at jarvis-assist.help serves the SPA statically from the same origin, so API calls work. But if the frontend is ever served from a different origin (e.g., a CDN, a staging domain), all API calls will be blocked.
- Files: `backend/app/main.py:42`
- Trigger: Access the API from any origin other than `http://localhost:5173`.
- Workaround: In production, the SPA is served from the same Docker container, so same-origin requests bypass CORS. This only affects development with non-standard ports or external clients.

**Undo command deletes suggestions but not materialized records:**
- Symptoms: The `/undo` Telegram command deletes the InputSource and associated Suggestions, but if those suggestions were already auto-committed (Telegram inbound auto-materializes), the actual NutritionLog/Task/FitnessLog records remain orphaned.
- Files: `backend/app/domains/telegram/router.py:219-249`
- Trigger: User sends a message via Telegram (auto-committed), then sends `/undo`.
- Workaround: None. User must manually delete the materialized record via the web UI.

## Security Considerations

**No rate limiting on any endpoint:**
- Risk: The authentication endpoints (`/api/auth/login`, `/api/auth/register`) have no rate limiting. Brute-force attacks against login are trivially possible.
- Files: `backend/app/core/auth/router.py`, `backend/app/main.py`
- Current mitigation: Single-user app behind Caddy reverse proxy. No public registration flow marketed.
- Recommendations: Add `slowapi` or a middleware-based rate limiter. At minimum, rate-limit `/api/auth/login` to 5 attempts per minute per IP.

**JWT stored in localStorage (XSS-vulnerable):**
- Risk: JWT tokens are stored in `localStorage`, which is accessible to any JavaScript running on the page. An XSS vulnerability would allow token theft.
- Files: `frontend/src/hooks/useAuth.ts:31`, `frontend/src/api/client.ts:8`
- Current mitigation: Content-Security-Policy not configured. Single-user app with no user-generated HTML rendering.
- Recommendations: For a personal-use single-user app this is acceptable risk. If multi-user, migrate to httpOnly cookies.

**Telegram webhook secret validation is a simple string comparison:**
- Risk: The webhook secret is compared with `!=` operator, which is not constant-time. Timing attacks are theoretically possible (though practically infeasible over network).
- Files: `backend/app/domains/telegram/router.py:48-49`
- Current mitigation: Telegram's retry mechanism and HTTPS make this a very low-priority concern.
- Recommendations: Use `hmac.compare_digest()` for the comparison.

**Mass assignment via `setattr` in 12 update functions:**
- Risk: Service update functions iterate over a `data: dict` and call `setattr(model, key, value)` without allowlisting fields. If a router passes unvalidated keys, a user could overwrite `user_id`, `created_at`, or other protected fields.
- Files: `backend/app/domains/tasks/service.py:75`, `backend/app/domains/goals/service.py:36`, `backend/app/domains/nutrition/service.py:43`, `backend/app/domains/settings/service.py:24`, `backend/app/domains/fitness/service.py:60`, and 7 others
- Current mitigation: Routers use Pydantic schemas to validate input, which limits the keys that reach the service layer. But this is an implicit guarantee, not enforced at the service level.
- Recommendations: Add an explicit `UPDATABLE_FIELDS` set to each service and filter the dict before iteration.

**Default JWT secret in config:**
- Risk: `backend/app/config.py:17` has a default JWT secret value (`"change-me-to-a-random-string-of-at-least-32-bytes"`). If `.env` is not loaded, tokens are signed with this known value.
- Files: `backend/app/config.py:17`
- Current mitigation: Production loads `.env` via docker-compose env_file. Tests intentionally use the default.
- Recommendations: Refuse to start in production if `jwt_secret` equals the default value. Add a startup check.

## Performance Bottlenecks

**SQLite without WAL mode or connection pooling configuration:**
- Problem: The async engine is created with `echo=False` but no other optimizations. SQLite default journal mode blocks concurrent readers during writes.
- Files: `backend/app/core/db.py:11`
- Cause: `create_async_engine(settings.database_url, echo=False)` uses all defaults. No WAL mode, no busy timeout, no pool configuration.
- Improvement path: Add `connect_args={"timeout": 30}` and execute `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;` on connection init via an event listener.

**Missing indexes on high-query-volume columns:**
- Problem: The `tasks`, `suggestions`, `physical_fitness_logs`, `nutrition_logs`, `sleep_logs`, `mental_fitness_logs`, and `events` tables have `user_id` foreign keys but no explicit index. Every query filters by `user_id` + other criteria.
- Files: `backend/app/domains/tasks/models.py:14`, `backend/app/domains/suggestions/models.py:15`, `backend/app/domains/fitness/models.py:14`, `backend/app/domains/nutrition/models.py:18`, `backend/app/domains/sleep/models.py:14`, `backend/app/domains/mental/models.py:14`, `backend/app/domains/events/models.py:15`
- Cause: SQLAlchemy does not automatically create indexes for ForeignKey columns in SQLite.
- Improvement path: Add `index=True` to all `user_id` columns, plus composite indexes on `(user_id, date)` for date-filtered tables. Create an Alembic migration to add them.

**N+1 potential on NutritionLog.ingredients (lazy="select"):**
- Problem: `NutritionLog.ingredients` uses `lazy="select"`, meaning accessing ingredients on a list of meals triggers one query per meal. The dashboard endpoint uses `selectinload` (good), but `list_nutrition_logs` and several chart queries do not.
- Files: `backend/app/domains/nutrition/models.py:42-47`, `backend/app/domains/nutrition/service.py:17`
- Cause: Default lazy loading without explicit eager loading in list queries.
- Improvement path: Add `.options(selectinload(NutritionLog.ingredients))` to all queries that return NutritionLogs to the frontend, or change the default to `lazy="selectin"`.

**LLM calls are synchronous-blocking within request cycle:**
- Problem: All LLM calls (extraction, narration, food lookup, week planning) happen inline during the HTTP request. A slow LLM response (up to 30s timeout) blocks the request.
- Files: `backend/app/ai/llm.py:16` (30s timeout), `backend/app/domains/telegram/inbound.py:100`, `backend/app/ai/narration.py`
- Cause: No background task queue. LLM calls are awaited directly in route handlers.
- Improvement path: For Telegram inbound, respond 200 immediately and process extraction in a background task. For narration, implement response caching.

## Fragile Areas

**Telegram inbound processing (`inbound.py`):**
- Files: `backend/app/domains/telegram/inbound.py`
- Why fragile: A single function (307 lines) handles extraction, enrichment, materialization, disambiguation, quality gating, and response formatting. 5 different `except Exception` blocks silently degrade behavior. The control flow has multiple `continue` statements that skip items based on runtime conditions.
- Safe modification: Test changes via the existing `test_telegram_inbound_reply_e2e.py` and `test_extraction.py`. Always test with both successful and failed LLM responses.
- Test coverage: Covered by integration tests, but edge cases (partial extraction failure + successful enrichment, disambiguation with empty candidates) are not tested.

**Suggestion approval / materialization:**
- Files: `backend/app/domains/suggestions/service.py:478-504`
- Why fragile: The `approve_suggestion` function uses string comparison (`handler == "_async_task_action"`) and duck-typing (`hasattr(result, "__await__")`) to determine how to process each type. Adding a new extraction type requires updating both `MATERIALIZE_MAP` and potentially the approval logic.
- Safe modification: Always add new types to `MATERIALIZE_MAP` with an async function. Test both the Telegram auto-commit path and the manual approval path.
- Test coverage: `test_suggestions.py` covers happy paths. No tests for the edge case where a materializer raises.

**Chart endpoints (deficit, kcal, weight):**
- Files: `backend/app/domains/fitness/charts.py` (295 lines)
- Why fragile: Complex date arithmetic and data aggregation logic. Depends on user having a profile with height/weight/sex for TDEE calculation. Falls back to hardcoded values when profile is incomplete. No unit tests for the chart data logic (only integration tests).
- Safe modification: The chart tests in `test_fitness_charts.py` cover basic scenarios. Add tests for edge cases (no profile, no meals, single data point).
- Test coverage: Basic chart structure tested; calorie calculation logic paths are partially covered.

## Scaling Limits

**SQLite single-file database:**
- Current capacity: Single user with months of data (estimated <100MB).
- Limit: SQLite handles concurrent writes via file locking. Under 10+ concurrent write operations (e.g., multiple Telegram messages processed simultaneously), writes will queue or timeout. Maximum practical DB size ~10GB.
- Scaling path: For multi-user, migrate to PostgreSQL (the SQLAlchemy models are already compatible). Replace `sqlite+aiosqlite` connection string and adjust any SQLite-specific pragmas.

**Single container deployment:**
- Current capacity: One Docker container on a single GCE VM.
- Limit: No horizontal scaling. If the container crashes, the service is down until `systemctl restart`.
- Scaling path: Already mitigated by Docker `restart: unless-stopped`. For true HA, move to Cloud Run or add a second VM with shared storage.

## Dependencies at Risk

**LiteLLM version coupling:**
- Risk: LiteLLM is a rapidly-evolving library that wraps many LLM providers. Breaking changes in their API mapping layer can silently change extraction behavior.
- Impact: LLM responses may change format, causing JSON parse failures in `backend/app/ai/llm.py:56`.
- Migration plan: Pin exact version in `pyproject.toml`. Add integration tests that validate actual LLM response parsing with mocked responses.

## Missing Critical Features

**No React Error Boundaries:**
- Problem: The frontend has no ErrorBoundary components. An uncaught render error in any component crashes the entire app with a white screen.
- Blocks: Graceful degradation when individual widgets/charts fail to render.

**No request retry or timeout in frontend API client:**
- Problem: `frontend/src/api/client.ts` uses axios with no timeout configuration and no retry logic. A slow backend response will hang the UI indefinitely.
- Blocks: Reliable user experience when the server is under load or LLM calls are slow.
- Files: `frontend/src/api/client.ts`

**No automated database backup verification:**
- Problem: The `jarvis-backup.timer` systemd unit runs backups, but there is no automated restore-test or integrity check.
- Blocks: Confidence that backups are actually restorable.

## Test Coverage Gaps

**Telegram router is undertested for edge cases:**
- What's not tested: The callback query handler (`_handle_callback`) processes 4 different callback data formats (`act:`, `sugg:approve:`, `sugg:dismiss:`, `photo:`). Only basic paths are covered.
- Files: `backend/app/domains/telegram/router.py:252-400`
- Risk: Callback race conditions (two users clicking simultaneously) could corrupt data.
- Priority: Medium

**No tests for concurrent webhook deliveries:**
- What's not tested: Telegram retries webhooks when the first response is slow. The idempotency check in `inbound.py:60-76` prevents duplicates, but there are no tests that simulate concurrent deliveries.
- Files: `backend/app/domains/telegram/inbound.py:56-76`
- Risk: Duplicate data creation if the idempotency check has a race window.
- Priority: High

**Frontend pages have minimal test coverage:**
- What's not tested: Only `Fitness.test.tsx` exists for pages. No tests for Tasks, Goals, Journal, Progress, or WeeklySummary pages.
- Files: `frontend/src/pages/Tasks.tsx`, `frontend/src/pages/Goals.tsx`, `frontend/src/pages/Journal.tsx`, `frontend/src/pages/Progress.tsx`, `frontend/src/pages/WeeklySummary.tsx`
- Risk: Routing changes or prop changes break pages silently. Caught only by the build step (type errors) but runtime logic errors pass through.
- Priority: Low (components within pages are well-tested)

**No integration tests for the full request cycle:**
- What's not tested: End-to-end flow from HTTP request through auth, service, DB, and response serialization. Backend tests mock the DB or test services in isolation.
- Files: `backend/tests/conftest.py`
- Risk: Integration bugs between layers (e.g., Pydantic schema mismatch with actual DB model) are only caught in production.
- Priority: Medium

---

*Concerns audit: 2026-05-19*
