# Workout Calorie Estimation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a workout is logged, estimate calories burned (MET × weight × duration), store the estimate on the row, and display it as a chip on the workout card.

**Architecture:** A new `calories.py` module in `app/domains/fitness/` is the single calorie-calculation entry point, called from both write paths (manual `create_fitness_log` and AI suggestion `_materialize_fitness`). MET values are looked up in a new `exercise_met_values` table (seeded with ~30 activities); on miss we ask the LLM and cache the result. Weight comes from `WeightLog` via a new `weight_service.get_current_weight_kg` helper; the `body_weight_kg` column on `physical_fitness_logs` is dropped (with a one-shot backfill into `weight_logs`). Estimates are frozen at log time.

**Tech Stack:** FastAPI, SQLAlchemy (async), Alembic, pytest, React 19, Tailwind, Vitest.

**Spec:** `docs/superpowers/specs/2026-05-16-workout-calorie-estimation-design.md`

---

## File map

**Backend — new files:**
- `backend/app/domains/fitness/met_models.py` — `ExerciseMetValue` SQLAlchemy model
- `backend/app/domains/fitness/met_seed.py` — seed list (~30 entries) + `seed_met_values()` helper for tests
- `backend/app/domains/fitness/met_service.py` — `lookup_met()` (table read + AI fallback + cache write)
- `backend/app/domains/fitness/calories.py` — `estimate_calories()` entry point
- `backend/alembic/versions/<rev>_workout_calories_and_drop_body_weight.py` — migration
- `backend/tests/domains/test_fitness_calories.py` — unit + service tests
- `frontend/src/components/CaloriesChip.tsx` — 🔥 chip
- `frontend/src/__tests__/components/CaloriesChip.test.tsx`

**Backend — modified:**
- `backend/app/domains/fitness/models.py` — add 3 columns, drop `body_weight_kg`
- `backend/app/domains/fitness/schemas.py` — add 3 fields to response, drop `body_weight_kg` from all 3 schemas
- `backend/app/domains/fitness/service.py` — call `estimate_calories` in create + smart recompute in update
- `backend/app/domains/fitness/weight_service.py` — add `get_current_weight_kg`
- `backend/app/domains/suggestions/service.py` — `_materialize_fitness` becomes async + calls `estimate_calories`, drop `body_weight_kg`
- `backend/app/ai/schemas.py` — drop `body_weight_kg` from `ExtractedFitness`
- `backend/app/ai/prompts.py` — remove `body_weight_kg` mention from workout extraction guidance (weight stays as the existing `weight` type)
- `backend/tests/domains/test_fitness.py` — replace `body_weight_kg` test with `weight` flow

**Frontend — modified:**
- `frontend/src/types/api.ts` — `FitnessLog` type gains `calories_burned`, `met_value`, `calorie_source`; drop `body_weight_kg`
- `frontend/src/components/BellCard.tsx` — drop `body_weight_kg` label, add `CaloriesChip` to `WorkoutDetails`

---

## Phase 1: Database — new MET table + workout columns + drop body_weight_kg

### Task 1: Add `ExerciseMetValue` model

**Files:**
- Create: `backend/app/domains/fitness/met_models.py`

- [ ] **Step 1: Write the model**

```python
# backend/app/domains/fitness/met_models.py
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class ExerciseMetValue(Base):
    __tablename__ = "exercise_met_values"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    exercise_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    met: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # "seed" | "ai"
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 2: Register the model so Alembic sees it**

Add to `backend/app/domains/fitness/__init__.py` (or wherever models are imported for autogenerate; check the existing pattern with weight_models). Search for an existing import line:

```bash
grep -rn "from app.domains.fitness" backend/app/main.py backend/app/domains/fitness/__init__.py backend/alembic/env.py 2>/dev/null
```

If `alembic/env.py` imports models for autogenerate, add `from app.domains.fitness.met_models import ExerciseMetValue  # noqa: F401`. Otherwise, follow the same import pattern used for `weight_models`.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/fitness/met_models.py backend/app/domains/fitness/__init__.py backend/alembic/env.py
git commit -m "feat(fitness): ExerciseMetValue model"
```

---

### Task 2: Seed list module

**Files:**
- Create: `backend/app/domains/fitness/met_seed.py`

- [ ] **Step 1: Write the seed module**

```python
# backend/app/domains/fitness/met_seed.py
"""Seed MET values for common exercises.

Source: 2011 Compendium of Physical Activities (approximate values).
Keys are normalized: lower(), strip(). New entries should follow the
same convention.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_models import ExerciseMetValue

SEED_MET_VALUES: dict[str, float] = {
    "running": 9.8,
    "walking": 3.5,
    "brisk walking": 4.3,
    "cycling": 6.8,
    "weightlifting": 3.5,
    "strength training": 5.0,
    "yoga": 2.5,
    "swimming": 6.0,
    "hiking": 6.0,
    "rowing": 7.0,
    "elliptical": 5.0,
    "jump rope": 11.0,
    "pushups": 3.8,
    "pullups": 8.0,
    "sit-ups": 4.5,
    "squats": 5.0,
    "burpees": 8.0,
    "treadmill": 6.0,
    "stationary bike": 6.8,
    "stairmaster": 9.0,
    "pilates": 3.0,
    "crossfit": 8.0,
    "hiit": 8.0,
    "basketball": 6.5,
    "soccer": 7.0,
    "tennis": 7.3,
    "badminton": 5.5,
    "dancing": 4.8,
    "boxing": 7.8,
    "stretching": 2.3,
}


async def seed_met_values(db: AsyncSession) -> None:
    """Insert seed rows. Idempotent — skips keys that already exist."""
    from sqlalchemy import select

    existing = (await db.execute(select(ExerciseMetValue.exercise_key))).scalars().all()
    existing_keys = set(existing)
    for key, met in SEED_MET_VALUES.items():
        if key in existing_keys:
            continue
        db.add(ExerciseMetValue(exercise_key=key, met=met, source="seed"))
    await db.flush()
```

- [ ] **Step 2: Commit**

```bash
git add backend/app/domains/fitness/met_seed.py
git commit -m "feat(fitness): MET seed list and idempotent seeder"
```

---

### Task 3: Migration — new table, new columns, backfill, drop body_weight_kg

**Files:**
- Create: `backend/alembic/versions/<rev>_workout_calories_and_drop_body_weight.py`

- [ ] **Step 1: Generate the empty migration**

```bash
cd backend && source venv/bin/activate
alembic revision -m "workout calories and drop body_weight"
```

Note the generated revision id and filename.

- [ ] **Step 2: Look up the most recent revision id**

```bash
ls backend/alembic/versions/ | sort
# Pick the existing head; this becomes down_revision in the new file.
```

The latest migration before this one is `ecb01529fbcf_add_goal_progress_table.py` per the spec snapshot, but verify with the command above — use whatever is actually current.

- [ ] **Step 3: Write the migration body**

Replace the generated file's `upgrade()` and `downgrade()` with:

```python
"""workout calories and drop body_weight

Revision ID: <generated>
Revises: <current-head>
Create Date: 2026-05-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "<generated>"  # leave as alembic generated it
down_revision: Union[str, Sequence[str], None] = "<current-head>"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SEED_MET_VALUES = [
    ("running", 9.8), ("walking", 3.5), ("brisk walking", 4.3),
    ("cycling", 6.8), ("weightlifting", 3.5), ("strength training", 5.0),
    ("yoga", 2.5), ("swimming", 6.0), ("hiking", 6.0), ("rowing", 7.0),
    ("elliptical", 5.0), ("jump rope", 11.0), ("pushups", 3.8),
    ("pullups", 8.0), ("sit-ups", 4.5), ("squats", 5.0), ("burpees", 8.0),
    ("treadmill", 6.0), ("stationary bike", 6.8), ("stairmaster", 9.0),
    ("pilates", 3.0), ("crossfit", 8.0), ("hiit", 8.0), ("basketball", 6.5),
    ("soccer", 7.0), ("tennis", 7.3), ("badminton", 5.5), ("dancing", 4.8),
    ("boxing", 7.8), ("stretching", 2.3),
]


def upgrade() -> None:
    # 1. exercise_met_values table
    op.create_table(
        "exercise_met_values",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("exercise_key", sa.String(length=255), nullable=False),
        sa.Column("met", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exercise_key"),
    )

    # 2. seed it
    bind = op.get_bind()
    import uuid
    for key, met in SEED_MET_VALUES:
        bind.execute(
            sa.text(
                "INSERT INTO exercise_met_values (id, exercise_key, met, source) "
                "VALUES (:id, :key, :met, 'seed')"
            ),
            {"id": str(uuid.uuid4()), "key": key, "met": met},
        )

    # 3. add three new columns to physical_fitness_logs
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.add_column(sa.Column("calories_burned", sa.Float(), nullable=True))
        batch.add_column(sa.Column("met_value", sa.Float(), nullable=True))
        batch.add_column(sa.Column("calorie_source", sa.String(length=20), nullable=True))

    # 4. backfill body_weight_kg into weight_logs
    rows = bind.execute(sa.text(
        "SELECT user_id, date, body_weight_kg FROM physical_fitness_logs "
        "WHERE body_weight_kg IS NOT NULL"
    )).fetchall()
    for user_id, day, weight in rows:
        existing = bind.execute(sa.text(
            "SELECT 1 FROM weight_logs WHERE user_id = :uid AND date = :d "
            "AND status = 'confirmed' LIMIT 1"
        ), {"uid": user_id, "d": day}).first()
        if existing:
            continue
        bind.execute(sa.text(
            "INSERT INTO weight_logs (id, user_id, date, weight_kg, status) "
            "VALUES (:id, :uid, :d, :w, 'confirmed')"
        ), {"id": str(uuid.uuid4()), "uid": user_id, "d": day, "w": weight})

    # 5. drop body_weight_kg
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.drop_column("body_weight_kg")


def downgrade() -> None:
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.add_column(sa.Column("body_weight_kg", sa.Float(), nullable=True))
        batch.drop_column("calorie_source")
        batch.drop_column("met_value")
        batch.drop_column("calories_burned")
    op.drop_table("exercise_met_values")
```

- [ ] **Step 4: Run the migration**

```bash
cd backend && source venv/bin/activate
alembic upgrade head
```

Expected: no errors; new table + columns visible via `sqlite3 ../data/jarvis.db ".schema exercise_met_values"` and `".schema physical_fitness_logs"`.

- [ ] **Step 5: Verify seed rows**

```bash
sqlite3 ../data/jarvis.db "SELECT count(*) FROM exercise_met_values WHERE source='seed';"
```

Expected: `30`.

- [ ] **Step 6: Commit**

```bash
git add backend/alembic/versions/*workout_calories*.py
git commit -m "feat(fitness): migrate exercise_met_values + workout calorie cols"
```

---

### Task 4: Update PhysicalFitnessLog model — drop body_weight_kg, add 3 cols

**Files:**
- Modify: `backend/app/domains/fitness/models.py`

- [ ] **Step 1: Edit the model**

```python
# backend/app/domains/fitness/models.py
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class PhysicalFitnessLog(Base):
    __tablename__ = "physical_fitness_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    log_type: Mapped[str] = mapped_column(String(50), nullable=False)
    exercise_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_milestone: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    calories_burned: Mapped[float | None] = mapped_column(Float, nullable=True)
    met_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    calorie_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 2: Run the existing fitness tests to expose all the body_weight_kg call sites**

```bash
cd backend && source venv/bin/activate
pytest tests/domains/test_fitness.py -x
```

Expected: failures referencing `body_weight_kg`. Note them — they'll be cleaned up in Task 5.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/fitness/models.py
git commit -m "feat(fitness): drop body_weight_kg, add calorie cols on PhysicalFitnessLog"
```

---

### Task 5: Update fitness schemas — drop body_weight_kg, add 3 response fields

**Files:**
- Modify: `backend/app/domains/fitness/schemas.py`

- [ ] **Step 1: Edit the schemas**

Replace the three relevant classes:

```python
class FitnessCreate(BaseModel):
    date: Date
    log_type: str
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_milestone: bool = False
    notes: str | None = None
    source_id: str | None = None


class FitnessUpdate(BaseModel):
    date: Date | None = None
    log_type: str | None = None
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_milestone: bool | None = None
    notes: str | None = None
    source_id: str | None = None
    status: str | None = None


class FitnessResponse(BaseModel):
    id: str
    user_id: str
    date: Date
    log_type: str
    exercise_name: str | None
    duration_minutes: int | None
    value: float | None
    unit: str | None
    is_milestone: bool
    calories_burned: float | None
    met_value: float | None
    calorie_source: str | None
    notes: str | None
    source_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
```

- [ ] **Step 2: Update existing fitness test to use `weight` log type instead**

Edit `backend/tests/domains/test_fitness.py`. Replace `test_create_weight_log`:

```python
async def test_post_weight_endpoint(client, auth_headers):
    res = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"date": "2026-04-29", "weight_kg": 75.5},
    )
    assert res.status_code == 200
    assert res.json()["weight_kg"] == 75.5
```

(The old test was creating a fitness log with `log_type="weight"` and `body_weight_kg`. Now weight is a first-class endpoint.)

- [ ] **Step 3: Run tests**

```bash
cd backend && source venv/bin/activate
pytest tests/domains/test_fitness.py -x
```

Expected: green.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/fitness/schemas.py backend/tests/domains/test_fitness.py
git commit -m "feat(fitness): schemas drop body_weight_kg, add calorie fields"
```

---

## Phase 2: Weight helper

### Task 6: `get_current_weight_kg` helper

**Files:**
- Modify: `backend/app/domains/fitness/weight_service.py`
- Test: `backend/tests/domains/test_fitness_calories.py` (new)

- [ ] **Step 1: Write the failing test**

Create `backend/tests/domains/test_fitness_calories.py`:

```python
from datetime import date

import pytest

from app.domains.fitness.weight_service import get_current_weight_kg, upsert_weight


@pytest.fixture
async def user_id(client):
    res = await client.post(
        "/api/auth/register", json={"email": "c@e.com", "password": "p", "name": "C"}
    )
    # Decode JWT or fetch /api/auth/me; simplest: register returns the user id?
    # Check existing tests for pattern. If no id is returned, fetch via /api/auth/me.
    token = res.json()["token"]
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    return me.json()["id"]


async def test_get_current_weight_returns_none_when_no_logs(db_session, user_id):
    assert await get_current_weight_kg(db_session, user_id) is None


async def test_get_current_weight_returns_most_recent(db_session, user_id):
    await upsert_weight(db_session, user_id, 70.0, date(2026, 5, 1))
    await upsert_weight(db_session, user_id, 72.0, date(2026, 5, 10))
    await upsert_weight(db_session, user_id, 71.0, date(2026, 5, 5))
    assert await get_current_weight_kg(db_session, user_id) == 72.0
```

Note on fixtures: use the existing `client` and `db_session` fixtures from `backend/tests/conftest.py`. If `db_session` doesn't exist, check conftest for the right name and adjust. Use the same auth pattern as `tests/domains/test_fitness.py`.

- [ ] **Step 2: Run the test, watch it fail**

```bash
cd backend && source venv/bin/activate
pytest tests/domains/test_fitness_calories.py -x
```

Expected: `ImportError: cannot import name 'get_current_weight_kg'`.

- [ ] **Step 3: Implement the helper**

Append to `backend/app/domains/fitness/weight_service.py`:

```python
async def get_current_weight_kg(db: AsyncSession, user_id: str) -> float | None:
    """Most recent confirmed WeightLog.weight_kg for the user, or None."""
    stmt = (
        select(WeightLog)
        .where(WeightLog.user_id == user_id, WeightLog.status == "confirmed")
        .order_by(WeightLog.date.desc(), WeightLog.created_at.desc())
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    return row.weight_kg if row else None
```

- [ ] **Step 4: Run the test, watch it pass**

```bash
pytest tests/domains/test_fitness_calories.py -x
```

Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/weight_service.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): get_current_weight_kg helper"
```

---

## Phase 3: MET lookup service

### Task 7: `lookup_met` — table hit

**Files:**
- Create: `backend/app/domains/fitness/met_service.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/domains/test_fitness_calories.py`:

```python
from app.domains.fitness.met_seed import seed_met_values
from app.domains.fitness.met_service import lookup_met


async def test_lookup_met_table_hit_seed(db_session):
    await seed_met_values(db_session)
    met, source = await lookup_met(db_session, "running", user_id="u")
    assert met == 9.8
    assert source == "table"


async def test_lookup_met_normalizes_key(db_session):
    await seed_met_values(db_session)
    met, source = await lookup_met(db_session, "  Running  ", user_id="u")
    assert met == 9.8
    assert source == "table"
```

- [ ] **Step 2: Run, watch it fail**

```bash
pytest tests/domains/test_fitness_calories.py -x -k lookup_met
```

Expected: ImportError for `lookup_met`.

- [ ] **Step 3: Write minimal implementation (table only, no AI yet)**

Create `backend/app/domains/fitness/met_service.py`:

```python
"""MET lookup for exercises. Table-first, AI fallback with cache write."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_models import ExerciseMetValue

logger = logging.getLogger(__name__)


def _normalize(name: str) -> str:
    return name.strip().lower()


async def lookup_met(
    db: AsyncSession,
    exercise_name: str,
    user_id: str,
    source_id: str | None = None,
) -> tuple[float | None, str | None]:
    """Returns (met, source) where source is 'table'|'ai_cached'|'ai_fallback'|None.

    On success, also caches AI-discovered values so future lookups hit the table.
    """
    key = _normalize(exercise_name)
    if not key:
        return None, None

    row = (await db.execute(
        select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == key)
    )).scalar_one_or_none()
    if row is not None:
        source = "table" if row.source == "seed" else "ai_cached"
        return row.met, source

    # AI fallback added in Task 8
    return None, None
```

- [ ] **Step 4: Run, watch it pass**

```bash
pytest tests/domains/test_fitness_calories.py -x -k lookup_met
```

Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/met_service.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): lookup_met table hit + key normalization"
```

---

### Task 8: `lookup_met` — AI fallback + cache + audit

**Files:**
- Modify: `backend/app/domains/fitness/met_service.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/domains/test_fitness_calories.py`:

```python
from unittest.mock import AsyncMock, patch

from app.domains.fitness.met_models import ExerciseMetValue


async def test_lookup_met_ai_fallback_caches(db_session, user_id):
    # Empty table — no seed call.
    with patch(
        "app.domains.fitness.met_service.LiteLLMClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.complete = AsyncMock(return_value="6.5")
        met, source = await lookup_met(
            db_session, "underwater basket weaving", user_id=user_id
        )
    assert met == 6.5
    assert source == "ai_fallback"
    # Cached row inserted
    row = (await db_session.execute(
        select(ExerciseMetValue).where(
            ExerciseMetValue.exercise_key == "underwater basket weaving"
        )
    )).scalar_one()
    assert row.source == "ai"
    assert row.met == 6.5


async def test_lookup_met_ai_cached_after_first_fallback(db_session, user_id):
    # Pre-populate as AI-cached
    db_session.add(ExerciseMetValue(
        exercise_key="paddleboarding", met=6.0, source="ai"
    ))
    await db_session.flush()
    met, source = await lookup_met(db_session, "paddleboarding", user_id=user_id)
    assert met == 6.0
    assert source == "ai_cached"


async def test_lookup_met_ai_returns_garbage(db_session, user_id):
    with patch(
        "app.domains.fitness.met_service.LiteLLMClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.complete = AsyncMock(return_value="banana")
        met, source = await lookup_met(db_session, "wibbling", user_id=user_id)
    assert met is None
    assert source is None
    # No row written
    row = (await db_session.execute(
        select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == "wibbling")
    )).scalar_one_or_none()
    assert row is None


async def test_lookup_met_ai_returns_out_of_range(db_session, user_id):
    with patch(
        "app.domains.fitness.met_service.LiteLLMClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.complete = AsyncMock(return_value="50")  # too high
        met, source = await lookup_met(db_session, "lava bathing", user_id=user_id)
    assert met is None
    assert source is None
```

- [ ] **Step 2: Run, watch them fail**

```bash
pytest tests/domains/test_fitness_calories.py -x -k lookup_met
```

Expected: 4 failures (the new tests).

- [ ] **Step 3: Implement AI fallback in `met_service.py`**

Replace the body of `lookup_met` with:

```python
import re

from app.ai.audit import log_llm_call
from app.ai.llm import LiteLLMClient
from app.config import settings

_MET_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")
_MET_MIN = 0.5
_MET_MAX = 20.0


async def lookup_met(
    db: AsyncSession,
    exercise_name: str,
    user_id: str,
    source_id: str | None = None,
) -> tuple[float | None, str | None]:
    key = _normalize(exercise_name)
    if not key:
        return None, None

    row = (await db.execute(
        select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == key)
    )).scalar_one_or_none()
    if row is not None:
        source = "table" if row.source == "seed" else "ai_cached"
        return row.met, source

    # AI fallback
    prompt = (
        f"Return only a single decimal number representing the MET "
        f"(metabolic equivalent of task) value for this exercise: {exercise_name}. "
        "Reply with just the number, no units, no explanation."
    )
    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    try:
        raw = await llm.complete(prompt, temperature=0.0)
    except Exception:
        logger.warning("MET AI fallback failed exercise=%r", exercise_name, exc_info=True)
        return None, None

    m = _MET_RE.match(str(raw))
    if not m:
        logger.warning("MET AI fallback unparseable exercise=%r raw=%r", exercise_name, raw)
        return None, None
    met = float(m.group(1))
    if met < _MET_MIN or met > _MET_MAX:
        logger.warning("MET AI fallback out of range exercise=%r met=%s", exercise_name, met)
        return None, None

    db.add(ExerciseMetValue(exercise_key=key, met=met, source="ai"))
    await db.flush()
    await log_llm_call(
        db=db,
        user_id=user_id,
        action_type="met_lookup",
        input_summary=f"exercise={exercise_name}",
        output_data={"met": met, "key": key},
        model_used=settings.extraction_model,
        source_id=source_id,
    )
    return met, "ai_fallback"
```

- [ ] **Step 4: Run, watch them pass**

```bash
pytest tests/domains/test_fitness_calories.py -x -k lookup_met
```

Expected: 6 passed (2 from Task 7 + 4 new).

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/met_service.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): MET AI fallback with cache write + audit"
```

---

## Phase 4: `estimate_calories` entry point

### Task 9: `estimate_calories` — happy path + all skip reasons

**Files:**
- Create: `backend/app/domains/fitness/calories.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/domains/test_fitness_calories.py`:

```python
from datetime import date as date_

from app.domains.fitness.calories import estimate_calories
from app.domains.fitness.models import PhysicalFitnessLog


def _make_log(**overrides) -> PhysicalFitnessLog:
    defaults = dict(
        user_id="u",
        date=date_(2026, 5, 16),
        log_type="workout",
        exercise_name="running",
        duration_minutes=30,
    )
    defaults.update(overrides)
    return PhysicalFitnessLog(**defaults)


async def test_estimate_calories_happy_path(db_session, user_id):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    log = _make_log(user_id=user_id)

    cals, meta = await estimate_calories(db_session, user_id, log)

    # 9.8 MET * 70 kg * 0.5 h = 343.0
    assert cals == 343.0
    assert meta["met"] == 9.8
    assert meta["source"] == "table"


async def test_estimate_calories_no_duration(db_session, user_id):
    log = _make_log(user_id=user_id, duration_minutes=None)
    cals, meta = await estimate_calories(db_session, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_duration"


async def test_estimate_calories_zero_duration(db_session, user_id):
    log = _make_log(user_id=user_id, duration_minutes=0)
    cals, meta = await estimate_calories(db_session, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_duration"


async def test_estimate_calories_no_weight(db_session, user_id):
    await seed_met_values(db_session)
    log = _make_log(user_id=user_id)
    cals, meta = await estimate_calories(db_session, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_weight"


async def test_estimate_calories_no_met(db_session, user_id):
    # No seed, AI returns garbage
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    log = _make_log(user_id=user_id, exercise_name="invented sport")
    with patch("app.domains.fitness.met_service.LiteLLMClient") as MockClient:
        MockClient.return_value.complete = AsyncMock(return_value="nope")
        cals, meta = await estimate_calories(db_session, user_id, log)
    assert cals is None
    assert meta["reason"] == "no_met"


async def test_estimate_calories_uses_log_type_when_no_exercise_name(db_session, user_id):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    # No exercise_name; log_type="yoga" should be used as the lookup key
    log = _make_log(user_id=user_id, exercise_name=None, log_type="yoga")
    cals, meta = await estimate_calories(db_session, user_id, log)
    # 2.5 * 70 * 0.5 = 87.5
    assert cals == 87.5
    assert meta["source"] == "table"
```

- [ ] **Step 2: Run, watch them fail**

```bash
pytest tests/domains/test_fitness_calories.py -x -k estimate_calories
```

Expected: ImportError for `estimate_calories`.

- [ ] **Step 3: Implement `calories.py`**

```python
# backend/app/domains/fitness/calories.py
"""Calorie estimation for workouts.

Single entry point: estimate_calories(). Both write paths (manual and
AI-suggestion materialization) call this. Estimates are frozen at log
time — never recomputed for unrelated edits.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_service import lookup_met
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import get_current_weight_kg

logger = logging.getLogger(__name__)


async def estimate_calories(
    db: AsyncSession,
    user_id: str,
    log: PhysicalFitnessLog,
) -> tuple[float | None, dict]:
    """Returns (calories_kcal, metadata).

    metadata always has "met" and "source"; when calories is None,
    "reason" is one of: "no_duration", "no_weight", "no_met".
    """
    if not log.duration_minutes or log.duration_minutes <= 0:
        return None, {"met": None, "source": None, "reason": "no_duration"}

    weight_kg = await get_current_weight_kg(db, user_id)
    if weight_kg is None:
        return None, {"met": None, "source": None, "reason": "no_weight"}

    name = log.exercise_name or log.log_type or ""
    met, met_source = await lookup_met(db, name, user_id=user_id, source_id=log.source_id)
    if met is None:
        return None, {"met": None, "source": None, "reason": "no_met"}

    cals = round(met * weight_kg * (log.duration_minutes / 60.0), 1)
    return cals, {"met": met, "source": met_source}
```

- [ ] **Step 4: Run, watch them pass**

```bash
pytest tests/domains/test_fitness_calories.py -x -k estimate_calories
```

Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/calories.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): estimate_calories entry point"
```

---

## Phase 5: Wire into write paths

### Task 10: `create_fitness_log` populates calorie columns

**Files:**
- Modify: `backend/app/domains/fitness/service.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Write the failing integration test**

Append to `tests/domains/test_fitness_calories.py`:

```python
async def test_create_fitness_log_populates_calories(client, auth_headers, db_session, user_id):
    # Seed MET + log a weight first.
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))

    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["calories_burned"] == 343.0
    assert body["met_value"] == 9.8
    assert body["calorie_source"] == "table"


async def test_create_fitness_log_no_weight_no_calories(client, auth_headers, db_session):
    # No WeightLog -> calories null
    await seed_met_values(db_session)
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-16",
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
    )
    assert res.status_code == 200
    assert res.json()["calories_burned"] is None
    assert res.json()["calorie_source"] is None
```

Note: `auth_headers` and `user_id` should refer to the same user — wire that in conftest or use a shared fixture. Check the existing `auth_headers` fixture in `tests/domains/test_fitness.py` for the pattern.

- [ ] **Step 2: Run, watch fail**

```bash
pytest tests/domains/test_fitness_calories.py -x -k create_fitness
```

Expected: `calories_burned` not in response.

- [ ] **Step 3: Modify `service.create_fitness_log`**

Replace the function in `backend/app/domains/fitness/service.py`:

```python
async def create_fitness_log(db: AsyncSession, user_id: str, data: dict) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    fitness_log = PhysicalFitnessLog(user_id=user_id, **data)
    cals, meta = await estimate_calories(db, user_id, fitness_log)
    fitness_log.calories_burned = cals
    fitness_log.met_value = meta.get("met")
    fitness_log.calorie_source = meta.get("source")
    db.add(fitness_log)
    await db.flush()
    logger.info(
        "Fitness log created id=%s user=%s calories=%s source=%s",
        fitness_log.id, user_id, cals, meta.get("source"),
    )
    await db.refresh(fitness_log)
    return fitness_log
```

- [ ] **Step 4: Run, watch pass**

```bash
pytest tests/domains/test_fitness_calories.py -x -k create_fitness
```

Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/service.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): create_fitness_log estimates calories"
```

---

### Task 11: `update_fitness_log` recomputes only when inputs change

**Files:**
- Modify: `backend/app/domains/fitness/service.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/domains/test_fitness_calories.py`:

```python
async def test_update_recomputes_on_duration_change(
    client, auth_headers, db_session, user_id
):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    res = await client.post(
        "/api/fitness/logs", headers=auth_headers,
        json={"date": "2026-05-16", "log_type": "workout",
              "exercise_name": "running", "duration_minutes": 30},
    )
    lid = res.json()["id"]
    # 60 min instead of 30
    upd = await client.patch(
        f"/api/fitness/logs/{lid}", headers=auth_headers,
        json={"duration_minutes": 60},
    )
    assert upd.status_code == 200
    # 9.8 * 70 * 1.0 = 686.0
    assert upd.json()["calories_burned"] == 686.0


async def test_update_recomputes_on_exercise_change(
    client, auth_headers, db_session, user_id
):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    res = await client.post(
        "/api/fitness/logs", headers=auth_headers,
        json={"date": "2026-05-16", "log_type": "workout",
              "exercise_name": "running", "duration_minutes": 30},
    )
    lid = res.json()["id"]
    upd = await client.patch(
        f"/api/fitness/logs/{lid}", headers=auth_headers,
        json={"exercise_name": "yoga"},
    )
    # 2.5 * 70 * 0.5 = 87.5
    assert upd.json()["calories_burned"] == 87.5
    assert upd.json()["met_value"] == 2.5


async def test_update_does_not_recompute_on_notes_change(
    client, auth_headers, db_session, user_id
):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    res = await client.post(
        "/api/fitness/logs", headers=auth_headers,
        json={"date": "2026-05-16", "log_type": "workout",
              "exercise_name": "running", "duration_minutes": 30},
    )
    lid = res.json()["id"]
    original_cals = res.json()["calories_burned"]
    # Change weight in the meantime
    await upsert_weight(db_session, user_id, 80.0, date_(2026, 5, 17))
    upd = await client.patch(
        f"/api/fitness/logs/{lid}", headers=auth_headers,
        json={"notes": "felt good"},
    )
    # Calories should NOT have changed despite weight change.
    assert upd.json()["calories_burned"] == original_cals
```

- [ ] **Step 2: Run, watch fail**

```bash
pytest tests/domains/test_fitness_calories.py -x -k "update_recomputes or update_does_not"
```

- [ ] **Step 3: Modify `update_fitness_log`**

Replace the function in `backend/app/domains/fitness/service.py`:

```python
RECOMPUTE_TRIGGERS = {"duration_minutes", "exercise_name", "log_type"}


async def update_fitness_log(
    db: AsyncSession, fitness_log: PhysicalFitnessLog, data: dict
) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    should_recompute = bool(RECOMPUTE_TRIGGERS & data.keys())
    for key, value in data.items():
        setattr(fitness_log, key, value)
    if should_recompute:
        cals, meta = await estimate_calories(db, fitness_log.user_id, fitness_log)
        fitness_log.calories_burned = cals
        fitness_log.met_value = meta.get("met")
        fitness_log.calorie_source = meta.get("source")
    await db.flush()
    await db.refresh(fitness_log)
    logger.info("Fitness log updated id=%s user=%s recomputed=%s",
                fitness_log.id, fitness_log.user_id, should_recompute)
    return fitness_log
```

- [ ] **Step 4: Run, watch pass**

```bash
pytest tests/domains/test_fitness_calories.py -x -k "update_recomputes or update_does_not"
```

Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/fitness/service.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): update recomputes calories only when inputs change"
```

---

### Task 12: AI suggestion materialization populates calories

**Files:**
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/app/ai/schemas.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Drop `body_weight_kg` from `ExtractedFitness`**

In `backend/app/ai/schemas.py`:

```python
class ExtractedFitness(BaseModel):
    log_type: str
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_pr: bool = False
    notes: str | None = None
```

- [ ] **Step 2: Write the failing test**

Append to `tests/domains/test_fitness_calories.py`:

```python
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import _materialize_fitness, approve_suggestion


async def test_materialize_fitness_populates_calories(db_session, user_id):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))
    s = Suggestion(
        user_id=user_id,
        type="workout",
        body_text="ran 30 min",
        parsed_data={
            "log_type": "workout",
            "exercise_name": "running",
            "duration_minutes": 30,
        },
        status="pending",
    )
    db_session.add(s)
    await db_session.flush()
    record = await _materialize_fitness(db_session, user_id, s)
    assert record.calories_burned == 343.0
    assert record.met_value == 9.8
    assert record.calorie_source == "table"
```

- [ ] **Step 3: Run, watch fail**

```bash
pytest tests/domains/test_fitness_calories.py -x -k materialize_fitness
```

Expected: `_materialize_fitness` is sync; `body_weight_kg` not on ExtractedFitness anyway.

- [ ] **Step 4: Make `_materialize_fitness` async + drop body_weight_kg + estimate**

In `backend/app/domains/suggestions/service.py`:

```python
async def _materialize_fitness(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    parsed = suggestion.parsed_data
    record = PhysicalFitnessLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        log_type=parsed.get("log_type", "workout"),
        exercise_name=parsed.get("exercise_name"),
        duration_minutes=parsed.get("duration_minutes"),
        value=parsed.get("value"),
        unit=parsed.get("unit"),
        is_milestone=parsed.get("is_milestone", False),
        notes=parsed.get("notes"),
        status="confirmed",
    )
    cals, meta = await estimate_calories(db, user_id, record)
    record.calories_burned = cals
    record.met_value = meta.get("met")
    record.calorie_source = meta.get("source")
    db.add(record)
    return record
```

- [ ] **Step 5: Update `approve_suggestion` to await sync handlers conditionally**

The existing `MATERIALIZE_MAP` calls handlers synchronously via `record = handler(...)`. Now `_materialize_fitness` is async. Search the dispatcher:

```bash
grep -n "handler(db" backend/app/domains/suggestions/service.py
```

Update the dispatch logic in `approve_suggestion` so async handlers get awaited. The cleanest path: add `_materialize_fitness` to the special-case branch alongside `_async_meal` / `_async_weight`. In `MATERIALIZE_MAP` change the value for `"workout"` to `("fitness", "_async_fitness")` and add the branch:

```python
async def approve_suggestion(db: AsyncSession, suggestion: Suggestion) -> dict:
    entry = MATERIALIZE_MAP.get(suggestion.type)
    if entry is None:
        raise ValueError(f"Unknown suggestion type: {suggestion.type}")
    table_name, handler = entry
    if handler == "_async_meal":
        record = await _materialize_nutrition_async(db, suggestion.user_id, suggestion)
    elif handler == "_async_weight":
        record = await _materialize_weight_async(db, suggestion.user_id, suggestion)
    elif handler == "_async_fitness":
        record = await _materialize_fitness(db, suggestion.user_id, suggestion)
    else:
        record = handler(db, suggestion.user_id, suggestion)
        if record is None and suggestion.type == "goal_nudge":
            await _apply_goal_nudge(db, suggestion.user_id, suggestion)
    suggestion.status = "approved"
    suggestion.resolved_at = datetime.now(UTC)
    logger.info(
        "Suggestion approved id=%s type=%s table=%s user=%s",
        suggestion.id, suggestion.type, table_name, suggestion.user_id,
    )
    await db.flush()
    return {"table": table_name, "id": record.id if record else None}
```

And:

```python
MATERIALIZE_MAP = {
    "task": ("tasks", _materialize_task),
    "workout": ("fitness", "_async_fitness"),
    # ... rest unchanged
}
```

- [ ] **Step 6: Run all suggestion + calorie tests**

```bash
pytest tests/domains/test_fitness_calories.py tests/domains/ -k "materialize or approve or suggest" -x
```

Expected: green. If any other tests rely on `body_weight_kg` in `ExtractedFitness`, fix them.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/app/ai/schemas.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): AI workout materialization estimates calories"
```

---

### Task 13: Update AI extraction prompt — drop body_weight_kg field guidance

**Files:**
- Modify: `backend/app/ai/prompts.py`

- [ ] **Step 1: Find references**

```bash
grep -n "body_weight_kg" backend/app/ai/prompts.py
```

The current workout extraction guidance reads:
```
"  - workout: {log_type, exercise_name, duration_minutes, value, unit, is_pr, notes}\n"
```
(per Read at line 73, no body_weight_kg already — confirm). If `body_weight_kg` appears anywhere in `prompts.py`, remove it.

- [ ] **Step 2: Run extraction tests**

```bash
pytest tests/ -k extraction -x
```

Expected: green.

- [ ] **Step 3: Commit (if there were edits)**

```bash
git add backend/app/ai/prompts.py
git commit -m "chore(ai): remove body_weight_kg from workout extraction guidance"
```

If no edits were needed, skip the commit and proceed.

---

### Task 13b: Inject calorie preview into workout suggestion parsed_data

The bell card reads `calories_burned` etc. from `suggestion.parsed_data`, not from the eventual `PhysicalFitnessLog` row. Without this preview the chip never renders pre-approval. We compute the preview using the **table only** (no AI call here) so capture stays fast; the AI fallback still runs at materialization time.

**Files:**
- Modify: `backend/app/domains/fitness/capture.py`
- Modify: `backend/tests/domains/test_fitness_calories.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/domains/test_fitness_calories.py`:

```python
async def test_capture_workout_includes_calorie_preview(
    client, auth_headers, db_session, user_id
):
    await seed_met_values(db_session)
    await upsert_weight(db_session, user_id, 70.0, date_(2026, 5, 16))

    # Mock the extraction engine to return a deterministic workout item
    from unittest.mock import AsyncMock, patch
    fake = AsyncMock()
    fake.run = AsyncMock(return_value=type("R", (), {
        "items": [type("I", (), {
            "type": "workout",
            "body_text": "ran 30 min",
            "parsed_data": {
                "log_type": "workout",
                "exercise_name": "running",
                "duration_minutes": 30,
            },
            "goal_id": None,
        })()],
    })())
    with patch("app.domains.fitness.capture.ExtractionEngine", return_value=fake):
        res = await client.post(
            "/api/fitness/capture", headers=auth_headers,
            json={"text": "ran 30 min", "source_type": "fitness_page"},
        )
    assert res.status_code == 200
    workout = next(s for s in res.json()["suggestions"] if s["type"] == "workout")
    assert workout["parsed_data"]["calories_burned"] == 343.0
    assert workout["parsed_data"]["met_value"] == 9.8
    assert workout["parsed_data"]["calorie_source"] == "table"
```

- [ ] **Step 2: Run, watch fail**

```bash
cd backend && source venv/bin/activate
pytest tests/domains/test_fitness_calories.py -x -k capture_workout
```

Expected: `calories_burned` not in parsed_data.

- [ ] **Step 3: Add a capture-time preview helper**

Add to `backend/app/domains/fitness/calories.py`:

```python
async def preview_calories_from_parsed(
    db: AsyncSession,
    user_id: str,
    parsed_data: dict,
) -> dict:
    """Compute a table-only calorie preview to embed in suggestion.parsed_data.

    Skips the AI fallback to keep capture fast — the AI call happens at
    materialization time. Returns the parsed_data dict augmented with
    calories_burned / met_value / calorie_source (all may be None).
    """
    from app.domains.fitness.met_models import ExerciseMetValue
    from app.domains.fitness.met_service import _normalize
    from app.domains.fitness.weight_service import get_current_weight_kg
    from sqlalchemy import select

    out = dict(parsed_data)
    duration = parsed_data.get("duration_minutes")
    name = parsed_data.get("exercise_name") or parsed_data.get("log_type") or ""
    if not duration or duration <= 0 or not name:
        out["calories_burned"] = None
        out["met_value"] = None
        out["calorie_source"] = None
        return out

    weight_kg = await get_current_weight_kg(db, user_id)
    if weight_kg is None:
        out["calories_burned"] = None
        out["met_value"] = None
        out["calorie_source"] = None
        return out

    row = (await db.execute(
        select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == _normalize(name))
    )).scalar_one_or_none()
    if row is None:
        out["calories_burned"] = None
        out["met_value"] = None
        out["calorie_source"] = None
        return out

    source = "table" if row.source == "seed" else "ai_cached"
    out["calories_burned"] = round(row.met * weight_kg * (duration / 60.0), 1)
    out["met_value"] = row.met
    out["calorie_source"] = source
    return out
```

- [ ] **Step 4: Wire it into the capture flow**

In `backend/app/domains/fitness/capture.py`, replace the suggestion-creation loop:

```python
from app.domains.fitness.calories import preview_calories_from_parsed

# ...inside capture_text after `result.items = await enrich_meal_extractions(...)`:
    suggestions = []
    issues: list[str] = []
    for item in result.items:
        parsed = item.parsed_data or {}
        if item.type == "workout":
            parsed = await preview_calories_from_parsed(db, user_id, parsed)
        s = await create_suggestion(
            db, user_id,
            {
                "input_source_id": src.id, "type": item.type,
                "body_text": item.body_text, "parsed_data": parsed,
                "goal_id": item.goal_id,
            },
        )
        suggestions.append(s)
        for issue in (parsed or {}).get("resolution_issues", []) or []:
            issues.append(issue)
```

- [ ] **Step 5: Run, watch pass**

```bash
pytest tests/domains/test_fitness_calories.py -x -k capture_workout
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/fitness/calories.py backend/app/domains/fitness/capture.py backend/tests/domains/test_fitness_calories.py
git commit -m "feat(fitness): table-only calorie preview on workout suggestion"
```

---

## Phase 6: Frontend chip

### Task 14: Update API types

**Files:**
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Find the FitnessLog type**

```bash
grep -n "body_weight_kg\|FitnessLog\|PhysicalFitnessLog" frontend/src/types/api.ts
```

- [ ] **Step 2: Update the type**

Replace `body_weight_kg` with the three new fields. Example diff (apply to whatever the type is actually named):

```typescript
// before
body_weight_kg: number | null;

// after
calories_burned: number | null;
met_value: number | null;
calorie_source: "table" | "ai_cached" | "ai_fallback" | null;
```

If there's no `FitnessLog` type because the frontend doesn't fetch logs directly, skip — only the parsed_data shape on `Suggestion` matters here.

- [ ] **Step 3: Type-check**

```bash
cd frontend && npm run build
```

Expected: no TypeScript errors. If errors point to test fixtures using `body_weight_kg`, update those fixtures in the same commit.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/__tests__/
git commit -m "chore(types): drop body_weight_kg, add calorie fields"
```

---

### Task 15: `CaloriesChip` component

**Files:**
- Create: `frontend/src/components/CaloriesChip.tsx`
- Test: `frontend/src/__tests__/components/CaloriesChip.test.tsx`

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/__tests__/components/CaloriesChip.test.tsx
import { render, screen } from "@testing-library/react";
import { CaloriesChip } from "../../components/CaloriesChip";

describe("CaloriesChip", () => {
  it("renders calories with flame icon", () => {
    render(
      <CaloriesChip
        calories={210}
        met={7.0}
        durationMinutes={30}
        source="table"
      />
    );
    expect(screen.getByText(/~210 kcal/)).toBeInTheDocument();
  });

  it("returns null when calories is null", () => {
    const { container } = render(
      <CaloriesChip
        calories={null}
        met={null}
        durationMinutes={30}
        source={null}
      />
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("tooltip shows the math", () => {
    render(
      <CaloriesChip
        calories={210}
        met={7.0}
        durationMinutes={30}
        source="ai_fallback"
      />
    );
    const chip = screen.getByText(/~210 kcal/).closest("span");
    expect(chip).toHaveAttribute(
      "title",
      "~210 kcal · 7 MET × 30 min (ai_fallback)"
    );
  });
});
```

- [ ] **Step 2: Run, watch fail**

```bash
cd frontend && npm test -- --run CaloriesChip
```

Expected: 3 failures.

- [ ] **Step 3: Implement the component**

```typescript
// frontend/src/components/CaloriesChip.tsx
interface CaloriesChipProps {
  calories: number | null;
  met: number | null;
  durationMinutes: number | null;
  source: "table" | "ai_cached" | "ai_fallback" | null;
}

export function CaloriesChip({ calories, met, durationMinutes, source }: CaloriesChipProps) {
  if (calories === null) return null;
  const tooltip =
    met !== null && durationMinutes !== null && source !== null
      ? `~${calories} kcal · ${met} MET × ${durationMinutes} min (${source})`
      : `~${calories} kcal`;
  return (
    <span
      title={tooltip}
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs bg-accent-gold/10 text-accent-gold"
    >
      🔥 ~{calories} kcal
    </span>
  );
}
```

- [ ] **Step 4: Run, watch pass**

```bash
cd frontend && npm test -- --run CaloriesChip
```

Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/CaloriesChip.tsx frontend/src/__tests__/components/CaloriesChip.test.tsx
git commit -m "feat(fitness): CaloriesChip component"
```

---

### Task 16: Show chip in `BellCard.WorkoutDetails`

**Files:**
- Modify: `frontend/src/components/BellCard.tsx`

- [ ] **Step 1: Drop `body_weight_kg` from the FIELD_LABELS map**

Open `frontend/src/components/BellCard.tsx`, find line 142:
```typescript
body_weight_kg: "Body weight (kg)",
```
Remove it.

- [ ] **Step 2: Update `WorkoutDetails`**

Replace the function (around line 227) with:

```typescript
function WorkoutDetails({ parsedData }: { parsedData: Record<string, unknown> }) {
  const cals = (parsedData.calories_burned as number | null) ?? null;
  const met = (parsedData.met_value as number | null) ?? null;
  const dur = (parsedData.duration_minutes as number | null) ?? null;
  const source = (parsedData.calorie_source as
    | "table"
    | "ai_cached"
    | "ai_fallback"
    | null) ?? null;
  return (
    <div className="text-xs text-text-secondary flex items-center gap-2">
      <span>
        {(parsedData.exercise_name as string) ?? "Workout"} ·{" "}
        {dur ?? "—"} min
      </span>
      <CaloriesChip calories={cals} met={met} durationMinutes={dur} source={source} />
    </div>
  );
}
```

Add the import at the top of the file:
```typescript
import { CaloriesChip } from "./CaloriesChip";
```

- [ ] **Step 3: Run frontend tests**

```bash
cd frontend && npm test -- --run
```

Expected: all green. If any BellCard test fails because parsed_data doesn't include calorie fields, that's fine — chip simply doesn't render. Update any test that asserts on the precise text content of WorkoutDetails.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/BellCard.tsx
git commit -m "feat(fitness): show calories chip on workout bell card"
```

---

## Phase 7: Smoke test the whole flow

### Task 17: End-to-end manual sanity check

**Files:** none

- [ ] **Step 1: Run the full backend test suite**

```bash
cd backend && source venv/bin/activate
pytest -x
```

Expected: all green. Fix any unrelated breakage exposed by the schema/model changes (most likely candidates: `tests/domains/test_fitness*.py`, `test_fitness_capture.py`, `test_models_smoke.py`, suggestions tests).

- [ ] **Step 2: Run the full frontend test suite**

```bash
cd frontend && npm test -- --run
```

- [ ] **Step 3: Boot dev environment and try a workout**

```bash
make dev
```

Then in the UI:
1. Make sure the test user has a recent weight log (post one if not).
2. Capture text: "ran 30 min today" via the fitness page or the bell.
3. Approve the workout suggestion in the bell.
4. Verify the workout card shows the 🔥 chip with sensible calories.

- [ ] **Step 4: Try an unknown exercise to exercise the AI fallback**

Capture: "did 20 minutes of underwater basket weaving today"
Approve, check that:
- Workout card shows a chip with calories.
- `sqlite3 data/jarvis.db "SELECT * FROM exercise_met_values WHERE source='ai';"` shows the new row.
- `sqlite3 data/jarvis.db "SELECT * FROM ai_audit_logs WHERE action_type='met_lookup' ORDER BY created_at DESC LIMIT 1;"` shows the audit entry.

- [ ] **Step 5: Final commit if any cleanup**

```bash
git status
# If anything was tweaked: stage and commit.
```

---

## Self-review (already done by plan author; left here for traceability)

**Spec coverage:**
- ✅ MET formula and source: Tasks 7–9
- ✅ exercise_met_values table + seeding: Tasks 1–3
- ✅ Three new columns + drop body_weight_kg: Tasks 3–4
- ✅ Backfill from body_weight_kg into weight_logs: Task 3 step 3
- ✅ get_current_weight_kg helper: Task 6
- ✅ estimate_calories with all skip reasons + normalization: Tasks 7, 9
- ✅ AI fallback validation (range + parse) + audit: Task 8
- ✅ Manual create + update (smart recompute): Tasks 10–11
- ✅ Suggestion materialization: Task 12
- ✅ Calorie preview on suggestion (so chip renders pre-approval): Task 13b
- ✅ Schema cleanup (`body_weight_kg` removal): Tasks 5, 12, 14, 16
- ✅ Frontend chip with tooltip showing math (no weight): Task 15
- ✅ Bell card integration: Task 16
- ✅ AI extraction prompt cleanup: Task 13

**Type consistency:**
- `calories_burned: float | None`, `met_value: float | None`, `calorie_source: str | None` — same in model, schema, frontend type, component prop.
- `_normalize` lowercases + strips — same in `met_service` and `met_seed` (the seed list uses lowercase keys directly).
- `RECOMPUTE_TRIGGERS` uses `duration_minutes`, `exercise_name`, `log_type` — matches the lookup precedence in `estimate_calories`.

**Open considerations passed through to plan:**
- Synchronous AI fallback (per spec). Latency: one extra LLM call on first occurrence of a novel exercise; cached forever after.
- Backfill in migration is best-effort: skips where a WeightLog already exists for that user/date, never overwrites.
