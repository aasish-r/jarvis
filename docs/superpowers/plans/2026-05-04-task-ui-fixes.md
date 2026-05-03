# Task UI Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix three UX issues in the task manager — global cursor regression from Tailwind v4, the TaskDetailModal action row (looks-like-a-toggle + stuck-at-done), and the invisible InlineTaskInput controls — plus the backend plumbing that lets a PATCH-based status change stay consistent.

**Architecture:** Three front-end surfaces and one backend service function. Backend: extend `update_task` so any status change via `PATCH /api/tasks/{id}` keeps `completed_at` in sync and emits a `TaskEvent`. Frontend: add a compact `StatusMenu` popover, drive the modal with a primary-action-by-status pattern, and add visible ✓/✕ buttons plus outside-click dismissal to `InlineTaskInput`. One global CSS rule restores `cursor: pointer` across the app.

**Tech Stack:** FastAPI + SQLAlchemy + pytest (backend); React 19 + TypeScript + Tailwind v4 + Vitest + React Testing Library (frontend).

**Source spec:** `docs/superpowers/specs/2026-05-02-task-ui-fixes-design.md`

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/app/domains/tasks/service.py` | Modify `update_task` | Enforce `completed_at` invariant + emit `TaskEvent` on status change |
| `backend/tests/domains/test_tasks.py` | Add 3 tests | PATCH status transitions: to-done, from-done, no-status-change |
| `frontend/src/api/tasks.ts` | Add helper | `updateTask(id, patch)` thin wrapper over `PATCH /api/tasks/{id}` |
| `frontend/src/index.css` | Add `@layer base` rule | Restore `cursor: pointer` on interactive elements globally |
| `frontend/src/components/StatusMenu.tsx` | Create | Small popover listing valid status transitions for the modal |
| `frontend/src/components/TaskDetailModal.tsx` | Refactor action row | Primary button by status + "Change status ▾" menu |
| `frontend/src/components/InlineTaskInput.tsx` | Add controls + dismissal | Visible ✓/✕ buttons, document-level Escape, guarded outside-click |

---

## Task 1: Backend — `update_task` tracks status side effects (TDD)

**Files:**
- Modify: `backend/app/domains/tasks/service.py:41-47`
- Test: `backend/tests/domains/test_tasks.py` (append new tests)

The current `update_task` is a naïve `setattr` loop (`service.py:41-47`). After this task, any call that changes `status` also (a) keeps `completed_at` in sync and (b) logs a `TaskEvent`. This is required so the modal's new "Reopen" / "Move to X" menu items — which all call the generic PATCH — don't silently drop the audit trail.

- [ ] **Step 1.1: Write the failing test for transitioning INTO `done`**

Append to `backend/tests/domains/test_tasks.py`:

```python
async def test_patch_status_to_done_sets_completed_at_and_logs_event(client, auth_headers):
    created = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Ship it", "scheduled_date": "2026-05-03"}
    )
    tid = created.json()["id"]
    assert created.json()["completed_at"] is None

    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "done"})
    assert res.status_code == 200
    assert res.json()["status"] == "done"
    assert res.json()["completed_at"] is not None

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    assert events.status_code == 200
    transitions = [(e["from_status"], e["to_status"]) for e in events.json()]
    assert ("scheduled", "done") in transitions
```

- [ ] **Step 1.2: Write the failing test for transitioning OUT of `done`**

Append to the same file:

```python
async def test_patch_status_out_of_done_clears_completed_at_and_logs_event(client, auth_headers):
    created = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Undo me", "scheduled_date": "2026-05-03"}
    )
    tid = created.json()["id"]

    await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "done"})
    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "scheduled"})
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["completed_at"] is None

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    transitions = [(e["from_status"], e["to_status"]) for e in events.json()]
    assert ("done", "scheduled") in transitions
```

- [ ] **Step 1.3: Write the failing test for PATCH without a status change**

Ensures we don't emit spurious events when only, say, the title is edited:

```python
async def test_patch_without_status_change_does_not_log_event(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old title"})
    tid = created.json()["id"]

    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"title": "New title"})
    assert res.status_code == 200
    assert res.json()["title"] == "New title"

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    assert events.json() == []
```

- [ ] **Step 1.4: Run the tests and verify they fail**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_tasks.py -v -k "patch_status or patch_without_status"`

Expected: 3 failures. The first two fail on `completed_at` assertions and/or empty events. The third passes today (vacuously) — we'll re-run after the implementation to make sure we didn't break it.

- [ ] **Step 1.5: Implement the status side-effects in `update_task`**

Replace the body of `update_task` in `backend/app/domains/tasks/service.py:41-47` with:

```python
async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    old_status = task.status
    new_status = data.get("status")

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

`datetime`, `UTC`, and `log_event` are already imported at the top of the file (`service.py:2,7`).

- [ ] **Step 1.6: Run all task tests and verify they pass**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_tasks.py -v`

Expected: all existing tests still pass plus the three new ones. If `test_update_task` (which flips a task to "confirmed") now creates an event, that's correct — the test only asserts on the status in the response, so it should still pass.

- [ ] **Step 1.7: Lint + format**

Run: `cd backend && ruff check . && ruff format .`

Expected: no errors (formatter may rewrite whitespace — that's fine).

- [ ] **Step 1.8: Commit**

```bash
git add backend/app/domains/tasks/service.py backend/tests/domains/test_tasks.py
git commit -m "feat(tasks): update_task syncs completed_at and logs status-change events"
```

---

## Task 2: Global cursor fix

**Files:**
- Modify: `frontend/src/index.css`

Tailwind v4's Preflight resets `<button>` back to `cursor: default`. Restore `cursor: pointer` on interactive elements globally via a single `@layer base` rule so every existing and future button gets the right affordance without per-component work.

- [ ] **Step 2.1: Add the base-layer rule**

Append to `frontend/src/index.css` (below the focus-ring block at line 76-79):

```css
/* Restore pointer cursor on interactive elements — Tailwind v4 Preflight
   resets the historical default to `cursor: default`. */
@layer base {
  button:not(:disabled),
  [role="button"]:not(:disabled),
  summary {
    cursor: pointer;
  }
}
```

- [ ] **Step 2.2: Manual verification**

Start the dev server: `make dev`. In the browser at `http://localhost:5173`:

- Hover the TopNav links → pointer cursor.
- Open the Tasks page, hover the `+ Add a task` button → pointer.
- Click a scheduled task to open TaskDetailModal, hover the ✕ close button → pointer.
- Hover the `Start` / `Defer` / `Skip` buttons → pointer.
- Hover the day-tabs in DateStrip → pointer.
- If any disabled button exists (e.g. a pending save button), confirm it still shows the default arrow.

Expected: every interactive element shows the hand cursor; disabled buttons keep the default arrow.

- [ ] **Step 2.3: Commit**

```bash
git add frontend/src/index.css
git commit -m "fix(ui): restore pointer cursor on buttons (Tailwind v4 Preflight)"
```

---

## Task 3: Frontend — `updateTask` API helper

**Files:**
- Modify: `frontend/src/api/tasks.ts`

The modal's "Reopen" / "Confirm" / "Move to X" menu items all call `PATCH /api/tasks/{id}` with arbitrary field patches. Add one helper and reuse it everywhere.

- [ ] **Step 3.1: Add the helper**

Append to `frontend/src/api/tasks.ts` (after the existing `getTaskEvents` block, before `arrangeWeek`):

```typescript
export async function updateTask(id: string, patch: Partial<Task>): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}`, patch);
  return res.data;
}
```

`Task` is already imported at the top of the file (line 1).

- [ ] **Step 3.2: Typecheck**

Run: `cd frontend && npx tsc --noEmit`

Expected: no errors.

- [ ] **Step 3.3: Commit**

```bash
git add frontend/src/api/tasks.ts
git commit -m "feat(api): add updateTask helper wrapping PATCH /tasks/{id}"
```

---

## Task 4: `StatusMenu` popover component

**Files:**
- Create: `frontend/src/components/StatusMenu.tsx`

A small self-contained dropdown that lists a set of status-transition items. Closes on outside click or Escape. Uses absolute positioning relative to its trigger (the modal already handles its own scroll, so no portal needed).

- [ ] **Step 4.1: Create the component**

Write `frontend/src/components/StatusMenu.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";

export interface StatusMenuItem {
  label: string;
  onSelect: () => void;
}

interface Props {
  items: StatusMenuItem[];
}

export function StatusMenu({ items }: Props) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function handleMouseDown(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  if (items.length === 0) return null;

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="border border-border-default text-text-muted px-3 py-1.5 rounded text-xs"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        Change status ▾
      </button>
      {open && (
        <div
          role="menu"
          className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[180px] z-50"
        >
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                item.onSelect();
              }}
              className="block w-full text-left px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
```

Notes the implementer should keep in mind:
- The Escape handler calls `e.stopPropagation()` so the modal (which may add its own Escape-to-close handler later) doesn't also close. The spec explicitly calls this out (Risks section): "Escape should close the menu first, then the modal on a second press."
- The menu uses `mousedown` (not `click`) so outside-click fires before the item's own click — consistent with `InlineTaskInput`'s Part 4 dismissal pattern.
- No portal. The parent modal already scrolls its own content and stacks above the backdrop; a `z-50` menu inside the modal body is sufficient.

- [ ] **Step 4.2: Typecheck**

Run: `cd frontend && npx tsc --noEmit`

Expected: no errors.

- [ ] **Step 4.3: Commit**

```bash
git add frontend/src/components/StatusMenu.tsx
git commit -m "feat(ui): add StatusMenu popover component"
```

---

## Task 5: Refactor `TaskDetailModal` — primary action + status menu

**Files:**
- Modify: `frontend/src/components/TaskDetailModal.tsx` (full rewrite of the status section; unrelated sections untouched)

Replace the current four-button row (`Start | Complete | Defer | Skip`, two of which look like they're both "selected") with:

```
STATUS: SCHEDULED
[  Start  ]   Change status ▾
```

Exactly one dark primary button at all times, chosen by current status. Everything else lives in the ▾ menu. See the spec table for the primary button and menu contents per status. The Defer/Skip inline forms are preserved.

- [ ] **Step 5.1: Rewrite the imports and handler scaffolding**

Replace the header of `frontend/src/components/TaskDetailModal.tsx` (lines 1-46) with:

```tsx
import { useEffect, useState } from "react";
import {
  completeTask,
  deferTask,
  getTaskEvents,
  scheduleTask,
  skipTask,
  startTask,
  updateTask,
} from "../api/tasks";
import type { Task, TaskEvent } from "../types/api";
import { StatusMenu, type StatusMenuItem } from "./StatusMenu";

interface Props {
  task: Task;
  onClose: () => void;
  onUpdate: () => void;
}

// When reopening a terminal task or moving it "back to scheduled", we route
// to `scheduled` only if the task has a scheduled_date, otherwise `confirmed`.
// Without this, a task with no date could land in status=scheduled + date=null,
// which is an invalid state not produced by any other code path.
function reactivateStatus(task: Task): "scheduled" | "confirmed" {
  return task.scheduled_date ? "scheduled" : "confirmed";
}

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [deferDate, setDeferDate] = useState("");
  const [deferReason, setDeferReason] = useState("");
  const [skipReason, setSkipReason] = useState("");
  const [showDefer, setShowDefer] = useState(false);
  const [showSkip, setShowSkip] = useState(false);
  const [showScheduleDate, setShowScheduleDate] = useState(false);
  const [scheduleDate, setScheduleDate] = useState("");

  useEffect(() => {
    getTaskEvents(task.id).then(setEvents);
  }, [task.id]);

  async function runAndClose(fn: () => Promise<unknown>) {
    await fn();
    onUpdate();
    onClose();
  }
```

- [ ] **Step 5.2: Replace the action-row JSX**

Replace lines 63-133 (the `<div>` block containing `Status:`, the button row, and the Defer/Skip inline forms) with the following. Keep the surrounding `<div className="p-5 space-y-4">` wrapper and everything below (metadata grid, AI reasoning, history) intact.

```tsx
          <div>
            <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-2">
              Status: {task.status}
            </span>
            <div className="flex gap-2 flex-wrap items-center">
              {renderPrimaryButton()}
              <StatusMenu items={menuItems()} />
            </div>

            {showScheduleDate && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="date"
                  value={scheduleDate}
                  onChange={(e) => setScheduleDate(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                />
                <button
                  onClick={() =>
                    runAndClose(() => scheduleTask(task.id, scheduleDate))
                  }
                  disabled={!scheduleDate}
                  className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs disabled:opacity-50"
                >
                  Confirm schedule
                </button>
              </div>
            )}

            {showDefer && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="date"
                  value={deferDate}
                  onChange={(e) => setDeferDate(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="New date (optional)"
                />
                <input
                  type="text"
                  value={deferReason}
                  onChange={(e) => setDeferReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button
                  onClick={() =>
                    runAndClose(() =>
                      deferTask(task.id, deferDate || undefined, deferReason || undefined),
                    )
                  }
                  className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs"
                >
                  Confirm defer
                </button>
              </div>
            )}

            {showSkip && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="text"
                  value={skipReason}
                  onChange={(e) => setSkipReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button
                  onClick={() =>
                    runAndClose(() => skipTask(task.id, skipReason || undefined))
                  }
                  className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs"
                >
                  Confirm skip
                </button>
              </div>
            )}
          </div>
```

- [ ] **Step 5.3: Add the helper functions that drive the action row**

Add these helpers inside the `TaskDetailModal` component, after `runAndClose` and before the `return` statement:

```tsx
  const primaryBtnClass =
    "bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium";

  function renderPrimaryButton() {
    switch (task.status) {
      case "scheduled":
        return (
          <button
            onClick={() => runAndClose(() => startTask(task.id))}
            className={primaryBtnClass}
          >
            Start
          </button>
        );
      case "in_progress":
        return (
          <button
            onClick={() => runAndClose(() => completeTask(task.id))}
            className={primaryBtnClass}
          >
            Complete
          </button>
        );
      case "confirmed":
        return (
          <button
            onClick={() => setShowScheduleDate((v) => !v)}
            className={primaryBtnClass}
          >
            Schedule…
          </button>
        );
      case "done":
      case "skipped":
        return (
          <button
            onClick={() =>
              runAndClose(() =>
                updateTask(task.id, { status: reactivateStatus(task) }),
              )
            }
            className={primaryBtnClass}
          >
            Reopen
          </button>
        );
      case "pending_review":
        return (
          <button
            onClick={() =>
              runAndClose(() => updateTask(task.id, { status: "confirmed" }))
            }
            className={primaryBtnClass}
          >
            Confirm
          </button>
        );
      default:
        return null;
    }
  }

  function menuItems(): StatusMenuItem[] {
    // Every item closes the modal after its API call (via runAndClose) unless
    // it opens an inline form (Defer…/Skip…), which the user then confirms.
    switch (task.status) {
      case "scheduled":
        return [
          { label: "Mark complete", onSelect: () => runAndClose(() => completeTask(task.id)) },
          { label: "Defer…", onSelect: () => setShowDefer((v) => !v) },
          { label: "Skip…", onSelect: () => setShowSkip((v) => !v) },
          {
            label: "Move to backlog",
            onSelect: () => runAndClose(() => updateTask(task.id, { status: "confirmed" })),
          },
        ];
      case "in_progress":
        return [
          {
            label: "Back to scheduled",
            onSelect: () =>
              runAndClose(() => updateTask(task.id, { status: reactivateStatus(task) })),
          },
          { label: "Defer…", onSelect: () => setShowDefer((v) => !v) },
          { label: "Skip…", onSelect: () => setShowSkip((v) => !v) },
        ];
      case "confirmed":
        return [
          { label: "Mark complete", onSelect: () => runAndClose(() => completeTask(task.id)) },
          { label: "Skip…", onSelect: () => setShowSkip((v) => !v) },
        ];
      case "done":
        return [
          {
            label: "Move to in progress",
            onSelect: () =>
              runAndClose(() => updateTask(task.id, { status: "in_progress" })),
          },
          {
            label: "Move to scheduled",
            onSelect: () =>
              runAndClose(() => updateTask(task.id, { status: reactivateStatus(task) })),
          },
        ];
      case "skipped":
        return [
          {
            label: "Move to scheduled",
            onSelect: () =>
              runAndClose(() => updateTask(task.id, { status: reactivateStatus(task) })),
          },
          {
            label: "Move to backlog",
            onSelect: () => runAndClose(() => updateTask(task.id, { status: "confirmed" })),
          },
        ];
      case "pending_review":
        return [{ label: "Skip…", onSelect: () => setShowSkip((v) => !v) }];
      default:
        return [];
    }
  }
```

- [ ] **Step 5.4: Typecheck**

Run: `cd frontend && npx tsc --noEmit`

Expected: no errors.

- [ ] **Step 5.5: Manual verification in the browser**

Start `make dev`. In the Tasks page:

1. **Scheduled task:** Open the modal. The row should show `[Start]` (dark) and `Change status ▾` (outlined). Click `Start` → task transitions to in_progress, modal closes, list refreshes.
2. **In-progress task:** Open. Row shows `[Complete]` + `Change status ▾`. Menu lists: `Back to scheduled`, `Defer…`, `Skip…`.
3. **Completed (done) task:** Open. Row shows `[Reopen]` + `Change status ▾`. Click `Reopen` → task goes back to scheduled (or confirmed if no date). Check the history panel in the modal (scroll down) — the new `done → scheduled` event should appear.
4. **Skipped task:** Same as done. `Reopen` works; `Move to backlog` moves it to confirmed.
5. **Confirmed (backlog) task:** Open. Row shows `[Schedule…]`. Clicking it opens a date input; pick a date, confirm → task becomes scheduled on that date.
6. **Change status ▾ menu:** Click to open; click outside — menu closes; open again, press Escape — menu closes (modal stays open); press Escape again — modal closes (existing backdrop-click handler covers this).
7. **Defer… / Skip…:** selecting from the menu opens the inline form below the row; confirming runs the existing endpoint.

- [ ] **Step 5.6: Lint + format**

Run: `cd frontend && npx tsc --noEmit && npm run lint -- --fix`

If `npm run lint` doesn't exist, skip — ruff equivalent for TS is handled by the IDE.

- [ ] **Step 5.7: Commit**

```bash
git add frontend/src/components/TaskDetailModal.tsx
git commit -m "feat(tasks): primary-action + status-menu pattern in TaskDetailModal"
```

---

## Task 6: `InlineTaskInput` — visible controls and dismissal

**Files:**
- Modify: `frontend/src/components/InlineTaskInput.tsx`

Add explicit ✓ (parse) and ✕ (cancel) buttons so the affordance is discoverable, plus document-level Escape and guarded outside-click dismissal.

- [ ] **Step 6.1: Replace the component body**

Rewrite `frontend/src/components/InlineTaskInput.tsx` (the full file — paths are stable). Use the exact content below:

```tsx
import { useEffect, useRef, useState } from "react";
import { createTask, parseTask } from "../api/tasks";
import type { ParsedTask } from "../types/api";

interface Props {
  scheduledDate?: string;
  onCreated: () => void;
}

export function InlineTaskInput({ scheduledDate, onCreated }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ParsedTask | null>(null);
  const [parsing, setParsing] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  async function handleParse() {
    if (!text.trim()) return;
    setParsing(true);
    try {
      const parsed = await parseTask(text);
      setPreview(parsed);
    } finally {
      setParsing(false);
    }
  }

  async function handleConfirm() {
    if (!preview) return;
    await createTask({
      title: preview.title,
      description: preview.description ?? undefined,
      priority: preview.priority,
      due_date: preview.due_date ?? undefined,
      goal_id: preview.goal_id ?? undefined,
      estimated_minutes: preview.estimated_minutes ?? undefined,
      effort_level: preview.effort_level ?? undefined,
      effort_category: preview.effort_category ?? undefined,
      scheduled_date: scheduledDate ?? preview.scheduled_date ?? undefined,
      scheduled_time: preview.scheduled_time ?? undefined,
    });
    setText("");
    setPreview(null);
    setOpen(false);
    onCreated();
  }

  function handleCancel() {
    setText("");
    setPreview(null);
    setOpen(false);
  }

  // Document-level Escape: the spec explicitly wants Escape to work even when
  // focus has drifted off the <input> (e.g., the user clicked the preview card).
  useEffect(() => {
    if (!open) return;
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") handleCancel();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  // Guarded outside-click: if a preview is set, the user already spent an LLM
  // call — do not discard that work on an accidental click. Escape and the ✕
  // button still dismiss unconditionally.
  useEffect(() => {
    if (!open) return;
    function handleMouseDown(e: MouseEvent) {
      if (preview) return;
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        handleCancel();
      }
    }
    document.addEventListener("mousedown", handleMouseDown);
    return () => document.removeEventListener("mousedown", handleMouseDown);
  }, [open, preview]);

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="text-xs text-text-dim hover:text-text-primary py-2 px-4 rounded-lg hover:bg-bg-card transition-colors"
      >
        + Add a task{scheduledDate ? " for this day" : ""}
      </button>
    );
  }

  return (
    <div ref={containerRef} className="space-y-2">
      <div className="flex gap-2 items-stretch">
        <input
          autoFocus
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") handleParse();
          }}
          placeholder="Type naturally: call amma tomorrow ~15m"
          className="flex-1 border border-dashed border-border-focus rounded px-2 py-1.5 text-[13px] bg-[#fffdf9] focus:outline-none"
        />
        {!preview && (
          <button
            type="button"
            onClick={handleParse}
            disabled={!text.trim() || parsing}
            aria-label="Parse task"
            className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs font-medium disabled:opacity-50"
          >
            ✓
          </button>
        )}
        <button
          type="button"
          onClick={handleCancel}
          aria-label="Close"
          className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
        >
          ✕
        </button>
      </div>

      {parsing && <p className="text-xs text-text-dim italic">Parsing…</p>}

      {preview && (
        <div className="bg-bg-card border border-border-default rounded-lg p-3 space-y-2">
          <p className="text-[13px] text-text-primary font-medium">{preview.title}</p>
          <div className="flex flex-wrap gap-1.5 text-[9px]">
            <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              P{preview.priority}
            </span>
            {preview.estimated_minutes && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                ~{preview.estimated_minutes}m
              </span>
            )}
            {preview.effort_level && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                {preview.effort_level} · {preview.effort_category}
              </span>
            )}
            {preview.due_date && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                due {preview.due_date}
              </span>
            )}
          </div>
          {preview.ai_reasoning && (
            <p className="text-[11px] text-text-dim italic">{preview.ai_reasoning}</p>
          )}
          <div className="flex gap-2">
            <button
              onClick={handleConfirm}
              className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs font-medium"
            >
              Confirm
            </button>
            <button
              onClick={handleCancel}
              className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
```

Key differences from today (lines 1-127):
- Added `useEffect` and `useRef` imports.
- Added `containerRef` on the outer wrapper.
- Removed the old `onKeyDown` Escape handler from the `<input>` (kept Enter).
- Added a `useEffect` that attaches `keydown` to `document` while `open` is true (fires Escape even when focus has drifted off the input).
- Added a second `useEffect` for outside-click dismissal, guarded by `preview` so an accidental click doesn't discard a freshly-parsed preview.
- Added the ✓ button (compact dark primary, disabled when empty or parsing) and the ✕ button (outlined dim) in the input row.
- Hid the ✓ button while `preview` is set, so the existing Confirm/Cancel preview card remains the primary action surface.

- [ ] **Step 6.2: Typecheck**

Run: `cd frontend && npx tsc --noEmit`

Expected: no errors.

- [ ] **Step 6.3: Manual verification**

Run `make dev`. On the Tasks page:

1. Click `+ Add a task` → input opens with a ✓ (disabled, dark) and a ✕ (outlined).
2. Type text → ✓ enables.
3. Click outside the input (e.g. on the page background) → input closes with no preview spent.
4. Re-open, type text, click ✓ → preview card appears, ✓ disappears (✕ remains).
5. With the preview visible, click outside the input → input stays open (preview not discarded).
6. With the preview visible, press Escape → input closes.
7. Re-open, type text, press Enter → preview appears (existing accelerator still works).
8. Click ✕ → input closes at any stage.

- [ ] **Step 6.4: Commit**

```bash
git add frontend/src/components/InlineTaskInput.tsx
git commit -m "feat(tasks): visible ✓/✕ controls and dismissal for InlineTaskInput"
```

---

## Self-Review Checklist (for the implementer, before opening a PR)

- [ ] **Cursor fix verified** on at least: TopNav, Tasks page buttons, modal ✕, modal Start, DateStrip days, `+ Add a task`, ✓/✕ icons.
- [ ] **Modal golden path** works for all 6 statuses (scheduled, in_progress, confirmed, done, skipped, pending_review).
- [ ] **Escape key cascades correctly:** first press closes an open status menu, second press closes the modal.
- [ ] **History panel** shows the new events emitted by PATCH status changes (e.g. `done → scheduled` after Reopen).
- [ ] **InlineTaskInput** dismisses via ✕, outside-click (no preview), and Escape (focus anywhere).
- [ ] **InlineTaskInput** does NOT dismiss on outside-click when a preview is set.
- [ ] `pytest backend/tests/domains/test_tasks.py -v` green.
- [ ] `cd frontend && npx tsc --noEmit` clean.
- [ ] `cd backend && ruff check .` clean.
