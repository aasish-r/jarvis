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
