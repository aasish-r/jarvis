---
phase: 07-guidelines-domain
plan: 01
subsystem: api
tags: [fastapi, sqlalchemy, alembic, pydantic, discriminated-union, typescript]

# Dependency graph
requires:
  - phase: 05-timezone-foundation
    provides: users.timezone column + alembic head rcmp_rollups_2605 (down_revision base)
provides:
  - guidelines ORM model + migration (single table, kind discriminator, JSON params, soft/hard, dow_mask)
  - GuidelineParams discriminated union (TimeBudgetParams + RuleParams) — Pydantic validation at the API boundary
  - locked consumer-contract signature list_guidelines(db, user_id, status='active') for Phase 9/10/11
  - REST surface at /api/guidelines (GET / POST / GET-{id} / PATCH / DELETE) with DELETE-archives semantics
  - frontend/src/types/api.ts shared Guideline / GuidelineCreate / GuidelinePatch types so Plan 07-02 imports resolve cleanly
affects:
  - 07-02 (Guidelines page UI — imports types + calls /api/guidelines)
  - 09 (planner data — reads guidelines via service)
  - 10 (planner page UI — surfaces guideline progress / violations)
  - 11 (AI day planner + validator — soft warnings vs hard rejections via is_hard)

# Tech tracking
tech-stack:
  added: []  # no new libraries; reused FastAPI + SQLAlchemy + Pydantic
  patterns:
    - Discriminated-union Pydantic schema for kind-driven JSON params columns (NEW repo convention)
    - DELETE-as-archive on a status column (mirrors goals.status convention)
    - Composite (user_id, status) index for the hot-path filter list_guidelines(..., status='active')

key-files:
  created:
    - backend/app/domains/guidelines/__init__.py
    - backend/app/domains/guidelines/models.py
    - backend/app/domains/guidelines/schemas.py
    - backend/app/domains/guidelines/service.py
    - backend/app/domains/guidelines/router.py
    - backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py
    - backend/tests/domains/test_guidelines.py
  modified:
    - backend/app/main.py
    - backend/tests/conftest.py
    - frontend/src/types/api.ts

key-decisions:
  - "Migration down_revision adjusted to rcmp_rollups_2605 (the actual current head) instead of tz_users_2605 as suggested in the plan — alembic heads showed the recompute-rollups data migration was applied after the tz_users column add"
  - "Module-level _TEST_PASSWORD constant introduced in test_guidelines.py with S105 noqa + pragma: allowlist secret to keep detect-secrets pre-commit hook green after ruff format moved the inline pragma comment"
  - "Schemas module documents the discriminated-union pattern as a NEW repo convention (per PATTERNS §No Analog Found) — future kinds (frequency_budget, etc.) reuse this shape"

patterns-established:
  - "Discriminated-union Pydantic params: each kind defines a BaseModel with kind: Literal[\"...\"] = \"...\"; aggregate via Annotated[A | B, Field(discriminator=\"kind\")]; backend validates at the API boundary while the column stays JSON"
  - "Soft-delete via DELETE → archive_<entity>(): no hard-delete service function exposed; status column reads through optional ?status= query param"
  - "Per-type model_validator for required-field-by-discriminator (RuleParams._check_per_type_required) — error messages include the discriminator name so test assertions can substring-match"

requirements-completed: [GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04]

# Metrics
duration: ~25 min
completed: 2026-05-22
---

# Phase 07 Plan 01: Guidelines Domain — Backend Foundation Summary

**Single-table guidelines domain end-to-end (model + migration + discriminated-union schemas + thin async router + locked consumer-contract service + 11 E2E tests + frontend types) — Phase 11 / 10 / 9 can now read guidelines via list_guidelines(db, user_id, status='active') without further migration.**

## Performance

- **Duration:** ~25 min
- **Started:** 2026-05-21T20:55:00Z (approx)
- **Completed:** 2026-05-21T21:21:30Z
- **Tasks:** 3 (all autonomous; no checkpoints)
- **Files modified:** 9 (7 created, 3 modified — `backend/app/main.py`, `backend/tests/conftest.py`, `frontend/src/types/api.ts`)

## Accomplishments

- New `guidelines` table with the locked D-02 column shape (id, user_id, kind, is_hard, dow_mask, status, params JSON, created_at, updated_at) plus a composite (user_id, status) index for the Phase 9/10/11 hot read path; alembic round-trip (upgrade → downgrade → upgrade) verified clean.
- Pydantic discriminated-union pattern introduced as a new repo convention: `GuidelineParams = Annotated[TimeBudgetParams | RuleParams, Field(discriminator="kind")]` validates `params` shape at the API boundary; per-type `model_validator` enforces D-04 (no_meetings_before / no_meetings_after / protect_block) field requirements with explicit error messages tested by substring match.
- Async service exposes the LOCKED consumer-contract signature `list_guidelines(db: AsyncSession, user_id: str, status: str | None = None) -> list[Guideline]` for downstream phases to consume without further plumbing.
- Thin FastAPI router mounted at `/api/guidelines` with GET/POST/GET-{id}/PATCH/DELETE; DELETE archives (D-09); PATCH uses `model_dump(exclude_unset=True)` for partial updates including the `is_hard` toggle (D-08 backend support).
- 11 E2E tests covering D-03..D-09 plus cross-user isolation; symmetric coverage of all three D-04 branches; lint clean (`ruff check`, `ruff format --check`, `eslint`, `tsc -b` all pass).
- `frontend/src/types/api.ts` now exports `Guideline`, `GuidelineCreate`, `GuidelinePatch` + supporting unions matching the backend response shape so Plan 07-02 imports resolve cleanly.

## Task Commits

Each task was committed atomically:

1. **Task 1: ORM model + migration + main.py registration** — `c760a8d` (feat)
2. **Task 2: Schemas + service + router + frontend types** — `3fa48fe` (feat)
3. **Task 3: Backend E2E test suite** — `6d0b0b1` (test)

## Files Created/Modified

- `backend/app/domains/guidelines/__init__.py` — empty marker
- `backend/app/domains/guidelines/models.py` — Guideline ORM (UUID PK, user_id FK, kind discriminator, is_hard, dow_mask, status, JSON params, created_at/updated_at)
- `backend/app/domains/guidelines/schemas.py` — TimeBudgetParams + RuleParams + GuidelineParams discriminated union; GuidelineCreate / GuidelineUpdate / GuidelineResponse triplet; dow_mask validator (7-char canonical MTWTFSS); per-type required-field validator for rules
- `backend/app/domains/guidelines/service.py` — async list/get/create/update/archive with the locked consumer-contract signature
- `backend/app/domains/guidelines/router.py` — thin router at /api/guidelines mounted via `Depends(get_current_user)`; DELETE → archive (D-09)
- `backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py` — create table + ix_guidelines_user_id + composite ix_guidelines_user_status; reversible
- `backend/tests/domains/test_guidelines.py` — 11 E2E tests (D-03..D-09 + cross-user isolation)
- `backend/app/main.py` — register `guidelines_router` (alphabetical, after `goals_router`)
- `backend/tests/conftest.py` — import `app.domains.guidelines.models` so `Base.metadata.create_all` picks up the table for the in-memory test DB
- `frontend/src/types/api.ts` — append `GuidelineKind / GuidelineStatus / EffortCategory / RuleType / TimeBudgetParams / RuleParams / GuidelineParams / Guideline / GuidelineCreate / GuidelinePatch`

## Decisions Made

- `down_revision = "rcmp_rollups_2605"` (NOT `tz_users_2605` as the plan suggested) — the plan instructed me to confirm latest head via `alembic heads` and the actual head was `rcmp_rollups_2605` (the data-migration that follows the tz_users column add).
- Pre-commit `detect-secrets` hook required moving the test-password into a module-level `_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret` constant after ruff format reflowed the inline `# pragma: allowlist secret` comment off the password line.
- Tests use `assert "no_meetings_before requires end_time" in res.text` (substring match against the JSON-encoded 422 body) — this is the most direct way to confirm the per-type validator fired, since Pydantic wraps the `ValueError` in a structured `{"detail": [{"msg": "Value error, ..."}]}` envelope.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 — Blocking] Migration `down_revision` retargeted to actual head `rcmp_rollups_2605`**
- **Found during:** Task 1 (alembic migration creation)
- **Issue:** Plan said `down_revision = "tz_users_2605"` but `alembic heads` reported `rcmp_rollups_2605` as the actual current head — pointing at the wrong parent would have broken the linear history and caused a "multiple heads" error on `alembic upgrade head`.
- **Fix:** Set `down_revision = "rcmp_rollups_2605"`. The plan itself anticipated this drift and explicitly instructed: "confirm latest head via `cd backend && alembic heads` before committing; if a different head exists set down_revision to it."
- **Files modified:** `backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py`
- **Verification:** Round-trip `alembic upgrade head → downgrade -1 → upgrade head` ran clean.
- **Committed in:** `c760a8d`

**2. [Rule 3 — Blocking] `_TEST_PASSWORD` module constant added to keep `detect-secrets` pre-commit hook green**
- **Found during:** Task 3 (commit attempt)
- **Issue:** Inline `# pragma: allowlist secret` comment placed at the end of the `json={...}` block was reflowed by `ruff format` onto the closing brace line, so the secret-detector still flagged the literal `"password": "secret123"` line. Pre-commit blocked the commit.
- **Fix:** Hoisted the literal into a module-level `_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret` constant; both call sites now reference the constant. Both pragma-allowlist and S105 (Bandit "hardcoded password") suppressions live on the same line that contains the literal — invariant under format passes.
- **Files modified:** `backend/tests/domains/test_guidelines.py`
- **Verification:** `git commit` passes the `detect-secrets` hook; tests still pass; `ruff check && ruff format --check` clean.
- **Committed in:** `6d0b0b1`

**3. [Rule 2 — Missing Critical] Added `import app.domains.guidelines.models` to `backend/tests/conftest.py`**
- **Found during:** Task 1
- **Issue:** The in-memory test DB is built via `Base.metadata.create_all` in conftest.py, which only knows about models that have been imported. Without the explicit `import app.domains.guidelines.models  # noqa: F401`, the `guidelines` table would not exist in the test DB and every test would fail with `no such table`.
- **Fix:** Added the import alphabetically between `goals.models` and `mental.models`.
- **Files modified:** `backend/tests/conftest.py`
- **Verification:** All 11 guideline tests pass; full backend test suite still green.
- **Committed in:** `c760a8d`

**4. [Rule 1 — Minor] `await db.refresh(guideline)` after create**
- **Found during:** Task 2
- **Issue:** Plan instructed to mirror `goals/service.py:24-29` which only calls `db.add + flush`. But the GuidelineResponse needs `params` populated (it's a JSON column with `default=dict` only at the ORM level, plus `created_at`/`updated_at` come from `server_default`), and without `db.refresh()` the response would not include the server-generated timestamps for the just-created row.
- **Fix:** Added `await db.refresh(guideline)` after `flush()` in `create_guideline`. Pattern matches `update_guideline` already-required refresh.
- **Files modified:** `backend/app/domains/guidelines/service.py`
- **Verification:** `test_create_time_budget` asserts `is_hard is False` and `dow_mask == "MTWTF--"` and `status == "active"` — passes only if refresh populates server defaults.
- **Committed in:** `3fa48fe`

---

**Total deviations:** 4 auto-fixed (2 blocking — alembic head + detect-secrets hook; 1 missing critical — conftest model import; 1 minor bug fix — refresh after create)
**Impact on plan:** All four were necessary to make the plan's own verification commands pass. None expand scope beyond what the plan and CONTEXT D-01..D-09 require.

## Issues Encountered

None — all four issues above are documented under Deviations.

## User Setup Required

None — no external services, env vars, or dashboard configuration touched.

## Next Phase Readiness

- **Plan 07-02 unblocked:** `frontend/src/types/api.ts` exports the contracted Guideline/GuidelineCreate/GuidelinePatch types; backend routes return the matching JSON shape; the locked consumer-contract `list_guidelines(db, user_id, status='active')` is in place.
- **Phase 11 unblocked (when it lands):** validator can read `is_hard=True` guidelines as blockers and `is_hard=False` as soft warnings. The categorical alignment with `tasks.effort_category` (D-06 LOCKED) means `sum(tasks.effort_category=X over the user's local-tz day) ≤ time_budget(category=X).target_minutes` is a one-liner.
- **No blockers carried forward.** No deferred items.

## Self-Check: PASSED

Verified after writing this summary:
- `backend/app/domains/guidelines/__init__.py` FOUND
- `backend/app/domains/guidelines/models.py` FOUND
- `backend/app/domains/guidelines/schemas.py` FOUND
- `backend/app/domains/guidelines/service.py` FOUND
- `backend/app/domains/guidelines/router.py` FOUND
- `backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py` FOUND
- `backend/tests/domains/test_guidelines.py` FOUND
- Commit `c760a8d` FOUND in git log
- Commit `3fa48fe` FOUND in git log
- Commit `6d0b0b1` FOUND in git log
- `pytest tests/domains/test_guidelines.py` 11/11 passing
- `make lint` clean (ruff check, ruff format --check, eslint, tsc)
- `alembic upgrade head → downgrade -1 → upgrade head` round-trip clean

---
*Phase: 07-guidelines-domain*
*Completed: 2026-05-22*
