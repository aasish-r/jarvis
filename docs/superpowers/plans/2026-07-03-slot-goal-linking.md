# Planner Slot Goal Linking — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow planner slots to link directly to a single goal, with auto-derivation from tasks when all linked tasks share one goal.

**Architecture:** Add a nullable `goal_id` FK column to `time_blocks`. Update the planner service to handle goal setting (explicit + auto-derived from tasks) and update title/life-area derivation to prefer the direct goal link. Build a `GoalLinkPicker` frontend component and wire it into the create/edit popover forms. Show goal pill and task chips on the grid block.

**Tech Stack:** Python / SQLAlchemy / FastAPI (backend), TypeScript / React / TanStack Query / Tailwind CSS (frontend), Alembic (migrations), pytest (tests), Vitest + React Testing Library (frontend tests)

---

### Task 1: Database Migration — Add `goal_id` to `time_blocks`

**Files:**
- Create: `backend/alembic/versions/2026_07_03_add_goal_id_to_time_blocks.py`

- [ ] **Step 1: Write the Alembic migration**

```python
"""add goal_id to time_blocks

Revision ID: add_goal_id_to_time_blocks_20260703
Revises: add_life_area_and_goal_parent_20260701
Create Date: 2026-07-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "add_goal_id_to_time_blocks_20260703"
down_revision: str | Sequence[str] | None = "add_life_area_and_goal_parent_20260701"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.add_column(
            sa.Column("goal_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_time_blocks_goal_id_goals",
            "goals",
            ["goal_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_time_blocks_goal_id", ["goal_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.drop_index("ix_time_blocks_goal_id")
        batch_op.drop_constraint("fk_time_blocks_goal_id_goals", type_="foreignkey")
        batch_op.drop_column("goal_id")
```

**Note:** Check `alembic/versions/` for the actual head revision ID to use as `down_revision`. Run `cd backend && alembic heads` to find the current head. The placeholder `add_life_area_and_goal_parent_20260701` above may need to be updated.

- [ ] **Step 2: Run the migration**

Run: `cd backend && uv run alembic upgrade head`
Expected: Migration applies cleanly, no errors.

- [ ] **Step 3: Commit**

```bash
git add backend/alembic/versions/2026_07_03_add_goal_id_to_time_blocks.py
git commit -m "feat: add goal_id column to time_blocks table"
```

---

### Task 2: Backend ORM Model — Add `goal_id` and `goal` relationship to `TimeBlock`

**Files:**
- Modify: `backend/app/domains/planner/models.py`

- [ ] **Step 1: Add `goal_id` column and `goal` relationship**

Add to the `TimeBlock` class, after the `notes` field (before `created_at`):

```python
goal_id: Mapped[str | None] = mapped_column(
    ForeignKey("goals.id", ondelete="SET NULL"), nullable=True, index=True
)
goal: Mapped["Goal | None"] = relationship("Goal", lazy="selectin")
```

Add the forward reference import at the top (the `Goal` model is imported from `app.domains.goals.models` — check if there's a circular import issue; if so, use a string annotation `"Goal"` which SQLAlchemy resolves lazily, and add an `__future__` annotations import):

```python
from __future__ import annotations
```

This must be the first import in the file.

- [ ] **Step 2: Verify no import errors**

Run: `cd backend && uv run python -c "from app.domains.planner.models import TimeBlock; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/planner/models.py
git commit -m "feat: add goal_id FK and goal relationship to TimeBlock model"
```

---

### Task 3: Backend Schemas — Add `GoalSummaryOut`, update `TimeBlockOut`, `SlotCreateRequest`, `SlotUpdateRequest`

**Files:**
- Modify: `backend/app/domains/planner/schemas.py`

- [ ] **Step 1: Add `GoalSummaryOut` and update schemas**

Add the `GoalSummaryOut` class after `TaskSummaryOut`:

```python
class GoalSummaryOut(BaseModel):
    id: str
    name: str
    life_area: LifeArea
    status: str

    model_config = ConfigDict(from_attributes=True)
```

Add `goal` field to `TimeBlockOut`, after the `notes` field:

```python
goal: GoalSummaryOut | None = None
```

Add `goal_id` field to `SlotCreateRequest`, after `task_ids`:

```python
goal_id: str | None = None
```

Add `goal_id` field to `SlotUpdateRequest`, after `task_ids`:

```python
goal_id: str | None = None
```

- [ ] **Step 2: Verify import/schema errors**

Run: `cd backend && uv run python -c "from app.domains.planner.schemas import SlotCreateRequest, SlotUpdateRequest, TimeBlockOut; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/planner/schemas.py
git commit -m "feat: add goal fields to planner schemas"
```

---

### Task 4: Backend Service — Update `create_slot` and `update_slot` with goal handling

**Files:**
- Modify: `backend/app/domains/planner/service.py`

- [ ] **Step 1: Add `_resolve_goal_id` helper and update `_derive_slot_title` and `_resolve_slot_life_area`**

Add this helper function after `_title_from_tasks`:

```python
async def _resolve_goal_id(
    db: AsyncSession,
    user_id: str,
    *,
    explicit_goal_id: str | None,
    tasks: list[Task],
) -> str | None:
    """Determine the final goal_id for a slot.

    Priority: explicit goal_id > all tasks sharing one goal > None.
    Validates that the goal exists and belongs to the user.
    """
    if explicit_goal_id is not None:
        result = await db.execute(
            select(Goal).where(Goal.id == explicit_goal_id, Goal.user_id == user_id)
        )
        goal = result.scalar_one_or_none()
        if goal is None:
            raise ValueError(f"Goal {explicit_goal_id} not found")
        return explicit_goal_id

    if not tasks:
        return None

    task_goal_ids = {task.goal_id for task in tasks if task.goal_id}
    if len(task_goal_ids) == 1:
        return next(iter(task_goal_ids))

    return None
```

Update `_derive_slot_title` signature and body to accept an optional `goal_id` parameter. Insert the direct-goal check before the task-shared-goal check:

```python
async def _derive_slot_title(
    db: AsyncSession,
    user_id: str,
    *,
    title: str | None,
    block_type: str,
    effort_category: str | None,
    tasks: list[Task],
    goal_id: str | None = None,
) -> str:
    explicit_title = _normalize_title(title)
    if explicit_title:
        return explicit_title

    # Direct goal link (highest priority after explicit title)
    if goal_id:
        result = await db.execute(
            select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
        )
        goal = result.scalar_one_or_none()
        if goal and goal.name.strip():
            return goal.name.strip()[:255]

    # Task-shared goal (existing logic)
    task_goal_ids = {task.goal_id for task in tasks if task.goal_id}
    if len(task_goal_ids) == 1:
        tid = next(iter(task_goal_ids))
        result = await db.execute(select(Goal).where(Goal.id == tid, Goal.user_id == user_id))
        goal = result.scalar_one_or_none()
        if goal and goal.name.strip():
            return goal.name.strip()[:255]

    task_categories = {task.effort_category for task in tasks if task.effort_category}
    if len(task_categories) == 1:
        return _title_from_effort_category(next(iter(task_categories)))
    if effort_category:
        return _title_from_effort_category(effort_category)

    task_title = _title_from_tasks(tasks)
    if task_title:
        return task_title

    return _DEFAULT_TITLES.get(block_type, "Time Block")
```

Update `_resolve_slot_life_area` signature and body to accept an optional `goal_id` parameter. Add the direct-goal fallback before the default:

```python
async def _resolve_slot_life_area(
    db: AsyncSession,
    user_id: str,
    *,
    explicit_life_area: str | None,
    tasks: list[Task],
    goal_id: str | None = None,
) -> str:
    if explicit_life_area is not None:
        return explicit_life_area

    if not tasks:
        # Direct goal fallback (no tasks)
        if goal_id:
            result = await db.execute(
                select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
            )
            goal = result.scalar_one_or_none()
            if goal is not None:
                return goal.life_area
        return "personal"

    task_areas = {task.life_area for task in tasks if task.life_area}
    if len(task_areas) == 1:
        return next(iter(task_areas))
    if len(task_areas) > 1:
        raise ValueError("life_area is required when linked tasks span work and personal")

    goal_ids = {task.goal_id for task in tasks if task.goal_id}
    if len(goal_ids) == 1:
        gid = next(iter(goal_ids))
        result = await db.execute(select(Goal).where(Goal.id == gid, Goal.user_id == user_id))
        goal = result.scalar_one_or_none()
        if goal is not None:
            return goal.life_area

    # Direct goal fallback
    if goal_id:
        result = await db.execute(
            select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
        )
        goal = result.scalar_one_or_none()
        if goal is not None:
            return goal.life_area

    return "personal"
```

- [ ] **Step 2: Update `create_slot` to handle `goal_id`**

In `create_slot`, after popping `requested_life_area`, add:

```python
requested_goal_id: str | None = data.pop("goal_id", None)
```

After resolving tasks, resolve the goal:

```python
goal_id = await _resolve_goal_id(
    db, user_id, explicit_goal_id=requested_goal_id, tasks=tasks
)
data["goal_id"] = goal_id
```

Update the `_derive_slot_title` call to pass `goal_id=goal_id`:

```python
data["title"] = await _derive_slot_title(
    db,
    user_id,
    title=requested_title,
    block_type=data["block_type"],
    effort_category=data.get("effort_category"),
    tasks=tasks,
    goal_id=goal_id,
)
```

Update the `_resolve_slot_life_area` call to pass `goal_id=goal_id`:

```python
data["life_area"] = await _resolve_slot_life_area(
    db, user_id, explicit_life_area=requested_life_area, tasks=tasks, goal_id=goal_id
)
```

- [ ] **Step 3: Update `update_slot` to handle `goal_id`**

In `update_slot`, after popping `task_ids` and `requested_life_area`, add:

```python
requested_goal_id: str | None | _UNSET = object()
if "goal_id" in data:
    requested_goal_id = data.pop("goal_id")
```

Also add `_UNSET` sentinel near the top of the file (or use a module-level sentinel):

```python
_UNSET = object()
```

After the task junction replacement block (the `if task_ids is not None:` block), add goal resolution:

```python
# Resolve goal_id changes
goal_id_changed = False
if requested_goal_id is not _UNSET:
    goal_id = await _resolve_goal_id(
        db, user_id, explicit_goal_id=requested_goal_id, tasks=block.tasks
    )
    block.goal_id = goal_id
    goal_id_changed = True
elif task_ids is not None:
    # task_ids changed but goal_id not explicitly set — re-derive
    goal_id = await _resolve_goal_id(
        db, user_id, explicit_goal_id=None, tasks=tasks
    )
    block.goal_id = goal_id
```

Update the `life_area` resolution in update to pass `goal_id`:

In the `if task_ids is not None:` block, change the `_resolve_slot_life_area` call:

```python
block.life_area = await _resolve_slot_life_area(
    db, user_id, explicit_life_area=requested_life_area, tasks=tasks, goal_id=block.goal_id
)
```

In the `elif starts_at_changed:` block, add life_area re-resolution with goal_id:

```python
elif starts_at_changed:
    for task in block.tasks:
        await schedule_task(
            db, task, scheduled_date=block.starts_at.date(), scheduled_time=None
        )
    if requested_life_area is not None:
        block.life_area = requested_life_area
    else:
        block.life_area = await _resolve_slot_life_area(
            db, user_id, explicit_life_area=None, tasks=block.tasks, goal_id=block.goal_id
        )
```

In the final `elif requested_life_area is not None:` block (no task_ids change, no starts_at change), no changes needed — life_area is set directly.

- [ ] **Step 4: Verify no errors**

Run: `cd backend && uv run ruff check app/domains/planner/service.py && uv run ruff format app/domains/planner/service.py`
Expected: No errors.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/planner/service.py
git commit -m "feat: handle goal_id in planner slot create/update service"
```

---

### Task 5: Backend Tests — Add goal-linking tests

**Files:**
- Modify: `backend/tests/domains/test_planner_slot_crud.py`

- [ ] **Step 1: Add test helper fixture and goal-linking tests**

Add these tests at the end of the file:

```python
# ---- Goal linking ----


@pytest.fixture
async def goal_id(client, auth_and_user):
    """Create a goal and return its id."""
    headers, _ = auth_and_user
    res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Fitness", "category": "health", "life_area": "personal"},
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


async def test_create_slot_with_explicit_goal(client, auth_and_user, goal_id):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
            "goal_id": goal_id,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["goal"]["id"] == goal_id
    assert body["goal"]["name"] == "Fitness"
    assert body["title"] == "Fitness"  # title derived from goal


async def test_create_slot_auto_derives_goal_from_single_task(client, auth_and_user, goal_id):
    headers, _ = auth_and_user
    # Create a task linked to the goal
    task_res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Morning run", "goal_id": goal_id},
    )
    assert task_res.status_code == 200, task_res.text
    task_id = task_res.json()["id"]

    # Create slot with that task, no explicit goal
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-07-03T07:00:00",
            "ends_at": "2026-07-03T08:00:00",
            "task_ids": [task_id],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["goal"]["id"] == goal_id
    assert body["title"] == "Fitness"


async def test_create_slot_no_goal_when_tasks_have_conflicting_goals(
    client, auth_and_user
):
    headers, _ = auth_and_user
    goal_a = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Goal A", "category": "work", "life_area": "work"},
    )
    goal_b = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Goal B", "category": "home", "life_area": "personal"},
    )
    task_a = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Task A", "goal_id": goal_a.json()["id"]},
    )
    task_b = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Task B", "goal_id": goal_b.json()["id"]},
    )

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-07-03T14:00:00",
            "ends_at": "2026-07-03T15:00:00",
            "task_ids": [task_a.json()["id"], task_b.json()["id"]],
            "life_area": "work",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["goal"] is None


async def test_update_slot_set_goal(client, auth_and_user):
    headers, _ = auth_and_user
    # Create slot without goal
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
        },
    )
    assert create_res.status_code == 200
    slot_id = create_res.json()["id"]
    assert create_res.json()["goal"] is None

    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Reading", "category": "personal", "life_area": "personal"},
    )
    assert goal_res.status_code == 200

    # Update to set goal
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"goal_id": goal_res.json()["id"]},
    )
    assert patch_res.status_code == 200
    body = patch_res.json()
    assert body["goal"]["id"] == goal_res.json()["id"]
    assert body["title"] == "Reading"


async def test_update_slot_clear_goal(client, auth_and_user, goal_id):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
            "goal_id": goal_id,
        },
    )
    assert create_res.status_code == 200
    slot_id = create_res.json()["id"]

    # Clear goal
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"goal_id": None},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["goal"] is None


async def test_update_slot_nonexistent_goal_returns_400(client, auth_and_user):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
        },
    )
    assert create_res.status_code == 200
    slot_id = create_res.json()["id"]

    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"goal_id": "nonexistent-goal-id"},
    )
    assert patch_res.status_code == 400


async def test_create_slot_with_goal_derives_life_area(client, auth_and_user):
    headers, _ = auth_and_user
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Career Growth", "category": "career", "life_area": "work"},
    )
    assert goal_res.status_code == 200

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
            "goal_id": goal_res.json()["id"],
        },
    )
    assert res.status_code == 200
    assert res.json()["life_area"] == "work"
```

- [ ] **Step 2: Run the tests**

Run: `cd backend && uv run pytest tests/domains/test_planner_slot_crud.py -v`
Expected: All tests pass (both existing and new).

- [ ] **Step 3: Commit**

```bash
git add backend/tests/domains/test_planner_slot_crud.py
git commit -m "test: add goal-linking tests for planner slots"
```

---

### Task 6: Frontend Types — Add `GoalSummary` and update slot types

**Files:**
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Add `GoalSummary` interface and update slot types**

Add `GoalSummary` interface after `Goal` (near line 78):

```typescript
export interface GoalSummary {
  id: string;
  name: string;
  life_area: LifeArea;
  status: string;
}
```

Add `goal` field to `TimeBlockOut` (after `notes`):

```typescript
goal: GoalSummary | null;
```

Add `goal_id` to `SlotCreateRequest` (after `task_ids`):

```typescript
goal_id?: string | null;
```

Add `goal_id` to `SlotUpdateRequest` (after `task_ids`):

```typescript
goal_id?: string | null;
```

- [ ] **Step 2: Verify no type errors**

Run: `cd frontend && npx tsc --noEmit`
Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/types/api.ts
git commit -m "feat: add GoalSummary type and goal fields to slot types"
```

---

### Task 7: Frontend Component — Build `GoalLinkPicker`

**Files:**
- Create: `frontend/src/components/GoalLinkPicker.tsx`

- [ ] **Step 1: Write the GoalLinkPicker component**

```tsx
import { useMemo, useState } from "react";
import type { Goal, LifeArea } from "../types/api";

interface GoalLinkPickerProps {
  goals: Goal[];
  selectedGoalId: string | null;
  onChange: (goalId: string | null) => void;
  readOnly: boolean;
}

const DROPDOWN_CAP = 8;

function lifeAreaLabel(area: LifeArea): string {
  return area === "work" ? "Work" : "Personal";
}

export function GoalLinkPicker({
  goals,
  selectedGoalId,
  onChange,
  readOnly,
}: GoalLinkPickerProps) {
  const [query, setQuery] = useState("");

  const activeGoals = useMemo(
    () => goals.filter((g) => g.status === "active"),
    [goals],
  );

  const selectedGoal = useMemo(
    () => goals.find((g) => g.id === selectedGoalId) ?? null,
    [goals, selectedGoalId],
  );

  const candidates = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = activeGoals.filter((goal) => {
      if (goal.id === selectedGoalId) return false;
      if (!q) return true;
      return goal.name.toLowerCase().includes(q);
    });
    return filtered.slice(0, DROPDOWN_CAP);
  }, [activeGoals, query, selectedGoalId]);

  const removeGoal = () => {
    onChange(null);
  };

  return (
    <div>
      <p className="mb-1 text-[10px] font-medium text-text-muted">
        {readOnly ? "Linked goal (from tasks)" : "Link goal"}
      </p>

      {selectedGoal && (
        <div className="mb-1">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] ${
              readOnly
                ? "bg-bg-chip text-text-primary"
                : "bg-accent-gold/15 text-accent-gold-dark"
            }`}
          >
            <span className="max-w-[160px] truncate">{selectedGoal.name}</span>
            {!readOnly && (
              <button
                type="button"
                onClick={removeGoal}
                className="text-text-dim hover:text-accent-red"
                aria-label={`Unlink ${selectedGoal.name}`}
              >
                ×
              </button>
            )}
          </span>
        </div>
      )}

      {!readOnly && (
        <>
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search goals…"
            className="w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
            aria-label="Search goals"
          />
          {query.trim() && candidates.length > 0 && (
            <div className="mt-1 max-h-32 overflow-y-auto rounded border border-border-subtle bg-bg-page">
              {candidates.map((goal) => (
                <button
                  key={goal.id}
                  type="button"
                  onClick={() => {
                    onChange(goal.id);
                    setQuery("");
                  }}
                  className="flex w-full items-center gap-2 px-2 py-1 text-left text-[11px] text-text-primary hover:bg-bg-chip"
                >
                  <span className="min-w-0 flex-1 truncate">{goal.name}</span>
                  <span className="shrink-0 rounded px-1 py-0.5 text-[9px] text-text-dim bg-bg-chip">
                    {lifeAreaLabel(goal.life_area)}
                  </span>
                </button>
              ))}
            </div>
          )}
          {query.trim() && candidates.length === 0 && (
            <p className="mt-1 px-2 py-1 text-[11px] text-text-dim">
              No goals match
            </p>
          )}
        </>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify no errors**

Run: `cd frontend && npx tsc --noEmit`
Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/GoalLinkPicker.tsx
git commit -m "feat: add GoalLinkPicker component"
```

---

### Task 8: Frontend — Wire `GoalLinkPicker` into `ManualSlotPopover` and `SlotEditor`

**Files:**
- Modify: `frontend/src/components/ManualSlotPopover.tsx`
- Modify: `frontend/src/components/SlotEditor.tsx`

- [ ] **Step 1: Update `ManualSlotPopover`**

Add import for `GoalLinkPicker` and `Goal`:

```tsx
import { GoalLinkPicker } from "./GoalLinkPicker";
import type { Goal } from "../types/api";
```

Add `goals` to Props interface:

```tsx
interface Props {
  selectedDate: string;
  startTime: string;
  endTime: string;
  tasks: PlannerTaskSummary[];
  goals: Goal[];
  otherLinkedIds?: Set<string>;
  onCreate: (data: SlotCreateRequest) => void;
  onClose: () => void;
}
```

Destructure `goals` in the component params.

Add state and computed values after existing state declarations:

```tsx
const [selectedGoalId, setSelectedGoalId] = useState<string | null>(null);

// Auto-derive goal from tasks: if all selected tasks share one goal, auto-set
const autoDerivedGoalId = useMemo(() => {
  const goalsFromTasks = selectedTasks
    .map((t) => t.goal_id)
    .filter((g): g is string => g !== null);
  if (goalsFromTasks.length > 0 && new Set(goalsFromTasks).size === 1) {
    return goalsFromTasks[0];
  }
  return null;
}, [selectedTasks]);
const isGoalReadOnly = selectedTaskIds.length > 0 && autoDerivedGoalId !== null;
const effectiveGoalId = isGoalReadOnly ? autoDerivedGoalId : selectedGoalId;
```

Add `GoalLinkPicker` render below the `TaskLinkPicker` section (after its closing `</div>`):

```tsx
<div className="mb-3">
  <GoalLinkPicker
    goals={goals}
    selectedGoalId={effectiveGoalId}
    onChange={setSelectedGoalId}
    readOnly={isGoalReadOnly}
  />
</div>
```

Update the `onCreate` call in `handleSubmit` to include `goal_id`:

```tsx
onCreate({
  title: normalizedTitle,
  block_type: blockType,
  source: "manual",
  starts_at: buildDateTime(selectedDate, startTime),
  ends_at: buildDateTime(selectedDate, endTime),
  life_area: resolvedLifeArea,
  task_ids: selectedTaskIds,
  goal_id: effectiveGoalId,
  effort_category: effortCategory as SlotCreateRequest["effort_category"],
});
```

- [ ] **Step 2: Update `SlotEditor`**

Add import:

```tsx
import { GoalLinkPicker } from "./GoalLinkPicker";
import type { Goal } from "../types/api";
```

Add `goals` to `SlotEditorProps`:

```tsx
interface SlotEditorProps {
  block: PlannerTimeBlock;
  anchorRect: { top: number; left: number; width: number };
  tasks: PlannerTaskSummary[];
  goals: Goal[];
  otherLinkedIds?: Set<string>;
  onUpdate: (id: string, data: SlotUpdateRequest) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}
```

Destructure `goals` in component params.

Add state and computed values after existing state declarations:

```tsx
const [selectedGoalId, setSelectedGoalId] = useState<string | null>(
  () => block.goal?.id ?? null,
);

const autoDerivedGoalId = useMemo(() => {
  const selectedTasksList = selectedTaskIds
    .map((id) => tasksById.get(id))
    .filter((t): t is PlannerTaskSummary => Boolean(t));
  const goalsFromTasks = selectedTasksList
    .map((t) => t.goal_id)
    .filter((g): g is string => g !== null);
  if (goalsFromTasks.length > 0 && new Set(goalsFromTasks).size === 1) {
    return goalsFromTasks[0];
  }
  return null;
}, [selectedTaskIds, tasksById]);
const isGoalReadOnly = selectedTaskIds.length > 0 && autoDerivedGoalId !== null;
const effectiveGoalId = isGoalReadOnly ? autoDerivedGoalId : selectedGoalId;
```

Add `GoalLinkPicker` render below the `TaskLinkPicker`:

```tsx
<div className="mb-3">
  <GoalLinkPicker
    goals={goals}
    selectedGoalId={effectiveGoalId}
    onChange={setSelectedGoalId}
    readOnly={isGoalReadOnly}
  />
</div>
```

Update the `onUpdate` call in `handleSubmit` to include `goal_id`:

```tsx
onUpdate(block.id, {
  title: normalizedTitle,
  starts_at: buildDateTime(datePart, startTime),
  ends_at: buildDateTime(datePart, endTime),
  block_type: blockType,
  life_area: resolvedLifeArea,
  task_ids: selectedTaskIds,
  goal_id: effectiveGoalId,
  effort_category:
    blockType === "task"
      ? (derivedEffortCategory as SlotUpdateRequest["effort_category"])
      : null,
});
```

- [ ] **Step 3: Update `TimeGrid` and `Planner` to pass `goals` prop**

In `TimeGrid.tsx`, add `goals` to Props:

```tsx
import type { Goal } from "../types/api";

interface Props {
  // ... existing props
  goals?: Goal[];
}
```

Destructure `goals` from props.

Pass `goals` to `ManualSlotPopover`:

```tsx
<ManualSlotPopover
  selectedDate={selectedDate}
  startTime={time}
  endTime={activeCreateDraft.endTime}
  tasks={openTasks}
  goals={goals ?? []}
  otherLinkedIds={otherLinkedIds}
  onCreate={onCreateSlot}
  onClose={() => setActiveCreateDraft(null)}
/>
```

Pass `goals` to `GridBlock`:

```tsx
<GridBlock
  key={block.id}
  block={block}
  type="task"
  tasks={openTasks}
  goals={goals ?? []}
  otherLinkedIds={otherLinkedIds}
  onDelete={onDeleteBlock}
  onResize={onResizeBlock}
  onUpdate={onUpdateBlock}
/>
```

In `GridBlock.tsx`, add `goals` to Props and pass through to `SlotEditor`:

```tsx
import type { Goal } from "../types/api";

interface Props {
  // ... existing props
  goals?: Goal[];
}
```

Destructure `goals` and pass to `SlotEditor`:

```tsx
<SlotEditor
  block={block as PlannerTimeBlock}
  anchorRect={editorRect}
  tasks={linkableTasks}
  goals={goals ?? []}
  otherLinkedIds={otherLinkedIds}
  onUpdate={...}
  onDelete={handleDelete}
  onClose={() => setShowEditor(false)}
/>
```

In `Planner.tsx`, import `useGoals` and pass to `TimeGrid`:

```tsx
import { useGoals } from "../hooks/useGoals";

// Inside Planner component:
const { data: goals = [] } = useGoals();

// Pass to TimeGrid:
<TimeGrid
  // ... existing props
  goals={goals}
/>
```

- [ ] **Step 4: Verify no errors**

Run: `cd frontend && npm run lint`
Fix any errors.

Run: `cd frontend && npx tsc --noEmit`
Expected: No errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/ManualSlotPopover.tsx frontend/src/components/SlotEditor.tsx frontend/src/components/TimeGrid.tsx frontend/src/components/GridBlock.tsx frontend/src/pages/Planner.tsx
git commit -m "feat: wire GoalLinkPicker into create/edit forms and pass goals through TimeGrid"
```

---

### Task 9: Frontend — Show goal pill and task chips on `GridBlock`

**Files:**
- Modify: `frontend/src/components/GridBlock.tsx`

- [ ] **Step 1: Add goal pill and task chip rendering to `GridBlock`**

In the inner content `<div className="p-1.5 h-full flex flex-col justify-center relative">`, after the block type + life area row, add goal pill and task chips:

Replace the existing content inside that div. The current structure is:

```tsx
<div className="p-1.5 h-full flex flex-col justify-center relative">
  <div className="flex min-w-0 items-center gap-1.5">
    <span className={`min-w-0 flex-1 truncate text-[11px] leading-tight ${...}`}>
      {title}
    </span>
  </div>
  <div className="mt-0.5 flex min-w-0 items-center gap-1.5">
    {blockTypeLabel && (...)}
    {lifeArea && <LifeAreaChip lifeArea={lifeArea} />}
  </div>
  <span className="text-[10px] text-text-dim mt-0.5">
    {formatTimeRange(startsAt, endsAt)}
  </span>
  {/* Delete icon */}
  ...
</div>
```

Change it to:

```tsx
<div className="p-1.5 h-full flex flex-col justify-center relative overflow-hidden">
  <div className="flex min-w-0 items-center gap-1.5">
    <span
      className={`min-w-0 flex-1 truncate text-[11px] leading-tight ${
        isTask
          ? "font-medium text-text-primary"
          : "font-normal text-text-muted"
      }`}
    >
      {title}
    </span>
  </div>
  <div className="mt-0.5 flex min-w-0 items-center gap-1.5">
    {blockTypeLabel && (
      <span className="shrink-0 rounded-full bg-bg-chip px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wide text-text-muted">
        {blockTypeLabel}
      </span>
    )}
    {lifeArea && <LifeAreaChip lifeArea={lifeArea} />}
  </div>
  {/* Goal pill — task blocks only */}
  {isTask && (block as PlannerTimeBlock).goal && heightPx >= 60 && (
    <div className="mt-0.5 flex min-w-0 items-center">
      <span className="inline-flex items-center rounded-full bg-accent-gold/15 px-1.5 py-0.5 text-[9px] font-medium text-accent-gold-dark truncate max-w-full">
        {(block as PlannerTimeBlock).goal!.name}
      </span>
    </div>
  )}
  {/* Task chips — task blocks only */}
  {isTask && (block as PlannerTimeBlock).tasks.length > 0 && heightPx >= 80 && (
    <div className="mt-0.5 flex min-w-0 flex-wrap items-center gap-0.5">
      {(block as PlannerTimeBlock).tasks.slice(0, 2).map((task) => (
        <span
          key={task.id}
          className="inline-flex items-center rounded bg-bg-chip px-1 py-0.5 text-[9px] text-text-primary truncate max-w-[100px]"
        >
          {task.title}
        </span>
      ))}
      {(block as PlannerTimeBlock).tasks.length > 2 && (
        <span className="text-[9px] text-text-dim">
          +{(block as PlannerTimeBlock).tasks.length - 2}
        </span>
      )}
    </div>
  )}
  <span className="text-[10px] text-text-dim mt-0.5">
    {formatTimeRange(startsAt, endsAt)}
  </span>

  {/* Delete icon — visible on hover, task blocks only */}
  {isTask && isHovered && !isFlyingBack && (
    <button ... />
  )}
</div>
```

- [ ] **Step 2: Verify no errors**

Run: `cd frontend && npx tsc --noEmit`
Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/GridBlock.tsx
git commit -m "feat: show goal pill and task chips on planner grid blocks"
```

---

### Task 10: Frontend — Update optimistic updates in `usePlannerSlots`

**Files:**
- Modify: `frontend/src/hooks/usePlannerSlots.ts`

- [ ] **Step 1: Add `goal` to optimistic block creation**

In the `create.mutationFn` onMutate handler, add `goal` to the `optimisticBlock`:

```typescript
const optimisticBlock: PlannerTimeBlock = {
  id: `temp-${Date.now()}`,
  title: optimisticTitle,
  starts_at: data.starts_at,
  ends_at: data.ends_at,
  block_type: data.block_type,
  source: data.source ?? "manual",
  status: "planned",
  life_area: data.life_area ?? "personal",
  effort_category: data.effort_category ?? null,
  notes: data.notes ?? null,
  tasks: assignedTasks,
  goal: null, // Will be populated after server response
};
```

- [ ] **Step 2: Add `goal_id` to optimistic update in the `update` mutation**

In the `update.mutationFn` onMutate handler, add goal spreading to the block merge:

```typescript
...(data.goal_id !== undefined && {
  goal: data.goal_id
    ? {
        id: data.goal_id,
        name: "", // Will be resolved on server response
        life_area: "personal",
        status: "active",
      }
    : null,
}),
```

- [ ] **Step 3: Verify and lint**

Run: `cd frontend && npm run lint`
Expected: No errors.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/hooks/usePlannerSlots.ts
git commit -m "feat: update optimistic updates for goal_id in planner slots"
```

---

### Task 11: Final lint + verification

- [ ] **Step 1: Run backend linters**

Run: `cd backend && uv run ruff check . && uv run ruff format .`
Expected: No errors.

- [ ] **Step 2: Run frontend linters**

Run: `cd frontend && npm run lint`
Expected: No errors.

- [ ] **Step 3: Run backend tests**

Run: `cd backend && uv run pytest tests/domains/test_planner_slot_crud.py -v`
Expected: All tests pass.

- [ ] **Step 4: Run frontend tests**

Run: `cd frontend && npx vitest run`
Expected: All tests pass. If any existing tests break (e.g., `SlotEditor.test.tsx` or `TaskLinkPicker.test.tsx` due to new props), update them to pass the new `goals` prop.

- [ ] **Step 5: Fix any broken tests and commit**

For any test files that need `goals` prop added, pass `goals={[]}` or `goals={mockGoals}` as appropriate.

```bash
git add -A
git commit -m "fix: update tests for new goal props"
```
