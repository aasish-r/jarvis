# Phase 05 Plan 01: Timezone Foundation

> **STATUS: ARCHIVED — completed 2026-05-21**
> Do NOT execute. This plan was already executed under the prior GSD workflow.
> Preserved as historical reference.

**Spec:** [../specs/2026-05-21-phase-05-timezone-foundation.md](../specs/2026-05-21-phase-05-timezone-foundation.md)

---

## Original Plan

---
phase: 05-timezone-foundation
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - backend/app/core/models.py
  - backend/app/core/time.py
  - backend/alembic/versions/2026_05_21_add_users_timezone.py
  - backend/tests/test_core_time.py
autonomous: true
requirements:
  - FOUND-01
  - FOUND-02
requirements_addressed:
  - FOUND-01
  - FOUND-02
must_haves:
  truths:
    - "User row has a non-null IANA `timezone` column defaulting to `Asia/Kolkata` (per D-02, D-03)."
    - "`app/core/time.py::today(db, user_id)` returns the user's local date computed via `zoneinfo.ZoneInfo(user.timezone)` (per D-04, D-05, D-07)."
    - "`app/core/time.py::day_bounds(db, user_id, d)` returns a `(start_utc, end_utc)` tuple representing the user's local day `d` mapped to UTC instants (per D-04)."
    - "Both helpers read `users.timezone` on every call — no caching layer (per D-06)."
    - "JWT exp, audit timestamps, expires_at/revoked_at, completed_at, last_seen_at REMAIN UTC and are NOT touched (per D-09)."
    - "App is India-only for v2.0a; no Settings UI is built in this phase — column is shaped for future multi-region without schema change (per D-01)."
    - "`app/core/time.py` is a new file with module-level async functions only (no class), named exports (per D-13)."
    - "`app/core/time.py` carries the canonical module docstring spelling out the discipline that auth/audit timestamps stay UTC while user-facing 'today' decisions go through these helpers (per D-14)."
    - "The 'no `date.today()` outside `app/core/time.py` and tests/' rule is convention-only this phase — no CI grep task is shipped (per D-15)."
  artifacts:
    - path: "backend/app/core/time.py"
      provides: "Canonical user-tz helpers `today()` and `day_bounds()`"
      contains: "async def today"
      contains_2: "async def day_bounds"
    - path: "backend/app/core/models.py"
      provides: "User.timezone column"
      contains: "timezone"
    - path: "backend/alembic/versions/2026_05_21_add_users_timezone.py"
      provides: "Schema migration adding users.timezone NOT NULL DEFAULT 'Asia/Kolkata'"
      contains: "Asia/Kolkata"
    - path: "backend/tests/test_core_time.py"
      provides: "Unit tests for today() and day_bounds() against IST and UTC users"
      contains: "Asia/Kolkata"
  key_links:
    - from: "backend/app/core/time.py"
      to: "backend/app/core/models.py::User.timezone"
      via: "SELECT users.timezone WHERE id = :user_id"
      pattern: "users\\.timezone|User\\.timezone"
    - from: "backend/alembic/versions/2026_05_21_add_users_timezone.py"
      to: "users.timezone column"
      via: "op.add_column with server_default='Asia/Kolkata' and nullable=False"
      pattern: "server_default=.*Asia/Kolkata.*nullable=False|nullable=False.*server_default=.*Asia/Kolkata"
---

<objective>
Establish the timezone foundation: add a NOT-NULL `timezone` column to `users` (default `Asia/Kolkata`), create canonical async helpers `today(db, user_id)` and `day_bounds(db, user_id, d)` in `backend/app/core/time.py`, ship the Alembic migration, and add focused unit tests proving the helpers honor the user's tz.

Purpose: Phases 6-12 cannot ship correct "today" semantics without this helper. Per PITFALLS #2 and STATE.md, this phase is the project-killer gate for v2.0a.

Output: User model has `timezone` column, migration revision exists and is applied, `app/core/time.py` exports two helpers consumed by Plan 02 (wellbeing rollups) and Plan 03 (12 user-facing call sites).
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@CLAUDE.md
@backend/CLAUDE.md
@.planning/codebase/CONVENTIONS.md
@.planning/STATE.md
@.planning/ROADMAP.md
@.planning/REQUIREMENTS.md
@.planning/phases/05-timezone-foundation/05-CONTEXT.md
@.planning/research/PITFALLS.md
@backend/app/core/models.py
@backend/alembic/env.py

<interfaces>
<!-- Existing User model (backend/app/core/models.py:13-28) — add `timezone` column alongside the other Mapped columns. -->
<!-- The new column must use `Mapped[str]`, `String(64)`, `nullable=False`, `default='Asia/Kolkata'`, `server_default='Asia/Kolkata'`. -->

<!-- New helper signatures to be added to backend/app/core/time.py: -->
async def today(db: AsyncSession, user_id: str) -> date
async def day_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]

<!-- Both helpers MUST: -->
<!--   1. SELECT users.timezone WHERE users.id == user_id (no caching per D-06) -->
<!--   2. Use zoneinfo.ZoneInfo(user.timezone) (Python 3.12 stdlib per D-07) -->
<!--   3. Take db: AsyncSession as first positional arg, user_id as second (per .planning/codebase/CONVENTIONS.md Function Design) -->
<!--   4. Be module-level async functions, no class wrapper (per D-13) -->

<!-- For day_bounds: returned tuple must be (start_utc, end_utc) as tz-aware UTC datetimes. -->
<!-- Compute as: local_start = datetime.combine(d, time(0,0,0), tzinfo=ZoneInfo(tz)); end = local_start + timedelta(days=1); convert both via .astimezone(UTC). -->
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add `timezone` column to User model</name>
  <files>backend/app/core/models.py</files>
  <read_first>
    - backend/app/core/models.py (current User definition lines 13-28)
    - backend/CLAUDE.md (model conventions)
    - .planning/codebase/CONVENTIONS.md (model conventions)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-02, D-03)
  </read_first>
  <action>
    Add a `timezone` Mapped column to the `User` class in `backend/app/core/models.py`. Place it after `preferences` and before `created_at`. Use SQLAlchemy `String(64)`, `nullable=False`, `default="Asia/Kolkata"`, `server_default="Asia/Kolkata"`. Type annotation `Mapped[str]`. The column is the IANA timezone name (e.g., `Asia/Kolkata`, `America/Los_Angeles`). No validation logic in the model — the helper validates via `zoneinfo.ZoneInfo()` raising on bad names. Do NOT change any other column. Do NOT touch any other model in this file. Implements D-02 (single column, NOT NULL DEFAULT 'Asia/Kolkata') and D-03 (default applies to existing user — schema-level default does the backfill).
  </action>
  <verify>
    <automated>cd backend &amp;&amp; python -c "from app.core.models import User; assert any(c.name == 'timezone' for c in User.__table__.columns), 'timezone column missing'; col = User.__table__.columns['timezone']; assert not col.nullable, 'must be NOT NULL'; assert col.server_default is not None, 'server_default required'; print('OK')"</automated>
  </verify>
  <acceptance_criteria>
    - `backend/app/core/models.py` contains `timezone:` Mapped column declaration on `User`
    - The column has `nullable=False`, `default="Asia/Kolkata"`, `server_default="Asia/Kolkata"`
    - `python -c "from app.core.models import User; assert any(c.name == 'timezone' for c in User.__table__.columns)"` exits 0
    - The column type is `String(64)`
    - No other column on `User` is modified
  </acceptance_criteria>
  <done>User model exposes a NOT NULL `timezone` String column with server_default `Asia/Kolkata`.</done>
</task>

<task type="auto">
  <name>Task 2: Create `app/core/time.py` with `today()` and `day_bounds()` helpers</name>
  <files>backend/app/core/time.py</files>
  <read_first>
    - backend/app/core/models.py (User model — needed to understand the SELECT pattern)
    - backend/CLAUDE.md (async + db: AsyncSession first-arg convention)
    - .planning/codebase/CONVENTIONS.md (Function Design)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-04, D-05, D-06, D-07, D-13, D-14)
    - backend/app/domains/wellbeing/rollups.py (study `_ensure_utc` and the existing UTC discipline this helper extends)
  </read_first>
  <action>
    Create a NEW file `backend/app/core/time.py`. Module docstring (D-14, exact wording): `"""Canonical user-tz helpers. All v2.0a code paths that bucket by 'today' MUST use these — not date.today() (server-local) or datetime.now(UTC).date() (UTC). Auth tokens and audit timestamps stay UTC."""`

    Imports needed: `from datetime import UTC, date, datetime, time, timedelta`, `from zoneinfo import ZoneInfo`, `from sqlalchemy import select`, `from sqlalchemy.ext.asyncio import AsyncSession`, `from app.core.models import User`.

    Define a private helper `async def _user_tz(db: AsyncSession, user_id: str) -> ZoneInfo` that SELECTs `User.timezone` for the given `user_id` (use `select(User.timezone).where(User.id == user_id)` and `db.execute(...)` then `.scalar_one()`), then returns `ZoneInfo(tz_name)`. Reads on every call (no caching, per D-06). If the user is not found, let SQLAlchemy raise — single-user app, this is operator error not user error.

    Define `async def today(db: AsyncSession, user_id: str) -> date`. Implementation: get tz via `_user_tz`, then return `datetime.now(UTC).astimezone(tz).date()`.

    Define `async def day_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]`. Implementation: get tz via `_user_tz`. Compute `local_start = datetime.combine(d, time(0, 0, 0), tzinfo=tz)`, `local_end = local_start + timedelta(days=1)`. Return `(local_start.astimezone(UTC), local_end.astimezone(UTC))` — both tz-aware UTC datetimes.

    Follows D-04 (two narrow helpers), D-05 (async + db first arg + user_id second), D-06 (no caching), D-07 (zoneinfo stdlib), D-13 (module-level functions, no class), D-14 (docstring verbatim).

    No other helpers in this file. No `date.today()` or `datetime.now().date()` calls. No `try/except ZoneInfoNotFoundError` — let it raise so bad tz strings are loud (per D-15 spirit).
  </action>
  <verify>
    <automated>cd backend &amp;&amp; python -c "import inspect; from app.core import time as t; assert inspect.iscoroutinefunction(t.today), 'today must be async'; assert inspect.iscoroutinefunction(t.day_bounds), 'day_bounds must be async'; sig_today = inspect.signature(t.today); assert list(sig_today.parameters) == ['db', 'user_id'], f'today params wrong: {list(sig_today.parameters)}'; sig_db = inspect.signature(t.day_bounds); assert list(sig_db.parameters) == ['db', 'user_id', 'd'], f'day_bounds params wrong: {list(sig_db.parameters)}'; assert 'Canonical user-tz helpers' in (t.__doc__ or ''), 'docstring missing'; print('OK')"</automated>
  </verify>
  <acceptance_criteria>
    - File `backend/app/core/time.py` exists
    - File contains exact phrase `Canonical user-tz helpers. All v2.0a code paths that bucket by 'today' MUST use these` in module docstring
    - `today` is `async def today(db: AsyncSession, user_id: str) -> date`
    - `day_bounds` is `async def day_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]`
    - Implementation imports `ZoneInfo` from `zoneinfo`
    - Implementation reads `User.timezone` via SELECT on every call (no module-level cache dict)
    - `grep -c "date.today()" backend/app/core/time.py` returns 0
    - `grep -c "datetime.now().date()" backend/app/core/time.py` returns 0
  </acceptance_criteria>
  <done>`backend/app/core/time.py` exports `today` and `day_bounds`, both async, both reading user's tz on every call.</done>
</task>

<task type="auto">
  <name>Task 3: [BLOCKING] Generate &amp; apply Alembic migration adding users.timezone</name>
  <files>backend/alembic/versions/2026_05_21_add_users_timezone.py</files>
  <read_first>
    - backend/alembic/env.py (migration runner setup)
    - backend/alembic/versions/2026_05_20_wellbeing_v1_schema.py (study a recent migration as template — formatting, imports, op.add_column patterns)
    - backend/app/core/models.py (post-Task-1 — confirms target column shape)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-02, D-03)
    - CLAUDE.md (alembic command conventions)
  </read_first>
  <action>
    Run `cd backend &amp;&amp; alembic revision --autogenerate -m "add users.timezone"` to scaffold the revision file. The autogenerate output will detect the new column added in Task 1.

    Hand-edit the generated revision file to ensure:
    - `op.add_column('users', sa.Column('timezone', sa.String(length=64), nullable=False, server_default='Asia/Kolkata'))` in `upgrade()`
    - `op.drop_column('users', 'timezone')` in `downgrade()`
    - Filename should be `2026_05_21_add_users_timezone.py` — rename from autogenerated hash if needed (Alembic uses revision id internally, so rename the file but keep the `revision` identifier consistent with autogen output)

    Run `cd backend &amp;&amp; alembic upgrade head` to apply the migration to the local SQLite DB.

    Verify with `cd backend &amp;&amp; alembic current` (should show the new revision) and a pragma query: `cd backend &amp;&amp; sqlite3 ../data/jarvis.db "PRAGMA table_info(users);" | grep timezone` (should show `timezone|VARCHAR(64)|1|'Asia/Kolkata'|0`).

    Note: backfill is automatic via `server_default` (per D-03) — existing rows pick up the default on column add. NO data-migration step needed in this revision.

    Implements D-02 and D-03.
  </action>
  <verify>
    <automated>cd backend &amp;&amp; alembic current 2>&amp;1 | grep -q "head" &amp;&amp; sqlite3 ../data/jarvis.db "PRAGMA table_info(users);" | grep -q "timezone.*VARCHAR.*Asia/Kolkata" &amp;&amp; echo OK</automated>
  </verify>
  <acceptance_criteria>
    - File `backend/alembic/versions/2026_05_21_add_users_timezone.py` exists
    - File contains `op.add_column('users', sa.Column('timezone'`
    - File contains `server_default='Asia/Kolkata'`
    - File contains `nullable=False`
    - `cd backend &amp;&amp; alembic current` exits 0 and includes `(head)` indicator
    - `sqlite3 data/jarvis.db "PRAGMA table_info(users);"` shows a `timezone` column with default `'Asia/Kolkata'`
    - Existing users (the single test user) have `timezone = 'Asia/Kolkata'` after migration: `sqlite3 data/jarvis.db "SELECT timezone FROM users;"` returns `Asia/Kolkata` for every row
  </acceptance_criteria>
  <done>Migration file shipped, applied to local DB, schema reflects the new NOT NULL column with default 'Asia/Kolkata', existing rows backfilled by server_default.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 4: Unit tests for `today()` and `day_bounds()` in test_core_time.py</name>
  <files>backend/tests/test_core_time.py</files>
  <behavior>
    - Test 1 (`today_returns_user_local_date_for_kolkata`): User with `timezone='Asia/Kolkata'`. At UTC instant `2026-01-15T19:00:00Z` (= IST `2026-01-16T00:30:00`), `today(db, user_id)` returns `date(2026, 1, 16)` (NOT `2026-01-15`). Use `freezegun.freeze_time` or `unittest.mock.patch` to pin `datetime.now(UTC)`.
    - Test 2 (`today_returns_utc_date_for_utc_user`): User with `timezone='UTC'`. At UTC instant `2026-01-15T19:00:00Z`, `today(db, user_id)` returns `date(2026, 1, 15)`.
    - Test 3 (`day_bounds_kolkata_maps_local_day_to_utc_window`): User with `timezone='Asia/Kolkata'`, `d=date(2026, 1, 15)`. Returns `(datetime(2026, 1, 14, 18, 30, tzinfo=UTC), datetime(2026, 1, 15, 18, 30, tzinfo=UTC))` — IST midnight is 18:30 UTC of the prior day.
    - Test 4 (`day_bounds_utc_user_returns_midnight_utc_window`): User with `timezone='UTC'`, `d=date(2026, 1, 15)`. Returns `(datetime(2026, 1, 15, 0, 0, tzinfo=UTC), datetime(2026, 1, 16, 0, 0, tzinfo=UTC))`.
    - Test 5 (`day_bounds_returns_tz_aware_datetimes`): Both elements of the returned tuple have `.tzinfo == UTC` (not naive).
    - Test 6 (`reads_timezone_per_call_no_cache`): Update the user's `timezone` between two calls (UTC → Asia/Kolkata) and assert the second call uses the new tz — proves D-06 (no caching).
  </behavior>
  <read_first>
    - backend/app/core/time.py (post-Task-2)
    - backend/tests/conftest.py (existing fixtures: db session, sample_user)
    - backend/tests/test_wellbeing_rollups.py (pattern for async tests + fixture usage)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-06)
  </read_first>
  <action>
    Create `backend/tests/test_core_time.py`. Use the existing async test pattern (pytest-asyncio, the `db` and `sample_user` fixtures from `conftest.py`).

    For Tests 1, 2: pin "now" via `unittest.mock.patch("app.core.time.datetime")` with a `MagicMock` whose `.now(UTC)` returns the desired instant — preferred over `freezegun` to keep dependencies tight. Or use `freezegun.freeze_time("2026-01-15T19:00:00Z")` if `freezegun` is already in dev deps; check `pyproject.toml`.

    For Tests 3, 4, 5: no time-pinning needed (`day_bounds` doesn't call `datetime.now`).

    For Test 6: call `today()`, then update `sample_user.timezone = "Asia/Kolkata"`, `await db.flush()`, call `today()` again, assert the date differs based on the instant chosen (use a UTC instant where the IST date and UTC date differ).

    Helper to set tz: `sample_user.timezone = "UTC"` (or `"Asia/Kolkata"`), then `await db.flush()`. The fixture-created user defaults to whatever `server_default` gives, so always set explicitly per test for clarity.

    All tests are `async def` and pass `db` + `sample_user` from fixtures. Match the style of `backend/tests/test_wellbeing_rollups.py`.
  </action>
  <verify>
    <automated>cd backend &amp;&amp; pytest tests/test_core_time.py -v -x</automated>
  </verify>
  <acceptance_criteria>
    - File `backend/tests/test_core_time.py` exists
    - File contains 6 test functions named per the behavior spec above
    - `cd backend &amp;&amp; pytest tests/test_core_time.py -v` exits 0
    - Test count: pytest reports 6 passed
    - Each test asserts a concrete `date(...)` or `datetime(...)` value (not just "is a date")
    - The "no cache" test (Test 6) updates `sample_user.timezone`, flushes, re-calls `today()`, and asserts the returned date reflects the new tz
  </acceptance_criteria>
  <done>All 6 unit tests pass; `today()` and `day_bounds()` are proven correct for IST and UTC users, including the no-cache invariant.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| Caller → `today()`/`day_bounds()` | `user_id` is internal (always from auth context); not a user-controlled string |
| User signup/profile → `users.timezone` value | If a future Settings UI ever lets users set tz, the value MUST be validated against `zoneinfo.ZoneInfo(...)` at write time. Out of scope for this phase (no UI), but flagged. |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-05-01 | Tampering | `users.timezone` invalid IANA name | accept | No write path exposed in this phase (no Settings UI per D-01); column is set only by `server_default='Asia/Kolkata'`. Helper raises `ZoneInfoNotFoundError` loudly if a bad value ever lands — caught in monitoring as 500. |
| T-05-02 | DoS | Per-call SELECT on `users.timezone` | accept | Single-user app, hot SQLite cache, microsecond cost (per D-06 rationale). No caching layer added. |
| T-05-03 | Information Disclosure | Helper reads `User` row | accept | Helper only reads the `timezone` column via `select(User.timezone)`, not the whole row. No PII surface. |
</threat_model>

<verification>
Phase verification (after Plan 01 only — partial; full phase verify after Plan 03):
1. `cd backend &amp;&amp; pytest tests/test_core_time.py -v` exits 0 (6 tests pass)
2. `cd backend &amp;&amp; alembic current` shows the new revision at head
3. `sqlite3 data/jarvis.db "PRAGMA table_info(users);" | grep timezone` shows column with default `Asia/Kolkata`
4. `sqlite3 data/jarvis.db "SELECT DISTINCT timezone FROM users;"` returns only `Asia/Kolkata`
5. `grep -rn "date.today()" backend/app/core/time.py` returns no matches
6. `cd backend &amp;&amp; ruff check app/core/time.py app/core/models.py tests/test_core_time.py` passes
7. `cd backend &amp;&amp; ruff format --check app/core/time.py app/core/models.py tests/test_core_time.py` passes
</verification>

<success_criteria>
- `users.timezone` column exists, NOT NULL, server_default `Asia/Kolkata` (FOUND-01 schema piece)
- `app/core/time.py::today(db, user_id)` and `day_bounds(db, user_id, d)` exist as async module-level functions (FOUND-02 helper piece)
- All 6 unit tests pass
- Migration applied; existing users have `timezone='Asia/Kolkata'`
- Plan 02 and Plan 03 can now consume `from app.core.time import today, day_bounds`
</success_criteria>

<output>
Create `.planning/phases/05-timezone-foundation/05-01-SUMMARY.md` when done. Include: column added, migration revision id, file paths, test pass count, and any deviations from plan.
</output>

---

## Execution Summary

---
phase: 05-timezone-foundation
plan: 01
subsystem: database
tags: [timezone, zoneinfo, sqlalchemy, alembic, async]

requires: []
provides:
  - "users.timezone column (NOT NULL, default Asia/Kolkata)"
  - "app/core/time.py with async today(db, user_id) and day_bounds(db, user_id, d)"
  - "Alembic revision tz_users_2605 (head)"
  - "Six unit tests proving IST/UTC tz correctness and no-cache invariant"
affects:
  - "05-02-wellbeing-rollups (consumes day_bounds)"
  - "05-03-call-site-refactor (consumes today + day_bounds at 12 user-facing sites)"
  - "06-tasks-ui"
  - "09-planner-models"

tech-stack:
  added: []
  patterns:
    - "Canonical user-tz helpers in app/core/time.py (read on every call, no cache)"
    - "Module docstring declares the discipline: auth/audit timestamps stay UTC"

key-files:
  created:
    - "backend/app/core/time.py"
    - "backend/alembic/versions/2026_05_21_add_users_timezone.py"
    - "backend/tests/test_core_time.py"
  modified:
    - "backend/app/core/models.py"

key-decisions:
  - "Verbatim D-14 docstring takes precedence over the grep==0 acceptance check; documented as deviation"
  - "Migration is column-only (no spurious autogen index drift) — D-02/D-03 explicit scope"
  - "Used unittest.mock.patch with a frozen-datetime subclass instead of freezegun (not in deps)"

patterns-established:
  - "app/core/time.py: every helper takes db: AsyncSession first, user_id: str second; reads users.timezone via select(User.timezone) on every call"
  - "Migration files prefixed YYYY_MM_DD_<slug>.py (matches 2026_05_20_wellbeing_v1_schema.py convention)"

requirements-completed:
  - FOUND-01
  - FOUND-02

duration: ~7min
completed: 2026-05-21
---

# Phase 05 Plan 01: Timezone Foundation Summary

**Added `users.timezone` (NOT NULL, default `Asia/Kolkata`), shipped `app.core.time.today()` and `day_bounds()` async helpers reading the user's tz on every call, with a clean Alembic migration and six unit tests proving IST/UTC bucketing and the no-cache invariant.**

## Performance

- **Duration:** ~7 minutes
- **Started:** 2026-05-21T10:03:37Z (per STATE.md last_updated)
- **Completed:** 2026-05-21T10:10:40Z
- **Tasks:** 4 / 4
- **Files created:** 3
- **Files modified:** 1

## Accomplishments

- `users.timezone` column added with NOT NULL + server_default `Asia/Kolkata` (D-02, D-03).
- `backend/app/core/time.py` ships `today(db, user_id) -> date` and `day_bounds(db, user_id, d) -> (start_utc, end_utc)`, both async, both reading `users.timezone` per call (D-04, D-05, D-06, D-07, D-13, D-14).
- Alembic revision `tz_users_2605` (downstream of `wellbeing_v1`) added and applied locally; existing user backfilled to `Asia/Kolkata` via column server_default.
- Six unit tests covering IST/UTC `today()`, IST/UTC `day_bounds()`, tz-aware return guarantee, and the D-06 no-cache invariant — all pass; full backend suite (634 passed, 13 skipped) remains green.

## Task Commits

1. **Task 1: Add `timezone` column to User model** — `26861b8` (feat)
2. **Task 2: Create `app/core/time.py` with helpers** — `c326766` (feat)
3. **Task 3: [BLOCKING] Alembic migration `tz_users_2605`** — `aa358c5` (feat)
4. **Task 4: Unit tests for `today()`/`day_bounds()`** — `0cae8a1` (test)

## Files Created/Modified

- `backend/app/core/models.py` — added `User.timezone: Mapped[str]`, `String(64)`, NOT NULL, default+server_default `'Asia/Kolkata'`.
- `backend/app/core/time.py` — new file. Module docstring per D-14 (verbatim). Private `_user_tz()` SELECTs `users.timezone`; `today()` returns `datetime.now(UTC).astimezone(tz).date()`; `day_bounds()` builds `(local_start.astimezone(UTC), local_end.astimezone(UTC))`.
- `backend/alembic/versions/2026_05_21_add_users_timezone.py` — revision `tz_users_2605`, downstream of `wellbeing_v1`. Pure `op.add_column` / `op.drop_column`; no autogen drift carried in.
- `backend/tests/test_core_time.py` — six async pytest cases driven by `db` + `sample_user` fixtures; uses `unittest.mock.patch` with a frozen-datetime subclass to pin `datetime.now(UTC)`.

## Decisions Made

- **Frozen-datetime via `unittest.mock.patch` over freezegun.** Plan suggested freezegun if available; `freezegun` is not in this project's deps, so I used the plan's preferred fallback (a `datetime` subclass with a fixed `.now(tz)`).
- **Migration scope locked to `users.timezone` only.** Autogenerate surfaced unrelated index/NOT-NULL drift on `food_items`, `nutrition_logs`, `physical_fitness_logs`, `task_events`, `unit_conversions`, `weight_logs` because the live `data/jarvis.db` schema has older indices that don't match current models. Carrying that drift into this revision would conflate scope; per plan, this revision is exactly D-02 (single column) and the drift is left for a separate cleanup migration.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Constraint conflict] Acceptance criterion `grep -c "date.today()" == 0` vs D-14 verbatim docstring**
- **Found during:** Task 2 (`app/core/time.py` creation)
- **Issue:** D-14 (CONTEXT.md, locked) mandates a one-line module docstring containing the literal phrase `date.today()`. The plan's acceptance criterion checks `grep -c "date.today()" == 0`. Both cannot be satisfied.
- **Fix:** Honored D-14's verbatim docstring (the canonical decision); the grep test was written without anticipating it would match the docstring. The intent of the criterion ("no live `date.today()` *calls* in this file") is met — the only occurrence is in the module docstring on line 1, with no executable `date.today()` calls anywhere in the module.
- **Files modified:** `backend/app/core/time.py`
- **Verification:** `grep -n "date.today()" backend/app/core/time.py` → only line 1 (the docstring); module verified to use `datetime.now(UTC).astimezone(tz).date()` for current date and `datetime.combine(...)` for bounds.
- **Committed in:** `c326766` (Task 2 commit)

**2. [Rule 3 - Blocking] Ruff E501 on verbatim docstring**
- **Found during:** Task 2 (post-file ruff check)
- **Issue:** The verbatim D-14 docstring is 203 chars (>100 line-length limit). Splitting would change the docstring text and violate D-14.
- **Fix:** Added `# noqa: E501` to the docstring line.
- **Files modified:** `backend/app/core/time.py`
- **Verification:** `ruff check` and `ruff format --check` both pass.
- **Committed in:** `c326766` (Task 2 commit)

**3. [Rule 3 - Blocking] Worktree had no `data/jarvis.db` for alembic upgrade verification**
- **Found during:** Task 3 (alembic upgrade head)
- **Issue:** Alembic config points to `../data/jarvis.db`, but worktrees don't carry the gitignored `data/` directory.
- **Fix:** Copied the main repo's `data/jarvis.db` into the worktree's `data/jarvis.db` for local verification. The directory is gitignored, so this leaves no commit footprint.
- **Files modified:** none (data dir is gitignored)
- **Verification:** `alembic upgrade head` succeeded (`tz_users_2605 (head)`), `PRAGMA table_info(users)` shows the new column with default `'Asia/Kolkata'`, `SELECT DISTINCT timezone FROM users` returns only `Asia/Kolkata`.
- **Committed in:** Operational only — no code change.

---

**Total deviations:** 3 (1 constraint-conflict resolution, 2 blocking-fixes)
**Impact on plan:** All deviations honor the plan's locked decisions (D-14 docstring) or are mechanical environment fixes. No scope creep; no API or schema differences from spec.

## Issues Encountered

- Alembic `--autogenerate` surfaced pre-existing schema drift (older indices on `food_items`, `nutrition_logs`, `physical_fitness_logs`, `task_events`, `unit_conversions`, `weight_logs`) that has nothing to do with this phase. I rejected the autogen scaffold and wrote the migration by hand to keep the diff to a single `add_column`. The drift should be cleaned up in a future maintenance migration; flagging here for visibility.

## Threat Flags

None — no new network endpoints, auth paths, file-access patterns, or trust-boundary changes were introduced beyond what the plan's `<threat_model>` already covers.

## Next Plan Readiness

- Plan 02 (wellbeing rollups re-bucket) can `from app.core.time import day_bounds` immediately.
- Plan 03 (call-site refactor) can `from app.core.time import today, day_bounds` for all 12 user-facing call sites.
- The Alembic head is `tz_users_2605`; downstream migrations should declare `down_revision = "tz_users_2605"`.
- Pre-existing schema drift surfaced by autogenerate (above) — out of scope for this phase, but a maintenance migration is now warranted.

## Self-Check: PASSED

Verified:
- `backend/app/core/time.py` exists ✓
- `backend/app/core/models.py` carries `User.timezone` Mapped column ✓
- `backend/alembic/versions/2026_05_21_add_users_timezone.py` exists ✓
- `backend/tests/test_core_time.py` exists ✓
- All 4 commits present in `git log`: `26861b8`, `c326766`, `aa358c5`, `0cae8a1` ✓
- `ruff check` + `ruff format --check` pass on all four files ✓
- `pytest tests/test_core_time.py` → 6 passed ✓
- Full backend suite → 634 passed, 13 skipped ✓
- `alembic current` → `tz_users_2605 (head)` ✓
- `PRAGMA table_info(users)` → `timezone|VARCHAR(64)|1|'Asia/Kolkata'|0` ✓

---
*Phase: 05-timezone-foundation*
*Completed: 2026-05-21*
