# Task Manual Ordering Design

**Date:** 2026-05-27
**Status:** Approved, ready for plan

## Problem

Tasks today have a 1–5 priority but no user-controlled ordering within a priority. Within a band, the system uses `created_at` / `updated_at` / `completed_at` as tiebreakers (`backend/app/domains/tasks/service.py:172-207`, `frontend/src/components/TaskBoard.tsx:39-89`). The user can't say "this P2 matters more than that P2" without bumping its priority. Jira-style manual ordering within a priority band fixes this.

## Goals

1. User can drag-reorder same-priority tasks anywhere a list of tasks is rendered (Board columns, Week-view day lists, Backlog rail, Today rail).
2. The user-set order is the authoritative tiebreaker — it replaces every existing tiebreaker.
3. Cross-band drag (P3 dropped above a P1) auto-promotes the dragged task's priority and places it within the new band.
4. Behavior is consistent across all task surfaces (one global rank per task — no per-view state).

## Non-goals

- Custom multi-list ranks (a task has one rank, not one per view).
- Reordering done/skipped tasks across columns (within a column is fine).
- Cross-user ordering — every rank is scoped to one user, like every other task field.

## Decisions

| Question | Answer |
|---|---|
| Where does manual reorder work? | Everywhere tasks are listed |
| Sort rule | `priority ASC, sort_rank ASC` — strict priority bands, user order within |
| Cross-band drag | Auto-promote: dragged task takes the neighbor's priority |
| New task insert position | Bottom of its priority band |
| Order scope | One global rank per task |
| Storage | Integer `sort_rank` with sparse spacing (`STRIDE = 1024`) and lazy rebalance |
| Interaction | Drag-to-reorder, sharing the existing pointer sensor |

## Data model

Add one column to `tasks`:

```python
sort_rank: Mapped[int] = mapped_column(
    Integer, nullable=False, server_default="0", index=True,
)
```

A composite index `(user_id, priority, sort_rank)` covers the dominant query.

**Constants** (in `service.py`):

```python
RANK_STRIDE = 1024
RANK_REBALANCE_THRESHOLD = 1  # gap <= 1 triggers rebalance of the band
```

**Why integer not float:** integer midpoints are exact; floats accumulate precision drift after ~50 bisections. Integer + lazy rebalance gives deterministic behavior at our scale.

**Migration (Alembic):** add the column, then backfill per-user, per-priority, ordered by current `created_at ASC`, assigning `STRIDE, 2*STRIDE, 3*STRIDE, …`. This preserves today's perceived order on first load. The column is `NOT NULL` with a `server_default` of 0 so the schema migration succeeds before backfill; the backfill runs in the same Alembic revision.

## Sort rule

Canonical comparator everywhere:

```
ORDER BY priority ASC, sort_rank ASC
```

This **replaces** every existing tiebreaker (`created_at`, `updated_at`, `completed_at`). Once a user has set an order, that's the order — including in the `done` and `skipped` columns.

### Affected query sites

- `backend/app/domains/tasks/service.py:172-187` — `list_tasks_for_week`: `.order_by(Task.scheduled_date, Task.priority)` → `.order_by(Task.scheduled_date, Task.priority, Task.sort_rank)`
- `backend/app/domains/tasks/service.py:190-207` — `list_backlog`: `.order_by(Task.priority, Task.created_at)` → `.order_by(Task.priority, Task.sort_rank)`
- `backend/app/domains/tasks/service.py:213-233` — `list_board_tasks`: each `q()` call adds `.order_by(Task.priority, Task.sort_rank)`

### Frontend sort sites

- `frontend/src/components/TaskBoard.tsx:39-89` — `sortFor()`: replace per-column comparators with `priority - priority || sort_rank - sort_rank`.
- The `scheduled` column **keeps** its overdue/upcoming partition: overdue group renders first by default, both groups internally sort by `(priority, sort_rank)`. The user can drag an upcoming task above an overdue one within the column if they want — the partition is purely the initial render rule, not an enforced invariant.
- Other list surfaces (`DaySection`, `TaskRail`, `JarvisTasksRail`) use the same `priority, sort_rank` comparator.

## API surface

One new endpoint:

```
POST /api/tasks/{task_id}/reorder
body: { before_task_id?: string, after_task_id?: string }
```

- Exactly one of `before_task_id` / `after_task_id` is required (the neighbor on the side we're inserting next to).
- Service computes the new rank as the midpoint between that neighbor's rank and the rank of the task on the *other* side of the gap (or `neighbor_rank ± STRIDE` if there's no task on the other side).
- **Cross-band drop (auto-promote):** if the neighbor's `priority` differs from the moving task's, the service:
  1. Updates the moving task's `priority` to the neighbor's priority.
  2. Computes `sort_rank` within the new band.
  3. Logs a `priority_changed` event in the existing task events log so the audit trail captures the implicit promotion.
- Returns the updated `Task` (including new `priority` and `sort_rank`).

### Service helpers

In `backend/app/domains/tasks/service.py`:

- `assign_initial_rank(db, user_id, priority) -> int` — returns `max(sort_rank where user_id, priority) + STRIDE`, or `STRIDE` if the band is empty. Called from `create_task` and from `update_task` when priority changes.
- `reorder_task(db, task, before_id?, after_id?) -> Task` — resolves neighbors, computes midpoint, triggers `_rebalance_band` if the gap collapses to ≤ `RANK_REBALANCE_THRESHOLD`, persists. Auto-promotes priority if neighbor's priority differs.
- `_rebalance_band(db, user_id, priority)` — re-numbers tasks in that priority band by `STRIDE`, in current `(sort_rank, id)` order, in a single transaction.

### Priority-edit side effect

When `update_task` changes `priority`, the service re-ranks the task to the bottom of the new band (consistent with "new tasks → bottom of band"). The user can then reorder it within the new band if they want.

## Frontend

### Library

`@dnd-kit/sortable` — additive dep on top of the existing `@dnd-kit/core`. It provides `SortableContext` and `useSortable` for within-list reorder using the same `PointerSensor` configured in `TaskBoard.tsx:150-152`.

### Components touched

- `BoardColumn.tsx`: wrap children in `<SortableContext items={taskIds} strategy={verticalListSortingStrategy}>`.
- `BoardCard.tsx`: switch from `useDraggable` to `useSortable` — the existing drag-handle styling stays; we register sort-aware listeners.
- `DaySection.tsx` (Week view): same treatment so reorder works inside a day's task list.
- Backlog rail (`TaskRail.tsx`) and Today rail (`JarvisTasksRail.tsx`): wrap their lists in `SortableContext`.

### Drop logic

Three cases per drop event:

1. **Same-column drop, neighbor priority matches** → call `POST /reorder` with `before_task_id` = the task currently above the drop target (or `after_task_id` if dropping at top).
2. **Same-column drop, neighbor priority differs (cross-band)** → same call; the server promotes priority and returns the updated task.
3. **Cross-column drop** (e.g., backlog → scheduled) → keeps existing `updateTask`/`scheduleTask` flow; the backend assigns rank to bottom of band on insert, no separate reorder call.

### Optimistic updates

Mirror today's `moveLocally` pattern in `TaskBoard.tsx:107-127`:

- On drag end, patch the local list order immediately and clear any priority change.
- On API failure, restore the prior board state and `flashRejected(task.id)` for the existing red-ring feedback.

## Failure modes

| Scenario | Behavior |
|---|---|
| Two devices reorder the same task simultaneously | Last write wins on `sort_rank`. Both devices `await refresh()` after their write and converge. |
| Rebalance happens during a reorder | Rebalance is a single transaction that includes the new rank assignment; clients see the final state on `await refresh()`. |
| Reorder against a stale `before_task_id` (deleted task) | Server returns 404; client `flashRejected` and refreshes. |
| `before_task_id` and `after_task_id` both omitted | Server returns 400. |
| Reorder a task to the position it's already in | No-op; server returns the task unchanged, no rebalance. |

## Tests

### Backend (`tests/domains/test_tasks.py`)

- `assign_initial_rank` returns `STRIDE` for empty band; `max+STRIDE` otherwise.
- `reorder_task` between two neighbors → midpoint rank.
- `reorder_task` with only `before_task_id` (drop at top) → `before.rank - STRIDE` or recomputed via top-of-band logic.
- `reorder_task` with only `after_task_id` (drop at bottom) → `after.rank + STRIDE`.
- Cross-band reorder updates priority, logs `priority_changed` event, places task in new band.
- Rebalance triggers when gap is ≤1 and re-numbers the band by `STRIDE`.
- `update_task` with priority change re-ranks task to bottom of new band.
- `create_task` assigns rank to bottom of priority band.

### Frontend (`frontend/src/__tests__/TaskBoard.test.tsx`)

- Drag within column reorders → calls `/reorder` with correct `before_task_id`.
- Drag across band updates priority on the moved task in local state.
- Drag across column still does the existing status change, no `/reorder` call.
- Failure reverts board state and flashes the rejected card.

### Migration test

- Backfill assigns sequential ranks per `(user, priority)` ordered by `created_at`, with `STRIDE` spacing.

## Out of scope (deferred)

- Per-view ranks (one rank only).
- Server-side full-text search by rank position.
- Reordering across users (not supported anywhere in Jarvis).
- A "reset to date order" button (can be added if users ask).
