# Planner — editable times in slot creation + searchable task linker

**Date:** 2026-05-27
**Owner:** Aasish
**Status:** Draft

## Problem

Two papercuts in the planner's slot popovers, both surfaced after `89ca6e3` (editable calendar slots):

1. **`ManualSlotPopover`** (drag-to-create on the time grid) shows the start/end time as read-only text. If the drag landed slightly off, the only fix is to delete and re-drag, or create the slot and then click it to edit.
2. **Task linking in both popovers** uses a fixed-height scrolling checkbox list (in `ManualSlotPopover`) — or is missing entirely (in `SlotEditor`). With more than ~6 open tasks the user is forced to scroll a tiny pane to find what to link.

`SlotEditor` already supports time editing (lines 147-172 of the current file), so the time-editing fix is creation-side only.

## Goals

- Time can be adjusted in the creation popover the same way it can in the edit popover.
- Both popovers can link tasks via search instead of scrolling a list.
- A single task can be linked to multiple slots (split-effort use case — one task that needs more than one focus block).

## Non-goals

- No new backend endpoint. `GET /api/tasks?status=open` is sufficient.
- No changes to the AI plan flow or `ProposedBlock` rendering.
- No keyboard-navigated dropdown (arrow keys to highlight matches). Text search + click is the MVP; revisit if it feels missing.
- No fuzzy matching. Case-insensitive substring on `title` is enough for now.

## Design

### 1. Editable times in `ManualSlotPopover`

Replace the read-only `<p>{startTime} - {endTime}</p>` header (line 86) with two `<input type="time">` fields, styled and laid out exactly as `SlotEditor` does today (`grid-cols-2 gap-2`, lines 147-172).

The drag-derived times become initial state, not display-only. Reuse `compareTimes` from `lib/plannerSlots.ts` to validate `start < end` on submit, mirroring `SlotEditor`'s existing error path.

The popover is created from a drag, so the parent passes the dragged-out start/end times unchanged — that's already the contract today, no parent-side changes needed.

### 2. New shared `TaskLinkPicker` component

Combobox + chips pattern. One component, used in both popovers.

```
Linked
[× Refactor SlotEditor]  [× Migrate slots]

┌─ Search tasks… ──────────────────────┐
│ ref                                  │
└──────────────────────────────────────┘
  • Refactor migration script
  • Refactor calendar grid       (linked elsewhere)
  • Refresh prod backups
```

**Props:**
```ts
interface TaskLinkPickerProps {
  selectedIds: string[];
  onChange: (ids: string[]) => void;
  // For "linked elsewhere" hinting — IDs that this user has already attached
  // to OTHER slots on the visible day. Optional; if omitted, no hint shown.
  otherLinkedIds?: Set<string>;
}
```

**Behavior:**
- Renders selected tasks as removable chips at top, ordered by selection order.
- Search input filters tasks by case-insensitive substring on `title`. Empty input → show top 6 by priority.
- Dropdown shows up to 6 matches; selecting one adds it to the chip row and clears the search.
- Already-selected tasks are filtered out of the dropdown (selecting twice is meaningless).
- Tasks present in `otherLinkedIds` (linked to a different slot) still appear, marked with a dim "linked elsewhere" badge — multi-link is allowed, just signaled.
- Empty selected state: chip row hidden, only the input + dropdown shown.
- Empty result state: dropdown shows "No tasks match" in `text-text-dim`.

**Styling:** Tailwind only, no new shadcn additions. Match the popover's existing typography (`text-[11px]` body, `text-[10px]` labels, `bg-bg-page` inputs, `border-accent-gold` focus). Chips use `bg-bg-chip text-text-primary` with an `×` button that fires `onChange(selected.filter(...))`.

### 3. New `useOpenTasks` hook

```ts
// frontend/src/hooks/useOpenTasks.ts
export function useOpenTasks(): {
  tasks: PlannerTaskSummary[];  // shape-compatible subset of TaskResponse
  loading: boolean;
  error: Error | null;
};
```

- Fetches `GET /api/tasks?status=open` on mount via `apiClient`.
- Caches in module scope keyed by user (or simple SWR via existing patterns — match what `useDayPlan` does today).
- Maps `TaskResponse` → `PlannerTaskSummary` so picker only depends on the subset already used elsewhere.
- Re-fetched when a slot is created/updated/deleted is **not** required for v1 — open tasks rarely churn during a single planner session, and the existing `useDayPlan` invalidation already refreshes `unscheduled_tasks` for the visible day. If the picker stale-set bites, add invalidation; don't preempt.

### 4. Task linking in `SlotEditor`

Add a `TaskLinkPicker` section between "Slot type" and the error/footer. Initial `selectedIds` = `block.tasks.map(t => t.id)` (already on `PlannerTimeBlock`).

Submit path: include `task_ids: selectedIds` on the `SlotUpdateRequest` (field already exists in the schema, line 715 of `types/api.ts`). Backend already accepts and persists `task_ids` on update — no backend work.

Effort-category derivation: `SlotEditor` currently passes through `block.effort_category` for task-type blocks. After linking change, the same rule that `ManualSlotPopover` uses (line 41 — first selected task's effort category, falling back to null) applies on update. Keep that rule consistent in both popovers.

### 5. Replace old picker in `ManualSlotPopover`

Drop the `max-h-28` checkbox list (lines 133-156). Insert `<TaskLinkPicker />` in the same slot, wired to local `selectedTaskIds` state. The rest of `ManualSlotPopover` is unchanged.

## Data flow

```
Planner (page)
  └── useOpenTasks() ── GET /api/tasks?status=open ──→ tasks[]
       │
       │ (passed down to both popovers)
       ▼
  ManualSlotPopover ──┐
                       ├──→ TaskLinkPicker(selectedIds, onChange, otherLinkedIds)
  SlotEditor ─────────┘
```

`otherLinkedIds` is computed in `Planner` by reducing `dayPlan.scheduled_blocks` (excluding the block currently being edited, if any).

## Files touched

| File | Change |
|------|--------|
| `frontend/src/components/TaskLinkPicker.tsx` | **NEW** — chips + search input + dropdown. |
| `frontend/src/hooks/useOpenTasks.ts` | **NEW** — fetch + cache open tasks. |
| `frontend/src/components/ManualSlotPopover.tsx` | Replace checkbox list with `TaskLinkPicker`; replace read-only time text with two `<input type="time">` fields; reuse `compareTimes` validation. |
| `frontend/src/components/SlotEditor.tsx` | Add `TaskLinkPicker` section; include `task_ids` on update payload; recompute effort_category from selected tasks. |
| `frontend/src/pages/Planner.tsx` | Pass `otherLinkedIds` set to both popovers (computed once from `dayPlan.scheduled_blocks`). |
| `frontend/src/__tests__/components/TaskLinkPicker.test.tsx` | **NEW** — search filters, chip add/remove, "linked elsewhere" badge, empty-result message. |
| `frontend/src/__tests__/components/SlotEditor.test.tsx` | Add cases: linked tasks render as chips on open; saving emits `task_ids` on update. |
| `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx` | Add cases: editing start/end time inputs is reflected in the create payload; invalid range shows error. |

## Edge cases

- **Picker on a slot whose tasks are completed**: completed tasks are filtered server-side by `status=open`, so prior links to a now-completed task won't appear in search. Existing chips still render (we trust the link until removed).
- **Same task linked to two slots in one day**: both slots show it as a chip. Each slot persists its own `task_ids` row. Hint badge "linked elsewhere" appears in the dropdown when adding it to a third slot.
- **Network failure for `useOpenTasks`**: picker shows the input but the dropdown shows "Couldn't load tasks — retry" with a small retry button. Existing chips (from the editing block) are unaffected.
- **Time inputs in `ManualSlotPopover` set start ≥ end**: error string "End time must be after start time" appears, save blocked. Identical to `SlotEditor` today.

## Test plan

- Unit: `TaskLinkPicker` (search, chip add/remove, badge rendering, empty/error states).
- Unit: `useOpenTasks` (fetch, cache, error path).
- Component: `ManualSlotPopover` time editing — change start/end, submit, assert payload.
- Component: `SlotEditor` task linking — open with a block that has 1 linked task, search for another, save, assert `task_ids` includes both.
- Integration: `/validate` after merge — verify drag-to-create + edit flows hit the planner endpoints with the new fields.
