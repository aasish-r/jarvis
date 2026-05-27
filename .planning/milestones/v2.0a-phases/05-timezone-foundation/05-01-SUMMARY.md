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
