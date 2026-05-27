# Phase 05 Plan 02: Wellbeing Rollups TZ-Aware Refactor + Data Migration

> **STATUS: ARCHIVED — completed 2026-05-21**
> Do NOT execute. This plan was already executed under the prior GSD workflow.
> Preserved as historical reference.

**Spec:** [../specs/2026-05-21-phase-05-timezone-foundation.md](../specs/2026-05-21-phase-05-timezone-foundation.md)

---

## Original Plan

---
phase: 05-timezone-foundation
plan: 02
type: execute
wave: 2
depends_on:
  - 05-01
files_modified:
  - backend/app/domains/wellbeing/rollups.py
  - backend/app/domains/wellbeing/service.py
  - backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py
  - backend/tests/test_wellbeing_rollups.py
autonomous: true
requirements:
  - FOUND-03
requirements_addressed:
  - FOUND-03
must_haves:
  truths:
    - "Wellbeing daily rollups bucket events under the user's local day, not UTC (per D-10, D-12)."
    - "Two events spanning IST midnight (UTC `2026-01-15T18:00:00Z` and `2026-01-15T18:30:00Z`) for an `Asia/Kolkata` user produce TWO rollup rows (`2026-01-15` and `2026-01-16`), not one (per D-12)."
    - "Historical rollups have been re-bucketed under each user's tz via `recompute_rollups_for_dates()` in a one-shot data migration (per D-11)."
    - "`computed_at` on rollups remains UTC (it is an absolute timestamp, not a 'today' decision per D-09)."
    - "All callers of `_day_bounds()` pass the user's tz; the function signature is now `_day_bounds(user_tz, d)` (per D-10)."
  artifacts:
    - path: "backend/app/domains/wellbeing/rollups.py"
      provides: "tz-aware `_day_bounds()` and `recompute_rollups_for_dates()`"
      contains: "ZoneInfo"
    - path: "backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py"
      provides: "Data migration that recomputes historic rollups under each user's tz"
      contains: "recompute_rollups_for_dates"
    - path: "backend/tests/test_wellbeing_rollups.py"
      provides: "FOUND-03 regression test (D-12 spec)"
      contains: "Asia/Kolkata"
  key_links:
    - from: "backend/app/domains/wellbeing/rollups.py::_day_bounds"
      to: "user.timezone"
      via: "ZoneInfo(user_tz)"
      pattern: "ZoneInfo\\("
    - from: "backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py"
      to: "recompute_rollups_for_dates"
      via: "import + per-user-date-range loop"
      pattern: "recompute_rollups_for_dates"
---

<objective>
Make wellbeing rollups tz-aware: refactor `_day_bounds()` to accept the user's tz, ship a data-migration revision that re-buckets historic rollups under each user's tz via the existing idempotent `recompute_rollups_for_dates()`, and add the FOUND-03 regression test (D-12) proving two IST-midnight-spanning events produce two distinct daily rollup rows.

Purpose: FOUND-03 requires that wellbeing rollups continue to compute correct "today" buckets when the user's tz is non-UTC. Without this, every `wellbeing.summary()` consumer in v2.0a downstream phases will show subtly wrong daily numbers for an India user (off by 5h30m at the day boundary).

Output: `_day_bounds()` accepts `user_tz` parameter; recompute path threads tz through; migration runs across historic event range; regression test fails before refactor and passes after.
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
@.planning/phases/05-timezone-foundation/05-CONTEXT.md
@.planning/research/PITFALLS.md
@backend/app/domains/wellbeing/rollups.py
@backend/app/domains/wellbeing/service.py
@backend/app/domains/wellbeing/models.py
@backend/tests/test_wellbeing_rollups.py
@backend/app/core/time.py

<interfaces>
<!-- Existing function (backend/app/domains/wellbeing/rollups.py:51-54): -->
def _day_bounds(d: date) -> tuple[datetime, datetime]
<!-- assumes UTC midnight; MUST become: -->
def _day_bounds(user_tz: ZoneInfo, d: date) -> tuple[datetime, datetime]
<!-- where user_tz is a zoneinfo.ZoneInfo instance and the returned tuple is the (start_utc, end_utc) instants spanning the local day d in tz user_tz. -->

<!-- Existing function (backend/app/domains/wellbeing/rollups.py:102): -->
async def recompute_rollups_for_dates(db: AsyncSession, user_id: str, dates: Iterable[date]) -> None
<!-- internal call to `_day_bounds(d)` becomes `_day_bounds(user_tz, d)`. -->
<!-- Fetch user_tz ONCE at function entry (not per date) since the user is constant. -->

<!-- The refactor MUST preserve: -->
<!--   - The `dates` parameter is interpreted as LOCAL dates in the user's tz (callers already think in "local days") -->
<!--   - Event SELECT uses `start_utc <= occurred_at < end_utc` to bound by the user's local day window mapped to UTC -->
<!--   - `computed_at=datetime.now(UTC)` STAYS UTC (per D-09; absolute timestamp, not a "today" decision) -->
<!--   - The UPSERT-by-(user_id, date, domain) idempotency is preserved -->
</interfaces>
</context>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Add FOUND-03 regression test (RED)</name>
  <files>backend/tests/test_wellbeing_rollups.py</files>
  <behavior>
    - Test name: `test_recompute_buckets_events_in_user_local_day_kolkata`
    - Setup: `sample_user.timezone = "Asia/Kolkata"`, `await db.flush()`. Use `_seed_user_and_device(db, sample_user)` (existing helper in this test file).
    - Ingest TWO events on `x.com` for that device:
      - Event A: `event_type="tab_focused"`, `occurred_at=datetime(2026, 1, 15, 18, 0, 0, tzinfo=UTC)` (= IST `2026-01-15T23:30:00`)
      - Event B: `event_type="tab_focused"`, `occurred_at=datetime(2026, 1, 15, 18, 30, 0, tzinfo=UTC)` (= IST `2026-01-16T00:00:00`)
    - Call `await recompute_rollups_for_dates(db, sample_user.id, [date(2026, 1, 15), date(2026, 1, 16)])` — caller passes BOTH local IST dates (the date range to recompute).
    - Assert: `SELECT date FROM wellbeing_daily_rollups WHERE user_id = sample_user.id ORDER BY date` returns EXACTLY `[date(2026, 1, 15), date(2026, 1, 16)]` — TWO rows.
    - Assert: the row for `date(2026, 1, 15)` has `opens_count == 1` (Event A only — IST 23:30).
    - Assert: the row for `date(2026, 1, 16)` has `opens_count == 1` (Event B only — IST 00:00).
    - This test MUST FAIL before Task 2 and Task 3 ship (UTC-bucketed code lumps both events into `2026-01-15`).
  </behavior>
  <read_first>
    - backend/tests/test_wellbeing_rollups.py (existing fixture style + `_seed_user_and_device`, `_ev` helpers)
    - backend/app/domains/wellbeing/rollups.py (current `_day_bounds`, `recompute_rollups_for_dates`)
    - backend/app/domains/wellbeing/models.py (`WellbeingDailyRollup`, `WellbeingEvent` shapes)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-10, D-12)
  </read_first>
  <action>
    Append a new async test function to `backend/tests/test_wellbeing_rollups.py` named `test_recompute_buckets_events_in_user_local_day_kolkata`. Use the existing `_seed_user_and_device(db, sample_user)` and `_ev(user_id, device_id, event_type, domain, occurred_at)` helpers in that file. Set `sample_user.timezone = "Asia/Kolkata"` and `await db.flush()` before seeding.

    Use the EXACT timestamps from D-12: `datetime(2026, 1, 15, 18, 0, 0, tzinfo=UTC)` and `datetime(2026, 1, 15, 18, 30, 0, tzinfo=UTC)`. Both events are `tab_focused` on `x.com` from the seeded device. Add them via `db.add(_ev(...))` and `await db.flush()`.

    Call `recompute_rollups_for_dates(db, sample_user.id, [date(2026, 1, 15), date(2026, 1, 16)])`.

    Query: `select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id, WellbeingDailyRollup.domain == "x.com").order_by(WellbeingDailyRollup.date)`. Materialize via `result.scalars().all()`.

    Assert exactly two rows. Assert their `.date` attributes equal `date(2026, 1, 15)` and `date(2026, 1, 16)`. Assert each `.opens_count == 1`.

    EXPECTED state: this test FAILS now (red) — the existing `_day_bounds(d)` will bucket both events into `2026-01-15` UTC, producing one row with `opens_count == 2`. Run the test to confirm RED before moving to Task 2.

    Implements D-12 verbatim.
  </action>
  <verify>
    <automated>cd backend &amp;&amp; pytest tests/test_wellbeing_rollups.py::test_recompute_buckets_events_in_user_local_day_kolkata -v 2>&amp;1 | tail -20</automated>
  </verify>
  <acceptance_criteria>
    - File `backend/tests/test_wellbeing_rollups.py` contains a test named `test_recompute_buckets_events_in_user_local_day_kolkata`
    - Test uses the exact UTC timestamps `datetime(2026, 1, 15, 18, 0, 0, tzinfo=UTC)` and `datetime(2026, 1, 15, 18, 30, 0, tzinfo=UTC)`
    - Test sets `sample_user.timezone = "Asia/Kolkata"` before seeding events
    - Test asserts exactly TWO rollup rows exist after `recompute_rollups_for_dates`
    - Test asserts the rows are on `date(2026, 1, 15)` and `date(2026, 1, 16)`
    - The test currently FAILS (RED) — pytest exit code is non-zero. This is INTENTIONAL and is the gate for Task 2/3.
  </acceptance_criteria>
  <done>RED: regression test added, fails on current UTC-bucketed code, ready for the refactor to make it green.</done>
</task>

<task type="auto">
  <name>Task 2: Refactor `_day_bounds()` and `recompute_rollups_for_dates()` to be tz-aware (GREEN)</name>
  <files>backend/app/domains/wellbeing/rollups.py</files>
  <read_first>
    - backend/app/domains/wellbeing/rollups.py (full file — refactor surface)
    - backend/app/core/time.py (precedent for ZoneInfo usage)
    - backend/app/core/models.py (User.timezone)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-09 — `computed_at` stays UTC, D-10)
  </read_first>
  <action>
    Add `from zoneinfo import ZoneInfo` to imports. Add `from app.core.models import User` to imports.

    Change `_day_bounds(d: date) -> tuple[datetime, datetime]` (line 51) to `_day_bounds(user_tz: ZoneInfo, d: date) -> tuple[datetime, datetime]`. New body: `local_start = datetime.combine(d, time(0, 0, 0), tzinfo=user_tz); local_end = local_start + timedelta(days=1); return local_start.astimezone(UTC), local_end.astimezone(UTC)`.

    In `recompute_rollups_for_dates()` (line 102), at function entry — after the `if not dates: return` early-out and before the existing `overrides = await _category_overrides(...)` line — fetch the user's tz ONCE: `tz_result = await db.execute(select(User.timezone).where(User.id == user_id)); user_tz = ZoneInfo(tz_result.scalar_one())`.

    Update the call site inside the `for d in dates:` loop (line 125): `day_start, day_end = _day_bounds(user_tz, d)`. Everything else in the loop stays the same — `day_end` is still passed to `_compute_active_seconds(dev_events, day_end)` (it's already a UTC instant; the function only does arithmetic against it).

    Do NOT change `computed_at=datetime.now(UTC)` on line 171 — `computed_at` is an absolute timestamp per D-09, stays UTC.

    Do NOT change `_ensure_utc()` (line 45). Do NOT change `_compute_active_seconds()` — its `day_end` parameter is already UTC and is used only for `min()` clamping arithmetic.

    Implements D-10 (`_day_bounds(user_tz, d)` signature) and the rollup-loop tz threading.
  </action>
  <verify>
    <automated>cd backend &amp;&amp; pytest tests/test_wellbeing_rollups.py -v -x</automated>
  </verify>
  <acceptance_criteria>
    - `backend/app/domains/wellbeing/rollups.py` imports `ZoneInfo` from `zoneinfo`
    - `_day_bounds` signature is `def _day_bounds(user_tz: ZoneInfo, d: date) -> tuple[datetime, datetime]:`
    - `recompute_rollups_for_dates` fetches user.timezone once at function entry via `select(User.timezone).where(User.id == user_id)`
    - The call to `_day_bounds` inside the date loop passes both `user_tz` and `d`
    - `computed_at=datetime.now(UTC)` on line ~171 is UNCHANGED (absolute timestamp, per D-09)
    - `_ensure_utc()` body is UNCHANGED
    - `cd backend &amp;&amp; pytest tests/test_wellbeing_rollups.py -v` exits 0 — ALL tests pass, INCLUDING the new `test_recompute_buckets_events_in_user_local_day_kolkata` (was RED in Task 1, now GREEN)
    - The pre-existing wellbeing rollup tests (UTC-tz user) continue to pass
    - `grep -c "_day_bounds(d)" backend/app/domains/wellbeing/rollups.py` returns 0 (no old-signature call sites left)
  </acceptance_criteria>
  <done>GREEN: `_day_bounds` is tz-aware, `recompute_rollups_for_dates` threads user's tz through, regression test passes, all pre-existing tests still pass.</done>
</task>

<task type="auto">
  <name>Task 3: [BLOCKING] Data-migration revision recomputes historic wellbeing rollups under user's tz</name>
  <files>backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py</files>
  <read_first>
    - backend/alembic/versions/2026_05_21_add_users_timezone.py (Plan 01 revision — this revision will `down_revision = <its id>`)
    - backend/alembic/versions/2026_05_20_wellbeing_v1_schema.py (template for op patterns)
    - backend/app/domains/wellbeing/rollups.py (post-Task-2 — `recompute_rollups_for_dates` is the engine)
    - backend/app/domains/wellbeing/service.py (study how recompute is normally called from app code)
    - .planning/phases/05-timezone-foundation/05-CONTEXT.md (D-11)
  </read_first>
  <action>
    Create a NEW Alembic revision file `backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py`. This is a DATA migration (no DDL).

    Generate the skeleton: `cd backend &amp;&amp; alembic revision -m "recompute wellbeing rollups under user tz"`. Rename the file to `2026_05_21_recompute_wellbeing_rollups_tz.py`. Set `down_revision` to the revision id of the Plan 01 migration (the one that added `users.timezone`).

    `upgrade()` body — synchronous Alembic context, but our recompute function is async. Use `asyncio.run` to bridge:

    Imports needed in the migration: `import asyncio`, `from datetime import UTC, date, datetime, timedelta`, `from zoneinfo import ZoneInfo`, `from sqlalchemy import select`, `from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine`, `from alembic import op`.

    In `upgrade()`:
    1. Read the Alembic connection URL from `op.get_bind().engine.url` and convert from sync → async (for SQLite: replace `sqlite:///` with `sqlite+aiosqlite:///`).
    2. Create an async engine + session for the duration of the migration.
    3. For each user: SELECT all distinct local-dates that have events. Compute the local date set by mapping `WellbeingEvent.occurred_at` through `ZoneInfo(user.timezone)` to a local date. Use a Python-side computation (don't try to do it in SQLite — SQLite has no native tz support): `SELECT id, occurred_at FROM wellbeing_events WHERE user_id = ?` per user, then in Python compute `occurred_at.astimezone(user_tz).date()` for each, dedupe.
    4. Call `await recompute_rollups_for_dates(session, user_id, distinct_local_dates)` per user.
    5. `await session.commit()` and dispose the engine.

    Wrap the async work in a sync `def upgrade(): asyncio.run(_run_async_upgrade())` shape.

    `downgrade()` is a no-op (data migration; the underlying schema is unchanged). Add a single comment: `# Data-only migration: rollups are idempotent and re-derivable from raw events; downgrade has no inverse.`

    Verify by running `cd backend &amp;&amp; alembic upgrade head` and querying `SELECT user_id, date, COUNT(*) FROM wellbeing_daily_rollups GROUP BY user_id, date` to confirm rollup rows now reflect IST-bucketed days for the (single) test user.

    Implements D-11 (one-shot data migration via the idempotent recompute path).
  </action>
  <verify>
    <automated>cd backend &amp;&amp; alembic upgrade head 2>&amp;1 | tail -5 &amp;&amp; alembic current 2>&amp;1 | grep -q "head" &amp;&amp; echo OK</automated>
  </verify>
  <acceptance_criteria>
    - File `backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py` exists
    - File's `down_revision` points to the Plan 01 revision id (users.timezone)
    - File imports `recompute_rollups_for_dates` from `app.domains.wellbeing.rollups`
    - File computes per-user distinct local dates (mapping `occurred_at` through `ZoneInfo(user.timezone)`)
    - `upgrade()` is sync but invokes async work via `asyncio.run(...)` (Alembic's standard pattern for async DBs)
    - `downgrade()` is a no-op with a comment explaining why
    - `cd backend &amp;&amp; alembic upgrade head` exits 0
    - `cd backend &amp;&amp; alembic current` shows the new revision at head
    - For the test user (Asia/Kolkata): post-migration, `sqlite3 data/jarvis.db "SELECT COUNT(DISTINCT date) FROM wellbeing_daily_rollups"` reflects IST-bucketed days (count differs from pre-migration UTC bucketing if any events span IST midnight; equal if no events span the boundary — both are acceptable, the assertion is that the migration ran without error)
    - No DDL operations (`op.add_column`, `op.alter_column`, `op.drop_column`, etc.) appear in the file
  </acceptance_criteria>
  <done>Data-migration revision shipped, applied, historic rollups now reflect each user's tz-local day boundaries.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| Migration → DB | The data migration reads all events for all users and writes rollups; runs as the app DB user; no external input |
| `recompute_rollups_for_dates` caller → user_tz | `user_tz` is fetched from `users.timezone` (internal); not user-input at call time |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-05-04 | Tampering | Data migration corrupts existing rollups | mitigate | The migration uses the existing idempotent `recompute_rollups_for_dates()` path — same code that runs after every ingest. Worst case: rollups are recomputed from raw events (which are immutable). Raw `wellbeing_events` table is NOT modified by this migration. |
| T-05-05 | DoS | Migration scans full event history | accept | Single-user app, event volume is bounded (~weeks of v1.5 wellbeing data). No batching needed. |
| T-05-06 | Repudiation | `computed_at` field auditing | mitigate | `computed_at=datetime.now(UTC)` is explicitly preserved per D-09 — audit trail for "when was this rollup last recomputed" stays UTC. |
</threat_model>

<verification>
1. `cd backend &amp;&amp; pytest tests/test_wellbeing_rollups.py -v` exits 0 (all pre-existing tests + new FOUND-03 test pass)
2. `cd backend &amp;&amp; alembic upgrade head` exits 0
3. `cd backend &amp;&amp; alembic current` shows the recompute-rollups revision at head
4. `grep -c "ZoneInfo" backend/app/domains/wellbeing/rollups.py` returns &gt;= 1
5. `grep -c "_day_bounds(d)" backend/app/domains/wellbeing/rollups.py` returns 0 (no old-signature calls)
6. `grep -c "datetime.now(UTC)" backend/app/domains/wellbeing/rollups.py` returns &gt;= 1 (computed_at preserved)
7. `cd backend &amp;&amp; ruff check app/domains/wellbeing/rollups.py tests/test_wellbeing_rollups.py alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py` passes
8. `cd backend &amp;&amp; ruff format --check app/domains/wellbeing/rollups.py tests/test_wellbeing_rollups.py alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py` passes
</verification>

<success_criteria>
- `_day_bounds()` accepts `user_tz: ZoneInfo` and returns the (start_utc, end_utc) window for the user's local day
- `recompute_rollups_for_dates()` fetches the user's tz once at entry and threads it through
- Historic rollups have been recomputed under each user's tz via the data migration
- FOUND-03 regression test passes — two events spanning IST midnight produce two rollup rows
- `computed_at` and other UTC-correct timestamps remain UTC (D-09 honored)
</success_criteria>

<output>
Create `.planning/phases/05-timezone-foundation/05-02-SUMMARY.md` when done. Include: signature change, migration revision id, FOUND-03 test pass, and the count of distinct (user, date) rollup rows pre- and post-migration if measurable.
</output>

---

## Execution Summary

---
phase: 05-timezone-foundation
plan: 02
subsystem: wellbeing-rollups
tags: [timezone, zoneinfo, rollups, alembic, async-migration, FOUND-03]

requires:
  - "tz_users_2605 (Plan 01: users.timezone column + app.core.time helpers)"
provides:
  - "tz-aware _day_bounds(user_tz, d) in backend/app/domains/wellbeing/rollups.py"
  - "recompute_rollups_for_dates fetches users.timezone once and threads ZoneInfo through"
  - "Alembic revision rcmp_rollups_2605 (head) — re-buckets historic rollups under each user's tz"
  - "FOUND-03 regression test (D-12) covering IST-midnight-spanning events"
affects:
  - "05-03-call-site-refactor (call sites that previously assumed UTC day buckets in wellbeing surfaces)"
  - "downstream wellbeing summary consumers (dashboard tile, rail widget, journal enrichment, AI grounding)"

tech-stack:
  added: []
  patterns:
    - "Sync alembic upgrade() bridging to async work via asyncio.run + a fresh async engine derived from op.get_bind().engine.url (sqlite -> aiosqlite conversion)"
    - "Per-user local-date set computation in Python (SQLite has no native tz support)"
    - "ZoneInfo threaded through recompute_rollups_for_dates — fetched once at function entry, reused across the date loop"

key-files:
  created:
    - "backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py"
  modified:
    - "backend/app/domains/wellbeing/rollups.py"
    - "backend/tests/test_wellbeing_rollups.py"

key-decisions:
  - "Pin test_rollup_unterminated_session_caps_at_eod to sample_user.timezone='UTC' so its 23:59:50 UTC EOD assertion still holds under the new tz-aware _day_bounds (under default Asia/Kolkata, that instant is IST mid-day, not EOD) — Rule 1 deviation"
  - "Migration computes per-user local dates in Python, not SQL — SQLite has no native tz support; an in-Python ZoneInfo loop is the only correct way to map UTC instants to local dates"
  - "Migration uses a fresh async engine bound to the alembic-configured URL (translated sqlite -> aiosqlite) rather than reusing op.get_bind() — the bind is sync; mixing sync+async on the same connection is fragile"
  - "computed_at=datetime.now(UTC) deliberately UNCHANGED on rollup writes (D-09 — absolute timestamps stay UTC; only the local-day bucketing is tz-aware)"

patterns-established:
  - "Future tz-aware migrations on the existing async stack should follow the asyncio.run + create_async_engine pattern in 2026_05_21_recompute_wellbeing_rollups_tz.py"
  - "Tests that anchor events at literal UTC boundaries (e.g. 23:59:50 UTC) MUST set sample_user.timezone='UTC' explicitly — the default Asia/Kolkata makes those instants mid-day"

requirements-completed:
  - FOUND-03

duration: ~7min
completed: 2026-05-21
---

# Phase 05 Plan 02: Wellbeing Rollups TZ-Aware Refactor + Data Migration Summary

**Made `_day_bounds(user_tz, d)` tz-aware, threaded the user's `ZoneInfo` through `recompute_rollups_for_dates`, shipped data-migration `rcmp_rollups_2605` to re-bucket historic wellbeing rollups under each user's local day, and added the FOUND-03 regression test (D-12) proving two IST-midnight-spanning events produce two distinct daily rollup rows.**

## Performance

- **Duration:** ~7 minutes
- **Started:** 2026-05-21T15:52:00Z (from worktree setup time)
- **Completed:** 2026-05-21T15:59Z
- **Tasks:** 3 / 3
- **Files created:** 1
- **Files modified:** 2
- **Tests added:** 1 (FOUND-03 regression for IST-midnight bucketing)

## Accomplishments

- `_day_bounds()` signature changed from `(d: date)` to `(user_tz: ZoneInfo, d: date)`; body builds the local-day window in `user_tz`, then converts both edges back to UTC for event-query bounds — preserving the existing `start_utc <= occurred_at < end_utc` query shape (D-10).
- `recompute_rollups_for_dates()` fetches `users.timezone` exactly once at function entry via `select(User.timezone).where(User.id == user_id)`, then threads the resulting `ZoneInfo` through the per-date loop. The function's `dates` parameter now means LOCAL dates in the user's tz (clarified in updated docstring) (D-10/D-12).
- `computed_at=datetime.now(UTC)` deliberately preserved on rollup row inserts — `computed_at` is an absolute timestamp, not a "today" decision (D-09).
- `_ensure_utc()` and `_compute_active_seconds()` bodies unchanged: the latter only does arithmetic against `day_end` (already UTC), so the refactor is contained to `_day_bounds` + `recompute_rollups_for_dates`.
- New Alembic revision `rcmp_rollups_2605` (down_revision = `tz_users_2605`) walks every user, computes the per-user set of LOCAL dates that have any `wellbeing_events` row, and calls the (now tz-aware) idempotent `recompute_rollups_for_dates()` for each user across that local-date set (D-11).
- Migration verified locally: `alembic upgrade head` succeeds against `data/jarvis.db`, head reaches `rcmp_rollups_2605 (head)`, and `downgrade -1 && upgrade head` leaves rollup counts unchanged (proves migration idempotency).
- FOUND-03 regression test (`test_recompute_buckets_events_in_user_local_day_kolkata`) covers D-12 verbatim: two events at UTC 18:00 and 18:30 on Jan 15 produce TWO rollup rows (Jan 15 IST 23:30 and Jan 16 IST 00:00) when `sample_user.timezone="Asia/Kolkata"`. Test fails on pre-refactor code; passes post-refactor.

## Task Commits

1. **Task 1: Add FOUND-03 regression test (RED)** — `d44cb14` (test)
2. **Task 2: Refactor `_day_bounds` to be tz-aware (GREEN)** — `decb6b7` (feat)
3. **Task 3: Data-migration revision** — `1731874` (feat)

## Files Created/Modified

- `backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py` — NEW. Revision `rcmp_rollups_2605`. Sync `upgrade()` bridges to async via `asyncio.run` with a fresh async engine; pulls every user's events, maps `occurred_at -> ZoneInfo(user.timezone).date()`, calls `recompute_rollups_for_dates()` per user. `downgrade()` is a no-op with explanatory comment.
- `backend/app/domains/wellbeing/rollups.py` — MODIFIED. Added `from zoneinfo import ZoneInfo` and `from app.core.models import User`. `_day_bounds()` now takes `user_tz` first arg; `recompute_rollups_for_dates()` SELECTs `User.timezone` once at entry and threads it through. `computed_at` write unchanged.
- `backend/tests/test_wellbeing_rollups.py` — MODIFIED. Added `test_recompute_buckets_events_in_user_local_day_kolkata` (FOUND-03/D-12). Pinned `test_rollup_unterminated_session_caps_at_eod` to `timezone='UTC'` so its UTC-EOD assertion still holds under the new tz-aware code (otherwise the literal `23:59:50 UTC` event maps to IST mid-day on a different local date, no rollup row, NoResultFound).

## Decisions Made

- **Pinning `test_rollup_unterminated_session_caps_at_eod` to UTC.** The pre-existing test was written when `sample_user.timezone` did not exist and `_day_bounds` was UTC-only; its 23:59:50 UTC seed assumed UTC bucketing. The new default tz `Asia/Kolkata` (Plan 01 server_default) means that UTC instant is IST 05:29:50 — solidly inside `2026-05-21` IST, not at any EOD boundary. Setting `sample_user.timezone="UTC"` keeps the test's intent verbatim ("EOD-grace must not push past day_end") while making the tz assumption explicit.
- **Async engine in migration vs. reusing `op.get_bind()`.** Alembic's bind is a sync `Connection`; the project's `recompute_rollups_for_dates` is async and walks the async ORM. I chose a fresh `create_async_engine(async_url)` + `async_sessionmaker` over trying to wrap the sync bind — mixing sync+async on the same SQLite connection is fragile. The fresh engine is disposed in a `try/finally`.
- **Python-side date computation.** SQLite has no native tz support and our project doesn't ship a tz extension. SELECTing `(id, occurred_at)` per user and computing `occurred_at.astimezone(tz).date()` in Python is the only correct approach.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `test_rollup_unterminated_session_caps_at_eod` regressed under new tz-aware `_day_bounds`**
- **Found during:** Task 2 (post-refactor pytest run)
- **Issue:** Pre-existing test seeded a `tab_focused` event at literal `2026-05-20T23:59:50 UTC` and called `recompute_rollups_for_dates(date(2026, 5, 20))`. Under Plan 01's default `Asia/Kolkata` tz, that UTC instant maps to IST `2026-05-21T05:29:50` — so the IST `2026-05-20` window (UTC May 19 18:30 → May 20 18:30) excludes the event entirely, no rollup is written, and the `.scalar_one()` assertion raises `NoResultFound`.
- **Fix:** Set `sample_user.timezone = "UTC"` at the top of the test, before `_seed_user_and_device(...)`. The test's intent ("grace must not push past local-day end") only holds when the seeded UTC EOD instant is also the local-day EOD — pinning to UTC makes that explicit.
- **Files modified:** `backend/tests/test_wellbeing_rollups.py`
- **Verification:** Test passes post-fix; all 11 wellbeing rollup tests pass; full backend suite (635 passed, 13 skipped) clean.
- **Committed in:** `decb6b7` (Task 2 commit, alongside the GREEN refactor)

**2. [Rule 3 - Blocking] Worktree had no `data/jarvis.db` for `alembic upgrade` verification**
- **Found during:** Task 3 (alembic verification step)
- **Issue:** Alembic config points to `../data/jarvis.db`, but worktrees don't carry the gitignored `data/` directory. Same constraint as Plan 01.
- **Fix:** Copied the main repo's `data/jarvis.db` into the worktree's `data/jarvis.db` for local verification only. Directory is gitignored — no commit footprint.
- **Files modified:** none (gitignored)
- **Verification:** `alembic upgrade head` ran both `tz_users_2605` (Plan 01's still-pending DDL) and `rcmp_rollups_2605` cleanly; `alembic current` reports `rcmp_rollups_2605 (head)`; downgrade -1 + re-upgrade leaves rollup counts unchanged (1 user × 2 rollup rows × 1 distinct local date for the data we have).
- **Committed in:** Operational only — no code change.

---

**Total deviations:** 2 (1 test-pinning bug fix from Plan 01's tz-default cascade, 1 mechanical environment fix)
**Impact on plan:** All deviations are surface effects of Plan 01's `Asia/Kolkata` default + the async-on-sync-bind constraint; no scope creep, no API or schema differences from spec. The plan's three tasks shipped exactly as written.

## Issues Encountered

- The pre-existing `test_rollup_unterminated_session_caps_at_eod` was UTC-implicit (pre-Plan-01 era) and broke when this plan made `_day_bounds` tz-aware on top of Plan 01's `Asia/Kolkata` server_default. Other UTC-anchored tests (e.g., `9:00 UTC = 14:30 IST`) continue to pass because they're solidly mid-day in IST, not at the boundary. **Recommendation for future test authors:** when seeding events at UTC day boundaries, explicitly set the user's tz to UTC (or use IST-relative timestamps) — the default tz of `Asia/Kolkata` shifts all bucketing by 5h30m.

## Threat Flags

None — no new network endpoints, auth paths, file-access patterns, or trust-boundary changes were introduced beyond what the plan's `<threat_model>` already covers (T-05-04 mitigated via idempotent recompute path; T-05-05 accepted; T-05-06 mitigated by preserving `computed_at=datetime.now(UTC)`).

## Next Plan Readiness

- Plan 03 (call-site refactor) can now rely on:
  - `_day_bounds(user_tz, d)` and `recompute_rollups_for_dates()` are both tz-aware.
  - Historic rollups (post-migration) reflect the user's local-day buckets.
  - The Alembic head is `rcmp_rollups_2605`; downstream migrations should declare `down_revision = "rcmp_rollups_2605"`.
- Wellbeing `summary()` callers in v2.0a downstream phases will read tz-correct `by_domain` / `by_category` aggregates without further code changes (the summary path reads from rollups; rollups are now tz-correct).
- The `_range_bounds()` helper in `backend/app/domains/wellbeing/service.py` (line 43) still uses UTC midnight bounds — this is OUT OF SCOPE for Plan 02 (the plan's `<files_modified>` doesn't include service.py and the `<interfaces>` only refers to rollups.py). Plan 03's call-site refactor should consider whether `_range_bounds` needs the same tz-awareness for the `summary()` query window — flagging here so it isn't lost.

## Self-Check: PASSED

Verified:
- `backend/alembic/versions/2026_05_21_recompute_wellbeing_rollups_tz.py` exists ✓
- `backend/app/domains/wellbeing/rollups.py` modified (ZoneInfo imported, `_day_bounds(user_tz, d)`, `User.timezone` SELECT) ✓
- `backend/tests/test_wellbeing_rollups.py` modified (FOUND-03 test added, EOD-cap test pinned to UTC) ✓
- All 3 commits present in `git log`: `d44cb14`, `decb6b7`, `1731874` ✓
- `pytest tests/test_wellbeing_rollups.py` → 11 passed ✓
- Full backend suite → 635 passed, 13 skipped ✓
- `alembic current` → `rcmp_rollups_2605 (head)` ✓
- `alembic downgrade -1 && alembic upgrade head` → no error, rollup counts unchanged ✓
- `grep -c "ZoneInfo" backend/app/domains/wellbeing/rollups.py` → 3 (≥1 ✓)
- `grep -c "_day_bounds(d)" backend/app/domains/wellbeing/rollups.py` → 0 (no old call sites ✓)
- `grep -c "datetime.now(UTC)" backend/app/domains/wellbeing/rollups.py` → 1 (computed_at preserved ✓)
- `ruff check` + `ruff format --check` on all 3 plan files pass ✓
- `ruff check . && ruff format --check .` (project-wide) pass ✓
- No DDL operations in the new migration file (`grep -E 'op\.(add_column|alter_column|drop_column|create_table|drop_table)'` → 0) ✓

---
*Phase: 05-timezone-foundation*
*Wave: 2*
*Completed: 2026-05-21*
