# Spec: Planner Slot → Goal Linking

**Date:** 2026-07-03
**Status:** Draft

## Problem

Planner slots can currently only link to tasks. Goals are only connected indirectly via `task.goal_id`. This forces users to create tasks for everything they work on, even when they just want to time-block against a goal (e.g., "Working on Fitness") without creating granular tasks.

## Solution

Allow planner slots to link directly to a single goal via a nullable FK on the `time_blocks` table. A slot can link to both a goal and tasks simultaneously. When a user links tasks that all share one goal, the goal auto-attaches to the slot (and becomes non-editable). When there are no tasks (or conflicting task goals), the user can freely pick a goal.

## Decisions

| Question | Decision |
|----------|----------|
| Goal + tasks on same slot? | Yes, both together |
| Multiple goals per slot? | No, single goal per slot (nullable FK) |
| Auto-goal from tasks? | Yes — if all linked tasks share one `goal_id`, auto-set `block.goal_id` and make picker read-only |
| Explicit goal overrides auto-derived? | Yes — user-set goal always takes precedence |
| Goal picker UI? | Dedicated `GoalLinkPicker` component (mirrors `TaskLinkPicker`) |
| Goal visible on grid block? | Yes — goal pill + task chips on block |

## Data Model

### New column on `time_blocks`

```sql
ALTER TABLE time_blocks
  ADD COLUMN goal_id VARCHAR(36) REFERENCES goals(id) ON DELETE SET NULL;

CREATE INDEX ix_time_blocks_goal_id ON time_blocks(goal_id);
```

No data migration — existing slots get `goal_id = NULL`.

### ORM model changes (`backend/app/domains/planner/models.py`)

Add to `TimeBlock`:

```python
goal_id: Mapped[str | None] = mapped_column(
    ForeignKey("goals.id", ondelete="SET NULL"), nullable=True, index=True
)
goal: Mapped["Goal | None"] = relationship("Goal", lazy="selectin")
```

### New response type — `GoalSummaryOut`

A lightweight goal representation for embedding in slot responses:

```python
class GoalSummaryOut(BaseModel):
    id: str
    name: str
    life_area: LifeArea
    status: str

    model_config = ConfigDict(from_attributes=True)
```

### Schema changes (`backend/app/domains/planner/schemas.py`)

**`TimeBlockOut`** — add field:

```python
goal: GoalSummaryOut | None
```

**`SlotCreateRequest`** — add field:

```python
goal_id: str | None = None
```

**`SlotUpdateRequest`** — add field:

```python
goal_id: str | None = None
```

Since the router uses `model_dump(exclude_unset=True)`, the service can distinguish "not sent" (key absent from dict) from "explicitly clear" (key present, value `None`). The service checks `"goal_id" in data` to detect presence.

### Frontend type changes (`frontend/src/types/api.ts`)

**`TimeBlockOut` / `PlannerTimeBlock`** — add:

```typescript
goal: GoalSummary | null;
```

Where `GoalSummary` is:

```typescript
export interface GoalSummary {
  id: string;
  name: string;
  life_area: LifeArea;
  status: string;
}
```

**`SlotCreateRequest`** — add:

```typescript
goal_id?: string | null;
```

**`SlotUpdateRequest`** — add:

```typescript
goal_id?: string | null;
```

Sending `goal_id: null` explicitly clears the goal. Omitting it leaves the goal unchanged (or lets auto-derivation run if task_ids changed).

## Backend Service Logic

### `create_slot` changes

1. Pop `goal_id` from request data (like `task_ids` and `title`).
2. After deriving title and life area from tasks, resolve the final `goal_id`:
   - If `goal_id` was explicitly provided, use it.
   - Else if all linked tasks share a single `goal_id`, use that.
   - Else `None`.
3. Validate the goal exists and belongs to the user if set.
4. Set `block.goal_id` before flush.

### `update_slot` changes

1. Pop `goal_id` from request data.
2. If `goal_id` is explicitly provided (not `None` as "not sent" — need sentinel or check `"goal_id" in data`), set it directly.
3. If `task_ids` changed and `goal_id` was not explicitly provided, re-derive from tasks:
   - All tasks share one goal → set `block.goal_id`.
   - Tasks have no goal or conflicting goals → clear `block.goal_id`.
4. Validate goal ownership if set.

**Title derivation priority** (`_derive_slot_title`):

1. Explicit title (user-provided)
2. Direct goal link (`block.goal_id`) → goal name
3. Tasks' shared goal → goal name
4. Single effort category
5. Task title(s)
6. Default title by block_type

**Life area resolution** (`_resolve_slot_life_area`):

1. Explicit life_area
2. Linked tasks' areas (must be unanimous, else error)
3. Tasks' shared goal's life_area
4. Direct goal link's life_area ← new
5. Default "personal"

### Auto-goal validation on update

When `task_ids` changes:
- If tasks now span multiple goals, do NOT clear an explicitly-set `goal_id`.
- If no explicit `goal_id` was ever set and tasks are now goal-less or conflicting, clear `block.goal_id`.

## Frontend Components

### New: `GoalLinkPicker`

File: `frontend/src/components/GoalLinkPicker.tsx`

A single-select goal picker with:

- **Props:** `goals: Goal[]`, `selectedGoalId: string | null`, `onChange: (goalId: string | null) => void`, `readOnly: boolean`
- When `readOnly` is true: shows the linked goal as a non-removable chip, no search input. Label: "Linked goal (from tasks)".
- When `readOnly` is false: shows search input + dropdown of active goals, or empty state. Shows linked goal as removable chip above the input if one is selected.
- Goal dropdown items show: goal name + life_area badge.

### Changes: `ManualSlotPopover`

- Add state: `selectedGoalId: string | null`
- Compute `autoDerivedGoalId`: if all `selectedTaskIds` share a single `goal_id` via their task data, set to that goal. Else `null`.
- Compute `isGoalReadOnly`: `selectedTaskIds.length > 0 && autoDerivedGoalId !== null`
- Render `GoalLinkPicker` below `TaskLinkPicker`, passing:
  - `goals` (fetched from `listGoals()`, passed down via prop or React Query)
  - `selectedGoalId`: if `isGoalReadOnly` then `autoDerivedGoalId`, else `selectedGoalId`
  - `readOnly`: `isGoalReadOnly`
  - `onChange`: sets `selectedGoalId`
- Include `goal_id` in `onCreate` payload: `selectedGoalId` if not read-only, else `autoDerivedGoalId`

### Changes: `SlotEditor`

- Add state: `selectedGoalId: string | null`, initialized from `block.goal?.id ?? null`
- Same auto-derivation logic as `ManualSlotPopover` based on `selectedTaskIds`
- Render `GoalLinkPicker` below `TaskLinkPicker` (always visible)
- Include `goal_id` in `onUpdate` payload

### Changes: `GridBlock`

Add goal pill and task chips to the block display:

```
[Title]
[BlockType chip] [LifeArea chip]
[Goal pill]                        ← new: colored pill with goal name
[Task chip 1] [Task chip 2] [+N]   ← new: truncated task name chips
[Time range]
```

- Goal pill: distinct style (e.g., subtle colored background based on life_area)
- Task chips: same chip style as in `TaskLinkPicker`, truncated
- For short blocks (< ~60px height), hide task chips. For very short blocks, hide goal pill too.
- New props needed: `goals` list (to resolve goal name from `goal_id` on the block), or rely on `block.goal` from the API response.

### Data flow: goals for pickers

`ManualSlotPopover` and `SlotEditor` need a list of active goals. Options:
- Fetch via React Query `useQuery` in the parent (`TimeGrid` or `Planner`) and pass down as props.
- Or use the existing `listGoals()` API client directly in a lightweight `useGoals()` hook.

Preferred: a `useGoals()` hook using React Query, used in `TimeGrid` and passed to `ManualSlotPopover`/`SlotEditor`.

## Edge Cases

| Case | Behavior |
|------|----------|
| Goal deleted | `ON DELETE SET NULL` — slot loses goal link, remains intact |
| Tasks with conflicting goals added | If `goal_id` was explicit, keep it. If auto-derived, clear it. GoalLinkPicker becomes editable. |
| User removes all tasks | `goal_id` was auto-derived → clears, picker becomes editable. `goal_id` was explicit → stays. |
| AI plan accepted | AI generates `task_ids` only. Auto-derivation in service sets `goal_id` from shared task goal. |
| Slot with only a goal, no tasks | Fully valid. Goal is independently linked. Title derives from goal name. |

## Out of Scope

- AI plan generation flow changes (no `goal_id` in proposed blocks — auto-derivation handles it)
- Multiple goals per slot
- Goal progress tracking from slot completion
- Changes to the Telegram planner flow
