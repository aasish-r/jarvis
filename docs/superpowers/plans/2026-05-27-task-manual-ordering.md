# Task Manual Ordering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Jira-style drag-to-reorder within priority bands across every task surface (Board, Week, Backlog rail, Today rail), backed by an integer `sort_rank` column with sparse spacing and lazy rebalance.

**Architecture:** Add `tasks.sort_rank` (int, indexed). New tasks get `max(rank in band) + 1024`. Replace every `created_at`/`updated_at`/`completed_at` tiebreaker with `sort_rank`. New `POST /api/tasks/{id}/reorder` endpoint computes midpoints and lazy-rebalances when a band's gap collapses to ≤1. Cross-band drop auto-promotes priority. Frontend swaps `useDraggable` → `useSortable` (`@dnd-kit/sortable`) inside `BoardColumn`, `DaySection`, and the rails.

**Tech Stack:** SQLAlchemy 2 + Alembic (backend), FastAPI + Pydantic, React 19 + TypeScript, `@dnd-kit/core` + `@dnd-kit/sortable`, Vitest + pytest.

**Spec:** `docs/superpowers/specs/2026-05-27-task-manual-ordering-design.md`

---

## File Structure

### Created

- `backend/alembic/versions/2026_05_27_task_sort_rank.py` — Alembic revision adding `sort_rank` column + backfill.
- (No new frontend files — all changes are inside existing components.)

### Modified

| File | Responsibility | Changes |
|---|---|---|
| `backend/app/domains/tasks/models.py` | `Task` SQLAlchemy model | Add `sort_rank: int` column. |
| `backend/app/domains/tasks/schemas.py` | Pydantic schemas | Add `sort_rank` to `TaskResponse`; add `ReorderRequest`. |
| `backend/app/domains/tasks/service.py` | Business logic | Add `assign_initial_rank`, `reorder_task`, `_rebalance_band`; replace tiebreakers; re-rank on priority change. |
| `backend/app/domains/tasks/router.py` | HTTP routes | Add `POST /{task_id}/reorder`. |
| `backend/tests/domains/test_tasks.py` | Backend tests | Add backfill, ordering, reorder, cross-band, rebalance, priority-change tests. |
| `frontend/package.json` | Deps | Add `@dnd-kit/sortable`. |
| `frontend/src/types/api.ts` | TS types | Add `sort_rank: number` to `Task`. |
| `frontend/src/api/tasks.ts` | API client | Add `reorderTask()`. |
| `frontend/src/components/BoardColumn.tsx` | Column droppable | Wrap children in `SortableContext`. |
| `frontend/src/components/BoardCard.tsx` | Card | Switch `useDraggable` → `useSortable`. |
| `frontend/src/components/TaskBoard.tsx` | Board orchestrator | Update `sortFor` to use `sort_rank`; handle reorder events. |
| `frontend/src/components/DaySection.tsx` | Week-view day list | Wrap in `SortableContext`; reorder on drag. |
| `frontend/src/components/TaskCard.tsx` | Week-view card | `useSortable` integration. |
| `frontend/src/components/TaskRail.tsx` | Backlog rail list | Wrap in `SortableContext`. |
| `frontend/src/components/JarvisTasksRail.tsx` | Today rail list | Wrap in `SortableContext`. |
| `frontend/src/__tests__/TaskBoard.test.tsx` | Frontend tests | Add reorder + cross-band tests. |

---

## Tasks

### Task 1: Add sort_rank column to Task model

**Files:**
- Modify: `backend/app/domains/tasks/models.py:13-37`
- Modify: `backend/app/domains/tasks/schemas.py:38-60`

- [ ] **Step 1: Add column to model**

In `backend/app/domains/tasks/models.py`, after the `deferred_count` line (line 29), add:

```python
    sort_rank: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", index=True)
```

- [ ] **Step 2: Add field to TaskResponse schema**

In `backend/app/domains/tasks/schemas.py`, add to `TaskResponse` (after `deferred_count: int` on line 55):

```python
    sort_rank: int
```

- [ ] **Step 3: Run existing tests to confirm nothing broke yet**

Run: `cd backend && pytest tests/domains/test_tasks.py -x -q`
Expected: tests fail with missing `sort_rank` column on the response model OR schema validation errors. That's expected — we'll fix in the migration.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/tasks/models.py backend/app/domains/tasks/schemas.py
git commit -m "feat(tasks): add sort_rank column to Task model and response schema"
```

---

### Task 2: Alembic migration adds sort_rank with backfill

**Files:**
- Create: `backend/alembic/versions/2026_05_27_task_sort_rank.py`

- [ ] **Step 1: Write the migration**

Create `backend/alembic/versions/2026_05_27_task_sort_rank.py`:

```python
"""task sort_rank — manual ordering within priority bands

Revision ID: 2026_05_27_task_sort_rank
Revises: 2026_05_27_time_block_title
Create Date: 2026-05-27

Adds tasks.sort_rank (int) + composite index (user_id, priority, sort_rank).
Backfills per (user_id, priority) ordered by created_at ASC, with stride 1024.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_05_27_task_sort_rank"
down_revision: str | Sequence[str] | None = "2026_05_27_time_block_title"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STRIDE = 1024


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column("sort_rank", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_tasks_user_priority_sort_rank",
        "tasks",
        ["user_id", "priority", "sort_rank"],
    )

    # Backfill: per (user_id, priority), assign STRIDE, 2*STRIDE, ... in created_at ASC order.
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT id FROM tasks ORDER BY user_id, priority, created_at, id"
        )
    ).fetchall()

    last_key: tuple[str, int] | None = None
    rank = 0
    for (task_id,) in rows:
        # Re-fetch the (user_id, priority) for this id — keeps the SQL portable.
        meta = conn.execute(
            sa.text("SELECT user_id, priority FROM tasks WHERE id = :id"),
            {"id": task_id},
        ).fetchone()
        key = (meta[0], meta[1])
        if key != last_key:
            rank = STRIDE
            last_key = key
        else:
            rank += STRIDE
        conn.execute(
            sa.text("UPDATE tasks SET sort_rank = :r WHERE id = :id"),
            {"r": rank, "id": task_id},
        )


def downgrade() -> None:
    op.drop_index("ix_tasks_user_priority_sort_rank", table_name="tasks")
    op.drop_column("tasks", "sort_rank")
```

- [ ] **Step 2: Run the migration**

Run: `cd backend && alembic upgrade head`
Expected: `INFO  [alembic.runtime.migration] Running upgrade 2026_05_27_time_block_title -> 2026_05_27_task_sort_rank`

- [ ] **Step 3: Verify backfill in the dev DB**

Run: `cd backend && sqlite3 ../data/jarvis.db "SELECT user_id, priority, sort_rank, title FROM tasks ORDER BY user_id, priority, sort_rank LIMIT 20;"`
Expected: Each (user_id, priority) group has ranks 1024, 2048, 3072, … with no zeros.

- [ ] **Step 4: Run downgrade then re-upgrade to confirm reversibility**

Run: `cd backend && alembic downgrade -1 && alembic upgrade head`
Expected: succeeds both ways.

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/2026_05_27_task_sort_rank.py
git commit -m "migrate(tasks): add sort_rank column + backfill"
```

---

### Task 3: Service helpers — assign_initial_rank and rebalance

**Files:**
- Modify: `backend/app/domains/tasks/service.py:1-15` (imports + constants)
- Modify: `backend/app/domains/tasks/service.py:64-70` (`create_task`)
- Test: `backend/tests/domains/test_tasks.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/domains/test_tasks.py`:

```python
async def test_create_task_assigns_initial_rank(client, auth_headers):
    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    assert res.status_code == 200
    assert res.json()["sort_rank"] == 1024


async def test_create_task_appends_to_priority_band(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A", "priority": 2})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B", "priority": 2})
    assert a.json()["sort_rank"] == 1024
    assert b.json()["sort_rank"] == 2048


async def test_create_task_separate_bands_independent(client, auth_headers):
    p1 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    p2 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P2", "priority": 2})
    assert p1.json()["sort_rank"] == 1024
    assert p2.json()["sort_rank"] == 1024
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/domains/test_tasks.py::test_create_task_assigns_initial_rank tests/domains/test_tasks.py::test_create_task_appends_to_priority_band tests/domains/test_tasks.py::test_create_task_separate_bands_independent -v`
Expected: FAIL — all three return `sort_rank == 0` because we haven't added `assign_initial_rank` to `create_task` yet.

- [ ] **Step 3: Add constants + helper**

In `backend/app/domains/tasks/service.py`, after the imports block, before `_with_comment_counts` (line 17), add:

```python
RANK_STRIDE = 1024
RANK_REBALANCE_THRESHOLD = 1


async def assign_initial_rank(db: AsyncSession, user_id: str, priority: int) -> int:
    """Return rank for a new task at the bottom of its priority band."""
    result = await db.execute(
        select(sa_func.max(Task.sort_rank)).where(
            Task.user_id == user_id, Task.priority == priority
        )
    )
    current_max = result.scalar_one_or_none()
    return (current_max or 0) + RANK_STRIDE


async def _rebalance_band(db: AsyncSession, user_id: str, priority: int) -> None:
    """Re-number every task in (user_id, priority) by RANK_STRIDE in current order."""
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.priority == priority)
        .order_by(Task.sort_rank, Task.id)
    )
    for i, task in enumerate(result.scalars().all(), start=1):
        task.sort_rank = i * RANK_STRIDE
    await db.flush()
```

- [ ] **Step 4: Wire into create_task**

In `backend/app/domains/tasks/service.py`, replace the `create_task` function (currently lines 64-70):

```python
async def create_task(db: AsyncSession, user_id: str, data: dict) -> Task:
    priority = data.get("priority", 3)
    data["sort_rank"] = await assign_initial_rank(db, user_id, priority)
    task = Task(user_id=user_id, **data)
    db.add(task)
    await db.flush()
    logger.info("Task created id=%s user=%s rank=%d", task.id, user_id, task.sort_rank)
    await db.refresh(task)
    return task
```

- [ ] **Step 5: Run the new tests**

Run: `cd backend && pytest tests/domains/test_tasks.py::test_create_task_assigns_initial_rank tests/domains/test_tasks.py::test_create_task_appends_to_priority_band tests/domains/test_tasks.py::test_create_task_separate_bands_independent -v`
Expected: PASS.

- [ ] **Step 6: Run the full task test file to catch regressions**

Run: `cd backend && pytest tests/domains/test_tasks.py -x -q`
Expected: PASS (existing tests still work because they don't assert on `sort_rank`).

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/tasks/service.py backend/tests/domains/test_tasks.py
git commit -m "feat(tasks): assign sort_rank to new tasks at bottom of priority band"
```

---

### Task 4: Re-rank on priority change

**Files:**
- Modify: `backend/app/domains/tasks/service.py` (`update_task`, currently lines 73-90)
- Test: `backend/tests/domains/test_tasks.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_tasks.py`:

```python
async def test_priority_change_reranks_to_bottom_of_new_band(client, auth_headers):
    # Two P2 tasks already exist
    await client.post("/api/tasks", headers=auth_headers, json={"title": "P2-a", "priority": 2})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "P2-b", "priority": 2})
    # New P3 task
    p3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P3", "priority": 3})
    p3_id = p3.json()["id"]
    # Promote to P2 — should land at rank 3072 (bottom of P2)
    res = await client.patch(f"/api/tasks/{p3_id}", headers=auth_headers, json={"priority": 2})
    assert res.status_code == 200
    assert res.json()["priority"] == 2
    assert res.json()["sort_rank"] == 3072
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_tasks.py::test_priority_change_reranks_to_bottom_of_new_band -v`
Expected: FAIL — `sort_rank` is unchanged (still the P3 value).

- [ ] **Step 3: Update update_task**

In `backend/app/domains/tasks/service.py`, replace `update_task` (lines 73-90):

```python
async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    old_status = task.status
    new_status = data.get("status")
    old_priority = task.priority
    new_priority = data.get("priority")

    # If priority is changing, re-rank to bottom of new band before applying other fields.
    if new_priority is not None and new_priority != old_priority:
        data["sort_rank"] = await assign_initial_rank(db, task.user_id, new_priority)

    for key, value in data.items():
        setattr(task, key, value)

    if new_status is not None and new_status != old_status:
        if old_status == "done":
            task.completed_at = None
        if new_status == "done" and task.completed_at is None:
            task.completed_at = datetime.now(UTC)
        await log_event(db, task.id, task.user_id, old_status, new_status)

    await db.flush()
    await db.refresh(task)
    logger.info("Task updated id=%s user=%s", task.id, task.user_id)
    return task
```

- [ ] **Step 4: Run the test**

Run: `cd backend && pytest tests/domains/test_tasks.py::test_priority_change_reranks_to_bottom_of_new_band -v`
Expected: PASS.

- [ ] **Step 5: Run full suite**

Run: `cd backend && pytest tests/domains/test_tasks.py -x -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/tasks/service.py backend/tests/domains/test_tasks.py
git commit -m "feat(tasks): re-rank to bottom of new band on priority change"
```

---

### Task 5: Replace order-by tiebreakers with sort_rank

**Files:**
- Modify: `backend/app/domains/tasks/service.py:172-187` (`list_tasks_for_week`)
- Modify: `backend/app/domains/tasks/service.py:190-207` (`list_backlog`)
- Modify: `backend/app/domains/tasks/service.py:213-233` (`list_board_tasks`)
- Test: `backend/tests/domains/test_tasks.py`

- [ ] **Step 1: Write the failing tests**

Append:

```python
async def test_backlog_orders_by_priority_then_sort_rank(client, auth_headers):
    # Create three tasks: priorities 3, 1, 1 in that order.
    # Default rank assignment puts both P1s sequential (1024, 2048).
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A", "priority": 3})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B", "priority": 1})
    c = await client.post("/api/tasks", headers=auth_headers, json={"title": "C", "priority": 1})
    res = await client.get("/api/tasks/backlog", headers=auth_headers)
    titles = [t["title"] for t in res.json()]
    # Expected: B (P1, rank 1024), C (P1, rank 2048), A (P3, rank 1024)
    assert titles == ["B", "C", "A"]
    _ = (a, b, c)


async def test_board_columns_ordered_by_priority_then_rank(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A", "priority": 3})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B", "priority": 1})
    res = await client.get("/api/tasks/board", headers=auth_headers)
    confirmed = [t["title"] for t in res.json()["confirmed"]]
    assert confirmed == ["B", "A"]  # P1 before P3
    _ = (a, b)
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_tasks.py::test_backlog_orders_by_priority_then_sort_rank tests/domains/test_tasks.py::test_board_columns_ordered_by_priority_then_rank -v`
Expected: backlog test passes by coincidence (priority is already the primary key); board test FAILS because `list_board_tasks` returns tasks unordered.

- [ ] **Step 3: Update the three queries**

In `backend/app/domains/tasks/service.py`:

Replace `list_tasks_for_week` (lines 172-187):

```python
async def list_tasks_for_week(db: AsyncSession, user_id: str, week_start: date) -> list[Task]:
    week_end = week_start + timedelta(days=7)
    query = (
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.scheduled_date >= week_start,
            Task.scheduled_date < week_end,
        )
        .order_by(Task.scheduled_date, Task.priority, Task.sort_rank)
    )
    query = _with_comment_counts(query)
    result = await db.execute(query)
    tasks = _hydrate_rows(result.all())
    logger.debug("Listed week tasks user=%s start=%s count=%d", user_id, week_start, len(tasks))
    return tasks
```

Replace `list_backlog` (lines 190-207):

```python
async def list_backlog(db: AsyncSession, user_id: str) -> list[Task]:
    today_d = await today_helper(db, user_id)
    query = (
        select(Task)
        .where(
            Task.user_id == user_id,
            (
                (Task.status == "confirmed")
                | ((Task.status == "scheduled") & (Task.scheduled_date < today_d))
            ),
        )
        .order_by(Task.priority, Task.sort_rank)
    )
    query = _with_comment_counts(query)
    result = await db.execute(query)
    tasks = _hydrate_rows(result.all())
    logger.debug("Listed backlog user=%s count=%d", user_id, len(tasks))
    return tasks
```

In `list_board_tasks` (lines 213-233), update `q()` to add ordering:

```python
    async def q(*conds):
        query = (
            select(Task)
            .where(Task.user_id == user_id, *conds)
            .order_by(Task.priority, Task.sort_rank)
        )
        query = _with_comment_counts(query)
        res = await db.execute(query)
        return _hydrate_rows(res.all())
```

- [ ] **Step 4: Run tests**

Run: `cd backend && pytest tests/domains/test_tasks.py -x -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/tasks/service.py backend/tests/domains/test_tasks.py
git commit -m "feat(tasks): use sort_rank as canonical tiebreaker in backend queries"
```

---

### Task 6: reorder_task service function + endpoint

**Files:**
- Modify: `backend/app/domains/tasks/service.py` (add `reorder_task`)
- Modify: `backend/app/domains/tasks/schemas.py` (add `ReorderRequest`)
- Modify: `backend/app/domains/tasks/router.py` (add route)
- Test: `backend/tests/domains/test_tasks.py`

- [ ] **Step 1: Write the failing tests**

Append:

```python
async def test_reorder_between_two_neighbors_uses_midpoint(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})  # rank 1024
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})  # rank 2048
    c = await client.post("/api/tasks", headers=auth_headers, json={"title": "C"})  # rank 3072
    # Move C between A and B → midpoint(1024, 2048) = 1536
    res = await client.post(
        f"/api/tasks/{c.json()['id']}/reorder",
        headers=auth_headers,
        json={"after_task_id": a.json()["id"]},
    )
    assert res.status_code == 200
    assert res.json()["sort_rank"] == 1536
    _ = b


async def test_reorder_to_top_uses_above_band(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})  # rank 1024
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})  # rank 2048
    # Drop B at the top — before A.
    res = await client.post(
        f"/api/tasks/{b.json()['id']}/reorder",
        headers=auth_headers,
        json={"before_task_id": a.json()["id"]},
    )
    assert res.status_code == 200
    # New rank = a.rank // 2 = 512
    assert res.json()["sort_rank"] == 512


async def test_reorder_to_bottom_uses_below_band(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})  # rank 1024
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})  # rank 2048
    # Drop A after B (becomes the new bottom).
    res = await client.post(
        f"/api/tasks/{a.json()['id']}/reorder",
        headers=auth_headers,
        json={"after_task_id": b.json()["id"]},
    )
    assert res.status_code == 200
    # New rank = b.rank + 1024 = 3072
    assert res.json()["sort_rank"] == 3072


async def test_reorder_requires_one_of_before_or_after(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})
    res = await client.post(
        f"/api/tasks/{a.json()['id']}/reorder", headers=auth_headers, json={}
    )
    assert res.status_code == 400


async def test_reorder_404_when_neighbor_missing(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})
    res = await client.post(
        f"/api/tasks/{a.json()['id']}/reorder",
        headers=auth_headers,
        json={"after_task_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert res.status_code == 404
```

- [ ] **Step 2: Run to confirm failure**

Run: `cd backend && pytest tests/domains/test_tasks.py -k reorder -v`
Expected: all 5 new tests FAIL (404 because endpoint doesn't exist).

- [ ] **Step 3: Add ReorderRequest schema**

In `backend/app/domains/tasks/schemas.py`, after `SkipRequest` (around line 75), add:

```python
class ReorderRequest(BaseModel):
    before_task_id: str | None = None
    after_task_id: str | None = None
```

- [ ] **Step 4: Add reorder_task service**

In `backend/app/domains/tasks/service.py`, append before `list_tasks_for_week`:

```python
async def reorder_task(
    db: AsyncSession,
    task: Task,
    before_task_id: str | None,
    after_task_id: str | None,
) -> Task:
    """Move `task` to a new sort_rank position next to a neighbor.

    Exactly one of before/after must be provided. before = neighbor below
    the new position; after = neighbor above. Auto-promotes priority if
    neighbor is in a different band.
    """
    if (before_task_id is None) == (after_task_id is None):
        raise ValueError("exactly one of before_task_id / after_task_id required")

    neighbor_id = before_task_id or after_task_id
    neighbor_result = await db.execute(
        select(Task).where(Task.id == neighbor_id, Task.user_id == task.user_id)
    )
    neighbor = neighbor_result.scalar_one_or_none()
    if neighbor is None:
        raise LookupError("neighbor task not found")

    target_priority = neighbor.priority
    priority_changed = target_priority != task.priority

    # Find the rank of the task on the *other* side of the gap.
    if after_task_id is not None:
        # Inserting AFTER neighbor — find smallest rank greater than neighbor.sort_rank in same band.
        other_result = await db.execute(
            select(Task.sort_rank)
            .where(
                Task.user_id == task.user_id,
                Task.priority == target_priority,
                Task.sort_rank > neighbor.sort_rank,
                Task.id != task.id,
            )
            .order_by(Task.sort_rank.asc())
            .limit(1)
        )
        other_rank = other_result.scalar_one_or_none()
        if other_rank is None:
            new_rank = neighbor.sort_rank + RANK_STRIDE
        else:
            new_rank = (neighbor.sort_rank + other_rank) // 2
            if new_rank == neighbor.sort_rank or new_rank == other_rank:
                # Gap collapsed; rebalance.
                old_priority = task.priority
                task.priority = target_priority
                await _rebalance_band(db, task.user_id, target_priority)
                # Re-fetch neighbor's new rank after rebalance and recompute.
                await db.refresh(neighbor)
                other_result = await db.execute(
                    select(Task.sort_rank)
                    .where(
                        Task.user_id == task.user_id,
                        Task.priority == target_priority,
                        Task.sort_rank > neighbor.sort_rank,
                        Task.id != task.id,
                    )
                    .order_by(Task.sort_rank.asc())
                    .limit(1)
                )
                other_rank = other_result.scalar_one_or_none()
                new_rank = (
                    neighbor.sort_rank + other_rank
                ) // 2 if other_rank is not None else neighbor.sort_rank + RANK_STRIDE
                if priority_changed and old_priority != target_priority:
                    pass  # already updated above
    else:
        # before_task_id provided: inserting BEFORE neighbor.
        other_result = await db.execute(
            select(Task.sort_rank)
            .where(
                Task.user_id == task.user_id,
                Task.priority == target_priority,
                Task.sort_rank < neighbor.sort_rank,
                Task.id != task.id,
            )
            .order_by(Task.sort_rank.desc())
            .limit(1)
        )
        other_rank = other_result.scalar_one_or_none()
        if other_rank is None:
            new_rank = neighbor.sort_rank // 2
            if new_rank <= 0:
                old_priority = task.priority
                task.priority = target_priority
                await _rebalance_band(db, task.user_id, target_priority)
                await db.refresh(neighbor)
                new_rank = neighbor.sort_rank // 2
        else:
            new_rank = (neighbor.sort_rank + other_rank) // 2
            if new_rank == neighbor.sort_rank or new_rank == other_rank:
                old_priority = task.priority
                task.priority = target_priority
                await _rebalance_band(db, task.user_id, target_priority)
                await db.refresh(neighbor)
                other_result = await db.execute(
                    select(Task.sort_rank)
                    .where(
                        Task.user_id == task.user_id,
                        Task.priority == target_priority,
                        Task.sort_rank < neighbor.sort_rank,
                        Task.id != task.id,
                    )
                    .order_by(Task.sort_rank.desc())
                    .limit(1)
                )
                other_rank = other_result.scalar_one_or_none()
                new_rank = (
                    neighbor.sort_rank + other_rank
                ) // 2 if other_rank is not None else neighbor.sort_rank // 2

    # Apply priority change + new rank.
    if priority_changed and task.priority != target_priority:
        old = task.priority
        task.priority = target_priority
        await log_event(
            db,
            task.id,
            task.user_id,
            task.status,
            task.status,
            reason="priority_changed_via_reorder",
            metadata={"from_priority": old, "to_priority": target_priority},
        )
    task.sort_rank = new_rank
    await db.flush()
    await db.refresh(task)
    logger.info(
        "Task reordered id=%s priority=%d rank=%d user=%s",
        task.id, task.priority, task.sort_rank, task.user_id,
    )
    return task
```

- [ ] **Step 5: Add the route**

In `backend/app/domains/tasks/router.py`:

Update the schema import (line 19-32) to include `ReorderRequest`:

```python
from app.domains.tasks.schemas import (
    BoardResponse,
    DeferRequest,
    InsightResponse,
    ParsedTaskResponse,
    ParseTaskRequest,
    PlanWeekResponse,
    ReorderRequest,
    ScheduleRequest,
    SkipRequest,
    TaskCreate,
    TaskEventResponse,
    TaskResponse,
    TaskUpdate,
)
```

Update the service import (line 33-47) to include `reorder_task`:

```python
from app.domains.tasks.service import (
    complete_task,
    create_task,
    defer_task,
    delete_task,
    get_task,
    list_backlog,
    list_board_tasks,
    list_tasks,
    list_tasks_for_week,
    reorder_task,
    schedule_task,
    skip_task,
    start_task,
    update_task,
)
```

Append a new route at the bottom of the file (after `list_task_events_route`):

```python
@router.post("/{task_id}/reorder", response_model=TaskResponse)
async def reorder_task_route(
    task_id: str,
    req: ReorderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    try:
        updated = await reorder_task(db, task, req.before_task_id, req.after_task_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    return TaskResponse.model_validate(updated)
```

- [ ] **Step 6: Run reorder tests**

Run: `cd backend && pytest tests/domains/test_tasks.py -k reorder -v`
Expected: all 5 PASS.

- [ ] **Step 7: Run full suite**

Run: `cd backend && pytest tests/domains/test_tasks.py -x -q`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/app/domains/tasks/service.py backend/app/domains/tasks/schemas.py backend/app/domains/tasks/router.py backend/tests/domains/test_tasks.py
git commit -m "feat(tasks): POST /reorder endpoint with midpoint + lazy rebalance"
```

---

### Task 7: Cross-band reorder auto-promotes priority

**Files:**
- Test: `backend/tests/domains/test_tasks.py`

(Logic already lives in `reorder_task` from Task 6. This task verifies it.)

- [ ] **Step 1: Write the test**

Append:

```python
async def test_reorder_across_band_auto_promotes_priority(client, auth_headers):
    p1 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    p3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P3", "priority": 3})
    # Drop P3 above P1 (cross-band, should auto-promote to P1).
    res = await client.post(
        f"/api/tasks/{p3.json()['id']}/reorder",
        headers=auth_headers,
        json={"before_task_id": p1.json()["id"]},
    )
    assert res.status_code == 200
    assert res.json()["priority"] == 1
    assert res.json()["sort_rank"] == 512  # half of P1's 1024


async def test_reorder_cross_band_logs_event(client, auth_headers):
    p1 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    p3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P3", "priority": 3})
    p3_id = p3.json()["id"]
    await client.post(
        f"/api/tasks/{p3_id}/reorder",
        headers=auth_headers,
        json={"before_task_id": p1.json()["id"]},
    )
    events = await client.get(f"/api/tasks/{p3_id}/events", headers=auth_headers)
    reasons = [e["reason"] for e in events.json()]
    assert "priority_changed_via_reorder" in reasons
```

- [ ] **Step 2: Run**

Run: `cd backend && pytest tests/domains/test_tasks.py -k "auto_promote or cross_band" -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/domains/test_tasks.py
git commit -m "test(tasks): cross-band reorder auto-promotes priority and logs event"
```

---

### Task 8: Lazy rebalance when gap collapses

**Files:**
- Test: `backend/tests/domains/test_tasks.py`

- [ ] **Step 1: Write the test**

Append:

```python
async def test_rebalance_triggers_when_gap_collapses(client, auth_headers):
    # Create A and B with default ranks 1024, 2048.
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})
    a_id, b_id = a.json()["id"], b.json()["id"]

    # Force the gap to collapse by repeatedly inserting a probe between A and B.
    probe_ids: list[str] = []
    for i in range(15):
        p = await client.post(
            "/api/tasks", headers=auth_headers, json={"title": f"probe-{i}"}
        )
        pid = p.json()["id"]
        probe_ids.append(pid)
        # Place probe between A and B.
        res = await client.post(
            f"/api/tasks/{pid}/reorder",
            headers=auth_headers,
            json={"after_task_id": a_id},
        )
        assert res.status_code == 200

    # Check final ranks are all positive and strictly increasing within band.
    backlog = await client.get("/api/tasks/backlog", headers=auth_headers)
    ranks = [t["sort_rank"] for t in backlog.json() if t["priority"] == 3]
    assert ranks == sorted(ranks)
    assert all(r > 0 for r in ranks)
    assert len(set(ranks)) == len(ranks)  # all unique
    _ = (b_id, probe_ids)
```

- [ ] **Step 2: Run**

Run: `cd backend && pytest tests/domains/test_tasks.py::test_rebalance_triggers_when_gap_collapses -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/domains/test_tasks.py
git commit -m "test(tasks): rebalance keeps ranks strictly increasing under heavy insertion"
```

---

### Task 9: Frontend type + API client

**Files:**
- Modify: `frontend/src/types/api.ts:114-135`
- Modify: `frontend/src/api/tasks.ts`

- [ ] **Step 1: Add sort_rank to Task type**

In `frontend/src/types/api.ts`, in the `Task` interface (around line 114-135), add `sort_rank: number;` after `deferred_count: number;`:

```typescript
export interface Task {
  id: string;
  user_id: string;
  title: string;
  description: string | null;
  priority: number;
  status: string;
  due_date: string | null;
  goal_id: string | null;
  source_id: string | null;
  ai_reasoning: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  completed_at: string | null;
  deferred_count: number;
  sort_rank: number;
  comment_count: number;
  created_at: string;
  updated_at: string;
}
```

- [ ] **Step 2: Add reorderTask API call**

In `frontend/src/api/tasks.ts`, append:

```typescript
export async function reorderTask(
  id: string,
  args: { before_task_id?: string; after_task_id?: string },
): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/reorder`, args);
  return res.data;
}
```

- [ ] **Step 3: Run typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/tasks.ts
git commit -m "feat(tasks-fe): add sort_rank type field and reorderTask client"
```

---

### Task 10: Install @dnd-kit/sortable

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`

- [ ] **Step 1: Install the package**

Run: `cd frontend && npm install @dnd-kit/sortable@^8.0.0`
Expected: package added, lockfile updated.

- [ ] **Step 2: Verify import works**

Run: `cd frontend && node -e "console.log(Object.keys(require('@dnd-kit/sortable')).slice(0,5))"`
Expected: prints `['useSortable', 'SortableContext', 'arrayMove', ...]` or similar.

- [ ] **Step 3: Commit**

```bash
git add frontend/package.json frontend/package-lock.json
git commit -m "chore(fe): add @dnd-kit/sortable for within-list reorder"
```

---

### Task 11: Frontend sort comparator uses sort_rank

**Files:**
- Modify: `frontend/src/components/TaskBoard.tsx:39-89`

- [ ] **Step 1: Replace sortFor**

In `frontend/src/components/TaskBoard.tsx`, replace the `sortFor` function (lines 39-89):

```typescript
function sortFor(status: BoardStatus, tasks: Task[]): Task[] {
  const today = todayIso();

  if (status === "scheduled") {
    const overdue: Task[] = [];
    const upcoming: Task[] = [];
    for (const t of tasks) {
      if (t.scheduled_date && t.scheduled_date < today) overdue.push(t);
      else upcoming.push(t);
    }
    const cmp = (a: Task, b: Task) =>
      a.priority - b.priority || a.sort_rank - b.sort_rank;
    overdue.sort(cmp);
    upcoming.sort(cmp);
    return [...overdue, ...upcoming];
  }

  return [...tasks].sort(
    (a, b) => a.priority - b.priority || a.sort_rank - b.sort_rank,
  );
}
```

- [ ] **Step 2: Run frontend tests**

Run: `cd frontend && npm test -- --run`
Expected: PASS (existing TaskBoard test may need update — see Task 14).

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks-fe): sort columns by (priority, sort_rank) end-to-end"
```

---

### Task 12: BoardCard uses useSortable, BoardColumn provides SortableContext

**Files:**
- Modify: `frontend/src/components/BoardCard.tsx:1-50`
- Modify: `frontend/src/components/BoardColumn.tsx`

- [ ] **Step 1: Update BoardCard to useSortable**

In `frontend/src/components/BoardCard.tsx`, replace the imports and the `useDraggable` call (lines 1-33):

```typescript
import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { todayLocalIso } from "../lib/dates";
import type { BoardStatus, Task } from "../types/api";

interface Props {
  task: Task;
  column: BoardStatus;
  onOpen: (task: Task) => void;
  /**
   * When true, the card is in the process of being completed and renders the
   * fade-out completion animation (UI-SPEC I-03 / D-06). Defaults to false.
   * Reduced-motion users skip the animation via the motion-safe: prefix.
   */
  completing?: boolean;
}

function formatDate(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function BoardCard({
  task,
  column,
  onOpen,
  completing = false,
}: Props) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: task.id,
    data: { task, fromColumn: column },
  });

  const style: React.CSSProperties = {
    transform: CSS.Translate.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };
```

(The rest of the component — the `today` / `isOverdue` / borderClass / JSX — is unchanged.)

- [ ] **Step 2: Wrap BoardColumn children in SortableContext**

In `frontend/src/components/BoardColumn.tsx`, replace the imports + the rendered children block:

```typescript
import { useDroppable } from "@dnd-kit/core";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { Children, isValidElement, type ReactNode } from "react";
import type { BoardStatus } from "../types/api";

interface Props {
  status: BoardStatus;
  label: string;
  count: number;
  overdueCount?: number;
  children: ReactNode;
}

function extractTaskIds(children: ReactNode): string[] {
  // Children are <div data-task-id wrapping <BoardCard>>; pull task ids out
  // for SortableContext's required `items` prop.
  const ids: string[] = [];
  Children.forEach(children, (child) => {
    if (isValidElement<{ "data-task-id"?: string }>(child)) {
      const id = child.props["data-task-id"];
      if (id) ids.push(id);
    }
  });
  return ids;
}
```

Then, replace the `return ( ... )` block to wrap the inner content:

```typescript
  return (
    <div
      ref={setNodeRef}
      data-column={status}
      className={`flex flex-col min-w-[180px] flex-1 shrink-0 bg-bg-rail border rounded-lg p-2.5 transition-colors ${dropClass}`}
    >
      <header className="flex justify-between items-baseline mb-2 px-1">
        <span className="text-[10px] uppercase tracking-wider text-text-muted font-medium">
          {label}
        </span>
        <span className="text-[10px] text-text-dim">
          {count}
          {suffix}
        </span>
      </header>

      <div
        className="flex-1 overflow-y-auto min-h-[40px]"
        style={{ scrollbarGutter: "stable" }}
      >
        {count === 0 ? (
          <p className="text-[11px] text-text-dim italic px-1 py-2">No tasks</p>
        ) : (
          <SortableContext
            items={extractTaskIds(children)}
            strategy={verticalListSortingStrategy}
          >
            {children}
          </SortableContext>
        )}
      </div>
    </div>
  );
```

- [ ] **Step 3: Add `data-task-id` to the wrapper div in TaskBoard**

The `data-task-id` attribute is already set on the `<div>` wrapping `<BoardCard>` in `frontend/src/components/TaskBoard.tsx` (line ~199 inside `renderColumn`). Verify:

Run: `grep -n 'data-task-id' frontend/src/components/TaskBoard.tsx`
Expected: shows the line `key={task.id}` followed shortly by `data-task-id`. If missing, add `data-task-id={task.id}` to the wrapper div in `renderColumn`.

Note: looking at the current code in `frontend/src/components/TaskBoard.tsx:198-204`, the wrapper `<div>` does NOT have `data-task-id`. Add it:

```typescript
              <div
                key={task.id}
                data-task-id={task.id}
                className={
                  rejectedId === task.id
                    ? "animate-pulse ring-1 ring-accent-red rounded-lg"
                    : ""
                }
              >
```

- [ ] **Step 4: Typecheck + run tests**

Run: `cd frontend && npx tsc --noEmit && npm test -- --run`
Expected: typecheck clean; existing TaskBoard test still passes (it uses non-drag flows).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/BoardCard.tsx frontend/src/components/BoardColumn.tsx frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks-fe): board cards become sortable within columns"
```

---

### Task 13: TaskBoard handles same-column reorder + cross-band promotion

**Files:**
- Modify: `frontend/src/components/TaskBoard.tsx` (`handleDragEnd`, lines ~227-292)

- [ ] **Step 1: Update handleDragEnd to detect same-column reorder**

In `frontend/src/components/TaskBoard.tsx`, replace the imports section to add `arrayMove`:

```typescript
import {
  DndContext,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { arrayMove } from "@dnd-kit/sortable";
import { useCallback, useEffect, useState } from "react";
import { reorderTask, scheduleTask, skipTask, updateTask } from "../api/tasks";
import { todayLocalIso } from "../lib/dates";
import { tasksPageStore } from "../stores/tasksPageStore";
import type { BoardStatus, BoardTasks, Task } from "../types/api";
import { BoardCard } from "./BoardCard";
import { BoardColumn } from "./BoardColumn";
import { DatePickerPopover } from "./DatePickerPopover";
import { SkipReasonPopover } from "./SkipReasonPopover";
```

Replace `handleDragEnd`:

```typescript
  async function handleDragEnd(event: DragEndEvent) {
    const over = event.over;
    const active = event.active;
    if (!over) return;

    const task = active.data.current?.task as Task | undefined;
    const fromColumn = active.data.current?.fromColumn as
      | BoardStatus
      | undefined;
    if (!task || !fromColumn) return;

    // Drop target may be a column (cross-column move) or another card (within-column reorder).
    const toColumnFromColumn = over.data.current?.columnStatus as
      | BoardStatus
      | undefined;
    const overTask = over.data.current?.task as Task | undefined;
    const overFromColumn = over.data.current?.fromColumn as
      | BoardStatus
      | undefined;

    // Within-column reorder: dropped on another card in the same column.
    if (overTask && overFromColumn === fromColumn && overTask.id !== task.id) {
      const before = board;
      const items = sortFor(fromColumn, board[fromColumn]);
      const fromIdx = items.findIndex((t) => t.id === task.id);
      const toIdx = items.findIndex((t) => t.id === overTask.id);
      if (fromIdx === -1 || toIdx === -1) return;
      const reordered = arrayMove(items, fromIdx, toIdx);

      // Determine API args: place the moved task next to the neighbor on the
      // appropriate side. If we moved the task UP, it now sits BEFORE overTask.
      // If we moved it DOWN, it sits AFTER overTask.
      const movedDown = toIdx > fromIdx;
      const reqArgs = movedDown
        ? { after_task_id: overTask.id }
        : { before_task_id: overTask.id };

      // Optimistic local sort_rank update — assign a rank that puts the moved
      // task in the new position. We don't try to compute the exact midpoint
      // client-side; we just update the array order. The next refresh
      // applies the canonical rank from the server.
      const optimisticBoard: BoardTasks = {
        ...board,
        [fromColumn]: reordered.map((t, i) => ({
          ...t,
          // Synthesize a strictly-increasing local rank only inside the
          // moving task's priority band so sortFor renders the new order.
          sort_rank: t.id === task.id
            ? overTask.sort_rank + (movedDown ? 1 : -1)
            : t.sort_rank,
          priority:
            t.id === task.id ? overTask.priority : t.priority,
        })),
      };
      setBoard(optimisticBoard);

      try {
        await reorderTask(task.id, reqArgs);
        await refresh();
      } catch {
        setBoard(before);
        flashRejected(task.id);
      }
      return;
    }

    // Cross-column drop (existing flow).
    const toColumn = toColumnFromColumn;
    if (!toColumn) return;
    if (fromColumn === toColumn) return;

    if (!isAllowedTransition(fromColumn, toColumn)) {
      flashRejected(task.id);
      return;
    }

    if (toColumn === "scheduled") {
      const rect = (event.active.rect.current.translated ??
        event.active.rect.current.initial) as {
        left: number;
        top: number;
      } | null;
      setDatePicker({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    if (toColumn === "skipped") {
      const rect = (event.active.rect.current.translated ??
        event.active.rect.current.initial) as {
        left: number;
        top: number;
      } | null;
      setSkipPopover({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    const patch: Partial<Task> = {};
    if (toColumn === "confirmed") {
      patch.scheduled_date = null;
      patch.scheduled_time = null;
    }

    const before = board;
    setBoard(moveLocally(board, task.id, fromColumn, toColumn, patch));

    try {
      await updateTask(task.id, { status: toColumn, ...patch });
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }
```

- [ ] **Step 2: Typecheck + run tests**

Run: `cd frontend && npx tsc --noEmit && npm test -- --run`
Expected: clean.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks-fe): same-column drag-reorder calls /reorder; cross-band auto-promotes"
```

---

### Task 14: Frontend test — drag-reorder within column

**Files:**
- Modify: `frontend/src/__tests__/TaskBoard.test.tsx`

- [ ] **Step 1: Read existing test for context**

Run: `grep -n "describe\|test\|it" frontend/src/__tests__/TaskBoard.test.tsx | head -20`
Expected: shows the existing test names so we know what helpers are available.

- [ ] **Step 2: Add a reorder test**

Append to `frontend/src/__tests__/TaskBoard.test.tsx`:

```typescript
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { TaskBoard } from "../components/TaskBoard";
import * as tasksApi from "../api/tasks";
import type { BoardTasks, Task } from "../types/api";

function makeTask(overrides: Partial<Task>): Task {
  return {
    id: "t",
    user_id: "u",
    title: "T",
    description: null,
    priority: 3,
    status: "confirmed",
    due_date: null,
    goal_id: null,
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    sort_rank: 1024,
    comment_count: 0,
    created_at: "2026-05-27T00:00:00Z",
    updated_at: "2026-05-27T00:00:00Z",
    ...overrides,
  };
}

describe("TaskBoard ordering", () => {
  it("sorts confirmed column by (priority, sort_rank)", () => {
    const board: BoardTasks = {
      pending_review: [],
      confirmed: [
        makeTask({ id: "a", title: "A", priority: 3, sort_rank: 1024 }),
        makeTask({ id: "b", title: "B", priority: 1, sort_rank: 2048 }),
        makeTask({ id: "c", title: "C", priority: 1, sort_rank: 1024 }),
      ],
      scheduled: [],
      in_progress: [],
      done: [],
      skipped: [],
    };
    render(
      <TaskBoard
        board={board}
        setBoard={() => {}}
        loading={false}
        refresh={async () => {}}
        onOpenDetail={() => {}}
      />,
    );
    // P1 cards (C, B) precede P3 (A) in DOM order.
    const cards = screen.getAllByText(/^[ABC]$/);
    expect(cards.map((c) => c.textContent)).toEqual(["C", "B", "A"]);
  });
});

vi.mock("../api/tasks", async () => {
  const actual = await vi.importActual<typeof tasksApi>("../api/tasks");
  return { ...actual, reorderTask: vi.fn().mockResolvedValue(undefined) };
});
```

- [ ] **Step 3: Run tests**

Run: `cd frontend && npm test -- --run TaskBoard`
Expected: new "sorts confirmed column" test PASSes; existing tests unchanged.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/__tests__/TaskBoard.test.tsx
git commit -m "test(tasks-fe): board sorts by (priority, sort_rank)"
```

---

### Task 15: DaySection (Week view) supports within-day reorder

**Files:**
- Modify: `frontend/src/components/DaySection.tsx`
- Modify: `frontend/src/components/TaskCard.tsx`
- Modify: `frontend/src/pages/Tasks.tsx` (`handleDragEnd`, lines 103-138)

- [ ] **Step 1: Read DaySection to understand current structure**

Run: `cat frontend/src/components/DaySection.tsx`
Expected: shows how it iterates tasks and renders TaskCard.

- [ ] **Step 2: Wrap DaySection's task list in SortableContext**

In `frontend/src/components/DaySection.tsx`, add at the top of the imports:

```typescript
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
```

In the JSX, find the block that maps over `tasks` and renders `<TaskCard>`. Wrap it:

```typescript
<SortableContext
  items={tasks.map((t) => t.id)}
  strategy={verticalListSortingStrategy}
>
  {tasks.map((task) => (
    <TaskCard ... />
  ))}
</SortableContext>
```

(Keep all existing wrapper divs and props.)

- [ ] **Step 3: Switch TaskCard from useDraggable to useSortable**

In `frontend/src/components/TaskCard.tsx`, replace the `useDraggable` import + call with `useSortable`. Keep the `data: { task, type: "scheduled" }` so the existing cross-day logic in `Tasks.tsx` still works:

```typescript
import { useSortable } from "@dnd-kit/sortable";
// ... rest of imports unchanged

const { attributes, listeners, setNodeRef, transform, transition, isDragging } =
  useSortable({
    id: task.id,
    data: { task, type: "scheduled" },
  });

const style: React.CSSProperties = {
  transform: CSS.Translate.toString(transform),
  transition,
  opacity: isDragging ? 0.4 : 1,
};
```

(The exact line numbers depend on the current TaskCard layout — find the existing `useDraggable` call and swap.)

- [ ] **Step 4: Detect within-day reorder in Tasks.tsx**

In `frontend/src/pages/Tasks.tsx`, replace `handleDragEnd` (lines 103-138):

```typescript
  const handleDragEnd = useCallback(
    async (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;
      if (!source || !target) return;

      const sourceType = source.type as string;
      const task = source.task as Task;

      // Within-day reorder: dropped on another scheduled task on the same day.
      const targetTask = target.task as Task | undefined;
      const targetType = target.type as string | undefined;
      if (
        sourceType === "scheduled" &&
        targetType === "scheduled" &&
        targetTask &&
        targetTask.scheduled_date === task.scheduled_date &&
        targetTask.id !== task.id
      ) {
        // Determine before/after based on current ordering in the day.
        const dayTasks = tasksByDay[task.scheduled_date ?? ""] ?? [];
        const fromIdx = dayTasks.findIndex((t) => t.id === task.id);
        const toIdx = dayTasks.findIndex((t) => t.id === targetTask.id);
        const movedDown = toIdx > fromIdx;
        try {
          await reorderTask(task.id, movedDown
            ? { after_task_id: targetTask.id }
            : { before_task_id: targetTask.id });
        } catch {
          // Swallow — week query will refresh and revert visually.
        }
        return;
      }

      const zone = target.zone as string;

      if (zone === "day") {
        const date = target.date as string;
        if (sourceType === "backlog") {
          schedule({ task, date });
        } else if (sourceType === "suggestion") {
          schedule({
            task,
            date,
            time: (source.suggestedTime as string) ?? undefined,
          });
          removeSuggestion?.(task.id);
        } else if (sourceType === "scheduled" && task.scheduled_date !== date) {
          reschedule({ task, date });
        }
      } else if (zone === "backlog") {
        if (sourceType === "scheduled") {
          unschedule({ task });
        }
      }
    },
    [schedule, unschedule, reschedule, removeSuggestion, tasksByDay],
  );
```

Add the import at the top of `Tasks.tsx`:

```typescript
import { reorderTask } from "../api/tasks";
```

- [ ] **Step 5: Typecheck + tests**

Run: `cd frontend && npx tsc --noEmit && npm test -- --run`
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/DaySection.tsx frontend/src/components/TaskCard.tsx frontend/src/pages/Tasks.tsx
git commit -m "feat(tasks-fe): within-day drag-reorder in Week view"
```

---

### Task 16: Wrap Backlog rail (TaskRail) in SortableContext

**Files:**
- Modify: `frontend/src/components/TaskRail.tsx`

- [ ] **Step 1: Inspect current rail**

Run: `grep -n "useDraggable\|map\|task" frontend/src/components/TaskRail.tsx | head -30`
Expected: shows where the list is rendered.

- [ ] **Step 2: Wrap the list**

In `frontend/src/components/TaskRail.tsx`, add the imports:

```typescript
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
```

Wrap the rendered task list (find the `tasks.map(...)` block and surround it) with:

```typescript
<SortableContext
  items={tasks.map((t) => t.id)}
  strategy={verticalListSortingStrategy}
>
  {tasks.map((task) => /* existing item */)}
</SortableContext>
```

- [ ] **Step 3: Switch DraggableTaskChip from useDraggable to useSortable**

In `frontend/src/components/DraggableTaskChip.tsx`, replace the import:

```typescript
import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
```

Replace the `useDraggable` call (keep the existing `data` payload — find the line that begins `const { ... } = useDraggable({`):

```typescript
const {
  attributes,
  listeners,
  setNodeRef,
  transform,
  transition,
  isDragging,
} = useSortable({
  id: task.id,
  data: { task, type: "backlog" },  // keep the existing payload — only the import + hook name change
});

const style: React.CSSProperties = {
  transform: CSS.Translate.toString(transform),
  transition,
  opacity: isDragging ? 0.4 : 1,
};
```

- [ ] **Step 4: Add reorder hook in the rail's drag end handler**

The backlog rail dispatches drag events through `tasksPageStore.onDragEnd`, registered in `Tasks.tsx`. The reorder logic added in Task 15 already covers backlog-on-backlog drops via the same handler — verify by inspecting.

If the rail uses a separate handler, add the same `if (sourceType === "backlog" && targetType === "backlog" && targetTask)` branch that calls `reorderTask` with before/after.

- [ ] **Step 5: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/TaskRail.tsx frontend/src/components/DraggableTaskChip.tsx
git commit -m "feat(tasks-fe): backlog rail items reorderable within rail"
```

---

### Task 17: Wrap Today rail (JarvisTasksRail) in SortableContext

**Files:**
- Modify: `frontend/src/components/JarvisTasksRail.tsx`

- [ ] **Step 1: Inspect current rail**

Run: `grep -n "useDraggable\|map\|tasks" frontend/src/components/JarvisTasksRail.tsx | head -30`
Expected: shows where the list is rendered.

- [ ] **Step 2: Wrap the today-rail task list**

In `frontend/src/components/JarvisTasksRail.tsx`, add the imports:

```typescript
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
```

Find the `tasks.map(...)` block in the JSX and wrap it:

```typescript
<SortableContext
  items={tasks.map((t) => t.id)}
  strategy={verticalListSortingStrategy}
>
  {tasks.map((task) => /* existing item — unchanged */)}
</SortableContext>
```

If the rail items use a draggable component with `useDraggable`, swap it to `useSortable` using the same pattern as Task 16 step 3 (preserve the existing `data` payload).

- [ ] **Step 3: Within-rail reorder dispatch**

The Today rail dispatches drag events through `tasksPageStore.onDragEnd`, registered in `Tasks.tsx` (Task 15 already added a `targetType === "scheduled"` branch and a `targetType === "backlog"` branch will be needed if the today rail uses type "backlog"; if today-rail items use type `"scheduled"`, the Task 15 branch already covers it).

Verify by running and reordering manually in step 3 of Task 18.

- [ ] **Step 3: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/JarvisTasksRail.tsx
git commit -m "feat(tasks-fe): today rail items reorderable within rail"
```

---

### Task 18: Manual QA in browser

**Files:** none (verification step)

- [ ] **Step 1: Start dev**

Run: `make dev` (in repo root) — backend on 8000, frontend on 5173.
Expected: both come up clean, no console errors.

- [ ] **Step 2: Verify Board view reorder**

Open `http://localhost:5173/tasks?view=board`. Drag a P3 task above another P3 in the Backlog column.
Expected: order persists after a hard refresh.

- [ ] **Step 3: Verify cross-band auto-promote**

Drag a P3 task above a P1 task in the same column.
Expected: P3 now displays a P1 chip; reload confirms persistence; the task's event log (open detail modal) shows a `priority_changed_via_reorder` entry.

- [ ] **Step 4: Verify Week view within-day reorder**

Open `http://localhost:5173/tasks` (Week view). Drag a task above another task on the same day.
Expected: order persists; cross-day drag still reschedules.

- [ ] **Step 5: Verify backlog and today rails**

Open the rails (Today page, Tasks page rail). Drag-reorder within each rail.
Expected: order persists.

- [ ] **Step 6: Run lint**

Run: `make lint`
Expected: PASS.

- [ ] **Step 7: Commit any whitespace/lint fixes**

```bash
git add -u
git diff --cached --quiet || git commit -m "chore: lint fixes for manual ordering"
```

---

### Task 19: End-to-end test pass

**Files:** none (verification)

- [ ] **Step 1: Run all backend tests**

Run: `cd backend && pytest -x -q`
Expected: PASS.

- [ ] **Step 2: Run all frontend tests**

Run: `cd frontend && npm test -- --run`
Expected: PASS.

- [ ] **Step 3: Run lint one more time**

Run: `make lint`
Expected: PASS.

- [ ] **Step 4: Verify migration is in alembic head**

Run: `cd backend && alembic heads`
Expected: shows `2026_05_27_task_sort_rank (head)`.
