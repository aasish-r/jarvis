# Phase 9: Planner Models + compute_day Boundary - Pattern Map

**Mapped:** 2026-05-25
**Files analyzed:** 12 new/modified files
**Analogs found:** 12 / 12

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `backend/app/domains/planner/__init__.py` | config | N/A | `backend/app/domains/guidelines/__init__.py` | exact |
| `backend/app/domains/planner/models.py` | model | CRUD | `backend/app/domains/goals/models.py` | exact |
| `backend/app/domains/planner/schemas.py` | schema | request-response | `backend/app/domains/guidelines/schemas.py` | exact |
| `backend/app/domains/planner/service.py` | service | CRUD | `backend/app/domains/guidelines/service.py` | exact |
| `backend/app/domains/planner/router.py` | controller | request-response | `backend/app/domains/guidelines/router.py` | exact |
| `backend/app/domains/planner/compute_day.py` | service | request-response | `backend/app/domains/wellbeing/service.py` | exact |
| `backend/app/core/time.py` | utility | transform | `backend/app/core/time.py` (self-extend) | exact |
| `backend/app/domains/tasks/service.py` | service | CRUD | `backend/app/domains/tasks/service.py` (self-extend) | exact |
| `backend/alembic/versions/*_add_time_blocks.py` | migration | batch | `backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py` | exact |
| `backend/tests/domains/test_planner_compute_day.py` | test | request-response | `backend/tests/domains/test_gcal_service.py` | role-match |
| `backend/tests/domains/test_planner_slot_crud.py` | test | CRUD | `backend/tests/domains/test_guidelines.py` | exact |
| `backend/tests/test_core_time_week_bounds.py` | test | transform | `backend/tests/domains/test_gcal_service.py` | role-match |

## Pattern Assignments

### `backend/app/domains/planner/__init__.py` (config, N/A)

**Analog:** `backend/app/domains/guidelines/__init__.py`

Empty file. All domains use an empty `__init__.py` -- no barrel exports per project convention.

---

### `backend/app/domains/planner/models.py` (model, CRUD)

**Analog:** `backend/app/domains/goals/models.py`

**Imports pattern** (lines 1-7):
```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base
```

**Core model pattern** (goals/models.py lines 10-28):
```python
class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

**Guidelines model precedent for TEXT enum columns** (guidelines/models.py lines 17-19):
```python
    # 'time_budget' | 'rule' (no CHECK — D-02 keeps future kinds like 'frequency_budget' additive)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    is_hard: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
```

**Task model precedent for DateTime columns** (tasks/models.py lines 11-12):
```python
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
```

**Note on junction table:** The junction `time_block_tasks` can be modeled as either a plain `Table(...)` object (for `relationship(..., secondary=...)`) or as a full ORM class. CONTEXT D-08 says no payload columns, so `secondary=Table(...)` is cleanest. Use `relationship("Task", secondary=time_block_tasks, lazy="selectin")` on TimeBlock for eager-loading in compute_day.

---

### `backend/app/domains/planner/schemas.py` (schema, request-response)

**Analog:** `backend/app/domains/guidelines/schemas.py`

**Imports pattern** (guidelines/schemas.py lines 1-3):
```python
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
```

**Response model with from_attributes** (guidelines/schemas.py lines 157-170):
```python
class GuidelineResponse(BaseModel):
    """Response schema — mirrors ORM fields. ``params`` is rendered as a plain dict."""

    id: str
    user_id: str
    kind: str
    is_hard: bool
    dow_mask: str
    status: str
    params: dict
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
```

**Literal-typed enum validation** (guidelines/schemas.py lines 44-51):
```python
class TimeBudgetParams(BaseModel):
    """time_budget kind params: category + target + period (CONTEXT D-03/D-06)."""

    kind: Literal["time_budget"] = "time_budget"
    category: Literal["deep_work", "errand", "admin", "creative", "social", "exercise"]
    target_minutes: int = Field(gt=0)
    period: Literal["daily", "weekly"]
```

**Create schema with optional fields** (goals/schemas.py lines 7-15):
```python
class GoalCreate(BaseModel):
    name: str
    description: str = ""
    why: str = ""
    category: str = "general"
    target_value: float | None = None
    target_unit: str | None = None
    deadline: date | None = None
```

---

### `backend/app/domains/planner/service.py` (service, CRUD)

**Analog:** `backend/app/domains/guidelines/service.py`

**Imports pattern** (guidelines/service.py lines 1-6):
```python
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.guidelines.models import Guideline
```

**CRUD create pattern** (guidelines/service.py lines 31-37):
```python
async def create_guideline(db: AsyncSession, user_id: str, data: dict) -> Guideline:
    guideline = Guideline(user_id=user_id, **data)
    db.add(guideline)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline created id=%s user=%s", guideline.id, user_id)
    return guideline
```

**CRUD update pattern with allowlist** (guidelines/service.py lines 44-59):
```python
_UPDATABLE_FIELDS = frozenset({"kind", "params", "is_hard", "dow_mask", "status"})

async def update_guideline(db: AsyncSession, guideline: Guideline, data: dict) -> Guideline:
    if not data:
        return guideline
    for key, value in data.items():
        if key not in _UPDATABLE_FIELDS:
            continue
        setattr(guideline, key, value)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline updated id=%s user=%s", guideline.id, guideline.user_id)
    return guideline
```

**Soft-delete / archive pattern** (guidelines/service.py lines 63-69):
```python
async def archive_guideline(db: AsyncSession, guideline: Guideline) -> Guideline:
    """Soft delete — set status='archived' (D-09). NO hard-delete is exposed."""
    guideline.status = "archived"
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline archived id=%s user=%s", guideline.id, guideline.user_id)
    return guideline
```

**Cross-domain service call pattern** (tasks/service.py lines 98-109):
```python
async def schedule_task(
    db: AsyncSession, task: Task, scheduled_date: date, scheduled_time: time | None = None
) -> Task:
    old_status = task.status
    task.scheduled_date = scheduled_date
    task.scheduled_time = scheduled_time
    task.status = "scheduled"
    await db.flush()
    await log_event(db, task.id, task.user_id, old_status, "scheduled")
    await db.refresh(task)
    logger.info("Task scheduled id=%s date=%s user=%s", task.id, scheduled_date, task.user_id)
    return task
```

---

### `backend/app/domains/planner/router.py` (controller, request-response)

**Analog:** `backend/app/domains/guidelines/router.py`

**Imports pattern** (guidelines/router.py lines 1-20):
```python
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.guidelines.schemas import (
    GuidelineCreate,
    GuidelineResponse,
    GuidelineUpdate,
)
from app.domains.guidelines.service import (
    archive_guideline,
    create_guideline,
    get_guideline,
    list_guidelines,
    update_guideline,
)
```

**Router declaration** (guidelines/router.py line 24):
```python
router = APIRouter(prefix="/api/guidelines", tags=["guidelines"])
```

**GET endpoint with query param** (guidelines/router.py lines 27-34):
```python
@router.get("", response_model=list[GuidelineResponse])
async def list_guidelines_route(
    status: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await list_guidelines(db, current_user.id, status=status)
    return [GuidelineResponse.model_validate(g) for g in items]
```

**POST endpoint** (guidelines/router.py lines 37-46):
```python
@router.post("", response_model=GuidelineResponse)
async def create_guideline_route(
    req: GuidelineCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    guideline = await create_guideline(db, current_user.id, req.model_dump())
    return GuidelineResponse.model_validate(guideline)
```

**PATCH endpoint with 404 guard** (guidelines/router.py lines 62-85):
```python
@router.patch("/{guideline_id}", response_model=GuidelineResponse)
async def update_guideline_route(
    guideline_id: str,
    req: GuidelineUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    guideline = await get_guideline(db, current_user.id, guideline_id)
    if not guideline:
        logger.info("Guideline not found id=%s user=%s", guideline_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")
    data = req.model_dump(exclude_unset=True)
    updated = await update_guideline(db, guideline, data)
    return GuidelineResponse.model_validate(updated)
```

**DELETE endpoint (soft-delete)** (guidelines/router.py lines 88-100):
```python
@router.delete("/{guideline_id}")
async def delete_guideline_route(
    guideline_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DELETE archives (D-09); hard delete is not exposed to the user."""
    guideline = await get_guideline(db, current_user.id, guideline_id)
    if not guideline:
        logger.info("Guideline not found id=%s user=%s", guideline_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")
    await archive_guideline(db, guideline)
    return {"ok": True}
```

---

### `backend/app/domains/planner/compute_day.py` (service, request-response)

**Analog:** `backend/app/domains/wellbeing/service.py`

**Single-boundary function signature** (wellbeing/service.py lines 214-224):
```python
async def summary(
    db: AsyncSession,
    user_id: str,
    start: date,
    end: date,
    *,
    group_by: str | None = None,
    focus_blocks: list[tuple[datetime, datetime]] | None = None,
) -> dict:
    """The extraction-ready boundary. Returns the summary dict per the spec."""
    start_dt, end_dt = _range_bounds(start, end)
```

**Structured return shape** (wellbeing/service.py lines 305-313):
```python
    return {
        "range": {"start": start, "end": end},
        "totals": totals,
        "by_domain": by_domain_list,
        "by_category": by_category_list,
        "by_hour": by_hour,
        "top_distractions": top_distractions,
        "focus_block_compliance": focus_compliance,
    }
```

**Day-bounds usage from core/time.py** (gcal/service.py lines 238-239):
```python
    start_utc, end_utc = await day_bounds(db, user_id, d)
```

**Cross-domain read call** (gcal/service.py lines 217-253 -- `list_events_for_day` is called by compute_day):
```python
async def list_events_for_day(db: AsyncSession, user_id: str, d: date) -> list[dict]:
    """Read-through events.list per RESEARCH Pattern 3.
    Returns ``[]`` (NOT raising) when the connection is missing..."""
    conn = await _get_connection(db, user_id)
    if conn is None or conn.status != "active":
        return []
```

**Guidelines consumer contract** (guidelines/service.py lines 11-21):
```python
async def list_guidelines(
    db: AsyncSession, user_id: str, status: str | None = None
) -> list[Guideline]:
    """Locked consumer-contract signature for Phase 9/10/11 reads (D-16)."""
    stmt = select(Guideline).where(Guideline.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Guideline.status == status)
    result = await db.execute(stmt)
    items = list(result.scalars().all())
    return items
```

**Note:** compute_day diverges from wellbeing.summary() by returning a Pydantic model (D-01) instead of a plain dict. The return statement will be `return DayPlan(...)` instead of `return {...}`.

---

### `backend/app/core/time.py` (utility, transform) -- ADD `week_bounds`

**Analog:** Self (existing `day_bounds` function)

**`day_bounds` pattern to mirror** (core/time.py lines 24-29):
```python
async def day_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]:
    """Return the (start_utc, end_utc) tz-aware UTC instants bracketing the user's local day `d`."""
    tz = await _user_tz(db, user_id)
    local_start = datetime.combine(d, time(0, 0, 0), tzinfo=tz)
    local_end = local_start + timedelta(days=1)
    return (local_start.astimezone(UTC), local_end.astimezone(UTC))
```

**New `week_bounds` should mirror this pattern exactly**, substituting 7 days for 1 and anchoring to Monday. Signature: `async def week_bounds(db: AsyncSession, user_id: str, d: date) -> tuple[datetime, datetime]`.

---

### `backend/app/domains/tasks/service.py` -- ADD `has_committed_block`

**Analog:** Self (existing query patterns)

**Existing query pattern** (tasks/service.py lines 51-60):
```python
async def get_task(db: AsyncSession, user_id: str, task_id: str) -> Task | None:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    task = result.scalar_one_or_none()
    if task is None:
        return None
```

**Pattern for the new helper** (cross-domain JOIN read):
```python
async def has_committed_block(db: AsyncSession, user_id: str, task_id: str) -> bool:
    """Phase 9 D-17: True if task has any future planned slot."""
    from app.domains.planner.models import TimeBlock, TimeBlockTask
    stmt = (
        select(TimeBlock.id)
        .join(TimeBlockTask)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlockTask.task_id == task_id,
            TimeBlock.status == "planned",
            TimeBlock.ends_at >= datetime.now(UTC),
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None
```

---

### `backend/alembic/versions/*_add_time_blocks.py` (migration, batch)

**Analog:** `backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py`

**Full migration pattern** (guidelines migration, all lines):
```python
"""add guidelines table — Phase 7

Revision ID: guidelines_2607
Revises: rcmp_rollups_2605
Create Date: 2026-05-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "guidelines_2607"
down_revision: str | Sequence[str] | None = "rcmp_rollups_2605"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "guidelines",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("is_hard", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("dow_mask", sa.String(length=7), nullable=False, server_default="MTWTFSS"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_guidelines_user_id"),
        "guidelines",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_guidelines_user_status",
        "guidelines",
        ["user_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_guidelines_user_status", table_name="guidelines")
    op.drop_index(op.f("ix_guidelines_user_id"), table_name="guidelines")
    op.drop_table("guidelines")
```

**Key:** Phase 9 migration creates TWO tables (`time_blocks` + `time_block_tasks`) and THREE indices (composite `(user_id, starts_at)` on `time_blocks`, composite PK on junction, and `(task_id)` on junction). Use `op.create_table(...)` for both, then `op.create_index(...)` for the composite. The junction's PK gives bidirectional lookup via its composite PK.

---

### `backend/tests/domains/test_planner_compute_day.py` (test, request-response)

**Analog:** `backend/tests/domains/test_gcal_service.py` (service-level tests with direct DB manipulation)

**Test imports + fixtures pattern** (test_gcal_service.py lines 1-16):
```python
"""Service-layer tests for app.domains.gcal.service (D-22 boundary)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.domains.gcal import client as gcal_client
from app.domains.gcal import service
from app.domains.gcal.models import GCalCalendar, GCalConnection
```

**Direct service call test style** (test_gcal_service.py lines 43-80):
```python
@pytest.mark.asyncio
async def test_connect_persists_encrypted_refresh_and_default_selection(
    db, sample_user, mock_gcal_client
):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [...]
    conn = await service.connect(db, sample_user.id, code="4/0fake")

    assert conn.status == "active"
    assert conn.email == "alex@example.com"
```

**Note:** `compute_day` tests will call the service function directly with `db` + `sample_user.id` + a date, after seeding `time_blocks`, `tasks`, and mocking `gcal.list_events_for_day` and `guidelines.list_guidelines`. Use `monkeypatch` for the cross-domain calls.

---

### `backend/tests/domains/test_planner_slot_crud.py` (test, CRUD)

**Analog:** `backend/tests/domains/test_guidelines.py`

**HTTP test fixture pattern** (test_guidelines.py lines 9-24):
```python
_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "guideline@example.com",
            "password": _TEST_PASSWORD,
            "name": "Test",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]
```

**CRUD test through HTTP** (test_guidelines.py lines 30-52):
```python
async def test_create_time_budget(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
            "dow_mask": "MTWTF--",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["kind"] == "time_budget"
    assert body["is_hard"] is False
```

**User isolation test** (test_guidelines.py lines 362-401):
```python
async def test_user_scoping(client, auth_and_user):
    headers_a, _user_a_id = auth_and_user
    # User A creates...
    # Register User B...
    # User B cannot see User A's data
```

---

### `backend/tests/test_core_time_week_bounds.py` (test, transform)

**Analog:** `backend/tests/domains/test_gcal_service.py` (service-level, direct call with `db` fixture)

**Pattern:** Direct async test calling the utility function with different inputs:
```python
@pytest.mark.asyncio
async def test_week_bounds_monday_anchored(db, sample_user):
    # Set user timezone, then call week_bounds with various dates
    # Assert start is Monday 00:00 local -> UTC, end is next Monday 00:00 local -> UTC
```

Uses `db` + `sample_user` fixtures from conftest.py. The `sample_user` already has `timezone='Asia/Kolkata'` default.

---

## Shared Patterns

### Authentication
**Source:** `backend/app/core/auth/dependencies.py` (imported as `get_current_user`)
**Apply to:** All router endpoints in `planner/router.py`
```python
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User

# Every endpoint:
current_user: User = Depends(get_current_user),
db: AsyncSession = Depends(get_db),
```

### Error Handling (404 on missing entity)
**Source:** `backend/app/domains/guidelines/router.py` lines 69-72
**Apply to:** PATCH and DELETE slot endpoints
```python
    slot = await get_slot(db, current_user.id, slot_id)
    if not slot:
        logger.info("Slot not found id=%s user=%s", slot_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
```

### Logging Convention
**Source:** All service files
**Apply to:** All new service and router files
```python
import logging
logger = logging.getLogger(__name__)

# Info for writes:
logger.info("Slot created id=%s user=%s", slot.id, user_id)
# Debug for reads:
logger.debug("compute_day user=%s date=%s blocks=%d", user_id, d, len(blocks))
```

### User-scoped Queries
**Source:** `backend/app/domains/guidelines/service.py` line 15
**Apply to:** All queries in `service.py` and `compute_day.py`
```python
stmt = select(TimeBlock).where(TimeBlock.user_id == user_id)
```

### Router Registration in main.py
**Source:** `backend/app/main.py` lines 28, 57-78
**Apply to:** New planner router
```python
# In main.py imports:
from app.domains.planner.router import router as planner_router

# In router registration block:
app.include_router(planner_router)
```

### Test conftest.py Model Import
**Source:** `backend/tests/conftest.py` lines 8-30
**Apply to:** Add new model import for test DB creation
```python
import app.domains.planner.models  # noqa: F401
```

### Timezone-aware Day Bucketing
**Source:** `backend/app/core/time.py` lines 24-29
**Apply to:** All day-window queries in `compute_day.py`
```python
from app.core.time import day_bounds, today

start_utc, end_utc = await day_bounds(db, user_id, d)
# Then filter: TimeBlock.starts_at >= start_utc, TimeBlock.starts_at < end_utc
```

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| (none) | -- | -- | All files have strong analogs in existing codebase |

## Metadata

**Analog search scope:** `backend/app/domains/`, `backend/app/core/`, `backend/alembic/versions/`, `backend/tests/domains/`
**Files scanned:** ~25 (domains: goals, guidelines, wellbeing, gcal, tasks; core: time, models; tests: guidelines, gcal_service, goals)
**Pattern extraction date:** 2026-05-25
