---
phase: 04-portion-math
plan: 01
subsystem: database
tags: [alembic, sqlalchemy, pydantic, sqlite, fastapi, schema]

# Dependency graph
requires:
  - phase: 03
    provides: ingredient-level meal storage (MealIngredient, NutritionLog totals)
provides:
  - "nullable Float columns prepared_total_g and consumed_g on nutrition_logs"
  - "ExtractedNutrition Pydantic schema fields prepared_total_g, consumed_g, consumed_fraction"
  - "MealPatchRequest portion fields (PATCH-side input)"
  - "NutritionLogWithIngredients portion fields (read-side output)"
  - "alembic head 04a1add_portion (down_revision: a1b2c3d4e5f6)"
affects: [04-02 (LLM prompt grammar), 04-03 (enrichment + service scaling), 04-04 (frontend editor)]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Nullable schema additions with no backfill: legacy rows read NULL, treated as 100% portion downstream"
    - "Pydantic v2 declared-extras pattern: consumed_fraction declared explicitly so it survives validation"

key-files:
  created:
    - backend/alembic/versions/04a1_add_portion_columns_to_nutrition_logs.py
    - backend/tests/domains/test_nutrition_portion_schema.py
    - .planning/phases/04-portion-math/deferred-items.md
  modified:
    - backend/app/domains/nutrition/models.py
    - backend/app/domains/nutrition/schemas.py
    - backend/app/ai/schemas.py

key-decisions:
  - "Migration uses op.add_column directly (no batch_alter_table) — SQLite handles ADD COLUMN for nullable Floats natively, matching unit_conversions migration style"
  - "consumed_fraction lives on ExtractedNutrition (not just enrichment internals) so the LLM-emitted fractional cue (D-05.2) survives Pydantic v2 stripping"
  - "MealPatchRequest + NutritionLogWithIngredients are the only two schemas extended; NutritionCreate/Update/Response intentionally untouched (CONTEXT minimal-surface decision)"

patterns-established:
  - "Phase 4 portion-math substrate: any plan in waves 2–3 can read/write prepared_total_g & consumed_g without further schema changes"

requirements-completed: [SPEC-1, SPEC-2]

# Metrics
duration: ~25min
completed: 2026-05-20
---

# Phase 4 Plan 01: Portion-Math Schema Substrate Summary

**Two nullable Float columns (`prepared_total_g`, `consumed_g`) added to `nutrition_logs` plus matching Pydantic fields on `ExtractedNutrition`, `MealPatchRequest`, and `NutritionLogWithIngredients` — with `consumed_fraction` declared on the extraction schema to keep the fractional-cue path alive.**

## Performance

- **Duration:** ~25 minutes
- **Started:** 2026-05-20T04:12:00Z
- **Completed:** 2026-05-20T04:37:15Z
- **Tasks:** 5/5
- **Files modified:** 5 (3 modified + 2 created in code; +1 deferred-items doc)

## Accomplishments
- Alembic revision `04a1add_portion` applied to live SQLite (`PRAGMA table_info(nutrition_logs)` shows both columns as nullable REAL).
- ORM `NutritionLog` exposes `prepared_total_g` and `consumed_g` between `total_fiber_g` and `water_ml`, keeping totals/portion columns grouped.
- `ExtractedNutrition` carries `prepared_total_g`, `consumed_g`, AND `consumed_fraction` (per CONTEXT D-05.2 — fractional-cue path).
- `MealPatchRequest` + `NutritionLogWithIngredients` carry `prepared_total_g` and `consumed_g` (PATCH input + read output).
- 6 new pytest cases lock the contract for downstream plans.
- Whole backend test suite still passes (534 passed, 12 skipped).
- `ruff check .` + `ruff format --check .` both clean.

## Task Commits

Each task was committed atomically inside the worktree branch:

1. **Task 1: Create alembic revision adding prepared_total_g and consumed_g** — `a1f879d` (feat) — *cherry-picked into worktree from an errant `main` commit `8d73cee`; see deferred-items.md*
2. **Task 2: Add prepared_total_g and consumed_g to NutritionLog ORM** — `b5b70a1` (feat)
3. **Task 3: Extend ExtractedNutrition with portion fields** — `1460613` (feat)
4. **Task 4: Extend MealPatchRequest and NutritionLogWithIngredients with portion fields** — `0749657` (feat)
5. **Task 5: Add backend test for Pydantic round-trip and ORM columns** — `3b290a0` (test)

## Files Created/Modified

- `backend/alembic/versions/04a1_add_portion_columns_to_nutrition_logs.py` — alembic revision adding two nullable Float columns; `down_revision = 'a1b2c3d4e5f6'`. <!-- pragma: allowlist secret -->
- `backend/app/domains/nutrition/models.py` — two `Mapped[float | None]` columns on `NutritionLog`.
- `backend/app/ai/schemas.py` — three new `float | None = None` fields on `ExtractedNutrition` (`prepared_total_g`, `consumed_g`, `consumed_fraction`) with explanatory comment block.
- `backend/app/domains/nutrition/schemas.py` — portion fields added to `MealPatchRequest` and `NutritionLogWithIngredients`.
- `backend/tests/domains/test_nutrition_portion_schema.py` — 6 new tests covering Pydantic round-trip, default-None behavior, fractional-cue survival, ORM column presence, and response serialization.
- `.planning/phases/04-portion-math/deferred-items.md` — documents the errant `main` commit needing manual cleanup (see Issues Encountered).

## Decisions Made

- **Migration style: direct `op.add_column`, not `batch_alter_table`.** Mirrors `a1b2c3d4e5f6_add_unit_conversions_table.py` (the immediately preceding revision). SQLite supports `ADD COLUMN` for nullable Floats without rebuilding the table, so a batch op would add no value.
- **Field ordering on the ORM:** placed `prepared_total_g` and `consumed_g` immediately after `total_fiber_g` and before `water_ml`. Plan called this out as the right grouping; matches how the migration adds the columns positionally too (cols 20 + 21).
- **`consumed_fraction` is on the schema, not just the parsed_data dict.** Per CONTEXT D-05.2 the LLM emits this for `"had half of the salad"` style inputs. Pydantic v2 silently strips undeclared keys during `model_validate`, so we declared it as an optional float to keep the fractional-cue path alive end-to-end. Test `test_extracted_nutrition_consumed_fraction_survives_pydantic_roundtrip` is the regression guard.
- **Did NOT extend `NutritionCreate`/`NutritionUpdate`/`NutritionResponse`.** Per CONTEXT "minimal surface" decision — those serve generic CRUD, manual-create, and debug response surfaces; they are not on the portion-math hot path.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

**Errant commit on `main` during Task 1.** The first Bash invocation prefixed the absolute path of the main repo (`cd /Users/arampalli/code/misc/jarvis && ...`) before `git commit`, which landed `8d73cee feat(04-01): add alembic revision...` directly on `refs/heads/main` instead of the worktree-agent branch. Recovery:

1. Cherry-picked `8d73cee` into the worktree branch as `a1f879d` so the worktree contains the same change.
2. Did NOT self-recover by force-rewinding `refs/heads/main` — the destructive-git-prohibition forbids this.
3. Documented the cleanup needed (`git reset --hard 1f92036` on `main`) in `.planning/phases/04-portion-math/deferred-items.md`.

The orchestrator merge will replay `a1f879d` cleanly onto `main` once the user runs the documented reset (or accepts the duplicate; the cherry-pick produces a different SHA but identical tree state).

**Lessons:** Use only relative paths (or paths derived from `git rev-parse --show-toplevel` *inside* the worktree) when issuing git commands from the worktree. The cwd-drift hazard documented in the agent rules (#3097) materialized here because `cd /absolute/main/path` jumped out of the worktree silently — `[ -f .git ]` was true in the worktree but the `cd` switched to the main checkout where `.git` is a directory.

## Verification

All plan-level verification passed:

- `alembic upgrade head` exits 0; head is `04a1add_portion`.
- `sqlite3 data/jarvis.db "PRAGMA table_info(nutrition_logs)"` shows `prepared_total_g` (col 20) and `consumed_g` (col 21) as nullable REAL.
- `pytest tests/domains/test_nutrition_portion_schema.py -v` → 6 passed.
- `pytest tests/ -x` → 534 passed, 12 skipped (no regressions).
- `ruff check .` → All checks passed.
- `ruff format --check .` → 249 files already formatted.
- `grep -c "prepared_total_g" backend/app/domains/nutrition/models.py` → 1.
- `grep -c "prepared_total_g" backend/app/ai/schemas.py` → 1.
- `grep -c "consumed_fraction" backend/app/ai/schemas.py` → 1.
- `grep -c "prepared_total_g" backend/app/domains/nutrition/schemas.py` → 2.

Frontend lint (`npm run lint && npm run typecheck`) was NOT run from this worktree because no frontend files were modified and the worktree has no `node_modules`. The orchestrator/main checkout retains the lint gate via CI.

## Next Phase Readiness

Wave 2 is unblocked:
- **Plan 04-02** (LLM prompt grammar) can write `consumed_g` and `consumed_fraction` into `parsed_data` knowing the schema accepts both.
- **Plan 04-03** (enrichment + service scaling) can read/write `prepared_total_g` and `consumed_g` on `NutritionLog` and pass them via `MealPatchRequest`.
- **Plan 04-04** (frontend editor) — the read response carries both fields; frontend types layer in 04-04 itself.

No blockers from this plan. The `main`-branch errant-commit cleanup is documented in deferred-items.md and is independent of downstream plan readiness.

## Self-Check: PASSED

- `backend/alembic/versions/04a1_add_portion_columns_to_nutrition_logs.py` — FOUND
- `backend/app/domains/nutrition/models.py` (modified) — FOUND
- `backend/app/ai/schemas.py` (modified) — FOUND
- `backend/app/domains/nutrition/schemas.py` (modified) — FOUND
- `backend/tests/domains/test_nutrition_portion_schema.py` — FOUND
- Commits a1f879d, b5b70a1, 1460613, 0749657, 3b290a0 — all FOUND in `git log`.

---
*Phase: 04-portion-math*
*Completed: 2026-05-20*
