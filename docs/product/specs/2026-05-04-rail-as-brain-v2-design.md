# Right Rail as AI Planning Brain — Design (Spec C v2)

**Date:** 2026-05-04
**Status:** Draft
**Supersedes:** `2026-05-02-rail-as-brain-design.md` (Spec C v1)
**Scope:** Transform the `/tasks` companion rail from passive widgets into Jarvis's planning brain. Introduce a deterministic insights service, rename and enhance the week planning endpoint, adopt React Query project-wide, and implement full drag-and-drop task scheduling between the rail and day sections.

## Context and motivation

Today's flow on `/tasks`:
- User clicks **Arrange my week** in the page header.
- `arrangeWeek` (`backend/app/ai/week_arranger.py`) runs an LLM call proposing `scheduled_date` + `suggested_time` for backlog tasks.
- The response renders as **ghost cards** inside each `DaySection` — dashed-border cards with Accept/Dismiss buttons.
- The companion rail shows `TaskBacklogPeek` and `TaskPatterns` widgets — neither interactive.

Problems:
1. **Inline ghosts fight for attention with real tasks.** A day section with one confirmed task and three ghosts is visually noisy.
2. **The rail is dead weight on `/tasks`.** No planning affordance, no coaching, no interactivity.
3. **The LLM schedules blind** — it doesn't know about deferral streaks, effort clustering, goal gaps, or capacity issues. It just sees raw task JSON and hopes to notice patterns.
4. **No drag-and-drop.** Scheduling requires opening modals or clicking ghost card buttons. No direct manipulation.
5. **Two competing data-fetching patterns** — simple `useState`/`useEffect` hooks can't support optimistic updates or cache sharing between sibling components.

This spec addresses all five by relocating AI planning into the rail, adding a deterministic insights service that feeds both the UI and the LLM, adopting React Query as the shared data layer, and implementing full-vocabulary drag-and-drop.

## Non-goals

- No Google Calendar integration (designed for it, slot passes empty list)
- No changes to other pages' rail widgets — only `/tasks` gets the custom rail
- No conversational AI in the rail — coaching is observation-based, not chat-based (Phase 6)
- No time-of-day-aware scheduling beyond what the LLM suggests
- No kanban/backlog page — still a separate concern
- No mobile drag affordance polish beyond `@dnd-kit`'s touch sensor defaults
- No keyboard-only DnD accessibility beyond `@dnd-kit`'s defaults

## Relationship to Daily Planner

The original Phase 3 plan listed "Daily Planner" as a separate component with its own surface. This spec absorbs that concept: the Tasks page + rail IS the planner. Planning capabilities are added progressively:

| Capability | When |
|---|---|
| Plan-week with insights, no calendar | This spec |
| Google Calendar OAuth + feed into insights + plan-week | Follow-up spec |
| Plan-day: sequence tasks within a day using calendar gaps | Follow-up after calendar |
| GPS-style rerouting via Telegram | Separate, needs Telegram bot |

The "Daily Planner" line item in TRACKING.md Phase 3 is absorbed into "Task Manager + Planning Rail." The Today page remains its own surface (narration, greeting, tending) — no daily planner UI is added there.

---

## Part 1 — Backend: Insights Service

**New file:** `backend/app/ai/insights.py`

A pure-Python service (no LLM) that computes coaching observations from existing task and goal data. One function, two consumers.

### Schema

```python
class TaskInsight(BaseModel):
    type: str          # insight type identifier
    severity: str      # "critical" | "warning" | "info"
    message: str       # human-readable headline
    detail: str | None # supplementary context
    task_id: str | None
    date: str | None   # relevant day, if day-specific
```

### Function

```python
async def compute_insights(
    user_id: str,
    week_start: str,
    db: AsyncSession,
) -> list[TaskInsight]:
```

### Six insight types

| Type | Query source | Severity logic |
|---|---|---|
| `deferral_streak` | Tasks where `deferred_count >= 2` | ≥4 = critical, ≥2 = warning |
| `overdue_pressure` | Scheduled tasks where `scheduled_date < today` | ≥3 overdue = critical, else warning |
| `effort_imbalance` | Group scheduled tasks by day + `effort_category`, flag if >80% same category | warning |
| `goal_neglect` | Active goals with no linked tasks scheduled this week | info |
| `capacity_warning` | Sum `estimated_minutes` per day, flag if >360min | >6h = warning, >8h = critical |
| `completion_velocity` | Count `task_events` with `to_status=done` last 7 days vs total scheduled last 7 days | ratio < 0.3 = warning, else info |

### Two consumers

1. **`GET /api/tasks/insights?week_start=YYYY-MM-DD`** — returns `list[TaskInsight]` as JSON for the idle rail's Notices section.
2. **`POST /api/tasks/plan-week`** — calls `compute_insights` internally, formats them into a text block, and injects into the LLM prompt.

### Invalidation

Insights are a summary snapshot, not a live counter. They are NOT recomputed on every task schedule/unschedule. Refresh triggers:
- Rail mounts (navigate to `/tasks`)
- Plan-week completes
- 5-minute stale timer
- Manual refresh (if we add a refresh icon)

---

## Part 2 — Backend: Plan-Week (renamed from arrange-week)

**Rename:** `backend/app/ai/week_arranger.py` → `backend/app/ai/week_planner.py`
**Rename:** `WeekArranger` → `WeekPlanner`, method `arrange()` → `plan()`
**Rename endpoint:** `POST /api/tasks/arrange-week` → `POST /api/tasks/plan-week`

### Changes from current implementation

1. **Insights injection** — before calling the LLM, compute insights and inject as a structured briefing block in the prompt.
2. **Coaching response** — extend the LLM response to include `week_summary`.
3. **Calendar slot** — accept optional `calendar_events` parameter (empty list for now).

### Updated prompt structure

```
System: You are Jarvis, a personal life coach AI...
        [existing scheduling heuristics]

User:   Week starting: 2026-05-05

        Calendar blocks this week:
        [empty — no calendar integration yet]

        Insights about this user's week:
        - "Call dentist" has been deferred 4 times (originally due Apr 28)
        - Thursday has 6.5h of estimated task time
        - No tasks linked to goal "Get fit" this week
        - 3 tasks overdue, oldest is 5 days

        Factor these into your scheduling decisions.

        Backlog tasks to schedule:
        [JSON block]

        Already scheduled this week:
        [JSON block]

        Return JSON: {
          week_summary: "one paragraph explaining your overall approach",
          arrangements: [{task_id, suggested_date, suggested_time, reasoning}]
        }
```

### Updated response schema

```python
class WeekPlanResult(BaseModel):
    week_summary: str
    arrangements: list[ArrangementItem]

class ArrangementItem(BaseModel):
    task_id: str
    suggested_date: str
    suggested_time: str | None
    reasoning: str
```

### Method signature

```python
async def plan(
    self,
    backlog_tasks: list[dict],
    already_scheduled: list[dict],
    week_start: str,
    insights: list[TaskInsight],
    calendar_events: list[dict] | None = None,
) -> dict:
```

---

## Part 3 — Frontend: React Query Adoption (project-wide)

**New dependency:** `@tanstack/react-query`
**New file:** `frontend/src/lib/queryClient.ts`

### Setup

- `QueryClient` singleton in `queryClient.ts`
- `<QueryClientProvider>` wraps the app root in `App.tsx`

### Rewritten existing hooks

| Hook | Current | New |
|---|---|---|
| `useBacklog()` | `useState` + `useEffect` + `refresh()` | `useQuery({ queryKey: ["backlog"] })` |
| `useWeekTasks(weekStart)` | `useState` + `useEffect` + `refresh()` | `useQuery({ queryKey: ["weekTasks", weekStart] })` |
| `useSettings()` | `useState` + `useEffect` + `update()` | `useQuery` + `useMutation` with optimistic update |
| Other page hooks | Same pattern | Same migration |

### New hooks

| Hook | Purpose |
|---|---|
| `useInsights(weekStart)` | `useQuery` with `staleTime: 5 * 60 * 1000` |
| `usePlanWeek()` | `useMutation` — result stored in rail-local state |
| `useScheduleTask()` | `useMutation` with optimistic cache update |

### Optimistic update strategy for `useScheduleTask`

```
onMutate:
  1. Cancel in-flight ["backlog"] and ["weekTasks"] queries
  2. Snapshot both caches for rollback
  3. Remove task from source cache, add to target cache
  4. Return snapshots

onError:
  Restore both caches from snapshots

onSuccess:
  No-op — cache already correct

onSettled:
  Do NOT invalidate ["insights"]
```

Unschedule mutation (Day→Rail drag): same pattern in reverse — remove from weekTasks, add to backlog, `PATCH /api/tasks/{id}` with `{ scheduled_date: null, status: "confirmed" }` via the existing `TaskUpdate` schema.

---

## Part 4 — Frontend: JarvisTasksRail Component

**New file:** `frontend/src/components/JarvisTasksRail.tsx`

Rendered instead of the generic widget list when `pageId === "tasks"`. Manages two states internally.

### State A — Idle (Observant Coach)

Layout:
- "JARVIS / Planning your week" header
- **Notices section** — dedicated block with severity dots (red/amber/gray). Sourced from `useInsights()`.
- **"Plan my week" button** — disabled if backlog empty. Triggers `usePlanWeek()` mutation.
- **Backlog list** — each item is a `DraggableTaskChip`. Overdue items first with red left-border and "Xd late" badge. Scrollable.
- **Drop zone** — the backlog area also acts as a `useDroppable` target (`id: "rail-backlog"`) for unscheduling tasks dragged from day sections.

Data sources (independent queries, no store):
- `useBacklog()` → backlog list
- `useInsights(weekStart)` → notices section

Local state:
- `suggestions: ArrangementItem[]` — populated when plan-week returns
- `suggesting: boolean` — loading state for the button
- `weekSummary: string | null` — LLM coaching summary

### State B — Suggestions Ready (Day-Grouped with Coaching)

Layout:
- "JARVIS SUGGESTS" header
- **Coaching block** — `week_summary` from LLM, italic, in a card
- **Day groups** — suggestions grouped by `suggested_date`, sorted chronologically. Only today-forward.
- **Suggestion chips** — each shows title, suggested time, reasoning, and a **✓ accept button**
- **"Accept all" / "Skip" buttons** at the bottom

Three ways to accept a suggestion:
1. **Drag** chip to any day section → schedules to that day (user override)
2. **Click ✓** on chip → schedules to Jarvis's suggested day/time
3. **Accept all** → batch accept remaining suggestions

State transitions:
- A → B: "Plan my week" clicked
- B → A: "Skip" clicked, or "Accept all" completed, or all suggestions individually accepted
- Inside B: accepting one removes that chip, rest stay

### Accept all behavior

Loops through remaining suggestions, calls `useScheduleTask` for each. Shows inline progress ("Scheduling 3 of 5..."). Partial failures tolerated — successes stay, failures show a message. Does not abort batch on first failure.

---

## Part 5 — Frontend: Drag-and-Drop Architecture

**New dependencies:** `@dnd-kit/core`, `@dnd-kit/utilities`

### DndContext placement

`AppShell.tsx` wraps the main content row (page + rail) in `<DndContext>` + `<DragOverlay>`.

### Three draggable types

| Type | Component | Source | Data payload |
|---|---|---|---|
| `backlog-chip` | `DraggableTaskChip` | Rail backlog | `{ type: "backlog", task }` |
| `suggestion-chip` | `DraggableTaskChip` | Rail suggestions | `{ type: "suggestion", task, suggestedTime, reasoning }` |
| `task-card` | `TaskCard` | Day section | `{ type: "scheduled", task }` |

### Two drop target types

| Target | Component | Droppable ID | Data |
|---|---|---|---|
| Day section | `DaySection` | `day-${date}` | `{ zone: "day", date }` |
| Rail backlog | `JarvisTasksRail` | `rail-backlog` | `{ zone: "backlog" }` |

### onDragEnd handler

Registered from Tasks page into mini-store, read by AppShell's DndContext:

```
source = event.active.data.current
target = event.over?.data.current
if !target → no-op

if target.zone === "day":
  if source.type === "backlog" → scheduleTask(task, date)
  if source.type === "suggestion" → scheduleTask(task, date, suggestedTime); removeSuggestion(task.id)
  if source.type === "scheduled" and task.scheduled_date !== date → rescheduleTask(task, date)

if target.zone === "backlog":
  if source.type === "scheduled" → unscheduleTask(task)
```

### Visual states during drag

| State | Day sections | Rail backlog zone |
|---|---|---|
| Nothing dragging | Normal | Normal |
| Rail chip lifted | All show dashed `border-accent-gold-pale` | No change |
| Task card lifted from day | Other days show dashed `border-accent-gold-pale` | Shows "Drop to unschedule" highlight |
| Hovering over target | Solid `border-accent-gold`, `bg-accent-gold-pale` | Solid gold border |
| Drop failed (API error) | Brief red border flash | Brief red border flash |

### Drag overlay

Dragged item renders as semi-transparent copy with slight rotation + shadow via `DragOverlay`. Original item stays in place with reduced opacity until drop completes.

### Mini-store

**New file:** `frontend/src/stores/tasksPageStore.ts` (~15 lines)

```ts
interface TasksPageStore {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: Task) => void) | null;
}
```

Tasks page registers both on mount, clears on unmount. AppShell reads `onDragEnd` (defaults to no-op when null). JarvisTasksRail reads `openTaskDetail` for chip clicks.

---

## Part 6 — Frontend: Component Changes

### Modified: `AppShell.tsx`
- Wrap the flex row (main + rail) in `<DndContext onDragEnd={handler}>` + `<DragOverlay>`
- Read `onDragEnd` from mini-store, default to no-op

### Modified: `CompanionRail.tsx`
- Branch on `pageId === "tasks"` to render `<JarvisTasksRail />` instead of widget list
- Hide "Manage widgets" button on tasks page
- Collapse/resize behavior unchanged

### Modified: `DaySection.tsx`
- Wrap outer div with `useDroppable({ id: \`day-${date}\`, data: { zone: "day", date } })`
- Add drag-active visual states (dashed gold border, solid on hover)
- **Remove:** `ghosts` prop, ghost rendering loop, `GhostCard` type import

### Modified: `TaskCard.tsx`
- Wrap with `useDraggable({ id: \`task-${task.id}\`, data: { type: "scheduled", task } })`
- Reduced opacity when actively dragged
- Click behavior unchanged

### Modified: `pages/Tasks.tsx`
- **Remove:** `ghostsByDay`, `acceptGhost`, `dismissGhost`, `acceptAllGhosts`, `hasGhosts`, "Arrange my week" button, "Accept all" ghost button row, `GhostCard` type export
- **Add:** mini-store registration on mount (`onDragEnd`, `openTaskDetail`), cleanup on unmount
- **Add:** `handleDragEnd` function (logic from Part 5)
- **Replace:** `useWeekTasks()` and `useBacklog()` with React Query versions

### Modified: `lib/pages.ts`
- Remove `task_backlog_peek` and `task_patterns` from tasks page's `defaultRailWidgets`

### New: `DraggableTaskChip.tsx`
- Shared chip used in both rail states
- Props: `task`, `suggestedTime?`, `reasoning?`, `overdueDays?`, `onAccept?`, `onClick`, `dragId`
- Suggestion mode: time badge, reasoning text, ✓ accept button
- Backlog mode: priority, effort category, overdue indicator
- Wrapped with `useDraggable`

---

## Part 7 — Error Handling

### API failures

| Scenario | Behavior |
|---|---|
| `plan-week` fails | "Couldn't get suggestions — try again" inline in rail. Stay in State A. Backlog unaffected. |
| Single schedule-on-drag fails | Rollback optimistic cache. Flash red border on day section. Toast in rail. |
| Single unschedule fails | Rollback — task reappears in day, backlog chip removed. |
| "Accept all" partial failure | Continue accepting rest. Summary: "Scheduled 4 of 5. One failed." Failed chip reappears. |
| `/insights` fails | Rail renders without Notices section. No error shown. |

### Edge cases

| Case | Behavior |
|---|---|
| Empty backlog | "Plan my week" disabled. "Backlog is empty — add tasks to get started." |
| All suggestions for past days | Filter to today-forward. If none remain, back to idle with toast. |
| Drag suggestion to same day Jarvis suggested | Treated as accept. Same mutation, chip removed. |
| Drag task to same day it's on | No-op. |
| Drag dropped on no target | No-op. |
| Navigate away during plan-week | Rail unmounts, result discarded. No stale suggestions on return. |
| Suggested task completed/deleted externally | Chip silently removed when task not found in cache. |
| Rail at narrow width (200px) | Chip titles truncate with ellipsis. Reasoning wraps 2 lines max. |

---

## Part 8 — File Change Summary

### New files

| File | Purpose |
|---|---|
| `backend/app/ai/insights.py` | `compute_insights()` — six deterministic insight types |
| `backend/app/ai/week_planner.py` | `WeekPlanner.plan()` with insights injection + coaching |
| `frontend/src/lib/queryClient.ts` | React Query `QueryClient` singleton |
| `frontend/src/components/JarvisTasksRail.tsx` | State A/B rail UI |
| `frontend/src/components/DraggableTaskChip.tsx` | Shared draggable chip |
| `frontend/src/stores/tasksPageStore.ts` | Mini-store for DnD + modal bridges |
| `frontend/src/hooks/useInsights.ts` | `useQuery` for insights endpoint |
| `frontend/src/hooks/usePlanWeek.ts` | `useMutation` for plan-week |
| `frontend/src/hooks/useScheduleTask.ts` | `useMutation` with optimistic cache update |

### Modified files

| File | Change |
|---|---|
| `backend/app/domains/tasks/router.py` | Rename `arrange-week` → `plan-week`, add `GET /insights` |
| `backend/app/domains/tasks/schemas.py` | Add `InsightResponse`, rename to `PlanWeekResponse` with `week_summary` |
| `backend/app/ai/schemas.py` | `WeekArrangementResult` → `WeekPlanResult` with `week_summary` |
| `frontend/src/App.tsx` | Wrap with `<QueryClientProvider>` |
| `frontend/src/components/AppShell.tsx` | Wrap content in `<DndContext>` + `<DragOverlay>` |
| `frontend/src/components/CompanionRail.tsx` | Branch `pageId === "tasks"` for `<JarvisTasksRail />` |
| `frontend/src/components/DaySection.tsx` | Add `useDroppable`, remove ghost props/rendering |
| `frontend/src/components/TaskCard.tsx` | Add `useDraggable` |
| `frontend/src/pages/Tasks.tsx` | Remove ghosts, add mini-store registration + `handleDragEnd` |
| `frontend/src/lib/pages.ts` | Remove tasks page `defaultRailWidgets` |
| `frontend/src/hooks/useBacklog.ts` | Rewrite to `useQuery` |
| `frontend/src/hooks/useWeekTasks.ts` | Rewrite to `useQuery` |
| `frontend/src/hooks/useSettings.ts` | Rewrite to `useQuery` + `useMutation` |
| `frontend/src/hooks/useRailWidgets.ts` | Adapt to React Query settings hook |
| `frontend/src/api/tasks.ts` | Add `planWeek()`, `getInsights()`, rename `arrangeWeek` |
| `frontend/src/types/api.ts` | Add `TaskInsight`, update to `PlanWeekResponse` |
| `frontend/package.json` | Add `@tanstack/react-query`, `@dnd-kit/core`, `@dnd-kit/utilities` |

### Deleted files

| File | Reason |
|---|---|
| `backend/app/ai/week_arranger.py` | Renamed to `week_planner.py` |

### Kept as-is

| File | Reason |
|---|---|
| `frontend/src/widgets/TaskBacklogPeek.tsx` | Registry entry preserved, removed from tasks defaults |
| `frontend/src/widgets/TaskPatterns.tsx` | Same — kept for potential other-page use |

---

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| `@dnd-kit` learning curve | Stay within defaults (pointer sensor, closest-center collision). Don't customize until needed. |
| Rail height overflow with insights + backlog | Rail already scrolls. Keep as single flex column. Let `@dnd-kit` `autoScroll` handle drag-scroll. |
| React Query migration scope | Existing hooks are simple `useState`/`useEffect` — mechanical rewrite. Do it in one pass. |
| Three draggable types add DnD complexity | `onDragEnd` handler is a single switch on `source.type` × `target.zone`. Linear, not combinatorial. |
| Insights queries add backend load | All six are simple SQL queries on indexed columns. Sub-100ms expected. 5-minute stale timer limits frequency. |
| Optimistic updates can briefly show stale state | Snapshots enable instant rollback. Eventual consistency via background PATCH is fine for a single-user app. |
| `useSyncExternalStore` mini-store feels ad-hoc | It's 15 lines with two function refs. If a second cross-component channel emerges, revisit with Zustand/Jotai. |
| Plan-week suggestions reference tasks that were modified externally | Chips silently removed if task not found in cache. |
