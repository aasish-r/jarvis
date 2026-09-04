# Task Board — Design (Spec B)

**Date:** 2026-05-02
**Status:** Approved
**Scope:** Add a kanban-style board view to `/tasks` that shows every task grouped by status. Existing weekly agenda stays; the two views become tabs on the Tasks page.

## Context and motivation

Today `/tasks` has a single view: a weekly agenda, vertically scrolling by day. It's the right mental model for *executing your week* but the wrong one for *seeing everything you're responsible for*. Users need a board view to:
- See backlog depth at a glance (how many tasks in `confirmed`, how many awaiting review).
- Triage `pending_review` AI-extracted tasks in bulk.
- Drag tasks between statuses to change state.
- Audit recent `done` / `skipped` work.

This spec adds that view as a second tab, keeping the weekly agenda as the default.

## Non-goals

- No changes to backend task models or status semantics.
- No new AI endpoints.
- No "bulk edit" UI (multi-select + batch operation). One card at a time.
- No column customization (users can't reorder columns or hide them).
- No filters/search on the board in this spec — deferred to a later pass.
- No new rail content for the board — the rail shows `JarvisTasksRail` (Spec C) on both views. If Spec C isn't merged yet, the rail falls back to today's widget set for the board tab.
- No changes to the weekly agenda view.

## Dependency order

- **Spec A** (bug fixes) is independent — can merge before, after, or in parallel with this.
- **Spec C** (rail as brain) is independent — the board works whether Spec C is in or not.
- This spec shares `@dnd-kit/core` as a frontend dependency; if Spec C lands first, it's already installed. Otherwise Spec B installs it.

## Solution

### Part 1 — Tab switcher on `/tasks`

**File (modified):** `frontend/src/pages/Tasks.tsx`
**File (new):** `frontend/src/components/TasksViewTabs.tsx` (small presentational component)

Add a tab row directly below the page header, before the `WeekStrip`:

```
This Week                                      [ Arrange my week ]  [ + Add ]
May 5 – May 11, 2026

┌─────────────┬─────────────┐
│ Week view  │ Board view  │
└─────────────┴─────────────┘

(view content here)
```

- **Week view** (default): existing `WeekStrip` + day sections + `InlineTaskInput` — unchanged.
- **Board view**: new `TaskBoard` component (Part 2).

**View persistence:**
- Active tab persists in URL query param: `?view=week` (default) or `?view=board`.
- Makes the choice shareable, survives refresh, and keeps back-button behavior predictable.
- Implementation: `useSearchParams()` at the top of `Tasks.tsx`; pass `view` into child render.

**Header behavior per tab:**
- "Arrange my week" button: hidden on Board view (it only makes sense for weekly planning).
- "+ Add" button: on Board view, opens the same `InlineTaskInput`-style quick-add, but the task is created with `status: "confirmed"` (goes to backlog) rather than scheduled for today.

**Display title:**
- Week view: "This Week" with the date range subtitle (unchanged).
- Board view: "Task Board" with a subtitle like "All your tasks by status".

### Part 2 — `TaskBoard` component

**File (new):** `frontend/src/components/TaskBoard.tsx`

Renders six columns horizontally, each scrollable vertically, with the full board horizontally scrollable on narrow viewports.

#### Columns (left → right)

| Column | Status filter | Notes |
|---|---|---|
| Pending review | `pending_review` | AI-extracted, awaiting user confirm |
| Backlog | `confirmed` | User-created or AI-confirmed, not yet scheduled |
| Scheduled | `scheduled` | Has a `scheduled_date`; overdue tasks float to the top with red accent |
| In progress | `in_progress` | Actively being worked on |
| Done | `done` AND `completed_at >= now - 30d` | Rolling 30-day window |
| Skipped | `skipped` AND `updated_at >= now - 30d` | Rolling 30-day window |

Column headers show the status name + count: `Backlog · 12`.

#### Overdue treatment in the Scheduled column

Tasks with `scheduled_date < today` appear at the **top** of the Scheduled column, visually distinguished:
- Red left border (`border-l-2 border-accent-red`).
- "Overdue · May 1" label replacing the normal scheduled date.
- Grouped together above the "upcoming" scheduled tasks, with a subtle divider line between the overdue and on-time sections.

The column header reflects this: `Scheduled · 14 (3 overdue)` when overdue tasks exist.

#### Sort order within each column

Each column has a default sort function. The sort logic is encapsulated per-column (not hardcoded in the board), making it easy to swap in AI-driven ordering later (see Phase 6 in TRACKING.md).

- **Pending review / Backlog**: `priority` asc, then `created_at` desc.
- **Scheduled**: overdue first (`scheduled_date < today`, sorted `scheduled_date` asc), then upcoming (`scheduled_date` asc, `scheduled_time` asc).
- **In progress**: `updated_at` desc.
- **Done / Skipped**: `completed_at` / `updated_at` desc (most recent first).

#### Card design

Each card is a compact variant of the existing `TaskCard`:

```
┌──────────────────────────┐
│ Call dentist             │
│ P3 · ~15m · 🎯 Health    │
│                          │
│ due 2026-05-10  ⚠        │   (due or overdue indicator)
└──────────────────────────┘
```

Fields shown (when present):
- Title
- Priority chip (`P1`–`P5`)
- Estimate (`~30m`)
- Goal chip (if linked)
- Due date (with red accent if overdue)
- Scheduled date (for Scheduled column only; other columns don't need it)

Click a card → opens `TaskDetailModal` (same as weekly agenda).

Cards use `@dnd-kit/core`'s `useDraggable` — see Part 3 for drag behavior.

#### Empty columns

When a column has zero cards, show a muted placeholder: "No tasks" in `text-text-dim italic`. Don't hide the column.

#### Responsive

- Desktop: all 6 columns visible, each ~220px wide, horizontal scroll if viewport < 1400px.
- Tablet (~768–1100px): horizontal scroll required; touch-friendly.
- Mobile (< 768px): Board tab is hidden. The weekly agenda is the mobile-friendly view. No mobile fallback for the board in this spec.

### Part 3 — Drag-to-change-status

**Behavior:** cards draggable out of any column, droppable into any other column. Dropping changes the task's status, with side effects handled by the backend `update_task` (Spec A Part 3 — not a hard dependency; if Spec A isn't merged, this spec's drag handler must also clear `completed_at` client-side before PATCH).

**Rule set for each drop target:**

| Drop column | On drop |
|---|---|
| Pending review | Reject (you can't manually push a task back to AI-pending). Card snaps back. |
| Backlog | `PATCH { status: "confirmed", scheduled_date: null, scheduled_time: null }`. If coming from Scheduled/In progress, clears date. |
| **Scheduled** | **Requires a date.** Open inline date picker popover (react-datepicker) at drop location; on date confirm, `PATCH { status: "scheduled", scheduled_date: <picked>, scheduled_time: null }`. On cancel, card snaps back. |
| In progress | `PATCH { status: "in_progress" }`. |
| Done | `PATCH { status: "done" }`. Backend sets `completed_at`. |
| Skipped | Open inline popover for optional `reason`, then `POST /api/tasks/{id}/skip` with reason. Cancel → snap back. |

The date picker and skip-reason popover are **inline popovers** positioned at the drop location, not new modals. Dismiss on Escape or outside click → card snaps back.

**Drag visual feedback:**
- Lifted card rotates 2° + shadow.
- All eligible drop columns get a `border-accent-gold-pale` dashed outline when any drag is in progress.
- Rejected drops (Pending review target) get the `border-accent-red` flash treatment.
- Hovered drop column gets `bg-accent-gold-pale` tint on its column body.

**Drag restrictions:**
- Cards in the Pending review column can only be dragged to Backlog or Skipped. Dragging to Scheduled or Done from Pending review requires going through Backlog first (confirm → schedule). This encodes the invariant "AI suggestions must be user-confirmed before acting on them."
- All other columns: any target is fine (per the drop rules above).

### Part 4 — Data source: reuse backlog + week endpoints + new endpoint

**Problem:** Today we have `GET /api/tasks`, `GET /api/tasks/week`, `GET /api/tasks/backlog`. None of them return everything needed for the board in one call (`pending_review`, `in_progress`, recent `done`, recent `skipped`).

**Decision:** The generic `GET /api/tasks` already accepts `?status=` filtering but is all-time and doesn't window `done` / `skipped` to the 30-day rolling range.

**File (modified):** `backend/app/domains/tasks/router.py`, `backend/app/domains/tasks/service.py`

Add a new endpoint: `GET /api/tasks/board` that returns one payload with all six columns pre-filtered server-side:

```json
{
  "pending_review": [...],
  "confirmed": [...],
  "scheduled": [...],
  "in_progress": [...],
  "done": [...],          // last 30d
  "skipped": [...]        // last 30d
}
```

The `scheduled` bucket includes **all** scheduled tasks (both overdue and upcoming). The frontend sorts overdue tasks to the top and styles them with a red accent — the API doesn't split them.

Service function `list_board_tasks(db, user_id)` runs the six queries (or a single query with `IN (...)` + a CASE-sorted result, whichever is simpler). Default window: 30 days, constant in the service.

Single endpoint is preferred over six parallel calls because:
- One round-trip.
- Trivial to add an optional `?window_days=` query param later.
- Board refresh (after any PATCH) is one call.

### Part 5 — Refresh strategy

After any drag-drop or modal-triggered status change, refresh the board data. Implementation: a `useBoardTasks()` hook with a `refresh()` function, called from:
- The drag-end handler in `TaskBoard`.
- The `onUpdate` prop of `TaskDetailModal` when opened from a board card.

Optimistic UI: on successful drop intent (before the API call returns), move the card locally to the target column. On failure, revert + flash red.

### Part 6 — Shared API client additions

**File (modified):** `frontend/src/api/tasks.ts`, `frontend/src/types/api.ts`

Add:
```ts
export interface BoardTasks {
  pending_review: Task[];
  confirmed: Task[];
  scheduled: Task[];
  in_progress: Task[];
  done: Task[];
  skipped: Task[];
}

export async function listBoardTasks(): Promise<BoardTasks> { ... }
```

Also ensure `updateTask(id, patch)` exists (added by Spec A Part 3 — if Spec A hasn't merged, this spec adds it).

### Part 7 — Route / URL

Single route `/tasks` keeps ownership. Tab switch via `?view=board`. No new route entry in `App.tsx`.

### Part 8 — Tests

Backend:
- `GET /api/tasks/board` returns six bucketed lists for the current user.
- `done` and `skipped` respect the 30-day window (tasks older than 30d are excluded).
- `scheduled` includes all scheduled tasks (overdue and upcoming).

Frontend:
- `TaskBoard` renders six columns with correct counts.
- Scheduled column shows overdue tasks at the top with red accent.
- Dragging a card from Backlog to Scheduled opens a date picker popover; confirming schedules; cancelling snaps back.
- Dragging to Pending review is rejected.
- Tab switch writes `?view=board` to URL and persists across refresh.

## File change summary

### Backend
| File | Change |
|---|---|
| `backend/app/domains/tasks/router.py` | Add `GET /api/tasks/board` route |
| `backend/app/domains/tasks/service.py` | Add `list_board_tasks(db, user_id)` service |
| `backend/app/domains/tasks/schemas.py` | Add `BoardResponse` schema |
| `backend/tests/domains/test_tasks.py` | Add board endpoint tests |

### Frontend
| File | Change |
|---|---|
| `frontend/src/pages/Tasks.tsx` | Add `?view` param handling; mount `TaskBoard` when `view=board` |
| `frontend/src/components/TasksViewTabs.tsx` | **New.** Week/Board tab switcher |
| `frontend/src/components/TaskBoard.tsx` | **New.** 6-column kanban grid |
| `frontend/src/components/BoardColumn.tsx` | **New.** Single column with droppable area + header + card list |
| `frontend/src/components/BoardCard.tsx` | **New.** Draggable compact task card variant |
| `frontend/src/components/DatePickerPopover.tsx` | **New.** Inline date picker (react-datepicker) for drag-to-scheduled |
| `frontend/src/components/SkipReasonPopover.tsx` | **New.** Inline reason input for drag-to-skipped |
| `frontend/src/hooks/useBoardTasks.ts` | **New.** Fetches and refreshes board data |
| `frontend/src/api/tasks.ts` | Add `listBoardTasks()`, ensure `updateTask()` |
| `frontend/src/types/api.ts` | Add `BoardTasks` type |
| `frontend/package.json` | `@dnd-kit/core`, `@dnd-kit/utilities`, `react-datepicker`, `@types/react-datepicker` |

## Risks and mitigations

- **`done` / `skipped` windowing feels arbitrary.** 30 days is a starting point; easy to make configurable later via query param or user setting. Don't build that now.
- **Board not available on mobile.** Intentional — the weekly agenda is the mobile-friendly view. Board tab is hidden on viewports < 768px.
- **Six columns on a 1280px laptop are cramped.** Columns are min-width 220px with horizontal scroll. Users on smaller screens can scroll; we don't hide columns.
- **Pending review → Done shortcut blocked.** Some users may want to mark an AI suggestion "done" directly. Intentional friction: pending_review means Jarvis proposed it and the user hasn't confirmed the task is real. Jumping to Done would bypass the "is this actually a task?" check. If this becomes painful, revisit; don't add a shortcut pre-emptively.
- **Optimistic UI diverges from server on concurrent edits.** Low risk (single-user app), but worth noting. If the board shows a stale card after a drop, a `refresh()` cleans it up.
- **Overdue tasks shown inline in Scheduled.** Overdue is a visual treatment (red accent, sorted to top), not a separate column or status. This avoids column sprawl and keeps the data model clean. The sort function per column is encapsulated, making it easy to swap in AI-driven ordering in Phase 6.

## Interaction walkthroughs

**User has 8 pending_review tasks from AI extraction:**
1. Navigates to `/tasks?view=board`.
2. Pending review column shows 8 cards.
3. Drags each valid task to Backlog (one at a time). Drags the one that's actually not a task → to Skipped → brief reason popover → skipped.

**User wants to schedule a backlog task to next Tuesday:**
1. On Board view, drags the card from Backlog column toward Scheduled column.
2. On drop, date picker popover opens at drop location.
3. User picks Tuesday, clicks confirm. Card moves to Scheduled column.

**User has 3 overdue tasks from last week:**
1. Board view → Scheduled column shows 3 red-accented overdue cards at the top, oldest first, above a divider, then upcoming tasks below.
2. Drags one overdue card to Backlog → task unscheduled, moves to Backlog column.
3. Clicks another overdue card → TaskDetailModal opens → reschedules to tomorrow.
4. Drags the third to Done → marked complete immediately.

**User wants to see what they finished last week:**
1. Board view → Done column.
2. Cards sorted most-recent-first. Tasks completed more than 30 days ago don't appear.
