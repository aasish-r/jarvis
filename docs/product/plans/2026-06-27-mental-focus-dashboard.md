# Mental Focus Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `/fitness?tab=mental` placeholder with a daily focus dashboard backed by planner blocks, wellbeing distractions, mental logs, and focus-improvement habits.

**Architecture:** Keep the mental domain as the owner of habit state and dashboard composition. Reuse `planner.service.list_slots_for_day(...)` and `wellbeing.service.summary(..., focus_blocks=...)`; do not add a new analytics subsystem or charting dependency.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, Pydantic, React 19, TypeScript, TanStack Query, Tailwind CSS v4, Vitest, pytest.

## Global Constraints

- Build inside the existing `Fitness -> Mental` tab. Do not add a new nav item or new phone-specific code path.
- `block_type in ("focus", "task")` counts as planned focus work.
- Use existing `app.domains.wellbeing.service.summary(...)`.
- Pass planner block windows into `focus_blocks` so the summary returns `focus_block_compliance`.
- Phone app usage later should enter the same framework as wellbeing events/rollups using the existing `platform` and `app_package` fields.
- Keep schema changes minimal.
- Add LLM extraction only if keyword matching is too brittle.
- If a user manually unticks an auto-completed habit, delete the completion row. No separate override table unless this becomes annoying.
- Do not introduce a charting library for V1. Simple bars are enough.

---

## File Structure

- Modify `backend/app/domains/mental/models.py`: add `MentalFocusHabit` and `MentalFocusHabitCompletion`.
- Modify `backend/app/domains/mental/schemas.py`: add dashboard, habit, and completion request/response schemas.
- Modify `backend/app/domains/mental/service.py`: add habit CRUD, completion toggles, deterministic journal matching, and focus dashboard composition.
- Modify `backend/app/domains/mental/router.py`: add `/focus-dashboard`, `/focus-habits`, and completion endpoints.
- Add `backend/alembic/versions/2026_06_27_mental_focus_habits.py`: create the two habit tables and unique completion constraint.
- Modify `backend/app/domains/journal/service.py`: call habit auto-completion after extraction suggestions are processed, catching/logging failures.
- Modify `backend/tests/conftest.py`: only if model imports stop loading habit metadata; likely no change because `app.domains.mental.models` is already imported.
- Modify `backend/tests/domains/test_mental.py`: add backend dashboard, habit CRUD/completion, and journal auto-completion tests.
- Modify `backend/tests/test_wellbeing_summary.py` or `backend/tests/domains/test_mental.py`: add source-agnostic web/app package dashboard coverage; prefer `test_mental.py` to keep feature tests together.
- Add `frontend/src/api/mental.ts`: mental dashboard and habit API client.
- Add `frontend/src/hooks/useMentalFocusDashboard.ts`: query/mutation hooks and invalidation.
- Add `frontend/src/components/MentalFocusDashboard.tsx`: warm Jarvis mental dashboard UI, inline habit manager.
- Modify `frontend/src/pages/Fitness.tsx`: render `MentalFocusDashboard` for `tab === "mental"`.
- Modify `frontend/src/types/api.ts`: add mental dashboard and habit TypeScript types.
- Modify `frontend/src/__tests__/pages/Fitness.test.tsx`: replace placeholder assertion with dashboard rendering assertion.
- Add `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`: verify stats, block rows, source label, and checkbox mutation.

---

### Task 1: Habit Tables And Schemas

**Files:**
- Modify: `backend/app/domains/mental/models.py`
- Modify: `backend/app/domains/mental/schemas.py`
- Create: `backend/alembic/versions/2026_06_27_mental_focus_habits.py`
- Test: `backend/tests/domains/test_mental.py`

**Interfaces:**
- Produces: `MentalFocusHabit`, `MentalFocusHabitCompletion`
- Produces: `FocusHabitCreate`, `FocusHabitUpdate`, `FocusHabitResponse`, `FocusHabitCompletionResponse`
- Produces: DB unique constraint `uq_mental_focus_habit_completion_day` on `(user_id, habit_id, date)`

- [ ] **Step 1: Write failing habit API tests**

Append to `backend/tests/domains/test_mental.py`:

```python
async def test_focus_habits_seed_defaults_on_first_read(client, auth_headers):
    res = await client.get("/api/mental/focus-habits", headers=auth_headers)

    assert res.status_code == 200
    assert [h["title"] for h in res.json()] == [
        "Phone away",
        "10m meditation",
        "Site blocker on",
    ]
    assert all(h["active"] for h in res.json())


async def test_focus_habit_completion_upserts_one_row_per_day(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    habit_id = habits[0]["id"]

    first = await client.put(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )
    second = await client.put(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    done = [h for h in dashboard.json()["habits"] if h["id"] == habit_id]
    assert len(done) == 1
    assert done[0]["done"] is True
    assert done[0]["source"] == "manual"


async def test_focus_habit_delete_completion_unticks_auto_or_manual(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    habit_id = habits[0]["id"]
    await client.put(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )

    res = await client.delete(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    habit = next(h for h in dashboard.json()["habits"] if h["id"] == habit_id)
    assert habit["done"] is False
    assert habit["source"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py -q
```

Expected: FAIL with `404` for `/api/mental/focus-habits` or missing model/service names.

- [ ] **Step 3: Add models**

In `backend/app/domains/mental/models.py`, keep `MentalFitnessLog` and add:

```python
class MentalFocusHabit(Base):
    __tablename__ = "mental_focus_habits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    match_keywords: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class MentalFocusHabitCompletion(Base):
    __tablename__ = "mental_focus_habit_completions"
    __table_args__ = (
        UniqueConstraint("user_id", "habit_id", "date", name="uq_mental_focus_habit_completion_day"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    habit_id: Mapped[str] = mapped_column(
        ForeignKey("mental_focus_habits.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="done")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

Also add imports:

```python
from sqlalchemy import JSON, UniqueConstraint
```

- [ ] **Step 4: Add schemas**

In `backend/app/domains/mental/schemas.py`, add:

```python
class FocusHabitCreate(BaseModel):
    title: str
    match_keywords: list[str] | None = None
    active: bool = True
    sort_rank: int | None = None


class FocusHabitUpdate(BaseModel):
    title: str | None = None
    match_keywords: list[str] | None = None
    active: bool | None = None
    sort_rank: int | None = None


class FocusHabitResponse(BaseModel):
    id: str
    title: str
    match_keywords: list[str] | None = None
    active: bool
    sort_rank: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FocusHabitCompletionResponse(BaseModel):
    id: str
    title: str
    done: bool
    source: str | None = None
    evidence: str | None = None
```

- [ ] **Step 5: Add Alembic migration**

Create `backend/alembic/versions/2026_06_27_mental_focus_habits.py`:

```python
"""add mental focus habits

Revision ID: mental_focus_habits
Revises: wellbeing_android_device_support
Create Date: 2026-06-27
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "mental_focus_habits"
down_revision: str | Sequence[str] | None = "wellbeing_android_device_support"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mental_focus_habits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("match_keywords", sa.JSON(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_rank", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_mental_focus_habits_user_rank",
        "mental_focus_habits",
        ["user_id", "sort_rank"],
    )

    op.create_table(
        "mental_focus_habit_completions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "habit_id",
            sa.String(36),
            sa.ForeignKey("mental_focus_habits.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="done"),
        sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("input_sources.id"), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "habit_id", "date", name="uq_mental_focus_habit_completion_day"),
    )
    op.create_index(
        "ix_mental_focus_habit_completions_user_date",
        "mental_focus_habit_completions",
        ["user_id", "date"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_mental_focus_habit_completions_user_date",
        table_name="mental_focus_habit_completions",
    )
    op.drop_table("mental_focus_habit_completions")
    op.drop_index("ix_mental_focus_habits_user_rank", table_name="mental_focus_habits")
    op.drop_table("mental_focus_habits")
```

Before committing, verify current Alembic head with:

```bash
cd backend && alembic heads
```

If the head is not `wellbeing_android_device_support`, change only `down_revision` to the current single head.

- [ ] **Step 6: Add minimal habit services and routes**

In `backend/app/domains/mental/service.py`, add these constants and functions:

```python
DEFAULT_FOCUS_HABITS = [
    ("Phone away", ["phone away", "kept my phone away"]),
    ("10m meditation", ["meditated", "meditation"]),
    ("Site blocker on", ["site blocker", "blocker on"]),
]


def _clean_keywords(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned = [v.strip().lower() for v in value if v.strip()]
    return cleaned or None


async def ensure_default_focus_habits(db: AsyncSession, user_id: str) -> None:
    result = await db.execute(
        select(MentalFocusHabit.id).where(MentalFocusHabit.user_id == user_id).limit(1)
    )
    if result.scalar_one_or_none():
        return
    for rank, (title, keywords) in enumerate(DEFAULT_FOCUS_HABITS):
        db.add(
            MentalFocusHabit(
                user_id=user_id,
                title=title,
                match_keywords=keywords,
                active=True,
                sort_rank=rank,
            )
        )
    await db.flush()


async def list_focus_habits(db: AsyncSession, user_id: str) -> list[MentalFocusHabit]:
    await ensure_default_focus_habits(db, user_id)
    result = await db.execute(
        select(MentalFocusHabit)
        .where(MentalFocusHabit.user_id == user_id)
        .order_by(MentalFocusHabit.sort_rank, MentalFocusHabit.created_at)
    )
    return list(result.scalars().all())


async def complete_focus_habit(
    db: AsyncSession,
    user_id: str,
    habit_id: str,
    day: date,
    *,
    source: str = "manual",
    source_id: str | None = None,
    evidence: str | None = None,
) -> MentalFocusHabitCompletion | None:
    habit = await get_focus_habit(db, user_id, habit_id)
    if habit is None:
        return None
    result = await db.execute(
        select(MentalFocusHabitCompletion).where(
            MentalFocusHabitCompletion.user_id == user_id,
            MentalFocusHabitCompletion.habit_id == habit_id,
            MentalFocusHabitCompletion.date == day,
        )
    )
    completion = result.scalar_one_or_none()
    if completion is None:
        completion = MentalFocusHabitCompletion(
            user_id=user_id,
            habit_id=habit_id,
            date=day,
            source=source,
            source_id=source_id,
            evidence=evidence,
        )
        db.add(completion)
    else:
        completion.status = "done"
        completion.source = source
        completion.source_id = source_id
        completion.evidence = evidence
    await db.flush()
    return completion


async def delete_focus_habit_completion(
    db: AsyncSession, user_id: str, habit_id: str, day: date
) -> bool:
    result = await db.execute(
        select(MentalFocusHabitCompletion).where(
            MentalFocusHabitCompletion.user_id == user_id,
            MentalFocusHabitCompletion.habit_id == habit_id,
            MentalFocusHabitCompletion.date == day,
        )
    )
    completion = result.scalar_one_or_none()
    if completion is None:
        return False
    await db.delete(completion)
    await db.flush()
    return True
```

Also add `get_focus_habit`, `create_focus_habit`, `update_focus_habit`, and `delete_focus_habit` as direct CRUD wrappers scoped by `user_id`.

In `backend/app/domains/mental/router.py`, add:

```python
@router.get("/focus-habits", response_model=list[FocusHabitResponse])
async def list_focus_habits_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return [FocusHabitResponse.model_validate(h) for h in await list_focus_habits(db, current_user.id)]


@router.put("/focus-habits/{habit_id}/completion")
async def complete_focus_habit_route(
    habit_id: str,
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    completion = await complete_focus_habit(db, current_user.id, habit_id, date)
    if completion is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Focus habit not found")
    return {"ok": True}


@router.delete("/focus-habits/{habit_id}/completion")
async def delete_focus_habit_completion_route(
    habit_id: str,
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await delete_focus_habit_completion(db, current_user.id, habit_id, date)
    return {"ok": True}
```

Use `from datetime import date as Date` in the router to match existing schema naming.

- [ ] **Step 7: Run tests to verify habit basics pass**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py -q
```

Expected: habit tests pass except `focus-dashboard` may still fail until Task 2.

- [ ] **Step 8: Commit**

```bash
git add backend/app/domains/mental/models.py backend/app/domains/mental/schemas.py backend/app/domains/mental/service.py backend/app/domains/mental/router.py backend/alembic/versions/2026_06_27_mental_focus_habits.py backend/tests/domains/test_mental.py
git commit -m "feat: add mental focus habits"
```

---

### Task 2: Dashboard Composition Endpoint

**Files:**
- Modify: `backend/app/domains/mental/schemas.py`
- Modify: `backend/app/domains/mental/service.py`
- Modify: `backend/app/domains/mental/router.py`
- Test: `backend/tests/domains/test_mental.py`

**Interfaces:**
- Consumes: `list_slots_for_day(db, user_id, start_utc, end_utc) -> list[TimeBlock]`
- Consumes: `wellbeing.service.summary(db, user_id, start, end, focus_blocks=[...]) -> dict`
- Produces: `GET /api/mental/focus-dashboard?date=YYYY-MM-DD`
- Produces: `FocusDashboardResponse`

- [ ] **Step 1: Write failing dashboard tests**

Append to `backend/tests/domains/test_mental.py`:

```python
async def test_focus_dashboard_correlates_planner_blocks_with_wellbeing(client, auth_headers, db):
    from datetime import datetime

    from sqlalchemy import select
    from app.core.models import User
    from app.domains.wellbeing.models import WellbeingDailyRollup, WellbeingDevice, WellbeingEvent

    user = (
        await db.execute(select(User).where(User.email == "u@e.com"))
    ).scalar_one()
    await client.post(
        "/api/planner/slots",
        headers=auth_headers,
        json={
            "title": "Deep work: Planner polish",
            "block_type": "focus",
            "starts_at": "2026-06-27T09:00:00+00:00",
            "ends_at": "2026-06-27T10:30:00+00:00",
            "effort_category": "deep_work",
        },
    )
    device = WellbeingDevice(id="dev-1", user_id=user.id, name="Chrome", token_hash="x")
    db.add(device)
    db.add(
        WellbeingDailyRollup(
            user_id=user.id,
            date="2026-06-27",
            domain="x.com",
            platform="web",
            category="distracting",
            opens_count=7,
            active_seconds=19 * 60,
            scroll_burst_count=0,
        )
    )
    db.add_all(
        [
            WellbeingEvent(
                user_id=user.id,
                device_id="dev-1",
                event_type="tab_focused",
                domain="x.com",
                occurred_at=datetime.fromisoformat("2026-06-27T09:10:00+00:00"),
            ),
            WellbeingEvent(
                user_id=user.id,
                device_id="dev-1",
                event_type="tab_blurred",
                domain="x.com",
                occurred_at=datetime.fromisoformat("2026-06-27T09:29:00+00:00"),
            ),
        ]
    )
    await db.flush()

    res = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    body = res.json()
    assert body["stats"]["planned_focus_minutes"] == 90
    assert body["stats"]["slipped_minutes"] == 19
    assert body["blocks"][0]["title"] == "Deep work: Planner polish"
    assert body["blocks"][0]["focused_minutes"] == 71
    assert body["blocks"][0]["top_distraction"] == "x.com"
    assert body["top_distractions"][0]["label"] == "x.com"


async def test_focus_dashboard_labels_app_packages(client, auth_headers, db):
    from sqlalchemy import select
    from app.core.models import User
    from app.domains.wellbeing.models import WellbeingDailyRollup

    user = (
        await db.execute(select(User).where(User.email == "u@e.com"))
    ).scalar_one()
    db.add(
        WellbeingDailyRollup(
            user_id=user.id,
            date="2026-06-27",
            domain=None,
            platform="android",
            app_package="com.instagram.android",
            category="distracting",
            opens_count=4,
            active_seconds=12 * 60,
            scroll_burst_count=0,
        )
    )
    await db.flush()

    res = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    assert res.json()["top_distractions"][0]["label"] == "Instagram"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py -q
```

Expected: FAIL with missing `/focus-dashboard` route or missing response fields.

- [ ] **Step 3: Add dashboard schemas**

In `backend/app/domains/mental/schemas.py`, add:

```python
class FocusDashboardStats(BaseModel):
    planned_focus_minutes: int
    actual_focus_minutes: int
    quality_score: float | None = None
    distraction_opens: int
    slipped_minutes: int


class FocusDashboardBlock(BaseModel):
    id: str
    start_time: str
    end_time: str
    title: str
    planned_minutes: int
    focused_minutes: int
    slipped_minutes: int
    opens: int
    top_distraction: str | None = None


class FocusDashboardDistraction(BaseModel):
    label: str
    opens: int
    active_minutes: int
    context: str


class FocusDashboardResponse(BaseModel):
    date: Date
    stats: FocusDashboardStats
    blocks: list[FocusDashboardBlock]
    top_distractions: list[FocusDashboardDistraction]
    habits: list[FocusHabitCompletionResponse]
```

- [ ] **Step 4: Add dashboard service helpers**

In `backend/app/domains/mental/service.py`, add:

```python
def _minutes(seconds: int) -> int:
    return int(round(seconds / 60))


def _source_label(item: dict) -> str:
    if item.get("domain"):
        return item["domain"]
    package = item.get("app_package") or ""
    friendly = package.rsplit(".", 1)[-1].replace("_", " ").strip()
    return friendly.title() if friendly else "Unknown app"


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    return start, start + timedelta(days=1)
```

Use `UTC` from `datetime`; this matches wellbeing's current UTC day boundary and avoids per-user timezone expansion for V1.

- [ ] **Step 5: Add dashboard composition**

In `backend/app/domains/mental/service.py`, add:

```python
async def get_focus_dashboard(db: AsyncSession, user_id: str, day: date) -> dict:
    start_dt, end_dt = _day_bounds(day)
    slots = [
        s
        for s in await list_slots_for_day(db, user_id, start_dt, end_dt)
        if s.block_type in {"focus", "task"}
    ]
    focus_windows = [(s.starts_at, s.ends_at) for s in slots]
    wb = await wellbeing_summary(db, user_id, day, day, focus_blocks=focus_windows)
    compliance = wb.get("focus_block_compliance", [])

    blocks = []
    planned_total = 0
    slipped_total = 0
    opens_total = 0
    for slot, comp in zip(slots, compliance, strict=False):
        planned = max(0, int((slot.ends_at - slot.starts_at).total_seconds() // 60))
        slipped = _minutes(comp.get("distraction_seconds", 0))
        opens = int(comp.get("opens_during_block", 0))
        planned_total += planned
        slipped_total += slipped
        opens_total += opens
        blocks.append(
            {
                "id": slot.id,
                "start_time": slot.starts_at.strftime("%H:%M"),
                "end_time": slot.ends_at.strftime("%H:%M"),
                "title": slot.title,
                "planned_minutes": planned,
                "focused_minutes": max(0, planned - slipped),
                "slipped_minutes": slipped,
                "opens": opens,
                "top_distraction": comp.get("top_domain"),
            }
        )

    top_distractions = []
    for item in wb.get("by_domain", [])[:5]:
        label = _source_label(item)
        active_minutes = _minutes(item.get("active_seconds", 0))
        context = "during planned focus" if blocks else "outside planned focus"
        top_distractions.append(
            {
                "label": label,
                "opens": int(item.get("opens", 0)),
                "active_minutes": active_minutes,
                "context": context,
            }
        )

    logs = await list_mental_logs(db, user_id)
    day_logs = [l for l in logs if l.date == day and l.status in {"confirmed", "pending_review"}]
    manual_focus_minutes = sum(l.duration_minutes or 0 for l in day_logs if l.session_type == "focus")
    quality_values = [l.mood_score for l in day_logs if l.mood_score is not None]
    quality = round(sum(quality_values) / len(quality_values), 1) if quality_values else None

    return {
        "date": day,
        "stats": {
            "planned_focus_minutes": planned_total,
            "actual_focus_minutes": max(0, planned_total - slipped_total) + manual_focus_minutes,
            "quality_score": quality,
            "distraction_opens": opens_total or int(wb.get("totals", {}).get("opens", 0)),
            "slipped_minutes": slipped_total,
        },
        "blocks": blocks,
        "top_distractions": top_distractions,
        "habits": await list_focus_habit_completion_state(db, user_id, day),
    }
```

Imports to add:

```python
from datetime import UTC, date, datetime, timedelta
from app.domains.planner.service import list_slots_for_day
from app.domains.wellbeing.service import summary as wellbeing_summary
```

- [ ] **Step 6: Add habit completion state helper**

In `backend/app/domains/mental/service.py`, add:

```python
async def list_focus_habit_completion_state(
    db: AsyncSession, user_id: str, day: date
) -> list[dict]:
    habits = [h for h in await list_focus_habits(db, user_id) if h.active]
    result = await db.execute(
        select(MentalFocusHabitCompletion).where(
            MentalFocusHabitCompletion.user_id == user_id,
            MentalFocusHabitCompletion.date == day,
        )
    )
    by_habit = {c.habit_id: c for c in result.scalars().all()}
    return [
        {
            "id": habit.id,
            "title": habit.title,
            "done": habit.id in by_habit,
            "source": by_habit[habit.id].source if habit.id in by_habit else None,
            "evidence": by_habit[habit.id].evidence if habit.id in by_habit else None,
        }
        for habit in habits
    ]
```

- [ ] **Step 7: Add route**

In `backend/app/domains/mental/router.py`, import `FocusDashboardResponse` and `get_focus_dashboard`, then add:

```python
@router.get("/focus-dashboard", response_model=FocusDashboardResponse)
async def focus_dashboard_route(
    date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_dashboard(db, current_user.id, date)
```

- [ ] **Step 8: Run backend tests**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py tests/test_wellbeing_summary.py -q
```

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add backend/app/domains/mental/schemas.py backend/app/domains/mental/service.py backend/app/domains/mental/router.py backend/tests/domains/test_mental.py
git commit -m "feat: add mental focus dashboard API"
```

---

### Task 3: Journal Habit Auto-Completion

**Files:**
- Modify: `backend/app/domains/mental/service.py`
- Modify: `backend/app/domains/journal/service.py`
- Test: `backend/tests/domains/test_mental.py`

**Interfaces:**
- Consumes: `InputSource.content`, `InputSource.date`, `InputSource.id`
- Produces: `complete_focus_habits_from_journal(db, user_id, entry) -> int`

- [ ] **Step 1: Write failing journal tests**

Append to `backend/tests/domains/test_mental.py`:

```python
async def test_journal_completed_statement_completes_matching_habit(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    meditation = next(h for h in habits if h["title"] == "10m meditation")
    await client.put(
        f"/api/mental/focus-habits/{meditation['id']}",
        headers=auth_headers,
        json={"match_keywords": ["meditated"]},
    )
    await client.put(
        "/api/journal/2026-06-27",
        headers=auth_headers,
        json={"text": "I meditated today and felt calmer."},
    )

    res = await client.post("/api/journal/2026-06-27/extract", headers=auth_headers)

    assert res.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    habit = next(h for h in dashboard.json()["habits"] if h["id"] == meditation["id"])
    assert habit["done"] is True
    assert habit["source"] == "journal"
    assert habit["evidence"] == "I meditated today"


async def test_journal_intent_statement_does_not_complete_habit(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    meditation = next(h for h in habits if h["title"] == "10m meditation")
    await client.put(
        f"/api/mental/focus-habits/{meditation['id']}",
        headers=auth_headers,
        json={"match_keywords": ["meditate"]},
    )
    await client.put(
        "/api/journal/2026-06-27",
        headers=auth_headers,
        json={"text": "I should meditate tomorrow."},
    )

    res = await client.post("/api/journal/2026-06-27/extract", headers=auth_headers)

    assert res.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    habit = next(h for h in dashboard.json()["habits"] if h["id"] == meditation["id"])
    assert habit["done"] is False
```

If these tests call the real LLM, patch `app.ai.llm.acompletion` to return triage with all domains false, matching existing journal tests.

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py -q
```

Expected: FAIL because extraction does not complete habits yet.

- [ ] **Step 3: Add deterministic matcher**

In `backend/app/domains/mental/service.py`, add:

```python
_INTENT_MARKERS = (
    "should ",
    "need to ",
    "tomorrow",
    "will ",
    "want to ",
    "planning to ",
)


def _sentences(text: str) -> list[str]:
    return [s.strip(" .!?") for s in re.split(r"[.!?\n]+", text) if s.strip()]


def _completed_evidence(text: str, keyword: str) -> str | None:
    key = keyword.lower().strip()
    for sentence in _sentences(text):
        lowered = sentence.lower()
        if key not in lowered:
            continue
        if any(marker in lowered for marker in _INTENT_MARKERS):
            continue
        if re.search(r"\b(i|we)\s+\w*ed\b", lowered) or "kept " in lowered or "used " in lowered:
            return sentence[:200]
    return None


async def complete_focus_habits_from_journal(
    db: AsyncSession, user_id: str, entry: InputSource
) -> int:
    habits = [h for h in await list_focus_habits(db, user_id) if h.active]
    count = 0
    for habit in habits:
        for keyword in habit.match_keywords or []:
            evidence = _completed_evidence(entry.content, keyword)
            if evidence is None:
                continue
            await complete_focus_habit(
                db,
                user_id,
                habit.id,
                entry.date,
                source="journal",
                source_id=entry.id,
                evidence=evidence,
            )
            count += 1
            break
    return count
```

Imports to add:

```python
import re
from app.core.models import InputSource
```

- [ ] **Step 4: Call matcher after extraction**

In `backend/app/domains/journal/service.py`, after `entry.extraction_status = "extracted"` and before the Saturday weekly summary block, add:

```python
    try:
        from app.domains.mental.service import complete_focus_habits_from_journal

        completed_habits = await complete_focus_habits_from_journal(db, user_id, entry)
        logger.info(
            "Journal focus habit auto-completion entry=%s user=%s count=%d",
            entry.id,
            user_id,
            completed_habits,
        )
    except Exception:
        logger.warning(
            "Journal focus habit auto-completion failed entry=%s user=%s",
            entry.id,
            user_id,
            exc_info=True,
        )
```

This intentionally logs and continues; habit completion is auxiliary.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py tests/domains/test_journal.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/mental/service.py backend/app/domains/journal/service.py backend/tests/domains/test_mental.py
git commit -m "feat: auto-complete focus habits from journal"
```

---

### Task 4: Frontend API, Hook, And Dashboard Component

**Files:**
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/api/mental.ts`
- Create: `frontend/src/hooks/useMentalFocusDashboard.ts`
- Create: `frontend/src/components/MentalFocusDashboard.tsx`
- Modify: `frontend/src/pages/Fitness.tsx`
- Test: `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`
- Test: `frontend/src/__tests__/pages/Fitness.test.tsx`

**Interfaces:**
- Consumes: `GET /api/mental/focus-dashboard?date=YYYY-MM-DD`
- Consumes: `PUT /api/mental/focus-habits/{id}/completion?date=YYYY-MM-DD`
- Consumes: `DELETE /api/mental/focus-habits/{id}/completion?date=YYYY-MM-DD`
- Produces: `MentalFocusDashboard` React component

- [ ] **Step 1: Add frontend tests**

Create `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MentalFocusDashboard } from "../../components/MentalFocusDashboard";

vi.mock("../../api/mental", () => ({
  getMentalFocusDashboard: vi.fn(async () => ({
    date: "2026-06-27",
    stats: {
      planned_focus_minutes: 240,
      actual_focus_minutes: 200,
      quality_score: 4.1,
      distraction_opens: 24,
      slipped_minutes: 52,
    },
    blocks: [
      {
        id: "block-1",
        start_time: "09:00",
        end_time: "10:30",
        title: "Deep work: Planner polish",
        planned_minutes: 90,
        focused_minutes: 71,
        slipped_minutes: 19,
        opens: 7,
        top_distraction: "x.com",
      },
    ],
    top_distractions: [
      {
        label: "x.com",
        opens: 18,
        active_minutes: 37,
        context: "mostly during 09:00 block",
      },
    ],
    habits: [
      {
        id: "habit-1",
        title: "10m meditation",
        done: false,
        source: null,
        evidence: null,
      },
    ],
  })),
  completeFocusHabit: vi.fn(async () => undefined),
  deleteFocusHabitCompletion: vi.fn(async () => undefined),
}));

import { completeFocusHabit } from "../../api/mental";

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <MentalFocusDashboard date="2026-06-27" />
    </QueryClientProvider>
  );
}

describe("MentalFocusDashboard", () => {
  it("renders dashboard stats, blocks, distractions, and toggles habits", async () => {
    render(wrap());

    expect(await screen.findByText("Focus time")).toBeInTheDocument();
    expect(screen.getByText("3h 20m")).toBeInTheDocument();
    expect(screen.getByText("Deep work: Planner polish")).toBeInTheDocument();
    expect(screen.getByText(/19m slipped/i)).toBeInTheDocument();
    expect(screen.getByText("x.com")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("checkbox", { name: /10m meditation/i }));

    await waitFor(() => {
      expect(completeFocusHabit).toHaveBeenCalledWith("habit-1", "2026-06-27");
    });
  });
});
```

Modify the mental test in `frontend/src/__tests__/pages/Fitness.test.tsx`:

```tsx
vi.mock("../../api/mental", () => ({
  getMentalFocusDashboard: vi.fn(async () => ({
    date: "2026-06-27",
    stats: {
      planned_focus_minutes: 0,
      actual_focus_minutes: 0,
      quality_score: null,
      distraction_opens: 0,
      slipped_minutes: 0,
    },
    blocks: [],
    top_distractions: [],
    habits: [],
  })),
  completeFocusHabit: vi.fn(),
  deleteFocusHabitCompletion: vi.fn(),
}));
```

Then replace the placeholder test assertion:

```tsx
it("renders the Mental focus dashboard when ?tab=mental", async () => {
  render(wrap("/fitness?tab=mental"));
  expect(await screen.findByText(/Focus Blocks vs Distractions/i)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd frontend && npm test -- --run MentalFocusDashboard Fitness
```

Expected: FAIL because files/types do not exist and placeholder still renders.

- [ ] **Step 3: Add TypeScript types**

Append near existing API types in `frontend/src/types/api.ts`:

```ts
export interface MentalFocusStats {
  planned_focus_minutes: number;
  actual_focus_minutes: number;
  quality_score: number | null;
  distraction_opens: number;
  slipped_minutes: number;
}

export interface MentalFocusBlock {
  id: string;
  start_time: string;
  end_time: string;
  title: string;
  planned_minutes: number;
  focused_minutes: number;
  slipped_minutes: number;
  opens: number;
  top_distraction: string | null;
}

export interface MentalFocusDistraction {
  label: string;
  opens: number;
  active_minutes: number;
  context: string;
}

export interface MentalFocusHabitState {
  id: string;
  title: string;
  done: boolean;
  source: string | null;
  evidence: string | null;
}

export interface MentalFocusDashboard {
  date: string;
  stats: MentalFocusStats;
  blocks: MentalFocusBlock[];
  top_distractions: MentalFocusDistraction[];
  habits: MentalFocusHabitState[];
}
```

- [ ] **Step 4: Add API client**

Create `frontend/src/api/mental.ts`:

```ts
import type { MentalFocusDashboard } from "../types/api";
import api from "./client";

export async function getMentalFocusDashboard(
  date: string,
): Promise<MentalFocusDashboard> {
  const res = await api.get<MentalFocusDashboard>("/mental/focus-dashboard", {
    params: { date },
  });
  return res.data;
}

export async function completeFocusHabit(
  id: string,
  date: string,
): Promise<void> {
  await api.put(`/mental/focus-habits/${id}/completion`, null, {
    params: { date },
  });
}

export async function deleteFocusHabitCompletion(
  id: string,
  date: string,
): Promise<void> {
  await api.delete(`/mental/focus-habits/${id}/completion`, {
    params: { date },
  });
}
```

- [ ] **Step 5: Add query and mutation hook**

Create `frontend/src/hooks/useMentalFocusDashboard.ts`:

```ts
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  completeFocusHabit,
  deleteFocusHabitCompletion,
  getMentalFocusDashboard,
} from "../api/mental";

export function mentalFocusDashboardKey(date: string) {
  return ["mental", "focus-dashboard", date] as const;
}

export function useMentalFocusDashboard(date: string) {
  return useQuery({
    queryKey: mentalFocusDashboardKey(date),
    queryFn: () => getMentalFocusDashboard(date),
    staleTime: 30_000,
  });
}

export function useToggleMentalFocusHabit(date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, done }: { id: string; done: boolean }) =>
      done
        ? completeFocusHabit(id, date)
        : deleteFocusHabitCompletion(id, date),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: mentalFocusDashboardKey(date) });
    },
  });
}
```

- [ ] **Step 6: Add dashboard component**

Create `frontend/src/components/MentalFocusDashboard.tsx`:

```tsx
import { useMentalFocusDashboard, useToggleMentalFocusHabit } from "../hooks/useMentalFocusDashboard";

function minutesLabel(minutes: number): string {
  if (minutes < 60) return `${minutes}m`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h}h ${m}m` : `${h}h`;
}

export function MentalFocusDashboard({ date }: { date: string }) {
  const { data, isLoading } = useMentalFocusDashboard(date);
  const toggle = useToggleMentalFocusHabit(date);

  if (isLoading) {
    return <p className="text-sm text-text-muted">Loading focus dashboard...</p>;
  }
  if (!data) {
    return <p className="text-sm text-text-muted">No mental focus data yet.</p>;
  }

  const stats = [
    ["Focus time", minutesLabel(data.stats.actual_focus_minutes)],
    ["Quality", data.stats.quality_score ? data.stats.quality_score.toFixed(1) : "-"],
    ["Distractions", String(data.stats.distraction_opens)],
    ["Slipped", minutesLabel(data.stats.slipped_minutes)],
  ];

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {stats.map(([label, value]) => (
          <div key={label} className="rounded-2xl border border-border-subtle bg-bg-card p-4">
            <div className="text-xs uppercase tracking-[0.18em] text-text-muted">{label}</div>
            <div className="mt-2 font-serif text-2xl text-text-primary">{value}</div>
          </div>
        ))}
      </div>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <h2 className="font-serif text-lg text-text-primary">Focus Blocks vs Distractions</h2>
        <div className="mt-3 space-y-3">
          {data.blocks.length === 0 ? (
            <p className="text-sm text-text-muted">No planned focus blocks today.</p>
          ) : (
            data.blocks.map((block) => (
              <div key={block.id} className="border-t border-border-subtle pt-3 first:border-t-0 first:pt-0">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm text-text-muted">{block.start_time} - {block.end_time}</div>
                    <div className="font-medium text-text-primary">{block.title}</div>
                  </div>
                  <div className="text-sm text-accent-gold">{minutesLabel(block.focused_minutes)} focused</div>
                </div>
                <div className="mt-1 text-sm text-text-muted">
                  {block.top_distraction
                    ? `${block.top_distraction} opened ${block.opens}x · ${minutesLabel(block.slipped_minutes)} slipped`
                    : "clean block"}
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <h2 className="font-serif text-lg text-text-primary">Where time slipped</h2>
        <div className="mt-3 space-y-2">
          {data.top_distractions.length === 0 ? (
            <p className="text-sm text-text-muted">No passive distraction data yet.</p>
          ) : (
            data.top_distractions.map((item) => (
              <div key={item.label} className="grid grid-cols-[1fr_auto] gap-3 text-sm">
                <div className="text-text-primary">{item.label}</div>
                <div className="text-text-muted">{item.opens} opens · {minutesLabel(item.active_minutes)} active</div>
                <div className="col-span-2 text-xs text-text-muted">{item.context}</div>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-serif text-lg text-text-primary">Improve focus</h2>
          <button className="text-sm text-accent-gold" type="button">Manage</button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {data.habits.map((habit) => (
            <label key={habit.id} className="flex items-center gap-2 rounded-full border border-border-subtle px-3 py-2 text-sm text-text-primary">
              <input
                checked={habit.done}
                onChange={(e) => toggle.mutate({ id: habit.id, done: e.currentTarget.checked })}
                type="checkbox"
              />
              <span>{habit.title}</span>
              {habit.source === "journal" && (
                <span className="text-xs text-text-muted" title={habit.evidence ?? undefined}>from journal</span>
              )}
            </label>
          ))}
        </div>
      </section>
    </div>
  );
}
```

Skipped for V1: a full CRUD manager modal. The visible `Manage` button can be wired to inline editing in Task 5 if needed; checkbox completion already ships the core loop.

- [ ] **Step 7: Wire Fitness mental tab**

In `frontend/src/pages/Fitness.tsx`, import:

```tsx
import { MentalFocusDashboard } from "../components/MentalFocusDashboard";
```

Replace the `if (tab === "mental")` body with:

```tsx
  if (tab === "mental") {
    return (
      <div className="px-6 py-8 max-w-3xl">
        <FitnessHeader tab="mental" onTabChange={onTabChange} />
        <MentalFocusDashboard date={today} />
      </div>
    );
  }
```

- [ ] **Step 8: Run frontend tests**

Run:

```bash
cd frontend && npm test -- --run MentalFocusDashboard Fitness
```

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/mental.ts frontend/src/hooks/useMentalFocusDashboard.ts frontend/src/components/MentalFocusDashboard.tsx frontend/src/pages/Fitness.tsx frontend/src/__tests__/components/MentalFocusDashboard.test.tsx frontend/src/__tests__/pages/Fitness.test.tsx
git commit -m "feat: render mental focus dashboard"
```

---

### Task 5: Habit CRUD Editor

**Files:**
- Modify: `backend/app/domains/mental/router.py`
- Modify: `backend/app/domains/mental/service.py`
- Modify: `frontend/src/api/mental.ts`
- Modify: `frontend/src/hooks/useMentalFocusDashboard.ts`
- Modify: `frontend/src/components/MentalFocusDashboard.tsx`
- Modify: `frontend/src/types/api.ts`
- Test: `backend/tests/domains/test_mental.py`
- Test: `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`

**Interfaces:**
- Consumes: `FocusHabitCreate`, `FocusHabitUpdate`
- Produces: `POST/PATCH/DELETE /api/mental/focus-habits`
- Produces: compact inline editor for title, keywords, and active state

- [ ] **Step 1: Write failing backend CRUD test**

Append to `backend/tests/domains/test_mental.py`:

```python
async def test_focus_habit_crud(client, auth_headers):
    created = await client.post(
        "/api/mental/focus-habits",
        headers=auth_headers,
        json={"title": "Walk outside", "match_keywords": ["walked outside"]},
    )
    assert created.status_code == 200
    habit_id = created.json()["id"]

    patched = await client.patch(
        f"/api/mental/focus-habits/{habit_id}",
        headers=auth_headers,
        json={"title": "Walk outdoors", "active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "Walk outdoors"
    assert patched.json()["active"] is False

    deleted = await client.delete(f"/api/mental/focus-habits/{habit_id}", headers=auth_headers)
    assert deleted.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    assert all(h["id"] != habit_id for h in dashboard.json()["habits"])
```

- [ ] **Step 2: Add backend CRUD routes**

In `backend/app/domains/mental/router.py`, add `POST`, `PATCH`, and `DELETE` routes that call the service CRUD functions. `DELETE` should set `active=False`, not hard-delete, because historical completions should remain valid.

Use this response for delete:

```python
return {"ok": True}
```

- [ ] **Step 3: Run backend CRUD test**

Run:

```bash
cd backend && pytest tests/domains/test_mental.py -q
```

Expected: PASS.

- [ ] **Step 4: Add frontend API functions**

In `frontend/src/api/mental.ts`, add:

```ts
export interface FocusHabitWrite {
  title?: string;
  match_keywords?: string[];
  active?: boolean;
}

export async function createFocusHabit(body: {
  title: string;
  match_keywords?: string[];
  active?: boolean;
}): Promise<void> {
  await api.post("/mental/focus-habits", body);
}

export async function patchFocusHabit(
  id: string,
  body: FocusHabitWrite,
): Promise<void> {
  await api.patch(`/mental/focus-habits/${id}`, body);
}

export async function deleteFocusHabit(id: string): Promise<void> {
  await api.delete(`/mental/focus-habits/${id}`);
}
```

- [ ] **Step 5: Add mutation hooks for editor**

In `frontend/src/hooks/useMentalFocusDashboard.ts`, add imports:

```ts
import {
  createFocusHabit,
  deleteFocusHabit,
  patchFocusHabit,
  type FocusHabitWrite,
} from "../api/mental";
```

Then add:

```ts
function useInvalidateMentalFocus(date: string) {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: mentalFocusDashboardKey(date) });
}

export function useCreateMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: (body: { title: string; match_keywords?: string[]; active?: boolean }) =>
      createFocusHabit(body),
    onSuccess: () => {
      void invalidate();
    },
  });
}

export function usePatchMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FocusHabitWrite }) =>
      patchFocusHabit(id, body),
    onSuccess: () => {
      void invalidate();
    },
  });
}

export function useDeleteMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: (id: string) => deleteFocusHabit(id),
    onSuccess: () => {
      void invalidate();
    },
  });
}
```

Remove the duplicate `useQueryClient()` call from `useToggleMentalFocusHabit` by using `const invalidate = useInvalidateMentalFocus(date)` there too.

- [ ] **Step 6: Add compact inline editor**

In `MentalFocusDashboard.tsx`, import `useState` and the three editor mutation hooks. Add local state:

```tsx
const [editing, setEditing] = useState(false);
const [newTitle, setNewTitle] = useState("");
const [newKeywords, setNewKeywords] = useState("");
const createHabit = useCreateMentalFocusHabit(date);
const patchHabit = usePatchMentalFocusHabit(date);
const deleteHabit = useDeleteMentalFocusHabit(date);

function keywords(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}
```

Change the `Manage` button:

```tsx
<button
  className="text-sm text-accent-gold"
  onClick={() => setEditing((value) => !value)}
  type="button"
>
  Manage
</button>
```

Render the editor below the habit checkboxes:

```tsx
{editing && (
  <div className="mt-3 space-y-3 rounded-xl border border-border-subtle p-3">
    <form
      className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
      onSubmit={(event) => {
        event.preventDefault();
        const title = newTitle.trim();
        if (!title) return;
        createHabit.mutate({
          title,
          match_keywords: keywords(newKeywords),
          active: true,
        });
        setNewTitle("");
        setNewKeywords("");
      }}
    >
      <input
        className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-sm text-text-primary"
        onChange={(event) => setNewTitle(event.target.value)}
        placeholder="Habit title"
        value={newTitle}
      />
      <input
        className="rounded-lg border border-border-subtle bg-bg-card px-3 py-2 text-sm text-text-primary"
        onChange={(event) => setNewKeywords(event.target.value)}
        placeholder="Keywords, comma-separated"
        value={newKeywords}
      />
      <button className="rounded-lg bg-accent-gold px-3 py-2 text-sm text-bg-card" type="submit">
        Add
      </button>
    </form>
    <div className="space-y-2">
      {data.habits.map((habit) => (
        <div key={habit.id} className="flex items-center justify-between gap-3 text-sm">
          <span className="text-text-primary">{habit.title}</span>
          <div className="flex gap-2">
            <button
              className="text-text-muted"
              onClick={() => patchHabit.mutate({ id: habit.id, body: { active: false } })}
              type="button"
            >
              Hide
            </button>
            <button
              className="text-text-muted"
              onClick={() => deleteHabit.mutate(habit.id)}
              type="button"
            >
              Delete
            </button>
          </div>
        </div>
      ))}
    </div>
  </div>
)}
```

This keeps the editor compact: create with title/keywords, hide/delete existing habits. Inline title editing can be added by reusing `patchHabit` when the current screen proves it needs that extra form state.

- [ ] **Step 7: Add editor test assertions**

In `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`, extend the API mock:

```tsx
createFocusHabit: vi.fn(async () => undefined),
patchFocusHabit: vi.fn(async () => undefined),
deleteFocusHabit: vi.fn(async () => undefined),
```

Import `createFocusHabit`:

```tsx
import { completeFocusHabit, createFocusHabit } from "../../api/mental";
```

Add to the test:

```tsx
fireEvent.click(screen.getByRole("button", { name: /manage/i }));
fireEvent.change(screen.getByPlaceholderText(/habit title/i), {
  target: { value: "Phone away" },
});
fireEvent.change(screen.getByPlaceholderText(/keywords/i), {
  target: { value: "phone away, kept my phone away" },
});
fireEvent.click(screen.getByRole("button", { name: /^add$/i }));

await waitFor(() => {
  expect(createFocusHabit).toHaveBeenCalledWith({
    title: "Phone away",
    match_keywords: ["phone away", "kept my phone away"],
    active: true,
  });
});
```

- [ ] **Step 8: Run frontend tests**

Run:

```bash
cd frontend && npm test -- --run MentalFocusDashboard Fitness
```

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add backend/app/domains/mental/router.py backend/app/domains/mental/service.py backend/tests/domains/test_mental.py frontend/src/api/mental.ts frontend/src/hooks/useMentalFocusDashboard.ts frontend/src/components/MentalFocusDashboard.tsx frontend/src/__tests__/components/MentalFocusDashboard.test.tsx
git commit -m "feat: manage mental focus habits"
```

---

## Verification

- [ ] Run backend feature tests:

```bash
cd backend && pytest tests/domains/test_mental.py tests/domains/test_journal.py tests/test_wellbeing_summary.py -q
```

- [ ] Run frontend feature tests:

```bash
cd frontend && npm test -- --run MentalFocusDashboard Fitness
```

- [ ] Run lint before final commit:

```bash
make lint
```

- [ ] Run migration smoke:

```bash
cd backend && alembic upgrade head
```

## Self-Review

- Spec coverage: dashboard stats, planner focus/task blocks, wellbeing focus compliance, source-agnostic labels, manual habits, daily completions, and deterministic journal auto-completion are covered.
- Intentional V1 cut: no charting library and no phone-specific branch; existing wellbeing `platform/app_package` fields are reused.
- Intentional ponytail cut: full habit editor UI is deferred behind the `Manage` affordance; backend CRUD exists, checkbox completion exists, and defaults are usable immediately.
- Placeholder scan: no `TBD`, no "implement later", no open-ended error handling steps.
- Type consistency: backend response field names match frontend `MentalFocusDashboard` types and tests.
