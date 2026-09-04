# Goal Parent Linking in Edit Form

**Date:** 2026-07-03
**Status:** Approved

## Problem

Users can set a parent goal when creating a new goal, but cannot change or assign a parent goal when editing an existing goal. The backend fully supports updating `parent_goal_id` with cycle detection, but the frontend edit form (`GoalEditForm` inside `GoalCard`) has no UI for it — it silently preserves whatever parent was set at creation.

## Solution

Add a parent goal dropdown to the `GoalEditForm` in `GoalCard.tsx`, matching the existing pattern from `CreateGoalForm`. Allow selecting any active goal (excluding self and descendants) as a parent, enabling deeper nesting.

## Changes

### Frontend only — no backend or database changes

The backend already supports `parent_goal_id` in `GoalUpdate`, validates ownership and cycles, and the API layer's `updateGoal()` accepts it. No changes needed.

### `frontend/src/pages/Goals.tsx`

Pass the full `goals` array to every `GoalCard` as an `allGoals` prop, in both the top-level render and the recursive `renderGoalThread` call.

### `frontend/src/components/GoalCard.tsx`

1. **Add `allGoals: Goal[]` to `Props`** — provides the full goal list for building the dropdown.

2. **Add local state** — `parentGoalId: string | null` initialized from `goal.parent_goal_id ?? null`.

3. **Compute eligible parent goals** — filter `allGoals` to:
   - Status is `"active"`
   - Not the current goal (`goal.id`)
   - Not a descendant of the current goal (walk the children map to exclude the subtree)

4. **Render a `<select>` dropdown** in `GoalEditForm` with:
   - "None (top-level goal)" option with empty string value
   - One option per eligible goal, showing the goal name
   - Prefixed with indentation or label for goals that already have a parent (to show context)

5. **Include `parentGoalId` in `onSave` call** — send `parent_goal_id: parentGoalId ?? null`.

6. **Life area inheritance** — when the selected parent changes and the user hasn't manually overridden life area, inherit the parent's `life_area` for immediate visual feedback (matches `CreateGoalForm` behavior). The backend also does this, but client-side gives instant feedback.

### Files modified

| File | Change |
|------|--------|
| `frontend/src/pages/Goals.tsx` | Pass `allGoals={goals}` to `GoalCard` |
| `frontend/src/components/GoalCard.tsx` | Add `allGoals` prop, parent dropdown, local state, descendant exclusion logic |

## What's explicitly out of scope

- Backend changes (already done)
- Database migrations (column exists)
- Drag-and-drop reparenting
- Multi-level depth limits
- Cascade-on-delete for parent goals
