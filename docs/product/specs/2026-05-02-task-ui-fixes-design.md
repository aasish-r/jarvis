# Task UI Fixes — Design

**Date:** 2026-05-02
**Status:** Approved
**Scope:** Fix three UI/UX issues in the task manager surfaced during Phase 3 dogfooding.

## Problems

1. **Global cursor regression.** Buttons across the app (modal ✕, primary actions, date strip, ghost card buttons) show the default arrow cursor on hover instead of the pointer hand. Tailwind CSS v4's Preflight reset disables the historical `cursor: pointer` default on `<button>` elements.

2. **TaskDetailModal status control is unclear and not reversible.**
   - `Start` and `Complete` are both rendered with the dark primary-button fill and appear as if they are *both selected* (they look like a two-segment toggle).
   - Once a task reaches a terminal status (`done`, `skipped`), the modal renders **zero** action buttons (see `TaskDetailModal.tsx:69,74,79` — all guards require `scheduled` or `in_progress`). The user has no way to reverse the decision.
   - The overall affordance does not map to the mental model of "the task has a status; I can change it."

3. **InlineTaskInput cannot be dismissed.** The "+ Add a task" button expands into a dashed input (`InlineTaskInput.tsx:64-78`). In the opened-but-empty state, there is no ✕ button, no outside-click handler, and the Escape key only works while the input is focused. The only exit path is to type text, press Enter, wait for the parser, and then click Cancel.

## Non-goals

- No redesign of the modal's metadata grid (Priority/Estimate/Effort/Due date/Scheduled/Deferred).
- No changes to the Defer or Skip inline forms — they keep their existing date/reason inputs; only the way the user *reaches* them changes.
- No new generic state-machine abstraction in the backend — we preserve the existing explicit per-transition endpoints and add behavior to the generic PATCH path where it makes sense.
- No change to how tasks are created or parsed.
- **No kanban/full backlog page.** Brainstormed as a separate spec (Spec B).
- **No rail-widget changes or drag-drop.** The right-panel as AI "brain" (Arrange Week → rail, drag-to-schedule) is a separate spec (Spec C).

## Solution

### Part 1 — Global cursor fix

**File:** `frontend/src/index.css`

Add a base-layer override that restores pointer cursors on interactive elements:

```css
@layer base {
  button:not(:disabled),
  [role="button"]:not(:disabled),
  summary {
    cursor: pointer;
  }
}
```

**Rationale:**
- Tailwind v4's Preflight reset sets `<button>` back to `cursor: default` (the CSS spec default). This is intentional from the Tailwind team but surprises every codebase that migrated from v3.
- A single base-layer rule restores v3 behavior everywhere, including the modal ✕, `Start`/`Complete`/`Defer`/`Skip`, the date strip, ghost-card buttons, and any button added in the future.
- The `:not(:disabled)` guard keeps disabled buttons showing the default arrow, which is the correct a11y behavior.
- `[role="button"]` covers custom-pressable div/span elements; `summary` covers native disclosure widgets.

### Part 2 — TaskDetailModal: Primary action + "Change status ▾" menu

**File:** `frontend/src/components/TaskDetailModal.tsx`

Replace the current four-button row (`Start | Complete | Defer | Skip`) with:

```
STATUS: SCHEDULED
[  Start  ]   Change status ▾
```

Only ever one dark primary button. The "Change status ▾" outlined button opens a small popover menu with all other valid transitions.

#### Primary button by current status

| Current status | Primary button | On click |
|---|---|---|
| `scheduled` | **Start** | call existing `POST /api/tasks/{id}/start` |
| `in_progress` | **Complete** | call existing `POST /api/tasks/{id}/complete` |
| `confirmed` (backlog) | **Schedule…** | open an inline date picker; on confirm, `PATCH /api/tasks/{id}/schedule` |
| `done` | **Reopen** | `PATCH /api/tasks/{id}` with `{status: "scheduled" if scheduled_date else "confirmed"}` |
| `skipped` | **Reopen** | same as `done` — PATCH to `scheduled` or `confirmed` based on whether `scheduled_date` is set |
| `pending_review` | **Confirm** | `PATCH /api/tasks/{id}` with `{status: "confirmed"}` |

#### "Change status ▾" menu items

The menu lists every other valid transition. Items that trigger a secondary form (Defer/Skip) open that form inline below the action row, identical to today's behavior.

| Current status | Menu items |
|---|---|
| `scheduled` | Mark complete · Defer… · Skip… · Move to backlog |
| `in_progress` | Back to scheduled · Defer… · Skip… |
| `confirmed` | Mark complete · Skip… |
| `done` | Move to in progress · Move to scheduled |
| `skipped` | Move to scheduled · Move to backlog |
| `pending_review` | Skip… |

Implementation notes:
- "Move to scheduled" / "Back to scheduled" / "Move to backlog" / "Move to in progress" / "Mark complete" all call `PATCH /api/tasks/{id}` with the target status. See Part 3 for the backend behavior that makes these safe.
- "Defer…" and "Skip…" reuse the existing inline forms (`showDefer`, `showSkip` state) and existing `POST /api/tasks/{id}/defer` and `POST /api/tasks/{id}/skip` endpoints.
- The menu is a simple dropdown: absolute-positioned below the trigger, closes on outside click or Escape, items are `<button>` elements with `role="menuitem"`.

#### Rationale for this shape

- **Eliminates the "looks selected" problem** — there is always exactly one dark primary button.
- **Preserves the one-click forward path** — the common case (`scheduled → in_progress → done`) is still a single click. No dropdowns required for the golden path.
- **Solves the stuck-at-done problem** — `Reopen` is always available as the primary button when a task is in a terminal status, and the menu offers further granularity.
- **Context-aware** — the menu always reflects what transitions are actually meaningful from here; no dead options.

### Part 3 — Backend: `update_task` handles status side effects

**File:** `backend/app/domains/tasks/service.py`

Today, `update_task` (`service.py:41-47`) is a naïve `setattr` loop. The modal's "Reopen" and "Move to X" menu items call `PATCH /api/tasks/{id}` with a new `status`, which means we need two side effects to happen in the service layer:

1. **`completed_at` must be kept in sync with status.**
   - Transitioning *into* `done`: set `completed_at = datetime.now(UTC)` if it is not already set.
   - Transitioning *out of* `done` (to any other status): clear `completed_at = None`.

2. **Status changes must emit a `TaskEvent`.** Today, the dedicated endpoints (`start`/`complete`/`skip`/`defer`) each call `log_event()`. A status change via PATCH skips that logging, leaving a gap in the history panel. Close the gap.

```python
async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    old_status = task.status
    new_status = data.get("status")

    for key, value in data.items():
        setattr(task, key, value)

    if new_status and new_status != old_status:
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

**Why not a new `/reopen` endpoint?** Reopening is a status change with a cleanup side-effect; it doesn't encode new domain semantics the way `start`, `complete`, `skip`, and `defer` do (those have bespoke behaviors like `deferred_count++` and reason logging). Keeping the logic inside `update_task` means any future status edit path (bulk edit, admin tool, another UI surface) gets the correct invariants for free.

**Testing:**
- Add a test for PATCH `status: done → scheduled` clearing `completed_at` and creating a `TaskEvent`.
- Add a test for PATCH `status: scheduled → done` setting `completed_at` and creating a `TaskEvent`.
- Existing tests for the dedicated endpoints remain unchanged.

### Part 4 — InlineTaskInput visible controls and dismissal

**File:** `frontend/src/components/InlineTaskInput.tsx`

**Problem:** Today the opened state relies entirely on keyboard shortcuts (Enter to parse, Escape to cancel) with no visible controls. The affordance is invisible: new users have no way to know how to submit or close the input without guessing. There is also no outside-click handler, so the input can become orphaned.

Add explicit visible controls so the actions are discoverable, and keep the keyboard shortcuts as accelerators.

#### Empty state (no preview yet)

Layout:

```
┌────────────────────────────────────────────┐
│ [Type naturally: call amma... ]  ✓  ✕   │
└────────────────────────────────────────────┘
```

- **✓ button (submit/parse)** — calls the existing `handleParse()`. Disabled when `text` is empty or `parsing` is true. Uses the primary button treatment (dark fill) at a compact size so it reads as the main action.
- **✕ button (close)** — calls the existing `handleCancel()`. Uses the same outlined/dim treatment as the modal and backlog panel close buttons.
- **Enter** still triggers parse; **Escape** still cancels — as accelerators, not the only path.

#### Preview state (after parsing completes)

The existing preview card with Confirm/Cancel buttons is the primary action surface. To avoid duplicate "confirm-like" icons in the input row, hide the ✓ button while `preview` is set. Keep the ✕ visible so the whole compose flow can still be dismissed from a single consistent spot.

#### Dismissal paths

1. **✕ close button** — always visible in both empty and preview states. Runs `handleCancel()`.
2. **Document-level Escape listener** active while `open` is true. Move the Escape handler off the `<input>`'s `onKeyDown` and onto a `useEffect` that attaches `keydown` to `document`. Ensures Escape works even when focus has drifted elsewhere (e.g., the user clicked the preview card).
3. **Outside-click dismissal**, guarded so it does not discard a pending preview:
   ```tsx
   useEffect(() => {
     if (!open) return;
     const handler = (e: MouseEvent) => {
       if (preview) return;
       if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
         handleCancel();
       }
     };
     document.addEventListener("mousedown", handler);
     return () => document.removeEventListener("mousedown", handler);
   }, [open, preview]);
   ```

   When a `preview` exists the user has spent an LLM call to parse their input; an accidental outside click should not discard that work. Escape and ✕ still dismiss unconditionally in that case.

## File change summary

| File | Change |
|---|---|
| `frontend/src/index.css` | Add `@layer base` cursor rule (Part 1) |
| `frontend/src/components/TaskDetailModal.tsx` | Replace action row with primary button + "Change status ▾" menu (Part 2) |
| `frontend/src/api/tasks.ts` | Add `updateTask(id, patch)` helper wrapping `PATCH /api/tasks/{id}` (used by reopen and all "Move to X" menu items) |
| `backend/app/domains/tasks/service.py` | Extend `update_task` with status-change side effects (Part 3) |
| `backend/tests/domains/test_tasks.py` | Add tests for PATCH status transitions (Part 3) |
| `frontend/src/components/InlineTaskInput.tsx` | Add ✓/✕ buttons, Escape listener, guarded outside-click dismiss (Part 4) |

## Risks and mitigations

- **The PATCH-based transitions bypass validation that the dedicated endpoints might do.** Today the dedicated endpoints (`start`/`complete`/`skip`/`defer`) do not validate that the source status is legal — they just flip the flag. So the generic PATCH path is not dropping any existing guardrails; it's just becoming more frequently used. If we later want stricter validation, it belongs in `update_task` and will protect both paths.

- **The menu popover needs careful stacking vs. the modal backdrop.** Keep the menu positioned relative to the "Change status ▾" button inside the modal content; no portal needed because the modal already scrolls its own content.

- **Escape key in modal vs. menu.** When the status menu is open, Escape should close the menu first, then the modal on a second press. Standard stopPropagation pattern.
