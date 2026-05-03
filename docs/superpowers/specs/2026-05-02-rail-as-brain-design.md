# Right Rail as AI Brain for Tasks — Design (Spec C)

**Date:** 2026-05-02
**Status:** Approved
**Scope:** Move `arrangeWeek` AI suggestions out of inline day-section ghost cards and into the companion rail on `/tasks`. Add drag-and-drop from the rail onto day sections. Establish the right rail as the primary "brain" surface for task planning.

## Context and motivation

Today's flow:
- On `/tasks`, the user clicks **Arrange my week** in the page header.
- `arrangeWeek` (`backend/app/ai/week_arranger.py`, exposed via `POST /api/tasks/arrange-week`) runs an LLM call that proposes `scheduled_date` + `suggested_time` for backlog tasks.
- The response is rendered as **ghost cards** inside each `DaySection` — dashed-border cards with Accept ✓ / Dismiss ✕ buttons.
- Ghosts live in `pages/Tasks.tsx` state (`ghostsByDay`) and route through `DaySection` props (`components/DaySection.tsx:57-93`).

Problems with this layout:
1. **Inline ghosts fight for attention with real tasks.** A Wednesday section showing one confirmed task and three ghost cards is visually noisy and makes it hard to distinguish committed vs. proposed.
2. **The rail is dead weight on `/tasks`.** Today the rail shows the `TaskBacklogPeek` widget (aggregate counts) and `TaskPatterns` — neither interactive. Nothing in the rail helps the user plan.
3. **Product principle:** the right rail should be Jarvis's reasoning surface. AI output belongs there, not interleaved into the committed-work view.

This spec relocates the planning affordance to where it belongs, introduces direct drag-to-schedule, and simplifies `DaySection` by removing the ghost concept.

## Non-goals

- No new AI endpoint. Reuses existing `POST /api/tasks/arrange-week`.
- No changes to `week_arranger.py` prompt or response shape.
- No intelligent re-ranking beyond what `arrangeWeek` already returns.
- No drag between day sections (existing task cards stay non-draggable).
- No time-of-day-aware suggestions — belongs to Phase 4.
- No backlog kanban page — still Spec B.
- No changes to other pages' rail widgets. This spec only affects the `/tasks` rail content.

## Solution

### Part 1 — Replace Tasks-page rail content with `JarvisTasksRail`

**File (new):** `frontend/src/components/JarvisTasksRail.tsx`
(Routing for which component renders on `/tasks` is covered in Part 5.)

The `/tasks` rail stops using the generic widget registry for its default content and instead renders a single page-specific component, `JarvisTasksRail`. Other pages keep the existing widget system unchanged.

**Two states the component renders:**

#### State A — Idle (no active suggestions)

Shown when no `arrangeWeek` call has run yet, or the user dismissed the last set.

Layout:

```
JARVIS
Planning for the rest of this week

12 tasks in your backlog · 3 overdue

[ Suggest a plan for the week ]

─────────── Backlog ───────────

⚠ Call dentist            2d overdue
⚠ Finalize Q2 plan        1d overdue
  Research gym options    P2
  Update résumé           P3
  Book flights
  ...
```

Behavior:
- **Counts line**: pulled from `useBacklog()` (overdue computed client-side same as `BacklogPanel`).
- **Suggest a plan button**: disabled if backlog is empty. Clicking invokes `arrangeWeek(weekStart)` and transitions to State B on response.
- **Backlog list**: each item is a **`DraggableTaskChip`** (see Part 2). Scrollable. Overdue items appear first.
- **Click** on a chip: opens `TaskDetailModal` via page context.
- **Drag** a chip onto a `DaySection`: schedules that task to the drop date (Part 3).

#### State B — Suggestions ready

Shown after `arrangeWeek` returns. Replaces the Idle content.

Layout:

```
JARVIS SUGGESTS
I'd arrange your week like this.

Mon, May 4
┌───────────────────────────┐
│ Call dentist         9am │   ← DraggableTaskChip
│ "due soon, short block"  │
└───────────────────────────┘

Wed, May 6
┌───────────────────────────┐
│ Finalize Q2 plan    10am │
│ "deep work slot"         │
└───────────────────────────┘

Fri, May 8
┌───────────────────────────┐
│ Update résumé            │
│ "lower priority, flexible"│
└───────────────────────────┘

[ Accept all ]   [ Skip ]
```

Behavior:
- **Only shows days from today forward** — past days are filtered out on the client, even if the LLM suggested them. If every suggestion was for a past day, transition back to Idle with a toast "Nothing to schedule this week."
- **Grouping**: suggestions grouped by `suggested_date`, sorted chronologically.
- **Chips are draggable**: dropping on a different `DaySection` schedules to that day (with or without the suggested_time — user override wins).
- **Click** chip: opens `TaskDetailModal`.
- **Accept all**: loops over all remaining suggestions and schedules each. Pre-dismissed/already-dragged chips are excluded (they're already off the list). Shows inline progress ("Scheduling 5 tasks…") because it's N API calls.
- **Skip**: clears all suggestions without scheduling, returns to State A. No server call.

State transitions:
- A → B: user clicked "Suggest a plan".
- B → A: user clicked "Skip", or "Accept all" completed, or every suggestion was individually accepted.
- Inside B: accepting one suggestion (via drag or direct schedule) removes that chip; the rest stay visible.

### Part 2 — `DraggableTaskChip` shared component

**File (new):** `frontend/src/components/DraggableTaskChip.tsx`

A small card used in both rail states. Unifies:
- **Backlog chip** (Idle state): title, priority, optional overdue badge.
- **Suggestion chip** (State B): title, suggested time, LLM reasoning.

Props:
```ts
interface Props {
  task: Task;
  suggestedTime?: string | null;     // present only in suggestion mode
  reasoning?: string | null;          // present only in suggestion mode
  overdueDays?: number | null;        // present only in idle backlog mode
  onClick: () => void;                // opens detail modal
  dragId: string;                     // unique DnD identifier
}
```

Wrapped with `useDraggable` from `@dnd-kit/core`. Visual drag preview is the chip itself with slight rotation + shadow to signal "lifted".

### Part 3 — Day sections become drop targets

**File (modified):** `frontend/src/components/DaySection.tsx`
**File (new):** none — changes are inline.

Each `DaySection` wraps its outer div with `useDroppable({ id: \`day-${date}\` })` from `@dnd-kit/core`. `data: { date }` carried on the droppable so the DnD handler knows where to schedule.

Visual states:
- **Resting**: no change from today's appearance.
- **Dragging in progress (any chip lifted)**: all day sections show a 1px dashed `border-accent-gold-pale` to signal they are drop-eligible.
- **Hovered (`isOver`)**: background switches to `bg-accent-gold-pale`, border to solid `border-accent-gold`. Matches the rail's visual vocabulary.
- **Drop rejected** (e.g., API failure): brief `border-accent-red` flash on the section via a local animation.

The drop handler lives on the Tasks page (Part 4), not in the `DaySection`. Day sections just declare themselves droppable.

### Part 4 — Page-scoped store to bridge rail ↔ page

**File (new):** `frontend/src/stores/tasksPageStore.ts`
**File (modified):** `frontend/src/pages/Tasks.tsx`

The companion rail is rendered by `AppShell.tsx` as a *sibling* of the page content, not as a child. That means the Tasks page can't wrap both in a single React Context Provider without either (a) lifting ownership up to `AppShell` (polluting the shell with page-specific concerns) or (b) rendering the rail inside the page (breaking the existing shell layout).

Solution: a lightweight page-scoped store that both the page and the rail subscribe to.

```ts
// tasksPageStore.ts — ~40 lines using useSyncExternalStore
interface TasksPageState {
  suggestions: ArrangementItem[];
  suggesting: boolean;
  openTaskDetail: ((task: Task) => void) | null;
  scheduleTaskToDay: ((task: Task, date: string, time?: string | null) => Promise<void>) | null;
  acceptAllSuggestions: (() => Promise<void>) | null;
  dismissSuggestions: (() => void) | null;
  requestSuggestions: (() => Promise<void>) | null;
}
```

Flow:
1. `pages/Tasks.tsx` calls `tasksPageStore.register({ openTaskDetail, scheduleTaskToDay, ... })` in a `useEffect` on mount, and `tasksPageStore.clear()` on unmount.
2. `JarvisTasksRail` reads the store via a `useTasksPageStore()` hook built on `useSyncExternalStore`.
3. When the user navigates off `/tasks`, both the page and `JarvisTasksRail` unmount (the rail is conditionally rendered by page in Part 5), so there's no stale-handler risk.

The store is intentionally purpose-built and small. No Zustand/Jotai/Redux dependency. If a second cross-component channel emerges, we revisit the abstraction then.

**`DndContext` placement:** `@dnd-kit` requires a single `DndContext` to wrap *both* the draggables (rail chips) and the droppables (day sections). Since the rail and page are siblings under `AppShell`, the `DndContext` must live in `AppShell.tsx` wrapping the shell's main content row.

Store adds one more field so AppShell can wire the context's `onDragEnd` to the page's handler:

```ts
onDragEnd: ((e: DragEndEvent) => void) | null;
```

`AppShell.tsx` reads `onDragEnd` from the store (defaulting to a no-op when null), and passes it to its single `<DndContext onDragEnd={handler}>`. Tasks page registers its handler on mount alongside the other store fields. On other pages the store's `onDragEnd` is null → DndContext is inert.

### Part 5 — Rail routing: Tasks page gets its own rail content

**File (modified):** `frontend/src/components/CompanionRail.tsx` (or a new hook)
**File (modified):** `frontend/src/lib/pages.ts`

Today `CompanionRail` renders a list of `RailWidget` instances from the user's settings. For `/tasks` specifically, we render `JarvisTasksRail` as a single full-panel component instead of the widget list. Other pages remain unchanged.

Minimal change:

```tsx
// In CompanionRail.tsx, inside the visibleWidgets map area:
{pageId === "tasks" ? (
  <JarvisTasksRail />
) : editing ? (
  <RailEditMode ... />
) : (
  visibleWidgets.map((id) => <RailWidget key={id} widgetId={id} />)
)}
```

Widget settings for Tasks (the `task_backlog_peek` and `task_patterns` defaults in `lib/pages.ts:53`) are dropped — `JarvisTasksRail` supersedes them. Keep the registry entries in `widgets/registry.ts` in case we want them back later; just remove them from the Tasks page's `defaultRailWidgets`.

The "Manage widgets" button stays hidden on the Tasks page (no widgets to manage).

### Part 6 — Page-level changes

**File (modified):** `frontend/src/pages/Tasks.tsx`
**File (modified):** `frontend/src/components/DaySection.tsx`

Remove from the page:
1. **Ghost-card state and handlers**: `ghostsByDay`, `setGhostsByDay`, `acceptGhost`, `dismissGhost`, `acceptAllGhosts`, `hasGhosts`, and the "Accept all" button row they power (`Tasks.tsx:19-23, 32, 87-116, 122, 154-163`).
2. **"Arrange my week" button** from the page header (`Tasks.tsx:134-140`). The CTA moves into the rail.
3. **`ghosts` prop and ghost rendering loop** in `DaySection.tsx` (`DaySection.tsx:9, 13-14, 27-28, 34, 57-93`).

Remove from `DaySection.tsx`: the entire `ghosts.map(...)` block. `GhostCard` type export from `Tasks.tsx` goes away.

Add to the page: the store registration (Part 4), and the `handleDragEnd` handler which is attached to the `DndContext` that lives in `AppShell` (Part 4).

Simplified shape of `handleDragEnd`:

```ts
function handleDragEnd(e: DragEndEvent) {
  if (!e.over) return;
  const date = (e.over.data?.current as any)?.date;
  if (!date) return;
  const dragged = activeDragRef.current;  // either a task (backlog) or an ArrangementItem
  if ("suggested_time" in dragged) {
    scheduleTaskToDay(dragged.task, date, dragged.suggested_time);
    removeSuggestion(dragged.task.id);
  } else {
    scheduleTaskToDay(dragged, date);
  }
}
```

### Part 7 — Dependency: `@dnd-kit/core`

Add `@dnd-kit/core` (and `@dnd-kit/utilities` for transform helpers) to `frontend/package.json`. Lightweight (~13kb gzipped), accessible, supports pointer + keyboard + touch sensors out of the box.

```bash
npm install @dnd-kit/core @dnd-kit/utilities
```

No other DnD dependencies needed. No react-dnd, no react-beautiful-dnd.

### Part 8 — Error handling

- `arrangeWeek` fails: show "Couldn't get suggestions" inline in the rail, stay in State A. Do not clear the backlog list.
- A single schedule-on-drop fails: revert optimistic state, flash the day section red, show a small toast/message in the rail "Couldn't schedule — try again".
- `Accept all` partial failure: continue accepting the rest, show a summary at the end ("Scheduled 4 of 5. One failed."). Do not abort the batch on the first failure.

## Interaction walkthrough

**New user on Tasks page, first time:**
1. Rail shows Idle state with backlog counts and "Suggest a plan" CTA.
2. User can drag any backlog task onto a day to schedule it manually.

**User clicks "Suggest a plan":**
1. Button shows "Thinking…" spinner.
2. `arrangeWeek` returns, rail transitions to State B with chips grouped by day.
3. User reviews and either:
   - Clicks "Accept all" → every suggestion is scheduled (batch). Rail returns to Idle.
   - Drags individual chips onto different days to override Jarvis's placement.
   - Clicks "Skip" → all suggestions dismissed without scheduling.

**User drags a suggestion to a different day:**
1. Chip lifts with `@dnd-kit` visual transform.
2. All day sections highlight as drop-eligible.
3. User releases over Thursday. Chip disappears from rail; task appears in Thursday day section.

## File change summary

| File | Change |
|---|---|
| `frontend/src/components/JarvisTasksRail.tsx` | **New.** State A/B rail UI |
| `frontend/src/components/DraggableTaskChip.tsx` | **New.** Shared chip for backlog and suggestions |
| `frontend/src/stores/tasksPageStore.ts` | **New.** Page-scoped store for rail↔page handlers |
| `frontend/src/components/AppShell.tsx` | Wrap shell content in `<DndContext>`, read `onDragEnd` from `tasksPageStore` |
| `frontend/src/pages/Tasks.tsx` | Register store handlers, add `onDragEnd` logic, remove ghost state, remove "Arrange" button |
| `frontend/src/components/DaySection.tsx` | Become `useDroppable`, remove ghost rendering |
| `frontend/src/components/CompanionRail.tsx` | Branch on `pageId === "tasks"` to render `JarvisTasksRail` |
| `frontend/src/lib/pages.ts` | Remove Tasks page's `defaultRailWidgets` entries |
| `frontend/package.json` | Add `@dnd-kit/core`, `@dnd-kit/utilities` |

## Risks and mitigations

- **`@dnd-kit` learning curve**: the library has a specific API (sensors, collision detection, modifiers). Stay within the defaults (pointer sensor, closest-center collision) — don't customize until we have a reason.
- **Rail height overflow**: Idle state's backlog list can be 20+ items; suggestions list can be 10+. Both need internal scroll. The rail already scrolls (`CompanionRail.tsx:90`), but nested scroll with drag-and-drop can be tricky. Keep the rail as a single flex column and let drag scroll via `@dnd-kit`'s `autoScroll` modifier.
- **Accept-all partial failures leave UI in mixed state**: handled in Part 8 — successes stay, failures surface as a toast. User can retry failed items.
- **Store pattern feels ad-hoc**: a 30-line `useSyncExternalStore` store is small and purpose-built. If the app grows a second cross-component channel, we revisit (Zustand, Jotai, etc.). YAGNI for now.
- **Suggestions over past days**: client filters to today-forward only. A future server-side fix in `week_arranger` prompt is cleaner but out of scope.

## Out of scope reminders

These are explicitly not part of Spec C:
- Kanban/backlog page (Spec B).
- Task modal fixes, cursor fix, InlineTaskInput fixes (Spec A).
- New AI ranking or scoring.
- Drag between day sections of already-scheduled tasks.
- Keyboard-only accessibility for drag-drop beyond `@dnd-kit`'s defaults.
- Mobile drag affordance polish beyond the library's touch sensor defaults.
