# Deficit Tracking Completeness — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A day counts toward the deficit summary only when breakfast, lunch, and dinner are each either logged or explicitly skipped.

**Architecture:** Add an `is_skipped` boolean to `nutrition_logs` so a "skip" is just a zero-kcal nutrition log row with the relevant `meal_type`. The deficit chart and the dashboard's deficit-today flip to "no data" for any day missing one of the three main meals. Skips can be created via a new `POST /api/nutrition/skips` endpoint (called by the UI) or via a new `meal_skip` AI extraction (Telegram). The day's meal list grows "missing slot" rows that offer **+ Log** / **Skip** buttons.

**Tech Stack:** Python/FastAPI/SQLAlchemy/Alembic backend; React 19/TypeScript/Vite/Tailwind/Vitest frontend; pytest for backend; LiteLLM for AI extraction.

**Spec:** `docs/superpowers/specs/2026-05-18-deficit-tracking-completeness-design.md`

---

## File Structure

**Backend — modify:**
- `backend/alembic/versions/<new>_add_is_skipped_to_nutrition_logs.py` (create)
- `backend/app/domains/nutrition/models.py` — add `is_skipped` column
- `backend/app/domains/nutrition/schemas.py` — add `NutritionSkipCreate`, `is_skipped` on responses
- `backend/app/domains/nutrition/service.py` — add `create_skip`
- `backend/app/domains/nutrition/router.py` — add `POST /api/nutrition/skips`
- `backend/app/domains/fitness/charts.py` — gate `deficit_chart` on main-meals presence
- `backend/app/domains/fitness/dashboard.py` — gate `deficit_today` and `deficit_week_cum`; expose `is_skipped` on dashboard meal rows
- `backend/app/ai/schemas.py` — add `meal_skip` to the docstring catalog (parsed_data is already a free dict)
- `backend/app/ai/prompts.py` — document `meal_skip` extraction shape
- `backend/app/domains/suggestions/service.py` — register `meal_skip` materializer

**Backend — tests:**
- `backend/tests/domains/test_nutrition.py` — add skip endpoint tests
- `backend/tests/domains/test_fitness_charts.py` — add main-meal gating cases
- `backend/tests/domains/test_fitness_dashboard.py` — add gating to dashboard tests
- `backend/tests/domains/test_telegram.py` — extend with `meal_skip` round-trip

**Frontend — modify:**
- `frontend/src/types/api.ts` — `is_skipped` on `NutritionLogWithIngredients`, `FitnessMealSummary`
- `frontend/src/api/fitness.ts` — add `postNutritionSkip`
- `frontend/src/hooks/useFitnessMutations.ts` — add `useCreateNutritionSkip`
- `frontend/src/components/DayMealsList.tsx` — render skipped rows + missing-meal slots
- `frontend/src/components/DeficitChart.tsx` — tooltip text update for empty days

**Frontend — tests:**
- `frontend/src/__tests__/components/DayMealsList.test.tsx` — new file
- `frontend/src/__tests__/pages/Fitness.test.tsx` — extend
- `frontend/src/__tests__/hooks/useFitnessDashboard.test.tsx` — extend

---

## Task 1: DB column + model — `is_skipped`

**Files:**
- Create: `backend/alembic/versions/<rev>_add_is_skipped_to_nutrition_logs.py`
- Modify: `backend/app/domains/nutrition/models.py`
- Test: `backend/tests/domains/test_nutrition.py`

- [ ] **Step 1: Add the model field**

In `backend/app/domains/nutrition/models.py`, add the column right after `is_cheat_meal`:

```python
    is_cheat_meal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
```

(server_default="0" so existing rows backfill False without code intervention; SQLite stores booleans as 0/1.)

- [ ] **Step 2: Generate the migration**

```bash
cd backend && source venv/bin/activate
alembic revision --autogenerate -m "add is_skipped to nutrition_logs"
```

Expected: a new file in `backend/alembic/versions/` containing an `add_column` for `is_skipped`. Open it and confirm the upgrade body looks like:

```python
def upgrade() -> None:
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.add_column(
            sa.Column(
                "is_skipped",
                sa.Boolean(),
                server_default=sa.text("0"),
                nullable=False,
            )
        )

def downgrade() -> None:
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.drop_column("is_skipped")
```

If autogenerate produced something else (extra columns, missing default), edit the file to match exactly. Confirm the `down_revision` matches the current head shown by `alembic heads` (currently `953e64db2b2c`).

- [ ] **Step 3: Run the migration**

```bash
alembic upgrade head
```

Expected: prints `Running upgrade ... -> <new_rev>, add is_skipped to nutrition_logs`.

- [ ] **Step 4: Smoke test the model**

Add to `backend/tests/domains/test_nutrition.py` (new test, near the top):

```python
@pytest.mark.asyncio
async def test_nutrition_log_is_skipped_default(client, auth_headers):
    res = await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "meal_type": "breakfast", "description": "egg"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_skipped"] is False
```

- [ ] **Step 5: Add `is_skipped` to `NutritionResponse`**

In `backend/app/domains/nutrition/schemas.py`, add to `NutritionResponse` (alphabetized doesn't matter; just add it next to `is_cheat_meal`):

```python
    is_cheat_meal: bool
    is_skipped: bool = False
    notes: str | None
```

Also add to `NutritionLogWithIngredients` (same file, right next to `is_cheat_meal`):

```python
    is_cheat_meal: bool
    is_skipped: bool = False
    notes: str | None
```

- [ ] **Step 6: Run the test**

```bash
cd backend && pytest tests/domains/test_nutrition.py::test_nutrition_log_is_skipped_default -v
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/alembic/versions backend/app/domains/nutrition/models.py backend/app/domains/nutrition/schemas.py backend/tests/domains/test_nutrition.py
git commit -m "feat(nutrition): add is_skipped column to nutrition_logs"
```

---

## Task 2: Service layer — `create_skip`

**Files:**
- Modify: `backend/app/domains/nutrition/service.py`
- Test: `backend/tests/domains/test_nutrition.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/domains/test_nutrition.py`:

```python
import pytest
from datetime import date as date_type
from app.domains.nutrition.service import create_skip
from app.domains.nutrition.models import NutritionLog
from sqlalchemy import select


@pytest.mark.asyncio
async def test_create_skip_happy_path(db_session, test_user):
    skip = await create_skip(
        db_session, test_user.id, date_type(2026, 5, 1), "breakfast"
    )
    assert skip.is_skipped is True
    assert skip.total_kcal == 0
    assert skip.meal_type == "breakfast"
    assert skip.status == "confirmed"
    assert skip.description == "Skipped"


@pytest.mark.asyncio
async def test_create_skip_rejects_non_main_meal(db_session, test_user):
    with pytest.raises(ValueError, match="meal_type must be one of"):
        await create_skip(
            db_session, test_user.id, date_type(2026, 5, 1), "snack"
        )


@pytest.mark.asyncio
async def test_create_skip_idempotent(db_session, test_user):
    a = await create_skip(
        db_session, test_user.id, date_type(2026, 5, 1), "lunch"
    )
    b = await create_skip(
        db_session, test_user.id, date_type(2026, 5, 1), "lunch"
    )
    assert a.id == b.id
    rows = (
        await db_session.execute(
            select(NutritionLog).where(
                NutritionLog.user_id == test_user.id,
                NutritionLog.date == date_type(2026, 5, 1),
                NutritionLog.meal_type == "lunch",
            )
        )
    ).scalars().all()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_create_skip_rejects_when_meal_already_logged(
    db_session, test_user
):
    db_session.add(
        NutritionLog(
            user_id=test_user.id,
            date=date_type(2026, 5, 1),
            meal_type="dinner",
            description="pizza",
            total_kcal=900,
            status="confirmed",
        )
    )
    await db_session.flush()
    with pytest.raises(ValueError, match="already logged"):
        await create_skip(
            db_session, test_user.id, date_type(2026, 5, 1), "dinner"
        )
```

- [ ] **Step 2: Run tests to verify failure**

```bash
cd backend && pytest tests/domains/test_nutrition.py -k create_skip -v
```

Expected: 4 errors with `ImportError` for `create_skip`.

- [ ] **Step 3: Implement `create_skip`**

Append to `backend/app/domains/nutrition/service.py`:

```python
MAIN_MEAL_TYPES = ("breakfast", "lunch", "dinner")


async def create_skip(
    db: AsyncSession,
    user_id: str,
    log_date: date_type,
    meal_type: str,
    source_id: str | None = None,
) -> NutritionLog:
    """Record that the user explicitly skipped one of the three main meals.

    A skip is a confirmed NutritionLog row with is_skipped=True and total_kcal=0.
    Idempotent: returns the existing skip if one already exists for
    (user_id, date, meal_type). Raises ValueError if meal_type is not one of
    breakfast/lunch/dinner, or if a non-skipped meal of that type already
    exists for that day.
    """
    if meal_type not in MAIN_MEAL_TYPES:
        raise ValueError(
            f"meal_type must be one of {MAIN_MEAL_TYPES}, got {meal_type!r}"
        )
    existing = (
        await db.execute(
            select(NutritionLog).where(
                NutritionLog.user_id == user_id,
                NutritionLog.date == log_date,
                NutritionLog.meal_type == meal_type,
            )
        )
    ).scalars().all()
    for row in existing:
        if row.is_skipped:
            return row
        raise ValueError(
            f"{meal_type} already logged for {log_date.isoformat()}; "
            "delete the meal before recording a skip"
        )
    log = NutritionLog(
        user_id=user_id,
        source_id=source_id,
        date=log_date,
        meal_type=meal_type,
        description="Skipped",
        total_kcal=0,
        is_skipped=True,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    await db.refresh(log)
    logger.info(
        "Nutrition skip created id=%s user=%s meal=%s date=%s",
        log.id, user_id, meal_type, log_date,
    )
    return log
```

- [ ] **Step 4: Run tests to verify pass**

```bash
cd backend && pytest tests/domains/test_nutrition.py -k create_skip -v
```

Expected: 4 PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/nutrition/service.py backend/tests/domains/test_nutrition.py
git commit -m "feat(nutrition): add create_skip service"
```

---

## Task 3: HTTP endpoint — `POST /api/nutrition/skips`

**Files:**
- Modify: `backend/app/domains/nutrition/schemas.py`
- Modify: `backend/app/domains/nutrition/router.py`
- Test: `backend/tests/domains/test_nutrition.py`

- [ ] **Step 1: Write failing endpoint tests**

Append to `backend/tests/domains/test_nutrition.py`:

```python
@pytest.mark.asyncio
async def test_post_skip_creates_log(client, auth_headers):
    res = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "breakfast"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["is_skipped"] is True
    assert body["meal_type"] == "breakfast"
    assert body["total_kcal"] == 0
    assert body["status"] == "confirmed"


@pytest.mark.asyncio
async def test_post_skip_rejects_snack(client, auth_headers):
    res = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "snack"},
    )
    assert res.status_code == 400
    assert "meal_type" in res.json()["detail"]


@pytest.mark.asyncio
async def test_post_skip_idempotent(client, auth_headers):
    a = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "lunch"},
    )
    b = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "lunch"},
    )
    assert a.status_code == 201
    assert b.status_code == 201
    assert a.json()["id"] == b.json()["id"]


@pytest.mark.asyncio
async def test_post_skip_conflicts_with_logged_meal(client, auth_headers):
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "dinner", "description": "pizza"},
    )
    res = await client.post(
        "/api/nutrition/skips",
        headers=auth_headers,
        json={"date": "2026-05-01", "meal_type": "dinner"},
    )
    assert res.status_code == 409
    assert "already logged" in res.json()["detail"]
```

- [ ] **Step 2: Run tests to verify failure**

```bash
cd backend && pytest tests/domains/test_nutrition.py -k post_skip -v
```

Expected: 4 FAIL (404 — route not registered).

- [ ] **Step 3: Add request schema**

In `backend/app/domains/nutrition/schemas.py`, append:

```python
class NutritionSkipCreate(BaseModel):
    date: Date
    meal_type: Literal["breakfast", "lunch", "dinner"]
```

- [ ] **Step 4: Add the route**

In `backend/app/domains/nutrition/router.py`, update imports and add the route:

Add to existing imports:

```python
from app.domains.nutrition.schemas import (
    NutritionCreate,
    NutritionResponse,
    NutritionSkipCreate,
    NutritionUpdate,
)
from app.domains.nutrition.service import (
    create_nutrition_log,
    create_skip,
    delete_nutrition_log,
    get_nutrition_log,
    list_nutrition_logs,
    update_nutrition_log,
)
```

Add the new route near the other `POST` route:

```python
@router.post("/skips", response_model=NutritionResponse, status_code=status.HTTP_201_CREATED)
async def create_skip_route(
    req: NutritionSkipCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        log = await create_skip(db, current_user.id, req.date, req.meal_type)
    except ValueError as e:
        msg = str(e)
        code = (
            status.HTTP_409_CONFLICT
            if "already logged" in msg
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=msg)
    return NutritionResponse.model_validate(log)
```

- [ ] **Step 5: Run tests to verify pass**

```bash
cd backend && pytest tests/domains/test_nutrition.py -k post_skip -v
```

Expected: 4 PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/nutrition/router.py backend/app/domains/nutrition/schemas.py backend/tests/domains/test_nutrition.py
git commit -m "feat(nutrition): add POST /api/nutrition/skips endpoint"
```

---

## Task 4: Deficit chart — gate on main-meals tracked

**Files:**
- Modify: `backend/app/domains/fitness/charts.py`
- Test: `backend/tests/domains/test_fitness_charts.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/domains/test_fitness_charts.py`. (If you don't already see helpers for setting up a profile/weight/meals, scan the existing tests in that file and reuse the same factory pattern.)

```python
import pytest
from datetime import date, timedelta
from app.domains.fitness.charts import deficit_chart
from app.domains.nutrition.models import NutritionLog


def _meal(user_id, day, meal_type, kcal=400, is_skipped=False):
    return NutritionLog(
        user_id=user_id,
        date=day,
        meal_type=meal_type,
        description="Skipped" if is_skipped else "x",
        total_kcal=0 if is_skipped else kcal,
        is_skipped=is_skipped,
        status="confirmed",
    )


@pytest.mark.asyncio
async def test_deficit_excludes_partial_main_meals(
    db_session, test_user_with_profile_and_weight
):
    user_id = test_user_with_profile_and_weight
    today = date(2026, 5, 10)
    db_session.add(_meal(user_id, today, "breakfast", kcal=300))
    # No lunch, no dinner.
    await db_session.flush()
    res = await deficit_chart(db_session, user_id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is True
    assert pt["net_deficit"] == 0
    assert res["summary"]["total_kcal"] == 0


@pytest.mark.asyncio
async def test_deficit_includes_all_main_meals_logged(
    db_session, test_user_with_profile_and_weight
):
    user_id = test_user_with_profile_and_weight
    today = date(2026, 5, 10)
    db_session.add(_meal(user_id, today, "breakfast", kcal=300))
    db_session.add(_meal(user_id, today, "lunch", kcal=500))
    db_session.add(_meal(user_id, today, "dinner", kcal=400))
    await db_session.flush()
    res = await deficit_chart(db_session, user_id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is False


@pytest.mark.asyncio
async def test_deficit_includes_main_meals_with_skips(
    db_session, test_user_with_profile_and_weight
):
    user_id = test_user_with_profile_and_weight
    today = date(2026, 5, 10)
    db_session.add(_meal(user_id, today, "breakfast", is_skipped=True))
    db_session.add(_meal(user_id, today, "lunch", is_skipped=True))
    db_session.add(_meal(user_id, today, "dinner", kcal=600))
    await db_session.flush()
    res = await deficit_chart(db_session, user_id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is False
    # Eaten = 600; savings >= 0 if target > 600
    assert pt["diet_savings"] + pt["diet_surplus"] > 0


@pytest.mark.asyncio
async def test_deficit_excludes_workout_only_day_without_meals(
    db_session, test_user_with_profile_and_weight, add_workout
):
    user_id = test_user_with_profile_and_weight
    today = date(2026, 5, 10)
    add_workout(user_id, today, calories_burned=300)
    await db_session.flush()
    res = await deficit_chart(db_session, user_id, "7d", today)
    pt = next(p for p in res["points"] if p["date"] == today.isoformat())
    assert pt["is_empty_day"] is True
    assert pt["workout_burn"] == 0
```

If `test_user_with_profile_and_weight` and `add_workout` fixtures don't exist, look at the existing tests in `test_fitness_charts.py` for the pattern they use to set up profile + weight + workout, and either reuse those fixtures or create local helpers that do the same.

- [ ] **Step 2: Run tests to verify failure**

```bash
cd backend && pytest tests/domains/test_fitness_charts.py -v
```

Expected: the 4 new tests fail. The "partial main meals" case fails because today's logged-breakfast-only currently sets `is_empty_day=False`.

- [ ] **Step 3: Update `deficit_chart` to gate on main meals**

Edit `backend/app/domains/fitness/charts.py`. Add a constant near the top of the file (after the existing `WINDOW_DAYS` / `NEAT_BONUS_KCAL`):

```python
MAIN_MEAL_TYPES = frozenset({"breakfast", "lunch", "dinner"})
```

Then in `deficit_chart`, replace the `is_empty_day` calculation. Find this section (around line 232):

```python
        eaten = eaten_by_date.get(cur, 0)
        logged_burn = burn_by_date.get(cur, 0)
        is_empty_day = (cur not in eaten_by_date) and (cur not in burn_by_date)
```

Replace with:

```python
        eaten = eaten_by_date.get(cur, 0)
        logged_burn = burn_by_date.get(cur, 0)
        has_all_main_meals = MAIN_MEAL_TYPES.issubset(
            main_meals_by_date.get(cur, set())
        )
        is_empty_day = not has_all_main_meals
```

And just before the `points: list[dict] = []` initialization (around line 215), build the `main_meals_by_date` index. Find the `eaten_by_date` loop:

```python
    eaten_by_date: dict[date_type, float] = {}
    for m in meals:
        eaten_by_date[m.date] = eaten_by_date.get(m.date, 0) + (m.total_kcal or 0)
```

Add right after it:

```python
    main_meals_by_date: dict[date_type, set[str]] = {}
    for m in meals:
        if m.meal_type in MAIN_MEAL_TYPES:
            main_meals_by_date.setdefault(m.date, set()).add(m.meal_type)
```

(Skips are already in `meals` because the query filters by `status == 'confirmed'` and skips have status='confirmed'; no `is_skipped` filter is needed.)

- [ ] **Step 4: Update the docstring**

In `deficit_chart`'s docstring, update the empty-day rule. Find:

```
      is_empty_day = no meals AND no workouts for that day
```

Replace with:

```
      is_empty_day = at least one of breakfast/lunch/dinner is neither
                     logged nor explicitly skipped for that day. Workouts
                     alone do not make a day "tracked".
```

- [ ] **Step 5: Run tests to verify pass**

```bash
cd backend && pytest tests/domains/test_fitness_charts.py -v
```

Expected: all PASS, including pre-existing tests. If a pre-existing test fails because it logged just one meal and expected `is_empty_day=False`, update that test to add the other two main meals or skips — that's the bug we're fixing.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/fitness/charts.py backend/tests/domains/test_fitness_charts.py
git commit -m "feat(fitness): require all 3 main meals for deficit day to count"
```

---

## Task 5: Dashboard — gate `deficit_today` and surface `is_skipped`

**Files:**
- Modify: `backend/app/domains/fitness/dashboard.py`
- Modify: `backend/app/domains/fitness/router.py` (only if MealsResponse / FitnessMealSummary live there)
- Test: `backend/tests/domains/test_fitness_dashboard.py` (or wherever dashboard tests live; grep first)

- [ ] **Step 1: Locate dashboard tests**

```bash
grep -rln "build_dashboard\|/fitness/dashboard" backend/tests | head
```

Use whatever file already exercises `build_dashboard` (likely `test_fitness_dashboard.py` or `test_fitness.py`). All test additions in this task land there.

- [ ] **Step 2: Write failing tests**

Add to that file:

```python
@pytest.mark.asyncio
async def test_dashboard_deficit_today_none_when_main_meal_missing(
    db_session, test_user_with_profile_and_weight
):
    user_id = test_user_with_profile_and_weight
    today = date(2026, 5, 10)
    db_session.add(NutritionLog(
        user_id=user_id, date=today, meal_type="breakfast",
        description="x", total_kcal=300, status="confirmed",
    ))
    await db_session.flush()
    out = await build_dashboard(db_session, user_id, today)
    assert out["kcal"]["deficit_today"] is None


@pytest.mark.asyncio
async def test_dashboard_deficit_today_set_with_skips(
    db_session, test_user_with_profile_and_weight
):
    user_id = test_user_with_profile_and_weight
    today = date(2026, 5, 10)
    for mt in ("breakfast", "lunch"):
        db_session.add(NutritionLog(
            user_id=user_id, date=today, meal_type=mt,
            description="Skipped", total_kcal=0, is_skipped=True,
            status="confirmed",
        ))
    db_session.add(NutritionLog(
        user_id=user_id, date=today, meal_type="dinner",
        description="x", total_kcal=600, status="confirmed",
    ))
    await db_session.flush()
    out = await build_dashboard(db_session, user_id, today)
    assert out["kcal"]["deficit_today"] is not None
    # is_skipped is reflected on the response so the UI can render skip rows
    skip_rows = [m for m in out["meals"] if m["is_skipped"]]
    assert len(skip_rows) == 2
```

- [ ] **Step 3: Run tests to verify failure**

```bash
cd backend && pytest tests/domains/<that_file>.py -k "deficit_today_none\|deficit_today_set_with_skips" -v
```

Expected: FAIL — `deficit_today` is currently never None when target is computed; `is_skipped` not yet on the response.

- [ ] **Step 4: Apply the gating in `build_dashboard`**

Edit `backend/app/domains/fitness/dashboard.py`. Add this import at the top:

```python
from app.domains.fitness.charts import MAIN_MEAL_TYPES
```

Find the `deficit_today` line (around line 76):

```python
    deficit_today = (target - consumed) if target is not None else None
```

Replace with:

```python
    main_meals_today = {
        m.meal_type for m in today_meals if m.meal_type in MAIN_MEAL_TYPES
    }
    has_all_main_meals = MAIN_MEAL_TYPES.issubset(main_meals_today)
    deficit_today = (
        (target - consumed) if (target is not None and has_all_main_meals) else None
    )
```

Find the `deficit_week_cum` block (around line 92):

```python
    deficit_week_cum = (
        sum((target - (m.total_kcal or 0)) for m in week_meals) if target is not None else 0
    )
```

Replace with:

```python
    if target is not None:
        # Only days where all 3 main meals are tracked (logged or skipped) contribute.
        main_meals_by_date: dict[date_type, set[str]] = {}
        for m in week_meals:
            if m.meal_type in MAIN_MEAL_TYPES:
                main_meals_by_date.setdefault(m.date, set()).add(m.meal_type)
        eaten_by_date: dict[date_type, float] = {}
        for m in week_meals:
            eaten_by_date[m.date] = eaten_by_date.get(m.date, 0) + (m.total_kcal or 0)
        deficit_week_cum = sum(
            target - eaten_by_date.get(d, 0)
            for d, types in main_meals_by_date.items()
            if MAIN_MEAL_TYPES.issubset(types)
        )
    else:
        deficit_week_cum = 0
```

- [ ] **Step 5: Add `is_skipped` to dashboard meal payload**

Find the `"meals"` block (around line 148):

```python
        "meals": [
            {
                "id": m.id,
                "meal_type": m.meal_type,
                ...
                "is_cheat_meal": m.is_cheat_meal,
            }
            for m in today_meals
        ],
```

Add `"is_skipped": m.is_skipped,` next to `"is_cheat_meal"`.

- [ ] **Step 6: Run tests to verify pass**

```bash
cd backend && pytest tests/domains/<that_file>.py -v
```

Expected: PASS for the two new tests. Pre-existing dashboard tests may fail if they assumed `deficit_today` was always set; update them to log all 3 main meals or skips.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/fitness/dashboard.py backend/tests/domains/<that_file>.py
git commit -m "feat(fitness): gate dashboard deficit_today on main meals tracked"
```

---

## Task 6: AI extraction — `meal_skip` type

**Files:**
- Modify: `backend/app/ai/prompts.py`
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/app/domains/telegram/inbound.py` (only if it filters on `item.type` allowlist)
- Test: `backend/tests/domains/test_telegram.py`

- [ ] **Step 1: Add prompt copy**

In `backend/app/ai/prompts.py`, find the `- meal: { ... }` block (around line 121) and add a new entry right after the `Rules for ingredients` list:

```python
        "  - meal_skip: {meal_type, date}\n"
        "    Use ONLY when the user explicitly says they skipped, missed, or "
        "didn't have one of breakfast/lunch/dinner — e.g. 'skipped breakfast', "
        "'no lunch today', 'didn't eat dinner', 'fasting until evening'. "
        "If the user says 'fasting until dinner' or similar, emit ONE meal_skip "
        "per skipped main meal (e.g. breakfast AND lunch).\n"
        "    Do NOT use for 'small breakfast', 'light lunch', 'just coffee for "
        "breakfast' — those are normal meals.\n"
        "    meal_type MUST be exactly one of breakfast, lunch, dinner.\n"
```

Update the `type` enumeration list a few lines above (around line 111) to include `meal_skip`:

```python
        '- type: one of "task", "task_action", "workout", "weight", "meal", '
        '"meal_skip", "sleep", "mood", '
        '"mental", "event", "goal_progress", "fitness_milestone"\n'
```

- [ ] **Step 2: Write a failing dispatcher test**

Append to `backend/tests/domains/test_telegram.py` (use the same fixtures the existing `meal_type='lunch'` test uses):

```python
@pytest.mark.asyncio
async def test_meal_skip_extraction_creates_skip_log(
    client, db_session, test_user, mock_llm
):
    mock_llm.queue_extraction([
        ExtractedItem(
            type="meal_skip",
            body_text="skipped breakfast",
            parsed_data={"meal_type": "breakfast", "date": "2026-05-10"},
        )
    ])
    res = await client.post(
        "/webhook/telegram",
        json=_make_telegram_message(test_user, "skipped breakfast"),
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.TELEGRAM_WEBHOOK_SECRET},
    )
    assert res.status_code == 200
    rows = (
        await db_session.execute(
            select(NutritionLog).where(
                NutritionLog.user_id == test_user.id,
                NutritionLog.meal_type == "breakfast",
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].is_skipped is True
    assert rows[0].total_kcal == 0
    assert rows[0].status == "confirmed"
```

The exact mock-LLM call shape and `_make_telegram_message` helper come from neighboring tests in this same file. Match what they do for `meal_type='lunch'`.

- [ ] **Step 3: Run test to verify failure**

```bash
cd backend && pytest tests/domains/test_telegram.py -k meal_skip -v
```

Expected: FAIL — no row created.

- [ ] **Step 4: Add `meal_skip` to the suggestion materializer map**

Edit `backend/app/domains/suggestions/service.py`. Add this materializer near the other nutrition materializers (after `_materialize_nutrition_async`):

```python
async def _materialize_nutrition_skip(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> NutritionLog:
    from app.domains.nutrition.service import create_skip

    parsed = suggestion.parsed_data or {}
    log_date = _parse_date(parsed.get("date")) or date.today()
    meal_type = (parsed.get("meal_type") or "").strip()
    if meal_type not in ("breakfast", "lunch", "dinner"):
        # Should not happen — extraction quality gate filters these out — but
        # belt-and-braces against a malformed parsed_data.
        raise ValueError(f"Invalid meal_type for skip: {meal_type!r}")
    return await create_skip(
        db, user_id, log_date, meal_type, source_id=suggestion.input_source_id
    )
```

Then add to `MATERIALIZE_MAP`:

```python
MATERIALIZE_MAP = {
    "task": ("tasks", _materialize_task),
    "task_action": ("task_action", "_async_task_action"),
    "workout": ("fitness", _materialize_fitness),
    "meal": ("nutrition", _materialize_nutrition_async),
    "meal_skip": ("nutrition", _materialize_nutrition_skip),
    "weight": ("weight", _materialize_weight_async),
    ...
}
```

- [ ] **Step 5: Verify Telegram inbound accepts `meal_skip`**

In `backend/app/domains/telegram/inbound.py`, search for any allowlist of `item.type` values:

```bash
grep -n "item.type\|item\.type ==\|in (\"task\"" backend/app/domains/telegram/inbound.py
```

If there's a filter like `if item.type not in {"task", "meal", ...}`, add `"meal_skip"` to it. Also check the quality-gate around `is_low_quality_meal_extraction` — that gate is meal-only by name, so it should not run for `meal_skip` items. If you find code calling it for any non-task type, scope it specifically to `item.type == "meal"`.

Add a small skip-quality gate for `meal_skip` items if any quality filtering happens at this layer:

```python
if item.type == "meal_skip":
    mt = (item.parsed_data or {}).get("meal_type")
    if mt not in ("breakfast", "lunch", "dinner"):
        # malformed skip — drop, don't stage
        continue
```

- [ ] **Step 6: Run test to verify pass**

```bash
cd backend && pytest tests/domains/test_telegram.py -k meal_skip -v
```

Expected: PASS.

- [ ] **Step 7: Run the broader test suite**

```bash
cd backend && pytest -x
```

Expected: all PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/app/ai/prompts.py backend/app/domains/suggestions/service.py backend/app/domains/telegram/inbound.py backend/tests/domains/test_telegram.py
git commit -m "feat(ai): meal_skip extraction type for telegram"
```

---

## Task 7: Frontend types + API client

**Files:**
- Modify: `frontend/src/types/api.ts`
- Modify: `frontend/src/api/fitness.ts`
- Modify: `frontend/src/hooks/useFitnessMutations.ts`

- [ ] **Step 1: Add `is_skipped` to types**

In `frontend/src/types/api.ts`:

In `FitnessMealSummary` (around line 254), add:

```typescript
export interface FitnessMealSummary {
  id: string;
  meal_type: string;
  meal_name: string | null;
  total_kcal: number | null;
  consumed_at_time: string | null;
  ingredient_count: number;
  is_cheat_meal: boolean;
  is_skipped: boolean;
}
```

In `NutritionLogWithIngredients` (around line 390), add:

```typescript
export interface NutritionLogWithIngredients {
  id: string;
  date: string;
  meal_type: string;
  meal_name: string | null;
  consumed_at_time: string | null;
  total_kcal: number | null;
  total_protein_g: number | null;
  total_carbs_g: number | null;
  total_fat_g: number | null;
  total_fiber_g: number | null;
  is_cheat_meal: boolean;
  is_skipped: boolean;
  ingredients: MealIngredient[];
}
```

Also add a request shape (anywhere reasonable in the file, e.g. near `PatchMealRequest`):

```typescript
export interface NutritionSkipCreate {
  date: string;
  meal_type: "breakfast" | "lunch" | "dinner";
}
```

- [ ] **Step 2: Add the API call**

In `frontend/src/api/fitness.ts`, add after the existing nutrition functions:

```typescript
import type {
  ...
  NutritionSkipCreate,
} from "../types/api";

export async function postNutritionSkip(
  body: NutritionSkipCreate,
): Promise<NutritionLogWithIngredients> {
  const res = await api.post<NutritionLogWithIngredients>(
    "/nutrition/skips",
    body,
  );
  return res.data;
}
```

(Update the import block at the top of the file to include `NutritionSkipCreate` in the existing `import type` statement.)

- [ ] **Step 3: Add the mutation hook**

Open `frontend/src/hooks/useFitnessMutations.ts`. Find an existing mutation that invalidates the dashboard query (e.g. `usePatchNutritionLog`) and use the same invalidation pattern. Add:

```typescript
import { postNutritionSkip } from "../api/fitness";
import type { NutritionSkipCreate } from "../types/api";

export function useCreateNutritionSkip() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: NutritionSkipCreate) => postNutritionSkip(body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["fitness", "dashboard"] });
      qc.invalidateQueries({ queryKey: ["fitness", "deficit"] });
    },
  });
}
```

If the existing mutations use a different invalidation key shape (like `["dashboard", date]`), match that exactly — do not invent a key.

- [ ] **Step 4: Run typecheck**

```bash
cd frontend && npx tsc --noEmit
```

Expected: PASS (no type errors).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/fitness.ts frontend/src/hooks/useFitnessMutations.ts
git commit -m "feat(frontend): add nutrition skip API client + hook"
```

---

## Task 8: `DayMealsList` — render skipped rows + missing-meal slots

**Files:**
- Modify: `frontend/src/components/DayMealsList.tsx`
- Test: `frontend/src/__tests__/components/DayMealsList.test.tsx` (create)

- [ ] **Step 1: Write failing component tests**

Create `frontend/src/__tests__/components/DayMealsList.test.tsx`:

```typescript
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DayMealsList } from "../../components/DayMealsList";
import type { NutritionLogWithIngredients } from "../../types/api";

vi.mock("../../api/fitness", () => ({
  postNutritionSkip: vi.fn().mockResolvedValue({}),
  deleteNutritionLog: vi.fn().mockResolvedValue(undefined),
  patchNutritionLog: vi.fn().mockResolvedValue(undefined),
}));

function withQuery(node: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{node}</QueryClientProvider>;
}

const baseMeal = (overrides: Partial<NutritionLogWithIngredients>) =>
  ({
    id: "id-" + (overrides.meal_type ?? "x"),
    date: "2026-05-17",
    meal_type: overrides.meal_type ?? "lunch",
    meal_name: null,
    consumed_at_time: null,
    total_kcal: 500,
    total_protein_g: null,
    total_carbs_g: null,
    total_fat_g: null,
    total_fiber_g: null,
    is_cheat_meal: false,
    is_skipped: false,
    ingredients: [],
    ...overrides,
  }) as NutritionLogWithIngredients;

describe("DayMealsList — skip slots", () => {
  it("renders missing-meal slots for any of breakfast/lunch/dinner not present", () => {
    render(
      withQuery(
        <DayMealsList
          meals={[baseMeal({ meal_type: "lunch" })]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    expect(screen.getByText(/Breakfast — not tracked/i)).toBeInTheDocument();
    expect(screen.getByText(/Dinner — not tracked/i)).toBeInTheDocument();
    expect(screen.queryByText(/Lunch — not tracked/i)).not.toBeInTheDocument();
  });

  it("renders a skipped meal as 'Breakfast — skipped'", () => {
    render(
      withQuery(
        <DayMealsList
          meals={[
            baseMeal({
              meal_type: "breakfast",
              is_skipped: true,
              total_kcal: 0,
              meal_name: null,
            }),
          ]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    expect(screen.getByText(/Breakfast — skipped/i)).toBeInTheDocument();
  });

  it("clicking Skip calls postNutritionSkip with the right meal_type", async () => {
    const { postNutritionSkip } = await import("../../api/fitness");
    render(
      withQuery(
        <DayMealsList
          meals={[]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    const skipButtons = screen.getAllByRole("button", { name: /^Skip$/i });
    fireEvent.click(skipButtons[0]); // breakfast — first slot in MAIN order
    await waitFor(() =>
      expect(postNutritionSkip).toHaveBeenCalledWith({
        date: "2026-05-17",
        meal_type: "breakfast",
      }),
    );
  });

  it("does not render missing slots if all three main meals are tracked", () => {
    render(
      withQuery(
        <DayMealsList
          meals={[
            baseMeal({ meal_type: "breakfast" }),
            baseMeal({ meal_type: "lunch" }),
            baseMeal({ meal_type: "dinner" }),
          ]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    expect(screen.queryByText(/not tracked/i)).not.toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run tests to verify failure**

```bash
cd frontend && npm test -- --run DayMealsList
```

Expected: FAIL — "not tracked" / "skipped" text not found.

- [ ] **Step 3: Update `DayMealsList.tsx`**

Edit `frontend/src/components/DayMealsList.tsx`. Add at the top of the file:

```typescript
import { useCreateNutritionSkip } from "../hooks/useFitnessMutations";

const MAIN_MEALS: Array<"breakfast" | "lunch" | "dinner"> = [
  "breakfast",
  "lunch",
  "dinner",
];

function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
```

Then in the component, after the existing `meals.map(...)` `<ul>` (around line 134), add the missing-slot rendering. Replace the existing return JSX (everything inside the outer `<section>`) with:

```tsx
  const tracked = new Set(meals.map((m) => m.meal_type));
  const missingSlots = MAIN_MEALS.filter((mt) => !tracked.has(mt));

  return (
    <section>
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          {heading}
        </h2>
        {headerControl}
      </div>
      {meals.length === 0 && missingSlots.length === 0 ? (
        <p className="italic text-sm text-text-dim py-4">
          {selected === todayResolved
            ? "Meals show up here."
            : `No meals logged on ${emptyLabel}.`}
        </p>
      ) : (
        <ul className="space-y-1">
          {meals.map((m) => {
            const isOpen = openId === m.id;
            const isEditing = editingId === m.id;
            if (m.is_skipped) {
              return (
                <li
                  key={m.id}
                  className="border border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm text-text-dim italic"
                >
                  <span>{capitalize(m.meal_type)} — skipped</span>
                  <UndoSkipButton mealId={m.id} />
                </li>
              );
            }
            return (
              <li key={m.id} className="border border-border-subtle rounded-md">
                <button
                  onClick={() => setOpenId(isOpen ? null : m.id)}
                  className="w-full flex justify-between items-baseline px-3 py-2 text-sm hover:bg-bg-chip"
                >
                  <span className="text-text-primary">
                    {m.meal_name ?? m.meal_type}
                    {m.consumed_at_time ? ` · ${m.consumed_at_time}` : ""}
                  </span>
                  <span className="text-text-muted">
                    {m.total_kcal ?? "—"} kcal
                  </span>
                </button>
                {isOpen && (
                  <div className="px-3 pb-2">
                    <ul className="text-xs text-text-secondary">
                      {m.ingredients.map((ing, i) => (
                        <li key={i} className="flex justify-between">
                          <span>
                            {ing.qty}
                            {ing.unit === "g" || ing.unit === "ml"
                              ? ing.unit
                              : ` ${ing.unit}`}{" "}
                            <span>{ing.name}</span>
                          </span>
                          <span className="text-text-muted">
                            {ing.kcal} kcal
                          </span>
                        </li>
                      ))}
                    </ul>
                    {isEditing ? (
                      <MealEditForm
                        meal={m}
                        onClose={() => setEditingId(null)}
                      />
                    ) : (
                      <div className="flex gap-3 mt-2 pt-2 border-t border-border-subtle text-xs">
                        <button
                          type="button"
                          onClick={() => setEditingId(m.id)}
                          className="text-text-muted hover:text-text-primary"
                        >
                          Edit
                        </button>
                        <DeleteMealButton mealId={m.id} />
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
          {missingSlots.map((mt) => (
            <MissingMealSlot key={mt} mealType={mt} date={selected} />
          ))}
        </ul>
      )}
    </section>
  );
```

Add the supporting components at the bottom of the file:

```tsx
function MissingMealSlot({
  mealType,
  date,
}: {
  mealType: "breakfast" | "lunch" | "dinner";
  date: string;
}) {
  const skip = useCreateNutritionSkip();
  return (
    <li className="border border-dashed border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm">
      <span className="text-text-dim italic">
        {capitalize(mealType)} — not tracked
      </span>
      <span className="flex gap-3 text-xs">
        {/* + Log opens the existing capture flow with meal_type pre-filled.
            Wiring is owned by the parent page; here we expose a no-op anchor
            so the visual contract is right. The Fitness page handles the
            actual log path through its capture rail. */}
        <button
          type="button"
          onClick={() =>
            skip.mutate({ date, meal_type: mealType })
          }
          disabled={skip.isPending}
          className="text-text-muted hover:text-text-primary disabled:opacity-50"
        >
          {skip.isPending ? "Skipping…" : "Skip"}
        </button>
      </span>
    </li>
  );
}

function UndoSkipButton({ mealId }: { mealId: string }) {
  const del = useDeleteNutritionLog();
  return (
    <button
      type="button"
      onClick={() => del.mutate(mealId)}
      disabled={del.isPending}
      className="text-text-muted hover:text-accent-red text-xs"
      aria-label="Undo skip"
    >
      ×
    </button>
  );
}
```

(Note: the spec mentioned a "+ Log" button, but inline meal logging from a slot would duplicate the existing capture rail. We render only "Skip" on the slot for v1 — the user logs through the capture rail as today. If you find an existing inline-log entry point, wire "+ Log" to it; otherwise leave it out. Document this on the PR.)

- [ ] **Step 4: Run tests to verify pass**

```bash
cd frontend && npm test -- --run DayMealsList
```

Expected: PASS for the new tests. The "+ Log" button assertion is not present, so the lack of that button does not fail.

- [ ] **Step 5: Manual UI smoke test**

```bash
cd /Users/arampalli/code/misc/jarvis && make dev
```

In the browser at http://localhost:5173:
1. Sign in (test user creds in `.env.test.local`).
2. Navigate to Fitness page.
3. Confirm: today's meal list shows three "— not tracked" rows for any unlogged main meals.
4. Click "Skip" on Breakfast → row flips to "Breakfast — skipped" with × undo.
5. Click × → row flips back to "Breakfast — not tracked".
6. Use the date picker to navigate to a past date → same behavior.
7. Confirm cumulative deficit number on the dashboard updates after skipping (matches API response).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/DayMealsList.tsx frontend/src/__tests__/components/DayMealsList.test.tsx
git commit -m "feat(fitness): missing-meal slots and skip rows in DayMealsList"
```

---

## Task 9: DeficitChart tooltip + downstream UI

**Files:**
- Modify: `frontend/src/components/DeficitChart.tsx`
- Test: `frontend/src/__tests__/components/DeficitChart.test.tsx` (extend if needed)

- [ ] **Step 1: Locate the empty-day tooltip text**

```bash
grep -n "is_empty_day\|No data\|No meals" frontend/src/components/DeficitChart.tsx
```

Find the tooltip block at `DeficitChart.tsx:413` (the `active.is_empty_day` branch).

- [ ] **Step 2: Update the tooltip copy**

Replace whatever text currently reads "No data" / "No meals or workouts" with:

```tsx
{active.is_empty_day ? (
  <div className="text-xs text-text-dim">
    Incomplete tracking — log or skip breakfast, lunch, and dinner so this
    day counts toward your deficit.
  </div>
) : ( ... )}
```

(Keep the rest of the tooltip layout exactly as-is.)

- [ ] **Step 3: Adjust the existing `DeficitChart` test if it asserts on tooltip copy**

```bash
cd frontend && npm test -- --run DeficitChart
```

If a test fails because the old tooltip text changed, update the assertion to the new copy. If no test asserts on it, no change needed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/DeficitChart.tsx frontend/src/__tests__/components/DeficitChart.test.tsx
git commit -m "fix(fitness): clearer tooltip when deficit day is incomplete"
```

---

## Task 10: Final verification

- [ ] **Step 1: Backend lint + tests**

```bash
cd /Users/arampalli/code/misc/jarvis
make lint
make test
```

Expected: all green. If `make lint` fails, run `make format` and fix anything ruff complains about that wasn't auto-fixable, then re-run `make lint`.

- [ ] **Step 2: Frontend typecheck**

```bash
cd frontend && npx tsc --noEmit
```

Expected: zero errors.

- [ ] **Step 3: Manual end-to-end check on `make dev`**

Confirm:
- POST `/api/nutrition/skips` works from the UI.
- Skip then unskip flips deficit-day visibility on the chart.
- Telegram message "skipped breakfast today" creates a skip row (test via the test user's Telegram if available; otherwise confirm via `tests/domains/test_telegram.py::test_meal_skip_extraction_creates_skip_log` passing).
- A day with breakfast logged + lunch skipped + dinner missing → chart shows blank/greyed bar; tooltip says "Incomplete tracking".

- [ ] **Step 4: Final commit (only if anything was tweaked during verification)**

If any cleanup happened during step 3, commit with:

```bash
git commit -m "chore: post-verification cleanup for deficit completeness"
```

Otherwise nothing to commit.

---

## Self-review notes (already applied during writing)

- Spec coverage check: schema change ✓, service helper ✓, HTTP endpoint ✓, deficit_chart gating ✓, dashboard gating ✓, AI prompt + dispatcher ✓, frontend types/API/hook ✓, UI rendering of skipped + missing slots ✓, tooltip copy ✓.
- "+ Log" button on the missing-slot was downscoped in Task 8 with a rationale — document this on the PR so it's a conscious choice, not a miss. The Skip path is fully wired; logging continues through the existing capture rail as today.
- Pre-existing tests that assumed "one meal = day counted" will fail under the new gate. Each affected task explicitly says to update those tests to the new contract — that is the bug we're fixing, not a regression to paper over.
- All migrations use a `server_default` so existing rows backfill False without code intervention.
