# Task Manager — Design Spec

> Date: 2026-05-02
> Phase: 3 (Active Coaching)
> Scope: Full task lifecycle — capture, AI enrichment, week planning, backlog management, goal integration

## 1. Overview

The Task Manager is Phase 3's first component. It turns Jarvis from a passive recorder into an active coach — one that breaks goals into tasks, proposes weekly schedules, and tracks how suggestions land.

### 1.1 Design Principles

- **AI proposes, user decides.** Every AI action goes through an approval step. No autonomous scheduling.
- **Bell is for existence, page is for placement.** New items needing approval go to the bell. Scheduling existing items happens inline on the Tasks page.
- **Collect data now, get smart later.** Phase 3 records effort, estimates, outcomes, and deferrals. Phase 5 uses that data for intelligent scheduling and personalization.
- **Witness framing applies to tasks too.** "3 tasks done this week" not "7 tasks remaining." Skipped tasks are a data point, not a failure.

### 1.2 What This Spec Does NOT Cover

- Daily Planner page (Phase 3, separate spec)
- Telegram Bot (Phase 3, separate spec)
- AI learning from outcomes / user memory (Phase 5)
- Intelligent scheduling with drudgery balancing (Phase 5)
- Cron infrastructure (Phase 5 — Phase 3 piggybacks on weekly summary trigger)

## 2. Data Model

### 2.1 Changes to `tasks` table

New columns added to the existing table:

| Column | Type | Default | Purpose |
|--------|------|---------|---------|
| `estimated_minutes` | int, nullable | null | AI-guessed duration, user-correctable |
| `effort_level` | string(20), nullable | null | light / medium / heavy — AI-inferred, user-correctable |
| `effort_category` | string(50), nullable | null | deep_work / errand / admin / creative / social / exercise — AI-inferred, user-correctable |
| `scheduled_date` | date, nullable | null | Which day it's slotted into (distinct from `due_date`) |
| `scheduled_time` | time, nullable | null | Optional time-of-day slot |
| `completed_at` | datetime, nullable | null | When marked done |
| `deferred_count` | int | 0 | Number of times deferred |

Existing columns remain unchanged: `id`, `user_id`, `source_id`, `goal_id`, `title`, `description`, `priority`, `status`, `due_date`, `ai_reasoning`, `created_at`, `updated_at`.

### 2.2 Task status lifecycle

```
pending_review → confirmed → scheduled → in_progress → done
                     ↑           ↑
                     └───────────┤ (defer: re-enters as confirmed or scheduled)
                                 ↓
                              skipped
```

| Status | Meaning |
|--------|---------|
| `pending_review` | AI-generated suggestion, awaiting approval in bell |
| `confirmed` | Approved, lives in backlog (no scheduled date) |
| `scheduled` | Assigned to a specific day |
| `in_progress` | User started working on it |
| `done` | Completed |
| `skipped` | User chose not to do it — logs reason |

**Deferral** is not a resting status. When a user defers a task, a `task_event` is logged (from_status → `deferred`, reason, original date in metadata), `deferred_count` is incremented, and the task immediately transitions to `confirmed` (no new date provided) or `scheduled` (new date provided). The task never stays in `deferred` — it's a recorded transition, not a state.

### 2.3 New table: `task_events`

Audit trail for every status transition.

| Column | Type | Purpose |
|--------|------|---------|
| `id` | string(36), PK | UUID |
| `task_id` | FK → tasks.id | Which task |
| `user_id` | FK → users.id | Data scoping |
| `from_status` | string(50) | Previous status |
| `to_status` | string(50) | New status |
| `reason` | text, nullable | Why (especially for deferrals and skips) |
| `metadata` | JSON, nullable | Extra context (e.g., `{"original_date": "2026-05-06"}` for deferrals) |
| `created_at` | datetime | When the transition happened |

Phase 5 will mine this table for AI feedback loop (deferral patterns, completion rates, timing preferences).

### 2.4 Goal status change

Existing `goals.status` values: `active | completed`.

Add: `inactive`.

| Status | Meaning |
|--------|---------|
| `active` | User is working on this. AI generates tasks for it. |
| `inactive` | Parked. Visible on Goals page but no AI task generation. |
| `completed` | Done. |

AI nudges (via bell suggestions) when:
- An active goal completes → suggest activating an inactive goal
- An active goal stalls (no progress entries in 2+ weeks) → nudge: "Keep active or park it?"

## 3. Backend Services & Endpoints

### 3.1 Task service enhancements (`domains/tasks/service.py`)

New functions added to existing service:

| Function | Purpose |
|----------|---------|
| `schedule_task(task, date, time?)` | Set `scheduled_date`/`scheduled_time`, transition to `scheduled`, log event |
| `complete_task(task)` | Set `done`, record `completed_at`, log event |
| `skip_task(task, reason?)` | Set `skipped`, log event with reason |
| `defer_task(task, new_date?, reason?)` | Increment `deferred_count`, log event with reason + original date in metadata, transition to `confirmed` or `scheduled` |
| `start_task(task)` | Transition `scheduled` → `in_progress`, log event |
| `list_tasks_for_week(user_id, week_start)` | Tasks grouped by `scheduled_date` for 7 days |
| `list_backlog(user_id)` | All `confirmed` tasks + overdue scheduled tasks |

### 3.2 Task events service (`domains/tasks/events_service.py`)

New file, owns the `task_events` table:

| Function | Purpose |
|----------|---------|
| `log_event(task_id, user_id, from, to, reason?, metadata?)` | Called by task service on every status transition |
| `list_events_for_task(task_id)` | Full history for task detail modal |
| `get_deferral_stats(user_id)` | Aggregate stats — Phase 5 will use this |

### 3.3 Natural language task parsing (`ai/task_parser.py`)

New file in the AI layer. Takes raw user input, returns a parsed task preview.

Input: `"call amma tomorrow evening ~15min"`

Output:
```json
{
  "title": "Call amma",
  "due_date": "2026-05-07",
  "scheduled_date": "2026-05-07",
  "scheduled_time": "18:00",
  "estimated_minutes": 15,
  "effort_level": "light",
  "effort_category": "social",
  "priority": 3,
  "goal_id": null,
  "ai_reasoning": "Parsed time from 'tomorrow evening', duration from '~15min'"
}
```

- Uses existing LiteLLMClient + Pydantic response model
- Receives active goals as context for auto-linking
- Time estimate heuristics: keyword matching ("call" → 15m, "research" → 60m, "draft" → 45m) — AI refines from context

### 3.4 Goal → task decomposition (`ai/goal_decomposer.py`)

New file in the AI layer. Looks at active goals and generates concrete task suggestions.

| Input | Source |
|-------|--------|
| Active goals | `goals` table where `status = 'active'` |
| Existing tasks per goal | `tasks` table where `goal_id` matches (to avoid duplicates) |
| Recent goal progress | `goal_progress` entries from last 2 weeks |

Output: list of `ExtractedItem` objects (same shape as journal extraction) → created as suggestions in the bell.

Trigger: runs during weekly summary generation (piggybacked on existing endpoint). Same trigger, two outputs: narrative summary + task suggestions.

### 3.5 AI week arrangement (`ai/week_arranger.py`)

New file in the AI layer. Proposes how to distribute backlog tasks across a week.

| Input | Source |
|-------|--------|
| Backlog tasks | `confirmed` tasks + overdue |
| Already scheduled | Tasks with `scheduled_date` in target week |
| Task metadata | Priority, effort_level, effort_category, estimated_minutes, due_date |

Output:
```json
{
  "arrangements": [
    {
      "task_id": "abc-123",
      "suggested_date": "2026-05-06",
      "suggested_time": null,
      "reasoning": "Due tomorrow, high priority"
    },
    {
      "task_id": "def-456",
      "suggested_date": "2026-05-07",
      "suggested_time": null,
      "reasoning": "You tend to have energy for deep work mid-week"
    }
  ]
}
```

Scheduling heuristics (baked into the LLM prompt — Phase 5 adds learned user preferences):
- Due-date tasks scheduled before their deadline
- High-priority tasks earlier in the week
- Spread effort categories across days (don't cluster all `admin` or `deep_work` on one day)
- Respect estimated_minutes — don't overload a day beyond ~6 hrs of task time
- Leave Sat/Sun lighter unless the user has weekend tasks

Trigger: on-demand, called when user clicks "Arrange my week" on the Tasks page.

### 3.6 Extraction pipeline enhancement

Extend `ai/schemas.py` `ExtractedTask`:

```python
class ExtractedTask(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None      # light/medium/heavy
    effort_category: str | None = None   # deep_work/errand/admin/creative/social/exercise
    ai_reasoning: str | None = None
```

Update extraction prompt to infer these fields from journal text. Update `_materialize_task` in suggestions service to map new fields into the task record.

### 3.7 Goal nudge suggestions

New suggestion type: `goal_nudge`.

Generated during weekly summary when:
1. An active goal was completed this week → "You finished '{goal}' — want to activate '{inactive_goal}'?"
2. An active goal has no progress entries in 2+ weeks → "Haven't seen activity on '{goal}' lately. Keep it active or park it?"

Actions in bell:
- Completion nudge: "Activate {goal}" / "Dismiss"
- Stall nudge: "Deactivate {goal}" / "Keep active" / "Dismiss"

Materialization: sets `goals.status` to `active` or `inactive` accordingly.

### 3.8 New endpoints

Task router (`/api/tasks`):

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/tasks/week?date=YYYY-MM-DD` | Tasks for the week containing that date, grouped by scheduled_date |
| `GET` | `/api/tasks/backlog` | All confirmed + overdue tasks |
| `POST` | `/api/tasks/parse` | Natural language → parsed preview (no save) |
| `POST` | `/api/tasks/{id}/complete` | Mark done |
| `POST` | `/api/tasks/{id}/skip` | Mark skipped, optional `reason` in body |
| `POST` | `/api/tasks/{id}/defer` | Defer with optional `new_date` + `reason` |
| `POST` | `/api/tasks/{id}/start` | Mark in_progress |
| `PATCH` | `/api/tasks/{id}/schedule` | Set scheduled_date + optional scheduled_time |
| `GET` | `/api/tasks/{id}/events` | Task event history |
| `POST` | `/api/tasks/arrange-week?date=YYYY-MM-DD` | AI arranges backlog into the target week, returns proposed arrangement |

Goal router addition:

| Method | Path | Purpose |
|--------|------|---------|
| `PATCH` | `/api/goals/{id}/status` | Set active / inactive / completed |

## 4. Frontend — Tasks Page

### 4.1 Route & Navigation

- New page: `/tasks`
- Mounted under **Plan** verb in top nav
- Plan dropdown: `Tasks` (default destination for Phase 3)
- Later additions: `Planner` (Daily Planner, Phase 3 separate spec)

### 4.2 Page Layout

```
┌────────────────────────────────────────────────────┬────────────────┐
│ Top nav                                     Plan ▾ │             🔔 │
├────────────────────────────────────────────────────┼────────────────┤
│                                                    │                │
│  This Week              [Arrange my week] [+ Add]  │  BACKLOG       │
│  May 5 – May 11, 2026                             │  12 unscheduled│
│                                                    │  2 overdue     │
│  Mon  Tue  Wed  Thu  Fri  Sat  Sun                 │  [View all →]  │
│   5    6    7    8    9   10   11                  │                │
│  ●●● ●◉●○  ●○   ●                                 │  TASK PATTERNS │
│                                                    │  More tasks    │
│  TUESDAY, MAY 6 — TODAY              4 tasks       │  done Mon–Wed  │
│                                                    │                │
│  ○ Pay rent — due tomorrow        P1  by EOD       │  GOAL MOMENTUM │
│  ○ Call amma                      P3  evening      │  Ship MVP: 4/7 │
│  ◌ Research music teachers    ↳Learn music  ~60m   │  Run 5k: 2 runs│
│    "Haven't worked on this in 2 weeks"             │  Learn music:  │
│  ● Review PR for auth refactor    P2  ✓ done       │  no activity   │
│  + Add a task for today                            │                │
│                                                    │  ⚙ Manage      │
│  WEDNESDAY, MAY 7                    2 tasks       │                │
│  ...                                               │                │
│                                                    │                │
└────────────────────────────────────────────────────┴────────────────┘
```

### 4.3 Task Card Anatomy

| Element | Style | Notes |
|---------|-------|-------|
| Checkbox | Circle, 18px | Empty → filled gold on done |
| Title | `body.sans` 13px | Clickable → opens detail modal |
| Priority chip | `P1`–`P5` | Red for P4-5. Hidden for P3 (it's the default) |
| Goal link | Gold chip `↳ Goal name` | Only if linked |
| Effort chips | Muted chips `heavy · deep_work` | Visible but receding, correctable on tap |
| Time estimate | Muted text `~30m` | Right-aligned |
| AI reasoning | Italic dim text below title | Only on AI-suggested tasks |
| Source badge | `from journal` / `from telegram` / `jarvis suggested` | Micro chip |

Card variants:
- **High-priority (P4-5)**: left border 3px `accent.red`
- **AI-suggested (ghost)**: left border 3px `accent.gold`, dashed outline, slightly transparent. Shows "Accept ✓" and "Dismiss ✕" actions. Appears after "Arrange my week."
- **Done**: checkbox filled gold with ✓, title strikethrough, dimmed opacity

### 4.4 Week Strip

- 7 day tabs, Mon–Sun
- Today highlighted with gold underline
- Task density dots per day:
  - Gold filled = task exists
  - Red filled = high-priority task
  - Gold hollow = ghost/suggested task (from "Arrange my week")
- Clicking a day scrolls to that day's section

### 4.5 "Arrange My Week" Flow

- Button in page header: "Arrange my week"
- Calls `POST /api/tasks/arrange-week`
- Response: list of task→day assignments with reasoning
- Ghost cards appear in each day's section (gold border, dashed outline, transparent)
- Each ghost card shows AI reasoning in italic: "Due tomorrow, high priority"
- Per-card actions: "Accept ✓" (schedules the task) / "Dismiss ✕" (returns to backlog)
- Batch action: "Accept all" button at top of first day section
- Ghost cards animate into solid cards on accept (120ms ease-out, border becomes solid)

### 4.6 Inline Task Creation

- "+ Add a task" at bottom of each day section, "+ Add" button in header for general creation
- Click → expands to text input (Inter 13px)
- Type naturally: "call dentist Thursday ~30m"
- On Enter → calls `POST /api/tasks/parse` → shows preview card below input
- Preview card: parsed title, due date, estimate, effort level, effort category, goal link — all editable inline
- "Confirm" → creates the task, schedules for that day
- Escape → cancels

### 4.7 Companion Rail on Tasks Page

Same 260px companion rail as all other pages (now resizable, see §5). Widgets:

**`task_backlog_peek` widget (compact mode — default):**
```
BACKLOG
12 unscheduled · 2 overdue
Oldest: "Renew gym membership" (5 days)
[View all →]
```

**Click "View all →"** → backlog **expands to fill the entire rail**. All widgets replaced by:
- Header: "Backlog" + close button (✕)
- Filters: All | By goal | High priority | Overdue
- Scrollable task list grouped: Overdue → Unscheduled → Done this week
- Each task: title, chips, "Drag to schedule →" hint on hover
- Drag task from expanded backlog onto a day section header (e.g., "TUESDAY, MAY 6") to schedule it for that day. Task snaps to the bottom of that day's list. Time slot is unset (user can set via detail modal).

**Click ✕ or press Escape** → backlog collapses, widgets return.

**Other widgets on Tasks page:**

`task_patterns`:
```
TASK PATTERNS
You complete more tasks Mon–Wed.
Thursday tasks often get deferred.
3 tasks deferred more than twice.
```

Also shows: `goal_momentum`, `open_loops`.

### 4.8 Task Detail Modal

Click a task title (from week view, backlog, or ghost suggestion) → centered modal (480px wide, max 80vh).

Contents:
- **Title** — editable inline (click to edit)
- **Status** — current state + transition buttons:
  - `confirmed` → "Schedule" (date picker)
  - `scheduled` → "Start" / "Defer" / "Skip"
  - `in_progress` → "Complete" / "Defer" / "Skip"
  - Defer: shows date picker (optional — blank = back to backlog) + reason text field. On confirm, task moves to `scheduled` (with date) or `confirmed` (without date).
  - Skip: shows reason text field. Terminal — task won't appear in backlog or week view.
- **Fields** (all editable):
  - Priority (1–5 dropdown)
  - Effort level (light / medium / heavy — tap to change)
  - Effort category (dropdown — tap to change)
  - Time estimate (editable)
  - Due date (date picker)
  - Scheduled date (date picker)
  - Goal link (dropdown of active goals)
- **AI reasoning** — read-only italic text, shown if present
- **Source** — `from journal` / `from telegram` / `jarvis suggested`
- **Event history** — timeline of status changes with timestamps and reasons (scrollable if long)
- Close: ✕ button or click backdrop

### 4.9 Mobile (< 768px)

- Week strip: horizontally scrollable, today centered
- Task cards: stack full-width
- Backlog: tapping "View all →" opens full-screen sheet (slides up from bottom). Close returns to widgets.
- Task detail modal: full-screen sheet
- "Arrange my week": same flow, ghost cards render inline
- Drag-to-schedule replaced by: long-press task in backlog → "Schedule for..." → day picker

## 5. Design System Changes

### 5.1 Resizable Companion Rail

Applies to all pages, not just Tasks.

- Default width: 260px (unchanged)
- Drag left edge to resize: min 200px, max 400px
- Resize handle: subtle 4px hover zone on left edge, cursor changes to `col-resize`
- Width persisted per-user in settings (single value, all pages share it)
- Animation: none — direct tracking during drag, commit on mouseup
- Mobile (< 768px): rail stacks below content, no resize handle

### 5.2 New Suggestion Type: `goal_nudge`

Added to the bell dropdown card types:

- Label: `GOAL` (micro uppercase chip)
- Body: "You finished 'Ship Jarvis MVP' — want to activate 'Learn driving'?"
- Actions: context-dependent ("Activate" / "Deactivate" / "Keep active" / "Dismiss")
- Materialization: sets `goals.status` accordingly

## 6. Goals Page Changes

### 6.1 Active / Inactive Sections

Goals page now shows two sections:

**Active goals** — full cards, same as today. These are the goals AI generates tasks for.

**Inactive goals** — compact collapsed list below a subtle divider:
```
INACTIVE
Learn driving · Learn music · Read 12 books
```

Each goal card gets a status menu (three-dot icon):
- Active goal: "Deactivate" / "Mark complete"
- Inactive goal: "Activate" / "Mark complete"

Activation animates the goal from the compact list into a full card in the Active section (160ms ease-out slide).

### 6.2 Goal Detail Enhancement

When viewing a goal detail (clicked from card), add:
- **Linked tasks** section — list of tasks with `goal_id` matching this goal (active + completed)
- "AI-generated" badge on tasks that came from goal → task decomposition
- Task status chips visible (confirmed / scheduled / done / skipped)

### 6.3 Goal Router Addition

| Method | Path | Purpose |
|--------|------|---------|
| `PATCH` | `/api/goals/{id}/status` | Set active / inactive / completed |

## 7. Testing Strategy

### 7.1 Backend

- **Task lifecycle tests**: create → schedule → start → complete; create → schedule → defer → reschedule → done; create → skip. Verify task_events are logged correctly at each transition.
- **Task events tests**: verify event creation, deferral stats aggregation.
- **Natural language parsing tests**: variety of inputs ("call amma tomorrow", "research music ~2hr", "buy groceries") → verify parsed output.
- **Goal decomposition tests**: mock LLM, verify suggestions created with correct types and goal links.
- **Week arrangement tests**: given a set of backlog tasks with priorities/efforts, verify reasonable distribution.
- **Extraction pipeline tests**: verify new fields (estimated_minutes, effort_level, effort_category) flow through triage → extraction → suggestion → materialization.
- **Goal nudge tests**: completed goal triggers activation nudge; stale goal triggers park nudge.
- **Goal status endpoint tests**: active ↔ inactive ↔ completed transitions.

### 7.2 Frontend

- **Tasks page rendering**: week strip, day sections, task cards with all chip variants.
- **"Arrange my week" flow**: ghost cards appear, accept/dismiss individual, accept all.
- **Inline task creation**: natural language input → preview → confirm.
- **Backlog**: expand/collapse in rail, filter, drag to schedule.
- **Task detail modal**: open, edit fields, status transitions, event history display.
- **Goals page**: active/inactive sections, status toggle, goal detail with linked tasks.
- **Resizable rail**: drag to resize, persisted width.

## 8. Migration

One Alembic migration:

1. Add columns to `tasks`: `estimated_minutes`, `effort_level`, `effort_category`, `scheduled_date`, `scheduled_time`, `completed_at`, `deferred_count`
2. Create `task_events` table
3. Add `inactive` to `goals.status` (no schema change needed — it's a free string column, but update any CHECK constraints if they exist)

## 9. Phase 5 Data Collection Summary

Phase 3 collects this data for Phase 5's intelligence features:

| Data | Table | Phase 5 Use |
|------|-------|-------------|
| Task outcomes (done/skipped/deferred) | `tasks.status` | AI feedback loop — which suggestions succeed |
| Deferral count + reasons | `tasks.deferred_count`, `task_events.reason` | Scheduling intelligence — what gets pushed and why |
| Status transition history | `task_events` | Pattern mining — completion times, deferral patterns by day/effort |
| Effort corrections | `tasks.effort_level/category` (user overrides AI) | User memory — learn what "hard" means for this person |
| Time estimate corrections | `tasks.estimated_minutes` (user overrides AI) | Time estimation model per user |
| Suggestion acceptance rates | `suggestions.status` (approved vs dismissed) | Goal decomposition quality — which task suggestions land |
| Goal activation patterns | `goals.status` transitions | Goal pacing — how many active goals the user can sustain |
