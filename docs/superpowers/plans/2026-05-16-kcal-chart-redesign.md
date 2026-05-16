# Calorie Chart Redesign — Diet + Deficit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the single confusing `KcalChart` with two charts (Diet, Deficit), switch the daily kcal target from `BMR × activity_multiplier` to `BMR × 1.2 (sedentary NEAT)`, surface workout calories as their own deficit contributor, and remove the now-orphaned `activity_level` profile field.

**Architecture:** Backend exposes two chart endpoints — `/fitness/kcal` (existing, simplified) and `/fitness/deficit` (new). The deficit endpoint computes per-day `diet_savings`, `diet_surplus`, `workout_burn` (incl. flat 100 kcal NEAT bonus on active days), `net_deficit`, plus a window-level `summary { total_kcal, fat_kg, from_diet, from_workouts }`. Frontend renames `KcalChart.tsx` → `DietChart.tsx` (simpler — no cumulative-deficit overlay) and adds `DeficitChart.tsx` for the new view. `activity_level` is dropped from the profile model, schemas, alembic, frontend types, and all test fixtures.

**Tech Stack:** Python 3 / FastAPI / SQLAlchemy 2 async / Alembic batch migrations. React 19 / TypeScript strict / Vite / Tailwind v4 `@theme` tokens. Pytest backend, Vitest + RTL frontend.

**Branch:** create one feature branch `feat/kcal-chart-redesign` for the entire plan. Commits follow each task; push at the end.

**Pre-flight:** before starting, run `make lint && make test` from repo root and confirm green. If anything is failing, fix or revert that first — this plan should land on a clean main.

---

## File Structure

### Backend

| Path | Action | Responsibility |
|------|--------|----------------|
| `backend/app/ai/tdee.py` | Modify | BMR + 1.2 NEAT baseline; drop `ACTIVITY_MULTIPLIERS`, `tdee()`, and `activity_level` parameter. |
| `backend/app/domains/profiles/models.py` | Modify | Drop `activity_level` column. |
| `backend/app/domains/profiles/schemas.py` | Modify | Drop `activity_level` from `UserProfileResponse` and `UserProfileUpdate`. |
| `backend/app/domains/profiles/service.py` | Modify | Drop `activity_level` from `REQUIRED_FOR_COMPLETE`. |
| `backend/app/domains/profiles/router.py` | Modify | Drop `activity_level` from `_serialize`. |
| `backend/app/domains/fitness/dashboard.py` | Modify | Stop passing `activity_level` to `daily_kcal_target`. |
| `backend/app/domains/fitness/charts.py` | Modify | Stop passing `activity_level`. Add `workout_burn` to each `kcal_chart` point. Add new `deficit_chart` function. |
| `backend/app/domains/fitness/router.py` | Modify | Add `GET /fitness/deficit` route. |
| `backend/alembic/versions/<new>_drop_activity_level.py` | Create | Drop `activity_level` column via `op.batch_alter_table`. |
| `backend/tests/ai/test_tdee.py` | Modify | Replace `tdee`/`ACTIVITY_MULTIPLIERS` tests with NEAT baseline assertions. |
| `backend/tests/domains/test_user_profiles.py` | Modify | Drop `activity_level` from fixtures + `is_complete` assertions. |
| `backend/tests/domains/test_fitness_dashboard.py` | Modify | Drop `activity_level` from profile fixture. |
| `backend/tests/domains/test_models_smoke.py` | Modify | Drop `activity_level` kwarg. |
| `backend/tests/domains/test_fitness_charts.py` | Create or extend | Add NEAT target test + 7 deficit-chart tests. |

### Frontend

| Path | Action | Responsibility |
|------|--------|----------------|
| `frontend/src/types/api.ts` | Modify | Drop `ActivityLevel` type and `activity_level` field; add `DeficitWindow`, `DeficitPoint`, `DeficitSeries`. |
| `frontend/src/api/fitness.ts` | Modify | Add `getDeficitSeries(window)`. |
| `frontend/src/hooks/useDeficitSeries.ts` | Create | React Query hook mirroring `useKcalSeries`. |
| `frontend/src/components/DietChart.tsx` | Create (rename from KcalChart) | Simplified chart: bars + target line, no cumulative-deficit, with title + caption per spec. |
| `frontend/src/components/KcalChart.tsx` | Delete | Replaced by `DietChart`. |
| `frontend/src/components/DeficitChart.tsx` | Create | Stacked bars + zero baseline + below-zero red bars + hero number + source breakdown. |
| `frontend/src/lib/buildDietCaption.ts` | Create | Pure function building the diet-chart caption from points. |
| `frontend/src/lib/buildDeficitSummary.ts` | Create | Pure function deriving display strings from the deficit summary. |
| `frontend/src/pages/Fitness.tsx` | Modify | Replace `<KcalChart />` with `<DietChart />` + `<DeficitChart />`. |
| `frontend/src/__tests__/components/KcalChart.test.tsx` | Delete | Replaced by `DietChart.test.tsx`. |
| `frontend/src/__tests__/components/DietChart.test.tsx` | Create | Title-by-window, caption format, missing-day rendering, empty state. |
| `frontend/src/__tests__/components/DeficitChart.test.tsx` | Create | Hero number, source breakdown chips, zero baseline, surplus bar below zero, empty state. |
| `frontend/src/__tests__/lib/buildDietCaption.test.ts` | Create | Pure tests for caption logic. |
| `frontend/src/__tests__/lib/buildDeficitSummary.test.ts` | Create | Pure tests for summary logic. |
| `frontend/src/__tests__/pages/Fitness.test.tsx` | Modify | Drop `activity_level` from mock; assert both charts render. |
| `frontend/src/__tests__/widgets/JarvisNotices.test.tsx` | Modify | Drop `activity_level` from mock. |
| `frontend/src/__tests__/lib/jarvisNotices.test.ts` | Modify | Drop `activity_level` from mock. |

---

## Phase 1 — Backend energy model + `activity_level` removal

### Task 1: Branch, baseline, and confirm green

**Files:** none

- [ ] **Step 1: Create the feature branch**

```bash
git checkout main
git pull --ff-only
git checkout -b feat/kcal-chart-redesign
```

- [ ] **Step 2: Confirm tests pass on the baseline**

Run: `make lint && make test`
Expected: all green. If anything fails, stop and fix it on main first.

---

### Task 2: Replace `tdee.py` with BMR + NEAT

**Files:**
- Modify: `backend/app/ai/tdee.py`
- Modify: `backend/tests/ai/test_tdee.py`

- [ ] **Step 1: Write the failing tests**

Replace the entire contents of `backend/tests/ai/test_tdee.py` with:

```python
from datetime import date

import pytest

from app.ai.tdee import (
    NEAT_MULTIPLIER,
    bmr_mifflin_st_jeor,
    daily_kcal_target,
)


def test_bmr_male_known():
    # 30y, 178cm, 75kg male: BMR = 10*75 + 6.25*178 - 5*30 + 5 = 1717.5
    assert bmr_mifflin_st_jeor(75.0, 178.0, 30, "male") == pytest.approx(1717.5, abs=0.5)


def test_bmr_female_known():
    # 30y, 165cm, 60kg: 10*60 + 6.25*165 - 5*30 - 161 = 1320.25
    assert bmr_mifflin_st_jeor(60.0, 165.0, 30, "female") == pytest.approx(1320.25, abs=0.5)


def test_bmr_other_average():
    male = bmr_mifflin_st_jeor(70, 170, 30, "male")
    female = bmr_mifflin_st_jeor(70, 170, 30, "female")
    assert bmr_mifflin_st_jeor(70, 170, 30, "other") == pytest.approx((male + female) / 2)


def test_neat_multiplier_is_sedentary():
    assert NEAT_MULTIPLIER == 1.2


def test_daily_target_maintenance_uses_bmr_x_neat():
    # No goal_weight: target = BMR * NEAT_MULTIPLIER
    target = daily_kcal_target(
        sex="male",
        height_cm=178,
        current_weight_kg=75,
        birth_year=1992,
        today=date(2026, 5, 15),
        goal_weight_kg=None,
    )
    age = 2026 - 1992
    expected = bmr_mifflin_st_jeor(75, 178, age, "male") * 1.2
    assert target == pytest.approx(expected, abs=1)


def test_daily_target_weight_loss_half_kg_per_week():
    # 0.5 kg/week -> 0.5 * 7700 / 7 ~= 550 daily deficit below BMR*NEAT
    target = daily_kcal_target(
        sex="male",
        height_cm=178,
        current_weight_kg=80,
        birth_year=1992,
        today=date(2026, 5, 15),
        goal_weight_kg=72,
    )
    age = 2026 - 1992
    base = bmr_mifflin_st_jeor(80, 178, age, "male") * 1.2
    assert target == pytest.approx(base - 550, abs=2)


def test_daily_target_weight_gain_half_kg_per_week():
    target = daily_kcal_target(
        sex="female",
        height_cm=165,
        current_weight_kg=55,
        birth_year=1995,
        today=date(2026, 5, 15),
        goal_weight_kg=60,
    )
    age = 2026 - 1995
    base = bmr_mifflin_st_jeor(55, 165, age, "female") * 1.2
    assert target == pytest.approx(base + 550, abs=2)


def test_daily_target_returns_none_when_profile_incomplete():
    assert (
        daily_kcal_target(
            sex=None,
            height_cm=178,
            current_weight_kg=75,
            birth_year=1992,
            today=date(2026, 5, 15),
            goal_weight_kg=None,
        )
        is None
    )


def test_daily_target_does_not_accept_activity_level_kwarg():
    # Sanity check: the parameter is gone. Passing it must raise TypeError.
    with pytest.raises(TypeError):
        daily_kcal_target(
            sex="male",
            height_cm=178,
            current_weight_kg=75,
            birth_year=1992,
            today=date(2026, 5, 15),
            goal_weight_kg=None,
            activity_level="moderate",
        )
```

- [ ] **Step 2: Run the new tests; expect collection errors / failures**

Run: `cd backend && pytest tests/ai/test_tdee.py -v`
Expected: failures because `NEAT_MULTIPLIER` doesn't exist yet, `tdee` import is removed, etc.

- [ ] **Step 3: Replace `backend/app/ai/tdee.py` with the new implementation**

Replace the entire file with:

```python
"""Mifflin-St Jeor BMR + NEAT-based daily kcal target.

Workout calories are NOT credited into the target — the target represents
the eating ceiling for a sedentary day. Logged workouts surface separately
in the deficit chart (see backend/app/domains/fitness/charts.py:deficit_chart).
"""

from datetime import date

# Sedentary NEAT multiplier — covers non-exercise activity thermogenesis only.
# Logged workouts are credited separately (see deficit chart) so adding an
# activity multiplier here would double-count them.
NEAT_MULTIPLIER = 1.2

# 7700 kcal ~= 1 kg body fat. Pace fixed at 0.5 kg/week (per spec v1).
KCAL_PER_KG_FAT = 7700
DEFAULT_PACE_KG_PER_WEEK = 0.5


def bmr_mifflin_st_jeor(weight_kg: float, height_cm: float, age_years: int, sex: str) -> float:
    if sex == "male":
        return 10 * weight_kg + 6.25 * height_cm - 5 * age_years + 5
    if sex == "female":
        return 10 * weight_kg + 6.25 * height_cm - 5 * age_years - 161
    # "other" -> average of male/female
    male = 10 * weight_kg + 6.25 * height_cm - 5 * age_years + 5
    female = 10 * weight_kg + 6.25 * height_cm - 5 * age_years - 161
    return (male + female) / 2


def daily_kcal_target(
    *,
    sex: str | None,
    height_cm: float | None,
    current_weight_kg: float | None,
    birth_year: int | None,
    today: date,
    goal_weight_kg: float | None,
) -> float | None:
    """Returns daily kcal target. None if any required field missing."""
    if not (sex and height_cm and current_weight_kg and birth_year):
        return None
    age_years = today.year - birth_year
    base = bmr_mifflin_st_jeor(current_weight_kg, height_cm, age_years, sex) * NEAT_MULTIPLIER
    if goal_weight_kg is None or abs(goal_weight_kg - current_weight_kg) < 0.1:
        return base
    daily_delta = DEFAULT_PACE_KG_PER_WEEK * KCAL_PER_KG_FAT / 7
    if goal_weight_kg < current_weight_kg:
        return base - daily_delta
    return base + daily_delta
```

- [ ] **Step 4: Run the tests; expect green**

Run: `cd backend && pytest tests/ai/test_tdee.py -v`
Expected: 8 passed. Importers of `tdee` / `ACTIVITY_MULTIPLIERS` elsewhere will now break — that's fine, we fix them in the next tasks before running the full suite.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/tdee.py backend/tests/ai/test_tdee.py
git commit -m "refactor(ai/tdee): switch to BMR x NEAT baseline, drop activity_level

Workout calories will be surfaced separately in the deficit chart, so
keeping an activity multiplier in the target would double-count them.
NEAT_MULTIPLIER = 1.2 (sedentary). The activity_level profile field
will be removed in follow-up commits."
```

---

### Task 3: Drop `activity_level` from callsites

**Files:**
- Modify: `backend/app/domains/fitness/charts.py:80-88` (callsite)
- Modify: `backend/app/domains/fitness/dashboard.py:68-76` (callsite)

- [ ] **Step 1: Update `charts.py` callsite**

In `backend/app/domains/fitness/charts.py`, replace the `daily_kcal_target(...)` call inside `kcal_chart` (around line 80–88) so it no longer passes `activity_level`:

```python
        target = daily_kcal_target(
            sex=profile.sex_at_birth,
            height_cm=profile.height_cm,
            current_weight_kg=last_weight,
            birth_year=profile.birth_year,
            today=cur,
            goal_weight_kg=goal_weight,
        )
```

- [ ] **Step 2: Update `dashboard.py` callsite**

In `backend/app/domains/fitness/dashboard.py` (around line 68–76), do the same:

```python
    target = daily_kcal_target(
        sex=profile.sex_at_birth,
        height_cm=profile.height_cm,
        current_weight_kg=today_weight.weight_kg if today_weight else None,
        birth_year=profile.birth_year,
        today=day,
        goal_weight_kg=goal_weight,
    )
```

- [ ] **Step 3: Run the full backend suite; expect failures only in tests that pass `activity_level` to `daily_kcal_target` or rely on the field**

Run: `cd backend && pytest -x`
Expected: failures in `test_user_profiles.py`, `test_fitness_dashboard.py`, `test_models_smoke.py` complaining about `activity_level`, plus any router tests that read it back. We fix these next.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/fitness/charts.py backend/app/domains/fitness/dashboard.py
git commit -m "refactor(fitness): stop passing activity_level into kcal target"
```

---

### Task 4: Drop `activity_level` from profile model + schemas + router

**Files:**
- Modify: `backend/app/domains/profiles/models.py:16`
- Modify: `backend/app/domains/profiles/schemas.py:9,22`
- Modify: `backend/app/domains/profiles/service.py:11`
- Modify: `backend/app/domains/profiles/router.py:19`

- [ ] **Step 1: Drop the column from the SQLAlchemy model**

In `backend/app/domains/profiles/models.py`, delete line 16 entirely:

```python
    activity_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
```

- [ ] **Step 2: Drop from Pydantic schemas**

In `backend/app/domains/profiles/schemas.py`, remove `activity_level: str | None` from `UserProfileResponse` (line 9) and `activity_level: str | None = None` from `UserProfileUpdate` (line 22).

Final shape of the file:

```python
from pydantic import BaseModel


class UserProfileResponse(BaseModel):
    user_id: str
    sex_at_birth: str | None
    birth_year: int | None
    height_cm: float | None
    primary_goal_id: str | None
    weekly_cheat_meals_limit: int
    weekly_cheat_workouts_limit: int
    is_complete: bool

    model_config = {"from_attributes": True}


class UserProfileUpdate(BaseModel):
    sex_at_birth: str | None = None
    birth_year: int | None = None
    height_cm: float | None = None
    primary_goal_id: str | None = None
    weekly_cheat_meals_limit: int | None = None
    weekly_cheat_workouts_limit: int | None = None
```

- [ ] **Step 3: Drop from the service-layer completeness gate**

In `backend/app/domains/profiles/service.py`, change the `REQUIRED_FOR_COMPLETE` tuple on line 11 to:

```python
REQUIRED_FOR_COMPLETE = ("sex_at_birth", "birth_year", "height_cm")
```

- [ ] **Step 4: Drop from router serializer**

In `backend/app/domains/profiles/router.py`, remove `activity_level=profile.activity_level,` from the `_serialize` builder. Final `_serialize`:

```python
def _serialize(profile) -> UserProfileResponse:
    return UserProfileResponse(
        user_id=profile.user_id,
        sex_at_birth=profile.sex_at_birth,
        birth_year=profile.birth_year,
        height_cm=profile.height_cm,
        primary_goal_id=profile.primary_goal_id,
        weekly_cheat_meals_limit=profile.weekly_cheat_meals_limit,
        weekly_cheat_workouts_limit=profile.weekly_cheat_workouts_limit,
        is_complete=is_complete(profile),
    )
```

- [ ] **Step 5: Verify no remaining backend references**

Run: `grep -rn "activity_level\|ACTIVITY_MULTIPLIERS" backend/app/`
Expected: zero results.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/profiles/
git commit -m "refactor(profiles): drop activity_level from model, schemas, service, router"
```

---

### Task 5: Update backend test fixtures and add NEAT-target dashboard test

**Files:**
- Modify: `backend/tests/domains/test_user_profiles.py:28,55,78`
- Modify: `backend/tests/domains/test_fitness_dashboard.py:41`
- Modify: `backend/tests/domains/test_models_smoke.py:29`

- [ ] **Step 1: Strip `activity_level` from `test_user_profiles.py` fixtures**

In `backend/tests/domains/test_user_profiles.py`, delete every `"activity_level": "moderate",` line (around 28, 55, 78). Also audit the file for any assertion that reads `activity_level` back from the response — if present, remove the assertion line.

- [ ] **Step 2: Strip `activity_level` from `test_fitness_dashboard.py` fixture**

In `backend/tests/domains/test_fitness_dashboard.py` line 41, remove the `"activity_level": "moderate",` line from the profile request payload.

- [ ] **Step 3: Strip `activity_level` from `test_models_smoke.py`**

In `backend/tests/domains/test_models_smoke.py` line 29, remove `activity_level="moderate",` from the `UserProfile(...)` constructor call.

- [ ] **Step 4: Run the suite; expect green except for whatever still relies on the old completeness gate**

Run: `cd backend && pytest -x`
Expected: green. If `test_user_profiles.py` has an assertion like `assert response["is_complete"] is False` based on `activity_level` being missing, that assertion's premise has changed — fix the fixture so it reflects the new completeness contract (a profile with `sex_at_birth`, `birth_year`, `height_cm` set IS now complete).

- [ ] **Step 5: Commit**

```bash
git add backend/tests/
git commit -m "test(backend): drop activity_level from profile fixtures"
```

---

### Task 6: Alembic migration to drop `activity_level` column

**Files:**
- Create: `backend/alembic/versions/<NEW_REVISION>_drop_activity_level.py`

- [ ] **Step 1: Generate the empty revision**

Run: `cd backend && alembic revision -m "drop activity_level from user_profiles"`
Expected: prints something like `Generating /Users/.../backend/alembic/versions/<hash>_drop_activity_level_from_user_profiles.py ...`. Note the new file path; use it in the next step.

- [ ] **Step 2: Fill in the upgrade and downgrade**

Replace the body of the new revision file with (preserving the `revision`, `down_revision`, `branch_labels`, `depends_on` lines that alembic generated):

```python
"""drop activity_level from user_profiles

Revision ID: <leave alembic-generated value>
Revises: <leave alembic-generated value>
Create Date: <leave alembic-generated value>

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "<leave alembic-generated value>"  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = "<leave alembic-generated value>"  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Drop the activity_level column. SQLite-safe via batch_alter_table."""
    with op.batch_alter_table("user_profiles") as batch:
        batch.drop_column("activity_level")


def downgrade() -> None:
    """Re-add the column as nullable. Original values are not restored."""
    with op.batch_alter_table("user_profiles") as batch:
        batch.add_column(sa.Column("activity_level", sa.String(length=20), nullable=True))
```

- [ ] **Step 3: Run the migration locally**

Run: `cd backend && alembic upgrade head`
Expected: clean upgrade. If it fails because earlier migrations created the column with a different declared type, inspect the original migration and match its type in the new `add_column` for the downgrade path.

- [ ] **Step 4: Run the full backend suite**

Run: `make test-backend`
Expected: green. Tests use an in-memory SQLite that's freshly built per session, so the migration runs in CI.

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/
git commit -m "feat(db): drop user_profiles.activity_level column"
```

---

### Task 7: Add `workout_burn` to `kcal_chart` points (diet endpoint enrichment, but the field stays unused by the simplified diet chart — see Phase 2 for the deficit endpoint)

> **Why this task exists:** the diet endpoint already iterates per-day. The simplified diet chart in Phase 3 doesn't use `workout_burn`, so this task is purely preparatory wiring for Phase 2's deficit endpoint, which reuses the same per-day loop. Keeping it in Phase 1 means Phase 2 only adds new code, not modifies existing.

Skip this task. Workout aggregation lives entirely inside `deficit_chart` (Phase 2) — the diet chart doesn't need it. Leaving the diet endpoint untouched on Phase 1 keeps the surface area small.

> **Action: do nothing here, just check the box.**

- [ ] **Acknowledged: skipping intentionally; deficit endpoint owns workout aggregation.**

---

## Phase 2 — Deficit endpoint

### Task 8: Build `deficit_chart` service function

**Files:**
- Modify: `backend/app/domains/fitness/charts.py`
- Create: `backend/tests/domains/test_fitness_charts.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_fitness_charts.py` with the following content. The fixtures use the same conftest pattern other domain tests use — the `client`, `auth_headers`, and `db_session` fixtures live in `backend/tests/conftest.py` and are auto-discovered. If a fixture you need has a different name, look in conftest.py before improvising.

```python
"""Tests for backend/app/domains/fitness/charts.py — deficit chart math."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.domains.fitness.charts import deficit_chart
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.goals.models import Goal
from app.domains.nutrition.models import NutritionLog
from app.domains.profiles.models import UserProfile


async def _seed_profile(db, user_id, *, target_kcal=1800):
    """Create a profile that produces a daily target of ~target_kcal under BMR*1.2."""
    # BMR for 30y / 178cm / 75kg male = 1717.5; * 1.2 = 2061. To land near 1800
    # we just don't worry about the exact value — tests assert the math
    # downstream from `target` rather than checking target itself.
    profile = UserProfile(
        user_id=user_id,
        sex_at_birth="male",
        height_cm=178.0,
        birth_year=1996,  # ~30y in 2026
    )
    db.add(profile)
    await db.flush()
    return profile


async def _seed_meal(db, user_id, day, kcal):
    log = NutritionLog(
        user_id=user_id,
        date=day,
        meal_type="lunch",
        meal_name="test meal",
        total_kcal=kcal,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    return log


async def _seed_workout(db, user_id, day, calories_burned):
    log = PhysicalFitnessLog(
        user_id=user_id,
        date=day,
        log_type="exercise",
        exercise_name="running",
        duration_minutes=30,
        calories_burned=float(calories_burned),
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    return log


@pytest.mark.asyncio
async def test_deficit_chart_savings_day_with_workout(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    yesterday = today - timedelta(days=1)
    # Yesterday: ate well under target, did a workout
    await _seed_meal(db_session, test_user.id, yesterday, kcal=1300)
    await _seed_workout(db_session, test_user.id, yesterday, calories_burned=200)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    # Saved by eating less + workout burn (incl. NEAT bonus 100 because there's input)
    assert pt["diet_savings"] > 0
    assert pt["diet_surplus"] == 0
    # workout_burn = 200 logged + 100 NEAT bonus
    assert pt["workout_burn"] == 300
    assert pt["net_deficit"] == pt["diet_savings"] + pt["workout_burn"]
    assert pt["is_empty_day"] is False


@pytest.mark.asyncio
async def test_deficit_chart_pure_surplus_day_no_workout(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    yesterday = today - timedelta(days=1)
    # Eat way over target, no workout
    await _seed_meal(db_session, test_user.id, yesterday, kcal=10_000)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    assert pt["diet_savings"] == 0
    assert pt["diet_surplus"] > 0
    assert pt["workout_burn"] == 100  # NEAT bonus only
    assert pt["net_deficit"] < 0
    assert pt["net_deficit"] == pt["workout_burn"] - pt["diet_surplus"]


@pytest.mark.asyncio
async def test_deficit_chart_surplus_day_workout_partially_offsets(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    yesterday = today - timedelta(days=1)
    # Surplus 400 (need a target ~1800 to hit this); workout 200
    await _seed_meal(db_session, test_user.id, yesterday, kcal=10_000)
    await _seed_workout(db_session, test_user.id, yesterday, calories_burned=200)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    # Surplus huge enough that workout 200 + NEAT 100 doesn't cover it
    assert pt["diet_surplus"] > pt["workout_burn"]
    assert pt["net_deficit"] < 0
    assert pt["workout_burn"] == 300


@pytest.mark.asyncio
async def test_deficit_chart_surplus_day_workout_fully_offsets(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    yesterday = today - timedelta(days=1)
    # Eat slightly over target, but enormous workout
    await _seed_meal(db_session, test_user.id, yesterday, kcal=2_000)
    await _seed_workout(db_session, test_user.id, yesterday, calories_burned=5_000)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    if pt["diet_surplus"] > 0:
        # workout fully covers the surplus -> net is positive
        assert pt["workout_burn"] > pt["diet_surplus"]
        assert pt["net_deficit"] > 0


@pytest.mark.asyncio
async def test_deficit_chart_empty_day(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    # Seed nothing for yesterday
    yesterday = today - timedelta(days=1)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    pt = next(p for p in result["points"] if p["date"] == yesterday.isoformat())

    assert pt["is_empty_day"] is True
    assert pt["diet_savings"] == 0
    assert pt["diet_surplus"] == 0
    assert pt["workout_burn"] == 0  # NEAT bonus is 0 on empty days
    # net_deficit on empty days excludes that day from the running total — value is 0.
    assert pt["net_deficit"] == 0


@pytest.mark.asyncio
async def test_deficit_chart_neat_bonus_only_on_active_days(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    active_day = today - timedelta(days=2)
    empty_day = today - timedelta(days=1)
    await _seed_meal(db_session, test_user.id, active_day, kcal=1500)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    active = next(p for p in result["points"] if p["date"] == active_day.isoformat())
    empty = next(p for p in result["points"] if p["date"] == empty_day.isoformat())

    # Active day with no logged workouts still gets a NEAT bonus
    assert active["workout_burn"] == 100
    # Empty day gets no NEAT bonus
    assert empty["workout_burn"] == 0


@pytest.mark.asyncio
async def test_deficit_chart_summary_breakdown(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    # Seed mixed days
    for offset, kcal, burn in [(1, 1500, 0), (2, 1900, 200), (3, 2200, 0)]:
        d = today - timedelta(days=offset)
        await _seed_meal(db_session, test_user.id, d, kcal=kcal)
        if burn > 0:
            await _seed_workout(db_session, test_user.id, d, calories_burned=burn)
    await db_session.flush()

    result = await deficit_chart(db_session, test_user.id, "7d", today)
    summary = result["summary"]

    # Identity: from_diet + from_workouts == total_kcal
    assert summary["from_diet"] + summary["from_workouts"] == summary["total_kcal"]


@pytest.mark.asyncio
async def test_deficit_chart_window_clamps_correctly(db_session, test_user):
    today = date(2026, 5, 15)
    await _seed_profile(db_session, test_user.id)
    # Seed a meal far in the past
    old = today - timedelta(days=30)
    await _seed_meal(db_session, test_user.id, old, kcal=1500)
    await db_session.flush()

    seven = await deficit_chart(db_session, test_user.id, "7d", today)
    thirty = await deficit_chart(db_session, test_user.id, "30d", today)

    assert len(seven["points"]) == 8  # inclusive of both endpoints, today + 7 prior
    assert len(thirty["points"]) == 31  # inclusive
```

- [ ] **Step 2: Run the new tests; expect ImportError on `deficit_chart`**

Run: `cd backend && pytest tests/domains/test_fitness_charts.py -v`
Expected: ImportError (deficit_chart not yet defined).

- [ ] **Step 3: Implement `deficit_chart` in `charts.py`**

Append the following to `backend/app/domains/fitness/charts.py` (do not remove existing functions). It mirrors `kcal_chart`'s shape but adds workout aggregation and per-day deficit math:

```python
NEAT_BONUS_KCAL = 100  # Flat bonus on any day with at least one input source.


async def deficit_chart(db: AsyncSession, user_id: str, window: str, today: date_type) -> dict:
    """Per-day deficit breakdown.

    For each day in the window, returns:
      diet_savings = max(0, target - eaten)
      diet_surplus = max(0, eaten - target)
      workout_burn = sum(calories_burned for confirmed workouts) + NEAT bonus (if any input)
      net_deficit  = diet_savings - diet_surplus + workout_burn
      is_empty_day = no meals AND no workouts for that day

    Plus a window summary:
      total_kcal     = sum(net_deficit) over non-empty days
      fat_kg         = total_kcal / 7700, or None when |total_kcal| < 1000
      from_diet      = sum(diet_savings - diet_surplus)
      from_workouts  = sum(workout_burn)
    """
    days = WINDOW_DAYS[window]
    start = today - timedelta(days=days)
    profile = await ensure_profile(db, user_id)
    goal_weight = None
    if profile.primary_goal_id:
        g = (
            await db.execute(select(Goal).where(Goal.id == profile.primary_goal_id))
        ).scalar_one_or_none()
        if g and g.target_value is not None and g.target_unit == "kg":
            goal_weight = g.target_value

    weights = await list_weights_in_range(db, user_id, start, today)
    weight_by_date = {w.date: w.weight_kg for w in weights}

    # Confirmed meals in range
    meals = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == user_id,
                    NutritionLog.date >= start,
                    NutritionLog.date <= today,
                    NutritionLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    eaten_by_date: dict[date_type, float] = {}
    for m in meals:
        eaten_by_date[m.date] = eaten_by_date.get(m.date, 0) + (m.total_kcal or 0)

    # Confirmed workouts in range
    workouts = (
        (
            await db.execute(
                select(PhysicalFitnessLog).where(
                    PhysicalFitnessLog.user_id == user_id,
                    PhysicalFitnessLog.date >= start,
                    PhysicalFitnessLog.date <= today,
                    PhysicalFitnessLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    burn_by_date: dict[date_type, float] = {}
    for w in workouts:
        if w.calories_burned:
            burn_by_date[w.date] = burn_by_date.get(w.date, 0) + w.calories_burned

    points: list[dict] = []
    total_kcal = 0
    from_diet = 0
    from_workouts = 0
    last_weight = None
    cur = start
    while cur <= today:
        if cur in weight_by_date:
            last_weight = weight_by_date[cur]
        target = daily_kcal_target(
            sex=profile.sex_at_birth,
            height_cm=profile.height_cm,
            current_weight_kg=last_weight,
            birth_year=profile.birth_year,
            today=cur,
            goal_weight_kg=goal_weight,
        )
        eaten = eaten_by_date.get(cur, 0)
        logged_burn = burn_by_date.get(cur, 0)
        is_empty_day = (cur not in eaten_by_date) and (cur not in burn_by_date)
        neat_bonus = 0 if is_empty_day else NEAT_BONUS_KCAL
        workout_burn = round(logged_burn + neat_bonus)

        if target is None or is_empty_day:
            diet_savings = 0
            diet_surplus = 0
            net = 0 if is_empty_day else 0
        else:
            diet_savings = max(0, round(target - eaten))
            diet_surplus = max(0, round(eaten - target))
            net = diet_savings - diet_surplus + workout_burn

        # Empty days don't contribute to any window total.
        if not is_empty_day:
            total_kcal += net
            from_diet += diet_savings - diet_surplus
            from_workouts += workout_burn

        points.append(
            {
                "date": cur.isoformat(),
                "diet_savings": diet_savings,
                "diet_surplus": diet_surplus,
                "workout_burn": workout_burn if not is_empty_day else 0,
                "net_deficit": net,
                "is_empty_day": is_empty_day,
            }
        )
        cur += timedelta(days=1)

    fat_kg: float | None = None
    if abs(total_kcal) >= 1000:
        fat_kg = round(total_kcal / 7700, 2)

    return {
        "window": window,
        "summary": {
            "total_kcal": total_kcal,
            "fat_kg": fat_kg,
            "from_diet": from_diet,
            "from_workouts": from_workouts,
        },
        "points": points,
    }
```

- [ ] **Step 4: Run the new tests; expect green**

Run: `cd backend && pytest tests/domains/test_fitness_charts.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/charts.py backend/tests/domains/test_fitness_charts.py
git commit -m "feat(fitness): add deficit_chart service with NEAT bonus and surplus math"
```

---

### Task 9: Wire `/fitness/deficit` route

**Files:**
- Modify: `backend/app/domains/fitness/router.py`

- [ ] **Step 1: Add the route**

In `backend/app/domains/fitness/router.py`, add after the existing `kcal_chart_route` (around line 159–165):

```python
from app.domains.fitness.charts import deficit_chart  # add to existing import line


@router.get("/deficit")
async def deficit_chart_route(
    window: str = Query("7d", pattern="^(7d|30d|90d)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await deficit_chart(db, current_user.id, window, date_type.today())
```

If `deficit_chart` is already part of the existing `from app.domains.fitness.charts import ...` line (line 12), just add the symbol there instead of a new import.

- [ ] **Step 2: Smoke-test the endpoint manually**

Run (in two terminals): `make dev-backend` and then `curl -H "Authorization: Bearer <token>" http://localhost:8000/api/fitness/deficit?window=7d`
Expected: JSON with `window`, `summary`, `points`. Skip if local dev isn't set up — the test in Step 3 covers correctness.

- [ ] **Step 3: Add a smoke test for the new route**

Add to `backend/tests/domains/test_fitness_charts.py`:

```python
@pytest.mark.asyncio
async def test_deficit_route_smoke(client, auth_headers):
    response = await client.get("/api/fitness/deficit?window=7d", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["window"] == "7d"
    assert "summary" in body and "points" in body
    assert {"total_kcal", "fat_kg", "from_diet", "from_workouts"} <= set(body["summary"])
```

If the project's auth fixture is named differently (check `backend/tests/conftest.py`), use that name.

- [ ] **Step 4: Run; expect green**

Run: `cd backend && pytest tests/domains/test_fitness_charts.py::test_deficit_route_smoke -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/router.py backend/tests/domains/test_fitness_charts.py
git commit -m "feat(fitness): expose GET /fitness/deficit"
```

---

## Phase 3 — Frontend

### Task 10: Frontend types — drop `ActivityLevel`, add deficit types

**Files:**
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Remove the `ActivityLevel` type alias and the field**

In `frontend/src/types/api.ts`:
- Delete the `ActivityLevel` type alias (lines 392–397).
- Remove the `activity_level: ActivityLevel | null;` line from `UserProfile` (line 404).

- [ ] **Step 2: Add the deficit types**

Append (the existing file has `KcalWindow`/`KcalSeries` blocks around line 264–275 — put the new ones near them for cohabitation):

```ts
export type DeficitWindow = "7d" | "30d" | "90d";

export interface DeficitPoint {
  date: string;
  diet_savings: number;
  diet_surplus: number;
  workout_burn: number;
  net_deficit: number;
  is_empty_day: boolean;
}

export interface DeficitSummary {
  total_kcal: number;
  fat_kg: number | null;
  from_diet: number;
  from_workouts: number;
}

export interface DeficitSeries {
  window: DeficitWindow;
  summary: DeficitSummary;
  points: DeficitPoint[];
}
```

- [ ] **Step 3: Confirm the typecheck shows the dependents we need to fix**

Run: `cd frontend && npx tsc --noEmit`
Expected: errors in the test fixtures (`Fitness.test.tsx`, `JarvisNotices.test.tsx`, `jarvisNotices.test.ts`) about the `activity_level` property not existing on `UserProfile`. Those are fixed in Task 11.

- [ ] **Step 4: Commit (allow temporary type errors in tests; they're fixed next task)**

```bash
git add frontend/src/types/api.ts
git commit -m "refactor(types): drop ActivityLevel, add DeficitSeries types"
```

---

### Task 11: Strip `activity_level` from frontend test fixtures

**Files:**
- Modify: `frontend/src/__tests__/pages/Fitness.test.tsx:24`
- Modify: `frontend/src/__tests__/widgets/JarvisNotices.test.tsx:18`
- Modify: `frontend/src/__tests__/lib/jarvisNotices.test.ts:35`

- [ ] **Step 1: Remove `activity_level: "moderate",` from each file**

Three single-line deletions.

- [ ] **Step 2: Verify**

Run: `grep -rn "activity_level\|ActivityLevel" frontend/src/`
Expected: zero results.

- [ ] **Step 3: Run typecheck and tests**

Run: `cd frontend && npx tsc --noEmit && npm test -- --run`
Expected: green.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/__tests__/
git commit -m "test(frontend): drop activity_level from profile fixtures"
```

---

### Task 12: Add deficit API client + hook

**Files:**
- Modify: `frontend/src/api/fitness.ts`
- Create: `frontend/src/hooks/useDeficitSeries.ts`

- [ ] **Step 1: Add the API method**

In `frontend/src/api/fitness.ts`:

Add `DeficitSeries`, `DeficitWindow` to the existing type import block at the top.

After the `getKcalSeries` function (line 35–38), add:

```ts
export async function getDeficitSeries(window: DeficitWindow): Promise<DeficitSeries> {
  const res = await api.get<DeficitSeries>("/fitness/deficit", { params: { window } });
  return res.data;
}
```

- [ ] **Step 2: Add the React Query hook**

Create `frontend/src/hooks/useDeficitSeries.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { getDeficitSeries } from "../api/fitness";
import type { DeficitWindow } from "../types/api";

export function useDeficitSeries(window: DeficitWindow) {
  return useQuery({
    queryKey: ["fitness", "deficit", window],
    queryFn: () => getDeficitSeries(window),
    staleTime: 60_000,
  });
}
```

- [ ] **Step 3: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: green.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/api/fitness.ts frontend/src/hooks/useDeficitSeries.ts
git commit -m "feat(fitness): add getDeficitSeries client + useDeficitSeries hook"
```

---

### Task 13: Diet caption helper (pure function + unit tests)

**Files:**
- Create: `frontend/src/lib/buildDietCaption.ts`
- Create: `frontend/src/__tests__/lib/buildDietCaption.test.ts`

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/__tests__/lib/buildDietCaption.test.ts`:

```ts
import { describe, expect, it } from "vitest";
import { buildDietCaption } from "../../lib/buildDietCaption";
import type { KcalPoint } from "../../types/api";

function pt(date: string, kcal: number, target: number | null): KcalPoint {
  return { date, kcal, target, deficit_day: null, deficit_cum: 0 };
}

describe("buildDietCaption", () => {
  it("reports the running under-target sum across the window", () => {
    const points = [
      pt("2026-05-09", 1500, 2000),
      pt("2026-05-10", 1700, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.text).toMatch(/under target by 800 kcal/i);
  });

  it("reports over-target when the running sum is negative", () => {
    const points = [
      pt("2026-05-09", 2400, 2000),
      pt("2026-05-10", 2200, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.text).toMatch(/over target by 600 kcal/i);
  });

  it("appends the worst-day aside when any single day crossed the target", () => {
    const points = [
      pt("2026-05-09", 1500, 2000),
      pt("2026-05-10", 2400, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.aside).toMatch(/Sun went over by 400/i);
  });

  it("omits the aside when no day crossed the target", () => {
    const points = [
      pt("2026-05-09", 1500, 2000),
      pt("2026-05-10", 1700, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.aside).toBe("");
  });

  it("returns the empty caption when no points", () => {
    const c = buildDietCaption([]);
    expect(c.empty).toBe(true);
    expect(c.text).toMatch(/Calories show up here once you log a meal/i);
  });

  it("returns the empty caption when all points have kcal=0", () => {
    const points = [pt("2026-05-09", 0, 2000), pt("2026-05-10", 0, 2000)];
    const c = buildDietCaption(points);
    expect(c.empty).toBe(true);
  });
});
```

- [ ] **Step 2: Run; expect failures**

Run: `cd frontend && npm test -- --run buildDietCaption`
Expected: import error.

- [ ] **Step 3: Implement**

Create `frontend/src/lib/buildDietCaption.ts`:

```ts
import type { KcalPoint } from "../types/api";

const SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export interface DietCaption {
  text: string;
  aside: string;
  empty: boolean;
}

export function buildDietCaption(points: KcalPoint[]): DietCaption {
  const pointsWithLog = points.filter((p) => p.kcal > 0);
  if (pointsWithLog.length === 0) {
    return {
      text: "Calories show up here once you log a meal.",
      aside: "",
      empty: true,
    };
  }

  let runningDelta = 0;
  let worst: { date: string; over: number } | null = null;
  for (const p of pointsWithLog) {
    if (p.target === null) continue;
    const delta = p.target - p.kcal;
    runningDelta += delta;
    if (delta < 0) {
      const over = -delta;
      if (worst === null || over > worst.over) {
        worst = { date: p.date, over };
      }
    }
  }

  const direction = runningDelta >= 0 ? "under" : "over";
  const magnitude = Math.abs(Math.round(runningDelta));
  const text = `Ate ${magnitude.toLocaleString()} kcal ${direction} target across the week`;

  let aside = "";
  if (worst) {
    const day = SHORT_DAYS[new Date(worst.date).getUTCDay()];
    aside = `(${day} went over by ${Math.round(worst.over)})`;
  }

  return { text, aside, empty: false };
}
```

- [ ] **Step 4: Run; expect green**

Run: `cd frontend && npm test -- --run buildDietCaption`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/buildDietCaption.ts frontend/src/__tests__/lib/buildDietCaption.test.ts
git commit -m "feat(diet): pure caption builder with worst-day aside"
```

---

### Task 14: Deficit summary helper (pure function + unit tests)

**Files:**
- Create: `frontend/src/lib/buildDeficitSummary.ts`
- Create: `frontend/src/__tests__/lib/buildDeficitSummary.test.ts`

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/__tests__/lib/buildDeficitSummary.test.ts`:

```ts
import { describe, expect, it } from "vitest";
import { buildDeficitSummary } from "../../lib/buildDeficitSummary";
import type { DeficitSummary } from "../../types/api";

function summary(over: Partial<DeficitSummary> = {}): DeficitSummary {
  return { total_kcal: 0, fat_kg: null, from_diet: 0, from_workouts: 0, ...over };
}

describe("buildDeficitSummary", () => {
  it("formats positive deficit as 'kcal saved'", () => {
    const r = buildDeficitSummary(summary({ total_kcal: 1210, fat_kg: 0.16 }));
    expect(r.hero).toBe("1,210");
    expect(r.subtitle).toMatch(/kcal saved/i);
    expect(r.subtitle).toMatch(/0\.16 kg of fat/);
  });

  it("formats negative deficit as 'kcal over'", () => {
    const r = buildDeficitSummary(summary({ total_kcal: -300, fat_kg: null }));
    expect(r.hero).toBe("300");
    expect(r.subtitle).toMatch(/over your weekly budget/i);
    expect(r.subtitle).not.toMatch(/kg of fat/);
  });

  it("omits 'kg of fat' clause when fat_kg is null", () => {
    const r = buildDeficitSummary(summary({ total_kcal: 400 }));
    expect(r.subtitle).not.toMatch(/kg of fat/);
  });

  it("formats source breakdown chips", () => {
    const r = buildDeficitSummary(
      summary({ from_diet: 540, from_workouts: 670 }),
    );
    expect(r.fromDiet).toBe("540 from eating less");
    expect(r.fromWorkouts).toBe("670 from workouts");
  });

  it("flags empty when nothing logged", () => {
    const r = buildDeficitSummary(summary());
    expect(r.empty).toBe(true);
  });
});
```

- [ ] **Step 2: Run; expect failures**

Run: `cd frontend && npm test -- --run buildDeficitSummary`
Expected: import error.

- [ ] **Step 3: Implement**

Create `frontend/src/lib/buildDeficitSummary.ts`:

```ts
import type { DeficitSummary } from "../types/api";

export interface DeficitDisplay {
  hero: string;
  subtitle: string;
  fromDiet: string;
  fromWorkouts: string;
  empty: boolean;
}

export function buildDeficitSummary(s: DeficitSummary): DeficitDisplay {
  const empty = s.total_kcal === 0 && s.from_diet === 0 && s.from_workouts === 0;
  const magnitude = Math.abs(Math.round(s.total_kcal));
  const direction = s.total_kcal >= 0 ? "saved" : "over";

  let subtitle = "";
  if (direction === "saved") {
    subtitle = `kcal saved`;
    if (s.fat_kg !== null) subtitle += ` · ≈ ${s.fat_kg.toFixed(2)} kg of fat`;
  } else {
    subtitle = `kcal over your weekly budget`;
  }

  return {
    hero: magnitude.toLocaleString(),
    subtitle,
    fromDiet: `${Math.round(s.from_diet).toLocaleString()} from eating less`,
    fromWorkouts: `${Math.round(s.from_workouts).toLocaleString()} from workouts`,
    empty,
  };
}
```

- [ ] **Step 4: Run; expect green**

Run: `cd frontend && npm test -- --run buildDeficitSummary`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/buildDeficitSummary.ts frontend/src/__tests__/lib/buildDeficitSummary.test.ts
git commit -m "feat(deficit): pure summary builder for hero number and chips"
```

---

### Task 15: `DietChart` component (replaces `KcalChart`)

**Files:**
- Create: `frontend/src/components/DietChart.tsx`
- Create: `frontend/src/__tests__/components/DietChart.test.tsx`
- Delete: `frontend/src/components/KcalChart.tsx`
- Delete: `frontend/src/__tests__/components/KcalChart.test.tsx`

- [ ] **Step 1: Write the failing component test**

Create `frontend/src/__tests__/components/DietChart.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getKcalSeries: vi.fn(async () => ({
    window: "7d",
    points: [
      { date: "2026-05-09", kcal: 0,    target: 1800, deficit_day: 1800, deficit_cum: 1800 },
      { date: "2026-05-10", kcal: 1500, target: 1800, deficit_day: 300,  deficit_cum: 2100 },
      { date: "2026-05-11", kcal: 2400, target: 1800, deficit_day: -600, deficit_cum: 1500 },
    ],
  })),
}));

import { DietChart } from "../../components/DietChart";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("DietChart", () => {
  it("renders title, caption, bars, target line, and missing-day flag", async () => {
    render(wrap(<DietChart />));
    expect(await screen.findByText(/Eaten vs target this week/i)).toBeInTheDocument();
    expect(await screen.findByText(/Ate \d+ kcal (under|over) target across the week/i)).toBeInTheDocument();
    expect(screen.getByTestId("kcal-bars")).toBeInTheDocument();
    expect(screen.getByTestId("kcal-target-line")).toBeInTheDocument();
    expect(document.querySelectorAll('[data-missing="true"]').length).toBe(1);
    // No deficit-cum line in the redesigned chart
    expect(screen.queryByTestId("kcal-deficit-cum")).not.toBeInTheDocument();
  });

  it("renders empty caption when no points", async () => {
    const { getKcalSeries } = await import("../../api/fitness");
    (getKcalSeries as unknown as { mockResolvedValueOnce: (v: unknown) => void })
      .mockResolvedValueOnce({ window: "7d", points: [] });
    render(wrap(<DietChart />));
    expect(await screen.findByText(/Calories show up here once you log a meal/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Implement the component**

Create `frontend/src/components/DietChart.tsx`:

```tsx
import { useState } from "react";
import { useKcalSeries } from "../hooks/useKcalSeries";
import { buildDietCaption } from "../lib/buildDietCaption";
import type { KcalWindow } from "../types/api";

const WINDOWS: KcalWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 200;
const PT = 24;
const PB = 28;
const PL = 36;
const PR = 8;

const TITLES: Record<KcalWindow, string> = {
  "7d": "Eaten vs target this week",
  "30d": "Eaten vs target last 30 days",
  "90d": "Eaten vs target last 90 days",
};

export function DietChart() {
  const [window, setWindow] = useState<KcalWindow>("7d");
  const { data } = useKcalSeries(window);
  const points = data?.points ?? [];
  const caption = buildDietCaption(points);

  // Use the first point's target as the line value (target is constant within a window).
  const target = points.find((p) => p.target !== null)?.target ?? 0;
  const yMax = Math.max(target * 1.34, ...points.map((p) => p.kcal), 1);
  const yFor = (v: number) => PT + (H - PT - PB) * (1 - v / yMax);
  const plotW = W - PL - PR;
  const xFor = (i: number) =>
    PL + plotW * ((i + 0.5) / Math.max(points.length, 1));
  const barW = points.length > 0 ? (plotW / points.length) * 0.55 : 0;
  const targetY = yFor(target);

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Diet</h2>
        <div className="flex gap-1 text-xs">
          {WINDOWS.map((w) => (
            <button
              key={w}
              onClick={() => setWindow(w)}
              className={
                window === w
                  ? "text-text-primary"
                  : "text-text-dim hover:text-text-secondary"
              }
            >
              {w}
            </button>
          ))}
        </div>
      </header>

      <h3 className="font-serif text-2xl text-text-primary mb-1">
        {TITLES[window]}
      </h3>
      <p className="font-serif italic text-sm text-text-muted mb-3">
        {caption.empty ? (
          caption.text
        ) : (
          <>
            <span className="not-italic font-medium text-text-secondary">
              {caption.text}
            </span>
            {caption.aside && (
              <span className="text-text-dim"> {caption.aside}</span>
            )}
          </>
        )}
      </p>

      {!caption.empty && points.length > 0 && (
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-48">
          <g data-testid="kcal-bars">
            {points.map((p, i) => {
              const x = xFor(i) - barW / 2;
              const missing = p.kcal === 0;
              const bh = missing ? (H - PT - PB) * 0.1 : (H - PB) - yFor(p.kcal);
              const by = missing ? H - PB - bh : yFor(p.kcal);
              return (
                <rect
                  key={p.date}
                  x={x}
                  y={by}
                  width={barW}
                  height={Math.max(2, bh)}
                  rx={2}
                  data-missing={missing ? "true" : "false"}
                  className={
                    missing
                      ? "fill-bg-chip stroke-border-default"
                      : "fill-text-secondary"
                  }
                  strokeDasharray={missing ? "2 2" : undefined}
                />
              );
            })}
          </g>
          {target > 0 && (
            <>
              <line
                data-testid="kcal-target-line"
                x1={PL}
                x2={W - PR}
                y1={targetY}
                y2={targetY}
                stroke="currentColor"
                strokeDasharray="4 3"
                strokeWidth={1.5}
                className="text-accent-gold"
              />
              <text
                x={PL + 4}
                y={targetY - 4}
                className="fill-accent-gold text-[10px] font-medium"
              >
                target · {Math.round(target).toLocaleString()}
              </text>
            </>
          )}
        </svg>
      )}
    </section>
  );
}
```

- [ ] **Step 3: Run the test; expect green**

Run: `cd frontend && npm test -- --run DietChart`
Expected: 2 passed.

- [ ] **Step 4: Delete the old component and its test**

```bash
rm frontend/src/components/KcalChart.tsx frontend/src/__tests__/components/KcalChart.test.tsx
```

- [ ] **Step 5: Commit (the deletions; Fitness.tsx still imports KcalChart, so the typecheck is broken until Task 17 — that's intentional and atomic with the wiring task)**

```bash
git add frontend/src/components/DietChart.tsx \
        frontend/src/__tests__/components/DietChart.test.tsx \
        frontend/src/components/KcalChart.tsx \
        frontend/src/__tests__/components/KcalChart.test.tsx
git commit -m "refactor(fitness): rename KcalChart -> DietChart, drop deficit-cum overlay"
```

> Note: `git add` of a deleted path stages the deletion. If your shell errors, use `git rm` instead.

---

### Task 16: `DeficitChart` component

**Files:**
- Create: `frontend/src/components/DeficitChart.tsx`
- Create: `frontend/src/__tests__/components/DeficitChart.test.tsx`

- [ ] **Step 1: Write the failing component test**

Create `frontend/src/__tests__/components/DeficitChart.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getDeficitSeries: vi.fn(async () => ({
    window: "7d",
    summary: { total_kcal: 1210, fat_kg: 0.16, from_diet: 540, from_workouts: 670 },
    points: [
      { date: "2026-05-09", diet_savings: 0,   diet_surplus: 0,   workout_burn: 0,   net_deficit: 0,    is_empty_day: true  },
      { date: "2026-05-10", diet_savings: 300, diet_surplus: 0,   workout_burn: 100, net_deficit: 400,  is_empty_day: false },
      { date: "2026-05-11", diet_savings: 0,   diet_surplus: 600, workout_burn: 100, net_deficit: -500, is_empty_day: false },
    ],
  })),
}));

import { DeficitChart } from "../../components/DeficitChart";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("DeficitChart", () => {
  it("renders hero number and source breakdown chips", async () => {
    render(wrap(<DeficitChart />));
    expect(await screen.findByText("1,210")).toBeInTheDocument();
    expect(screen.getByText(/540 from eating less/)).toBeInTheDocument();
    expect(screen.getByText(/670 from workouts/)).toBeInTheDocument();
    expect(screen.getByText(/0\.16 kg of fat/)).toBeInTheDocument();
  });

  it("renders zero baseline, savings stack, and below-zero red bar", async () => {
    render(wrap(<DeficitChart />));
    await screen.findByTestId("deficit-zero-line");
    expect(screen.getByTestId("deficit-savings-bars")).toBeInTheDocument();
    expect(screen.getByTestId("deficit-workout-bars")).toBeInTheDocument();
    const surplus = screen.getByTestId("deficit-surplus-bars");
    expect(surplus.querySelector("rect")).toBeTruthy();
    // Surplus bar uses accent-red fill class
    expect(surplus.querySelector('rect[data-surplus="true"]')).toBeTruthy();
  });

  it("renders empty caption when summary is empty", async () => {
    const { getDeficitSeries } = await import("../../api/fitness");
    (getDeficitSeries as unknown as { mockResolvedValueOnce: (v: unknown) => void })
      .mockResolvedValueOnce({
        window: "7d",
        summary: { total_kcal: 0, fat_kg: null, from_diet: 0, from_workouts: 0 },
        points: [],
      });
    render(wrap(<DeficitChart />));
    expect(
      await screen.findByText(/Your deficit shows up here once you start logging/i),
    ).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Implement the component**

Create `frontend/src/components/DeficitChart.tsx`:

```tsx
import { useState } from "react";
import { useDeficitSeries } from "../hooks/useDeficitSeries";
import { buildDeficitSummary } from "../lib/buildDeficitSummary";
import type { DeficitWindow } from "../types/api";

const WINDOWS: DeficitWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 240;
const PT = 16;
const PB = 28;
const PL = 36;
const PR = 8;

const TITLES: Record<DeficitWindow, string> = {
  "7d": "Deficit this week",
  "30d": "Deficit last 30 days",
  "90d": "Deficit last 90 days",
};

const MIN_BELOW = 200;

export function DeficitChart() {
  const [window, setWindow] = useState<DeficitWindow>("7d");
  const { data } = useDeficitSeries(window);
  const points = data?.points ?? [];
  const summary = data?.summary ?? {
    total_kcal: 0,
    fat_kg: null,
    from_diet: 0,
    from_workouts: 0,
  };
  const display = buildDeficitSummary(summary);

  // Vertical scale: top = max savings stack; bottom = max surplus (clamped MIN_BELOW)
  const yMaxAbove = Math.max(
    1,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_savings + p.workout_burn),
    ),
  );
  const yMaxBelow = Math.max(
    MIN_BELOW,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_surplus - p.workout_burn),
    ),
  );
  const totalScale = yMaxAbove + yMaxBelow;
  const plotH = H - PT - PB;
  const zeroY = PT + plotH * (yMaxAbove / totalScale);
  const yForAbove = (v: number) => zeroY - (v / yMaxAbove) * (plotH * (yMaxAbove / totalScale));
  const yForBelow = (v: number) => zeroY + (v / yMaxBelow) * (plotH * (yMaxBelow / totalScale));

  const plotW = W - PL - PR;
  const xFor = (i: number) =>
    PL + plotW * ((i + 0.5) / Math.max(points.length, 1));
  const barW = points.length > 0 ? (plotW / points.length) * 0.55 : 0;

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Deficit</h2>
        <div className="flex gap-1 text-xs">
          {WINDOWS.map((w) => (
            <button
              key={w}
              onClick={() => setWindow(w)}
              className={
                window === w
                  ? "text-text-primary"
                  : "text-text-dim hover:text-text-secondary"
              }
            >
              {w}
            </button>
          ))}
        </div>
      </header>

      <h3 className="font-serif text-2xl text-text-primary mb-1">
        {TITLES[window]}
      </h3>

      {display.empty ? (
        <p className="font-serif italic text-sm text-text-muted py-6">
          Your deficit shows up here once you start logging meals or workouts.
        </p>
      ) : (
        <>
          <div className="flex items-baseline gap-3 mb-2">
            <span className="font-serif text-4xl font-semibold text-text-primary">
              {display.hero}
            </span>
            <span className="font-serif italic text-sm text-text-muted">
              {display.subtitle}
            </span>
          </div>
          <div className="flex gap-5 text-xs text-text-muted mb-3">
            <span className="flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 bg-text-secondary rounded-sm" />
              {display.fromDiet}
            </span>
            <span className="flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 bg-accent-gold rounded-sm" />
              {display.fromWorkouts}
            </span>
          </div>

          <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56">
            {/* Above-zero: savings (dark, near baseline) + workout burn (gold, on top) */}
            <g data-testid="deficit-savings-bars">
              {points.map((p, i) => {
                if (p.is_empty_day || p.diet_savings <= 0) return null;
                const h = zeroY - yForAbove(p.diet_savings);
                return (
                  <rect
                    key={p.date}
                    x={xFor(i) - barW / 2}
                    y={zeroY - h}
                    width={barW}
                    height={Math.max(1, h)}
                    rx={2}
                    className="fill-text-secondary"
                  />
                );
              })}
            </g>
            <g data-testid="deficit-workout-bars">
              {points.map((p, i) => {
                if (p.is_empty_day) return null;
                const effective = Math.max(0, p.workout_burn - p.diet_surplus);
                if (effective <= 0) return null;
                const baseTop = zeroY - (zeroY - yForAbove(p.diet_savings));
                const h = (effective / yMaxAbove) * (plotH * (yMaxAbove / totalScale));
                return (
                  <rect
                    key={p.date}
                    x={xFor(i) - barW / 2}
                    y={baseTop - h}
                    width={barW}
                    height={Math.max(1, h)}
                    rx={2}
                    className="fill-accent-gold"
                  />
                );
              })}
            </g>

            {/* Below-zero red surplus bars */}
            <g data-testid="deficit-surplus-bars">
              {points.map((p, i) => {
                if (p.is_empty_day) return null;
                const surplusOver = Math.max(0, p.diet_surplus - p.workout_burn);
                if (surplusOver <= 0) return null;
                const h = yForBelow(surplusOver) - zeroY;
                return (
                  <rect
                    key={p.date}
                    data-surplus="true"
                    x={xFor(i) - barW / 2}
                    y={zeroY}
                    width={barW}
                    height={Math.max(1, h)}
                    rx={2}
                    className="fill-accent-red opacity-85"
                  />
                );
              })}
            </g>

            {/* Empty-day chips on the zero line */}
            <g>
              {points.map((p, i) => {
                if (!p.is_empty_day) return null;
                return (
                  <rect
                    key={p.date}
                    x={xFor(i) - barW / 2}
                    y={zeroY - 8}
                    width={barW}
                    height={16}
                    rx={2}
                    className="fill-bg-chip stroke-border-default"
                    strokeDasharray="2 2"
                  />
                );
              })}
            </g>

            {/* Zero baseline */}
            <line
              data-testid="deficit-zero-line"
              x1={PL}
              x2={W - PR}
              y1={zeroY}
              y2={zeroY}
              stroke="currentColor"
              strokeWidth={1}
              className="text-text-secondary"
            />
          </svg>
        </>
      )}
    </section>
  );
}
```

- [ ] **Step 3: Run the test; expect green**

Run: `cd frontend && npm test -- --run DeficitChart`
Expected: 3 passed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/DeficitChart.tsx \
        frontend/src/__tests__/components/DeficitChart.test.tsx
git commit -m "feat(fitness): add DeficitChart with savings/workout stacks and red surplus bars"
```

---

### Task 17: Wire `Fitness.tsx` to render both charts

**Files:**
- Modify: `frontend/src/pages/Fitness.tsx`

- [ ] **Step 1: Replace the import and the JSX**

In `frontend/src/pages/Fitness.tsx`:

Change the import:
```ts
import { KcalChart } from "../components/KcalChart";
```
to:
```ts
import { DietChart } from "../components/DietChart";
import { DeficitChart } from "../components/DeficitChart";
```

In the JSX (currently `<KcalChart />` between `<WeightChart />` and `<WorkoutHeatmap />`), replace the single line with:
```tsx
<DietChart />
<DeficitChart />
```

- [ ] **Step 2: Run the page-level test**

Run: `cd frontend && npm test -- --run Fitness`
Expected: green. The existing `Fitness.test.tsx` mocks `getKcalSeries`; it'll need to also mock `getDeficitSeries` if the page test exercises the deficit hook. If the test failures are about missing mocks, add a `getDeficitSeries` mock to the `vi.mock("../../api/fitness", ...)` block in `Fitness.test.tsx` returning an empty `{ window: "7d", summary: { total_kcal: 0, fat_kg: null, from_diet: 0, from_workouts: 0 }, points: [] }`.

- [ ] **Step 3: Run the full frontend suite**

Run: `cd frontend && npm test -- --run`
Expected: green.

- [ ] **Step 4: Manual smoke**

Start the dev server: `make dev`
Open `http://localhost:5173/fitness` and verify (a) the Diet chart renders with the new title and caption, (b) the Deficit chart renders below it with the hero number and source-breakdown chips, (c) bar visuals look like the Paper artboard. If you have no logged data yet, log a meal and a workout via the capture box to populate the charts.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/Fitness.tsx frontend/src/__tests__/pages/Fitness.test.tsx
git commit -m "feat(fitness): render DietChart + DeficitChart on Fitness page"
```

---

## Phase 4 — Verification

### Task 18: End-to-end verification

**Files:** none

- [ ] **Step 1: Confirm there are no remaining `activity_level` references**

Run: `grep -rn "activity_level\|ActivityLevel\|ACTIVITY_MULTIPLIERS" backend/app backend/tests frontend/src`
Expected: zero results. (Hits inside `backend/alembic/versions/` are fine — those are the historical create + new drop migrations.)

- [ ] **Step 2: Run the full lint + test suite**

Run: `make lint && make test`
Expected: green.

- [ ] **Step 3: Verify the alembic chain is consistent**

Run: `cd backend && alembic upgrade head && alembic check`
Expected: clean.

- [ ] **Step 4: Open the deployed-style preview**

Run: `make build` (or whatever the local production-equivalent build is) and skim the Fitness page. Check that the production bundle includes both new components.

- [ ] **Step 5: Final commit (only if Step 2 found anything to fix; otherwise skip)**

If lint or tests surfaced anything during Step 2, fix and commit per the same conventions used above. Otherwise this is purely a verification gate.

- [ ] **Step 6: Push the branch and open the PR**

```bash
git push -u origin feat/kcal-chart-redesign
gh pr create --title "Diet + Deficit charts; switch target to BMR x NEAT" --body "$(cat <<'EOF'
## Summary
- Replaces the single confusing KcalChart with two charts: **Diet** (eaten vs target) and **Deficit** (per-day savings + workout burn, with surplus days dipping below zero).
- Switches the daily kcal target from `BMR × activity_multiplier` to `BMR × 1.2` (sedentary NEAT). Workout calories are now credited only in the Deficit chart, removing the previous double-counting risk.
- Adds a flat 100-kcal NEAT bonus to any day with at least one logged input source.
- Removes the now-orphaned `activity_level` profile field across model, schemas, service, router, alembic, types, and all test fixtures.

Spec: `docs/superpowers/specs/2026-05-16-kcal-chart-redesign-design.md`
Visual reference: Paper artboard "17 · Fitness · Diet + Deficit (committed)".

## Test plan
- [ ] `make lint && make test` is green
- [ ] `grep -rn "activity_level" backend/app backend/tests frontend/src` returns nothing
- [ ] `/fitness` page renders both charts on the deployed preview
- [ ] Manual: log a meal under target; deficit hero number includes those kcal in `from_diet`
- [ ] Manual: log a workout; deficit hero includes `calories_burned + 100 NEAT` in `from_workouts`
- [ ] Manual: log a meal that exceeds target without a workout; the deficit chart shows a red bar below zero for that day
EOF
)"
```

---

## Self-Review

**1. Spec coverage:** Walked the spec section by section.
- §4.1 BMR + NEAT — Task 2.
- §4.2 Earned-kcal source — Task 8 (`PhysicalFitnessLog.calories_burned`).
- §4.3 Per-day formula — Task 8.
- §4.4 No migration — captured in Phase 1 by the absence of any banner/migration task.
- §6 Diet chart — Tasks 13 (caption), 15 (component).
- §6.3 Empty state — Task 13 unit test + Task 15 component test cover it.
- §7 Deficit chart — Tasks 14 (summary helper), 16 (component).
- §7.3 NEAT bonus — Task 8 (constant `NEAT_BONUS_KCAL = 100` + tests).
- §8 Backend — Tasks 2, 3, 4, 6, 8, 9.
- §8.4 `activity_level` removal — Tasks 3, 4, 6, 10, 11.
- §9 Frontend — Tasks 10, 12, 15, 16, 17.
- §10 Tests — every implementation task pairs a TDD test step.
- §11 Acceptance criteria — Task 17 step 4 manual smoke + Task 18.

**2. Placeholder scan:** Searched for "TBD", "TODO", "implement later", "similar to", "appropriate" — none in the plan body.

**3. Type consistency:**
- `daily_kcal_target` signature is `(*, sex, height_cm, current_weight_kg, birth_year, today, goal_weight_kg)` — used identically in Task 2 (definition) and Task 3 (callsite updates).
- `DeficitPoint` shape `{ date, diet_savings, diet_surplus, workout_burn, net_deficit, is_empty_day }` is consistent in: backend `deficit_chart` (Task 8), frontend `DeficitPoint` interface (Task 10), test fixtures (Task 16).
- `DeficitSummary` shape `{ total_kcal, fat_kg, from_diet, from_workouts }` matches between backend, types, helper, and tests.
- `buildDietCaption` returns `{ text, aside, empty }` — used identically in test (Task 13) and component (Task 15).
- `buildDeficitSummary` returns `{ hero, subtitle, fromDiet, fromWorkouts, empty }` — used identically in test (Task 14) and component (Task 16).
- Test data-testids: `kcal-bars`, `kcal-target-line`, `deficit-zero-line`, `deficit-savings-bars`, `deficit-workout-bars`, `deficit-surplus-bars` — unique and used in matching test/component pairs.

No drift found.
