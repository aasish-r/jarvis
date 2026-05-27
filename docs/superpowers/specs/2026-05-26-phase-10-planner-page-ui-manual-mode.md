# Phase 10: Planner Page UI (Manual Mode)

**Status:** ARCHIVED — completed 2026-05-26
**Milestone:** v2.0a Daily Planner — Planning Layer
**Requirements:** PLAN-01, PLAN-02, PLAN-03, PLAN-04, PLAN-05, PLAN-06, PLAN-07, PLAN-08, PLAN-10, GUIDE-05
**Plans:**
- [Plan 01](../plans/2026-05-26-phase-10-planner-page-ui-manual-mode-p01.md)
- [Plan 02](../plans/2026-05-26-phase-10-planner-page-ui-manual-mode-p02.md)
- [Plan 03](../plans/2026-05-26-phase-10-planner-page-ui-manual-mode-p03.md)
- [Plan 04](../plans/2026-05-26-phase-10-planner-page-ui-manual-mode-p04.md)
- [Plan 05](../plans/2026-05-26-phase-10-planner-page-ui-manual-mode-p05.md)
- [Plan 06](../plans/2026-05-26-phase-10-planner-page-ui-manual-mode-p06.md)

> **Migrated from `.planning/milestones/v2.0a-phases/10-planner-page-ui-manual-mode/`** — original GSD artifacts merged below.

## Goal

User can open a Planner page that shows their day on a time axis with GCal as read-only constraints, drag tasks to schedule them, and see Guidelines progress inline.

## Success Criteria

1. User can open a Planner page that shows today's time axis (00:00-24:00, configurable view range) with day-strip navigation to past or future days.
2. User can drag an unscheduled task from a side panel onto a time slot (creates a `time_block`), resize a `time_block` by dragging its edge, move it to a new time slot, or delete it (returns the task to the unscheduled side panel without deleting the task).
3. Planner page renders Google Calendar events as read-only blocks visually distinct from scheduled task blocks when GCal is connected.
4. Planner page surfaces Guidelines inline — current daily progress against time budgets ("focus: 2.3h / 4h target") and rule violations ("3pm meeting violates 'no meetings after 2pm Friday'").
5. When the planner page is empty, it shows three explicit empty states with CTAs: "Connect Google Calendar", "Schedule a task", and "Set up Guidelines" — never a sad blank grid.
6. Planner UI is verified against paper.design tokens via Paper MCP, with mockups for the three empty states reviewed before code lands.

## Context & Decisions

# Phase 10: Planner Page UI (Manual Mode) - Context

**Gathered:** 2026-05-25
**Status:** Ready for planning

<domain>
## Phase Boundary

Build the Planner page — a day-view with a vertical time grid where the user can drag unscheduled tasks from the right companion rail onto time slots, see Google Calendar events as read-only overlay blocks, and track Guidelines progress inline. Three explicit empty states ensure a new user never sees a dead blank grid.

**In scope:**
- New `Planner.tsx` page with time-axis grid (vertical, scrollable)
- `useDayPlan(date)` React Query hook consuming `GET /api/planner/day?date=YYYY-MM-DD`
- Day-strip navigation (reuses `DateStrip` pattern) for past/future days
- Drag-to-schedule from companion rail onto the grid (creates `time_block` via `POST /api/planner/slots`)
- Block resize (drag bottom edge to change `ends_at` via `PATCH /api/planner/slots/:id`)
- Block move (drag entire block to new time via `PATCH /api/planner/slots/:id`)
- Block delete (returns task to unscheduled list via `DELETE /api/planner/slots/:id`)
- GCal event overlay (read-only, visually distinct)
- Guidelines progress rendering in the companion rail
- Three empty states with CTAs (Connect GCal / Schedule a task / Set up Guidelines)
- Paper.design token conformance (Paper MCP verification before code lands)

**Out of scope (explicitly):**
- AI day planner / "Plan my day" button / proposal UI (Phase 11)
- Telegram replan (Phase 12)
- Slot lifecycle hooks (start/end notifications) — v2.0b
- Recurring task slot expansion (v2.1)
- Weekly summary view of planner data (v2.0b)

</domain>

<decisions>
## Implementation Decisions

### Time grid layout
- **D-01:** **Visible hour range defaults to 8am–10pm (working hours).** 14-hour window reduces visual noise from empty pre-dawn hours. User can scroll to see earlier/later. No dynamic auto-detection in v2.0a — keep it simple.
- **D-02:** **30-minute snap intervals.** Grid lines at every :00 and :30. Blocks snap to 30-min positions on drop, resize, and move. Clean visual density (2 rows per hour = 28 rows visible). Sufficient precision for task scheduling.
- **D-03:** **Page width deferred to sketch.** The planner may need wider-than-640px layout (time grid + companion rail), but final layout proportions will be decided via visual mockup before implementation.

### Companion rail as task source
- **D-04:** **Unscheduled tasks live in the right companion rail** — the existing `CompanionRail` + `JarvisTasksRail` surface, which already adapts per page via `pageId`. On the Planner page, the rail shows unscheduled tasks as draggable chips. This naturally transitions to AI-suggested tasks in Phase 11 (same rail, same chips, gold accent for suggestions). No separate left panel.
- **D-05:** **Task ordering: due-date urgency first, priority as tiebreaker.** Overdue tasks at top (with red accent, matching `DraggableTaskChip` overdue styling), then due-today, then due-this-week, then no-due-date. Priority sorts within each urgency tier. Mirrors the `compute_day` unscheduled_tasks ordering (priority ASC, due_date ASC NULLS LAST) but with urgency tiers overlaid.
- **D-06:** **Slot delete animates task back to rail** (~200ms fly-back animation). Provides spatial feedback about where the task went. Matches the drag-in animation direction.

### Drag interactions
- **D-07:** **Drop target = highlighted time-slot row.** When dragging over the grid, the 30-min row under the cursor highlights with subtle accent tint. Dropping places the block starting at that slot. Simple, intuitive, matches calendar-app conventions.
- **D-08:** **Drag uses existing `@dnd-kit/core`** already installed (Phase 6). `DraggableTaskChip` already has `useDraggable` wired up. Grid cells act as `useDroppable` targets. `AppShell`'s existing `DndContext` wraps the entire app — planner's grid cells register as drop targets within it.
- **D-09:** **Default block duration on drop = task's `estimated_minutes`** (from `compute_day.unscheduled_tasks[i].estimated_minutes`). If null/0, default to 30 minutes. User can immediately resize after drop.

### GCal overlay
- **D-10:** **GCal events render as visually distinct read-only blocks.** Different background color (muted/gray tint vs the warm-cream task blocks). No drag handles, no resize. Shows event title + time. All-day events render as a strip above the grid (not in the time columns).
- **D-11:** **GCal reauth state uses existing `GCalReauthBanner.tsx`** — already built in Phase 8. If `reauth_required`, banner replaces the GCal overlay area with reconnect CTA.

### Guidelines + empty states
- **D-12:** **Guidelines progress renders in the companion rail** (same right rail as unscheduled tasks, below the task list). Progress bars + rule violation alerts in a dedicated card section. Deferred to sketch for exact visual treatment.
- **D-13:** **Single smart empty state with 3-item checklist.** One centered card with checkmark/x items: GCal connected, Tasks scheduled, Guidelines set up. Each unchecked item has its CTA button. Once all satisfied, card disappears and planner renders normally. Visual specifics deferred to sketch.

### Jarvis companion rail consistency
- **D-14:** **The right companion rail remains present on the Planner page** — same as every other page in the app. The `AppShell` already renders `<CompanionRail />` unconditionally via `<Outlet />`. On the planner page, the rail content adapts (shows unscheduled tasks + guidelines progress) but the rail shell stays consistent.

### Claude's Discretion
- Exact pixel widths / proportions of time grid vs rail — decide during sketch/implementation based on what looks good with paper.design tokens.
- Whether to use CSS Grid or Flexbox for the time-axis layout — implementer's choice based on resize/snap ergonomics.
- `useDayPlan` hook internals (polling interval, stale time, optimistic updates on slot CRUD) — follow existing React Query patterns from `useBoardTasks` / `useWeekTasks`.
- Current-time marker styling (red line? gold line? pulsing dot?) — implementer's choice, verify with paper.design.
- Whether all-day GCal events render as a banner row or a separate header section above the grid.
- TypeScript type definitions for `DayPlan` response — hand-mirror from the backend Pydantic model or auto-generate.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 10: Planner Page UI (Manual Mode)" — goal, success criteria (6 items), depends on Phases 6/9
- `.planning/REQUIREMENTS.md` §"Daily Planner — Manual Mode" — PLAN-01 through PLAN-08, PLAN-10, GUIDE-05 (10 requirements total)
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — three empty states mandate (PITFALLS #6), paper.design verification, `time_blocks` is NEW table

### Phase 9 context (the backend contract this phase consumes)
- `.planning/phases/09-planner-models-compute-day-boundary/09-CONTEXT.md` — THE critical upstream dependency. Defines:
  - `DayPlan` shape (D-02): `{date, scheduled_blocks, gcal_events, unscheduled_tasks, guidelines}`
  - `TimeBlockOut` schema (D-03): `{id, starts_at, ends_at, block_type, source, status, effort_category, notes, tasks[]}`
  - `TaskSummaryOut` schema (D-03): `{id, title, priority, effort_category, goal_id, estimated_minutes, completed_at}`
  - `GuidelineProgressOut` schema (D-18): per-guideline progress with `time_budget` and `rule_violations`
  - Slot CRUD endpoints (D-28): POST/PATCH/DELETE at `/api/planner/slots`
  - Unscheduled tasks filter (D-04): `scheduled_date IS NULL, status IN (pending_review, confirmed), completed_at IS NULL`

### Prior phase context (UI patterns)
- `.planning/phases/07-guidelines-domain/07-CONTEXT.md` — `effort_category` vocabulary, card styling patterns, `dow_mask` format
- `frontend/src/components/DraggableTaskChip.tsx` — existing drag-enabled task chip with `@dnd-kit/core` (reuse directly)
- `frontend/src/components/AppShell.tsx` — DndContext wrapper, CompanionRail rendering, page-adaptive rail
- `frontend/src/components/CompanionRail.tsx` — right rail implementation, `pageId`-based content switching
- `frontend/src/components/JarvisTasksRail.tsx` — existing task rail (potential base for planner-page task source)
- `frontend/src/components/DateStrip.tsx` — day navigation strip (reuse for planner day-strip)
- `frontend/src/components/GCalReauthBanner.tsx` — reauth reconnect CTA (reuse on planner page)

### Design system
- Paper.design tokens (via Paper MCP) — MUST be consulted before coding; mockups for empty states + full state reviewed first
- Sketch findings skill (`sketch-findings-jarvis`) — validated CSS tokens, card patterns, warm-cream palette

### Conventions
- `CLAUDE.md` (root) — domain isolation, `user_id` scoping, paper.design rule
- `frontend/CLAUDE.md` — functional components, hooks, Tailwind only, strict TypeScript
- `.planning/codebase/CONVENTIONS.md` §"Function Design" — async patterns, hook patterns

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`DraggableTaskChip`** — fully wired `@dnd-kit/core` draggable with priority/effort/overdue display. Reuse as-is for planner rail chips. Already handles `isDragging` opacity and click vs drag differentiation.
- **`AppShell` DndContext** — already wraps the entire app in a `DndContext` with `PointerSensor`. Planner grid just needs to register `useDroppable` targets within this existing context.
- **`DateStrip`** — day navigation component accepting `entryDates`, `selectedDate`, `onChange`. Adapt for planner (may need different date-availability source — all dates are navigable, not just dates-with-entries).
- **`CompanionRail` + `JarvisTasksRail`** — right rail with page-adaptive content. `PATH_TO_PAGE` map needs a `/planner` entry. The rail already renders draggable task chips.
- **`GCalReauthBanner`** — reconnect banner for expired GCal tokens. Drop into planner page when `reauth_required`.
- **`useWeekTasks` / `useBoardTasks` hooks** — React Query patterns for task fetching. Mirror for `useDayPlan`.
- **CSS tokens in `index.css`** — `--color-bg-page`, `--color-bg-card`, `--color-border-default`, `--color-bg-chip`, accent-gold, accent-red. All validated in prior phases.

### Established Patterns
- **Single read-boundary** — UI calls one endpoint (`GET /api/planner/day`) and destructures the response. Never call slot CRUD for reads.
- **Optimistic mutations** — Phase 6's board uses `useMutation` + `queryClient.setQueryData` for instant UI feedback on drag-end. Planner slot CRUD should follow the same pattern.
- **DndContext at AppShell level** — means planner doesn't create its own context. It registers droppables and handles `onDragEnd` within the existing shell context.
- **`pageId` content switching** — CompanionRail switches content based on current route. Add `"/planner": "planner"` to both `PATH_TO_PAGE` maps (AppShell + CompanionRail).
- **Paper.design verification** — Phase 6 (Plan 03) and Phase 7 (Plan 03) both ran token audits as final plans. Phase 10 should do the same.

### Integration Points
- **`GET /api/planner/day?date=YYYY-MM-DD`** → `DayPlan` response (Phase 9 backend). Single read source.
- **`POST /api/planner/slots`** → create slot on drop (body: `{starts_at, ends_at, block_type:'task', task_ids:[id], effort_category, source:'manual'}`).
- **`PATCH /api/planner/slots/:id`** → update slot on resize/move (body: `{starts_at?, ends_at?}`).
- **`DELETE /api/planner/slots/:id`** → cancel slot (soft-delete, task returns to unscheduled list).
- **`AppShell.tsx`** — add `/planner` to `PATH_TO_PAGE`, register planner-specific `onDragEnd` handler.
- **`App.tsx`** — add `/planner` route pointing to `Planner.tsx` page.
- **`TopNav.tsx`** — add "Planner" nav link.

</code_context>

<specifics>
## Specific Ideas

- **"I want the right Jarvis rail experience to be present throughout the app"** — the companion rail stays on planner; unscheduled tasks + guidelines progress render inside the rail, not a separate panel. Consistent app-wide experience. Same rail that will later show AI suggestions (Phase 11) and task recommendations.
- **"Consistent with AI suggesting tasks to be scheduled?"** — confirms Phase 11's AI suggestions should appear in the same rail as unscheduled tasks (gold-accent chips with reasoning, already supported by `DraggableTaskChip`'s `suggestedTime`/`reasoning` props). Phase 10 lands the manual surface; Phase 11 adds AI chips alongside.
- **Due-date urgency then priority** — overdue tasks get the red left-border treatment (already in `DraggableTaskChip`), making them visually urgent at the top of the rail.
- **Fly-back animation on slot delete** — provides spatial continuity. User sees the task "return home" to the rail. ~200ms transition.
- **Highlighted row on drop** — simple gold tint on the target 30-min slot. No ghost preview block. Matches the existing `isDragging` opacity pattern.

</specifics>

<deferred>
## Deferred Ideas

**Within v2.0a (Phases 11/12 to handle):**
- Phase 11: AI "Plan my day" button + proposal UI on the planner page
- Phase 11: AI suggestion chips in the companion rail (gold-accent, with reasoning)
- Phase 11: Visual diff overlay (proposed vs current state)
- Phase 12: Telegram replan actions that mutate slots shown on the planner

**Deferred to sketch phase:**
- Exact page width / proportions (full-width vs constrained)
- Guidelines progress visual treatment in the rail (progress bars vs compact pills)
- Empty state card visual design (layout, CTA button styling)
- Current-time marker style

**Deferred to v2.0b:**
- Slot start/end notifications
- Weekly summary view consuming planner data
- Slot lifecycle states beyond `planned`/`cancelled`

**Deferred indefinitely:**
- Cross-day overnight slot rendering (physically possible in DB, not rendered in day grid)

</deferred>

---

*Phase: 10-Planner Page UI (Manual Mode)*
*Context gathered: 2026-05-25*

## UI Specification

---
phase: 10
slug: planner-page-ui-manual-mode
status: draft
shadcn_initialized: false
preset: none
created: 2026-05-26
---

# Phase 10 — UI Design Contract

> Visual and interaction contract for the Planner Page UI (Manual Mode). Generated by gsd-ui-researcher, verified by gsd-ui-checker.

---

## Design System

| Property | Value |
|----------|-------|
| Tool | none (Tailwind v4 @theme tokens) |
| Preset | not applicable |
| Component library | none (custom components) |
| Icon library | inline SVG / Unicode symbols (existing pattern) |
| Font | Inter (body/UI), Fraunces (page titles) |

---

## Spacing Scale

Declared values (must be multiples of 4):

| Token | Value | Usage |
|-------|-------|-------|
| xs | 4px | Grid block inset from edges, inline icon gaps |
| sm | 8px | Task chip internal padding, compact gaps |
| md | 12px | Rail section padding, time budget bar padding |
| lg | 16px | Default component spacing |
| xl | 24px | Page header padding |
| 2xl | 32px | Setup card internal padding (28px rounded to 32px) |
| 3xl | 48px | Time grid row height (48px) |

Exceptions:
- Grid row height: 48px (matches 3xl but semantically distinct — used as layout dimension not spacing)
- Left rail width: 240px (fixed)
- Right rail width: 260px (fixed)
- Hour label gutter: 52px (left inset for grid blocks past the time labels)
- Block right inset: 8px (gap from right grid edge)
- Setup card max-width: 400px

---

## Typography

| Role | Size | Weight | Line Height | Font |
|------|------|--------|-------------|------|
| Page title | 22px | 400 | 1.2 | Fraunces |
| Section header | 12px | 600 | 1.4 | Inter |
| Body / Task chip title | 11px | 500 | 1.4 | Inter |
| Time label (grid) | 11px | 400 | 1.0 | Inter |
| Block time | 10px | 400 | 1.2 | Inter |
| Metadata / badges | 9px | 400 | 1.0 | Inter |
| Dismiss link | 11px | 400 | 1.4 | Inter |

---

## Color

| Role | Token | Value | Usage |
|------|-------|-------|-------|
| Dominant (60%) | `--color-bg-page` | #faf7f2 | Page background, grid backdrop |
| Secondary (30%) | `--color-bg-rail` | #f6f2ea | Left rail, right rail backgrounds |
| Card surface | `--color-bg-card` | #ffffff | Task blocks, setup card, task chips |
| Accent (10%) | `--color-accent-gold` | #c89b63 | Drop target highlight, task block left-border, active step icon, resize handle hover, time budget OK fill, "Back to today" link |
| Destructive | `--color-accent-red` | #c25a3e | Overdue chip left-border, overdue label, time budget "over" fill, now-line |

### Block differentiation (critical)

| Property | Task Block | GCal Event |
|----------|-----------|------------|
| Background | `--color-bg-card` (#ffffff) | #f8f8f8 |
| Border | 1px `--color-accent-gold-pale` (#ece0cc) | 1px #e8e8e8 |
| Left border | 3px `--color-accent-gold` (#c89b63) | 3px #bdbdbd |
| Title weight | 500 | 400 |
| Title color | `--color-text-primary` (#2d2a26) | `--color-text-muted` (#6b655c) |
| Resize handle | Yes (bottom, gold on hover) | None |
| Cursor | pointer (moveable) | default (fixed) |

Accent reserved for:
- Task block left-border (gold = "yours")
- Drop target dashed outline and tint
- Active setup step icon ring
- Time budget progress bar (OK state)
- Resize handle on hover
- "Back to today" navigation link
- Suggested time text on task chips

---

## Layout Contract

### Three-column planner shell (unique to /planner)

```
[Left Rail 240px] | [Center Grid flex] | [Right Rail 260px]
```

- **Breaks standard AppShell pattern.** The `/planner` route renders its own shell variant instead of using the default `<main> + <CompanionRail>` layout.
- Full viewport width (no max-width constraint). Height: `calc(100vh - topnav-height)`.
- Both rails have `border-{l|r}: 1px solid var(--color-border-default)` and `background: var(--color-bg-rail)`.
- Center panel has `flex: 1; min-width: 0` and contains the day header + scrollable time grid.

### Left rail structure (top to bottom)

1. **Time budget bar** (12px padding, border-bottom subtle) — label "Xh Ym / Zh" + 4px progress bar
2. **Collapsible urgency sections** (scrollable overflow):
   - Overdue (red label, red left-border chips)
   - Due Today (gold label, gold left-border chips)
   - Upcoming (dim label, no accent border)
3. Section headers: chevron + label + total time + count badge

### Center panel structure

1. **Planner header** (sticky top) — DateStrip + day title + "Today" pill
2. **Time grid** (scrollable, auto-scroll to now-line minus 80px on load):
   - Hour labels at left edge (52px gutter)
   - Solid lines at :00, dashed lines at :30
   - 48px row height per 30-minute slot
   - Red now-line (2px) + 10px red dot at left edge
   - Grid blocks positioned absolutely within the grid

### Right rail structure (top to bottom)

1. **"Jarvis's reasoning" title** — placeholder for Phase 11 AI reasoning
2. **Empty reasoning message** — "Once you schedule tasks, Jarvis will explain why this plan makes sense."
3. **Guidelines progress** (pinned to bottom via `margin-top: auto`):
   - Per-guideline progress bars (time budgets)
   - Rule violation alerts (check/cross icons)

---

## Interaction Contract

### Drag-to-schedule

| Aspect | Specification |
|--------|--------------|
| Library | @dnd-kit/core (existing, AppShell DndContext) |
| Drag source | Task chips in left rail (`useDraggable`) |
| Drop targets | 30-minute grid cells (`useDroppable`) |
| Drop highlight | `background: rgba(200, 155, 99, 0.1)` + `border: 2px dashed var(--color-accent-gold-pale)` + label "Drop here - 11:30-12:00" |
| Snap | 30-minute intervals |
| Default duration | `task.estimated_minutes` or 30 min fallback |
| DragOverlay | Existing rotated chip pattern from AppShell |
| Activation | PointerSensor with 6px distance threshold (existing) |

### Block resize

| Aspect | Specification |
|--------|--------------|
| Handle | Centered 20px bar at block bottom, 2px height |
| Handle resting | `var(--color-border-default)` (barely visible) |
| Handle hover | `var(--color-accent-gold)` (on block hover) |
| Cursor | `ns-resize` |
| Snap | 30-minute increments |
| Min duration | 30 minutes (one row) |
| API call | `PATCH /api/planner/slots/:id` with new `ends_at` |

### Block move

| Aspect | Specification |
|--------|--------------|
| Cursor | `pointer` on task blocks (not GCal) |
| Behavior | Drag entire block to new time slot |
| Snap | 30-minute intervals |
| API call | `PATCH /api/planner/slots/:id` with new `starts_at` + `ends_at` |

### Block delete (slot cancel)

| Aspect | Specification |
|--------|--------------|
| Trigger | Right-click context menu or delete icon on hover |
| Animation | 200ms fly-back to left rail position |
| Easing | `ease-out` |
| API call | `DELETE /api/planner/slots/:id` |
| Result | Task reappears in left rail unscheduled list |

### Block hover state

```css
.grid-block:hover { box-shadow: 0 4px 12px rgba(45, 42, 38, 0.08); transform: translateY(-1px); }
```

Transition: `all 0.15s ease`

### Day navigation

- Reuse `DateStrip` pattern with all dates navigable (not restricted to dates-with-entries)
- "Today" pill button for quick return
- Arrow keys for keyboard nav between days

---

## Copywriting Contract

| Element | Copy |
|---------|------|
| Page title | "Planner" (Fraunces 22px) |
| Primary CTA (setup step 2) | "Connect Google Calendar" |
| Primary CTA (setup step 3) | "Schedule your first task" |
| Primary CTA (setup step 4) | "Set up Guidelines" |
| Setup card heading | "Get started with your planner" |
| Setup step 1 label | "Create your account" (always pre-completed) |
| Setup step 2 label | "Connect Google Calendar" |
| Setup step 2 description | "See your events as read-only blocks" |
| Setup step 3 label | "Schedule your first task" |
| Setup step 3 description | "Drag a task from the left rail onto a time slot" |
| Setup step 4 label | "Set up guidelines" |
| Setup step 4 description | "Define time budgets and rules" |
| Setup dismiss link | "I'll set this up later -- show me the planner" |
| Left rail empty | "No tasks yet. Add some tasks and they'll appear here for scheduling." |
| Left rail empty CTA | "+ Add a task" |
| Right rail empty | "Once you schedule tasks, Jarvis will explain why this plan makes sense." |
| Drop target label | "Drop here - {time range}" (e.g., "Drop here - 11:30-12:00") |
| Time budget format | "{category}: {current}h / {target}h" (e.g., "focus: 2.3h / 4h") |
| Rule violation format | "{time} {event} violates '{rule_name}'" (e.g., "3pm meeting violates 'no meetings after 2pm Friday'") |
| GCal reauth | Existing `GCalReauthBanner.tsx` copy (Phase 8) |
| Error state (API failure) | "Couldn't load your plan. Check your connection and try again." |
| Error retry CTA | "Retry" |

---

## Empty State Contract

### Setup steps card (centered overlay on faded 25% opacity grid)

| Step | State logic | Icon | Styling |
|------|-------------|------|---------|
| 1. Create your account | Always done | White checkmark on gold circle (28px) | Title struck through, muted text |
| 2. Connect Google Calendar | Done if GCal connected | Number or checkmark | Active: gold border circle + CTA button visible |
| 3. Schedule your first task | Done if any time_block exists | Number or checkmark | Pending: disabled number circle, title only |
| 4. Set up guidelines | Done if any guideline exists | Number or checkmark | Pending: disabled number circle, title only |

### Dismiss behavior

- Footer link click: card fades with `opacity: 0; transform: scale(0.96) translateY(-8px)` over 300ms
- Persist dismissal in user settings (show_planner_setup: false)
- Completing all steps triggers same fade-out
- Never show again once dismissed or fully completed

### Setup card CSS

```css
.setup-card {
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-lg);
  padding: 28px 32px;
  max-width: 400px;
  width: 100%;
  box-shadow: 0 4px 12px rgba(45, 42, 38, 0.08);
}
```

### Step icon states

| State | Background | Color | Border |
|-------|-----------|-------|--------|
| Done | `--color-accent-gold` | white | none |
| Active | `--color-bg-chip` | `--color-accent-gold` | 1.5px `--color-accent-gold-pale` |
| Pending | `--color-bg-chip` | `--color-text-disabled` | none |

---

## Component Inventory

| Component | New/Reuse | Purpose |
|-----------|-----------|---------|
| `PlannerPage.tsx` | New | Route-level page, orchestrates layout |
| `PlannerShell.tsx` | New | Three-column flex container (replaces default AppShell main area) |
| `PlannerHeader.tsx` | New | Day title + DateStrip + Today pill |
| `TimeGrid.tsx` | New | Scrollable vertical time grid with hour labels + now-line |
| `TimeSlot.tsx` | New | Individual 30-min droppable row |
| `GridBlock.tsx` | New | Positioned block (task or GCal) on the grid |
| `ResizeHandle.tsx` | New | Bottom-edge resize bar on task blocks |
| `TaskRail.tsx` | New | Left rail: time budget + urgency sections |
| `UrgencySection.tsx` | New | Collapsible section with header + chip list |
| `TimeBudgetBar.tsx` | New | Compact progress bar with label |
| `ReasoningRail.tsx` | New | Right rail: reasoning placeholder + guidelines |
| `GuidelinesProgress.tsx` | New | Progress bars + rule checks in right rail |
| `PlannerSetupCard.tsx` | New | Centered onboarding overlay with steps |
| `DateStrip.tsx` | Reuse | Day navigation (adapt: all dates navigable) |
| `DraggableTaskChip.tsx` | Reuse | Drag-enabled task chip in left rail |
| `GCalReauthBanner.tsx` | Reuse | Reconnect CTA when GCal token expired |
| `AppShell.tsx` | Modify | Add `/planner` to PATH_TO_PAGE, conditional layout |

---

## Animation Contract

| Animation | Duration | Easing | Trigger |
|-----------|----------|--------|---------|
| Block hover lift | 150ms | ease | Mouse enter on grid block |
| Drop highlight appear | 120ms | ease-out | Drag over droppable slot |
| Fly-back on delete | 200ms | ease-out | Slot deletion |
| Setup card dismiss | 300ms | ease | Dismiss link click or all steps complete |
| Chip drag opacity | instant | — | Drag start (0.5 opacity) |
| Now-line pulse | — | — | Static (no animation, just red line) |

---

## Accessibility Contract

| Concern | Implementation |
|---------|---------------|
| Focus ring | 2px solid `--color-accent-gold`, 2px offset (existing global) |
| Keyboard drag | Arrow keys to move focus between slots; Enter to place block |
| Screen reader | `aria-label` on each time slot ("9:00 AM to 9:30 AM, empty" or "9:00 AM to 10:00 AM, Deep work task") |
| Role | Time grid: `role="grid"`; rows: `role="row"`; cells: `role="gridcell"` |
| Live region | `aria-live="polite"` on left rail task count for slot delete feedback |
| Color contrast | All text meets WCAG AA (4.5:1 minimum) against their backgrounds |
| Reduced motion | Respect `prefers-reduced-motion: reduce` — disable fly-back and hover lift |

---

## Registry Safety

| Registry | Blocks Used | Safety Gate |
|----------|-------------|-------------|
| No registries | N/A | N/A |

This phase uses no shadcn or third-party registries. All components are custom-built with Tailwind v4 utility classes and the existing @theme tokens.

---

## Checker Sign-Off

- [ ] Dimension 1 Copywriting: PASS
- [ ] Dimension 2 Visuals: PASS
- [ ] Dimension 3 Color: PASS
- [ ] Dimension 4 Typography: PASS
- [ ] Dimension 5 Spacing: PASS
- [ ] Dimension 6 Registry Safety: PASS

**Approval:** pending

## Patterns Reference

# Phase 10: Planner Page UI (Manual Mode) - Pattern Map

**Mapped:** 2026-05-26
**Files analyzed:** 17 new/modified files
**Analogs found:** 15 / 17

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `frontend/src/pages/Planner.tsx` | page | request-response + event-driven | `frontend/src/pages/Tasks.tsx` | exact |
| `frontend/src/components/PlannerShell.tsx` | component (layout) | rendering | `frontend/src/components/AppShell.tsx` | role-match |
| `frontend/src/components/PlannerHeader.tsx` | component | rendering | `frontend/src/components/DateStrip.tsx` | exact |
| `frontend/src/components/TimeGrid.tsx` | component | event-driven | `frontend/src/components/JarvisTasksRail.tsx` | partial (droppable zones) |
| `frontend/src/components/TimeSlot.tsx` | component | event-driven | `frontend/src/components/JarvisTasksRail.tsx` (line 49-54) | partial (useDroppable) |
| `frontend/src/components/GridBlock.tsx` | component | event-driven | `frontend/src/components/DraggableTaskChip.tsx` | role-match |
| `frontend/src/components/ResizeHandle.tsx` | component | event-driven | none (novel interaction) | none |
| `frontend/src/components/TaskRail.tsx` | component | rendering + event-driven | `frontend/src/components/JarvisTasksRail.tsx` | exact |
| `frontend/src/components/UrgencySection.tsx` | component | rendering | `frontend/src/components/JarvisTasksRail.tsx` (section structure) | role-match |
| `frontend/src/components/TimeBudgetBar.tsx` | component | rendering | none (novel widget) | none |
| `frontend/src/components/ReasoningRail.tsx` | component | rendering | `frontend/src/components/CompanionRail.tsx` | role-match |
| `frontend/src/components/GuidelinesProgress.tsx` | component | rendering | `frontend/src/pages/Guidelines.tsx` | partial |
| `frontend/src/components/PlannerSetupCard.tsx` | component | rendering | `frontend/src/pages/Guidelines.tsx` (empty state, lines 211-236) | role-match |
| `frontend/src/hooks/useDayPlan.ts` | hook | request-response | `frontend/src/hooks/useWeekTasks.ts` | exact |
| `frontend/src/hooks/usePlannerSlots.ts` | hook | CRUD (mutations) | `frontend/src/hooks/useScheduleTask.ts` | exact |
| `frontend/src/api/planner.ts` | API module | CRUD | `frontend/src/api/tasks.ts` | exact |
| `frontend/src/types/api.ts` | type definitions | N/A | existing file (extend) | N/A |

**Modified files:**

| File | Change | Analog for Pattern |
|------|--------|-------------------|
| `frontend/src/App.tsx` | Add `/planner` route | existing route pattern (line 49-58) |
| `frontend/src/components/AppShell.tsx` | Add `/planner` to PATH_TO_PAGE, conditional layout | existing PATH_TO_PAGE map (lines 20-28) |
| `frontend/src/components/TopNav.tsx` | Add "Planner" to VERBS nav | existing VERBS structure (lines 13-38) |
| `frontend/src/types/api.ts` | Add `"planner"` to PageId, add DayPlan types | existing type union (lines 212-220) |

---

## Pattern Assignments

### `frontend/src/pages/Planner.tsx` (page, request-response + event-driven)

**Analog:** `frontend/src/pages/Tasks.tsx`

**Imports pattern** (lines 1-17):
```typescript
import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
// ... domain-specific component imports
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { BoardTasks, Task } from "../types/api";
```

**DragEnd handler pattern** (lines 103-138):
```typescript
const handleDragEnd = useCallback(
  (event: DragEndEvent) => {
    const source = event.active.data.current as
      | Record<string, unknown>
      | undefined;
    const target = event.over?.data.current as
      | Record<string, unknown>
      | undefined;
    if (!source || !target) return;

    const zone = target.zone as string;
    const sourceType = source.type as string;
    const task = source.task as Task;

    if (zone === "day") {
      const date = target.date as string;
      if (sourceType === "backlog") {
        schedule({ task, date });
      }
      // ... more conditions
    } else if (zone === "backlog") {
      if (sourceType === "scheduled") {
        unschedule({ task });
      }
    }
  },
  [schedule, unschedule, reschedule, removeSuggestion],
);
```

**Store registration pattern** (lines 140-145):
```typescript
useEffect(() => {
  tasksPageStore.register({
    onDragEnd: handleDragEnd,
    openTaskDetail: setDetailTask,
  });
  return () => tasksPageStore.clear();
}, [handleDragEnd]);
```

**Page layout structure** (lines 148-150):
```typescript
return (
  <div className={isBoard ? "flex flex-col h-[calc(100vh-100px)]" : ""}>
    {/* ... content */}
  </div>
);
```

---

### `frontend/src/components/PlannerShell.tsx` (component, layout)

**Analog:** `frontend/src/components/AppShell.tsx` (lines 71-109)

**Three-column layout pattern** — adapt from AppShell's two-column:
```typescript
// AppShell current layout (to be conditionally replaced for /planner)
<div className="flex flex-col md:flex-row flex-1">
  <main className="flex-1 min-w-0 px-6 py-8 md:px-12 md:py-10">
    <Outlet />
  </main>
  <CompanionRail />
</div>
```

**PlannerShell should render:**
```
[Left Rail 240px] | [Center Grid flex-1 min-w-0] | [Right Rail 260px]
```

Using rail styling from `CompanionRail.tsx` (lines 61-63):
```typescript
<aside
  className={`shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col relative w-full`}
  style={{ maxWidth: `${railWidth}px` }}
>
```

---

### `frontend/src/components/PlannerHeader.tsx` (component, rendering)

**Analog:** `frontend/src/components/DateStrip.tsx`

**Day navigation pattern** (full file):
```typescript
interface Props {
  entryDates: Set<string>;
  selectedDate: string;
  onSelect: (date: string) => void;
}

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function getWeekDates(centerDate: string): string[] {
  const center = new Date(centerDate + "T12:00:00");
  const day = center.getDay();
  const monday = new Date(center);
  monday.setDate(center.getDate() - ((day + 6) % 7));
  const dates: string[] = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    dates.push(d.toISOString().slice(0, 10));
  }
  return dates;
}
```

**"Back to today" link pattern** (lines 141-148):
```typescript
{selectedDate !== today && (
  <button
    onClick={() => onSelect(today)}
    className="ml-auto text-[11px] text-accent-gold font-medium hover:underline"
  >
    &larr; Back to today
  </button>
)}
```

**Page title styling from `Guidelines.tsx`** (lines 113-114):
```typescript
<h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
  Guidelines
</h1>
```

---

### `frontend/src/components/TimeSlot.tsx` (component, event-driven)

**Analog:** `frontend/src/components/JarvisTasksRail.tsx` lines 49-54

**useDroppable registration pattern:**
```typescript
const { setNodeRef: setBacklogDropRef, isOver: isBacklogOver } = useDroppable({
  id: "rail-backlog",
  data: { zone: "backlog" },
});
```

**Drop indicator styling** (lines 300-304):
```typescript
{isBacklogOver && (
  <div className="border-2 border-dashed border-accent-gold rounded-md p-3 mb-3 text-center">
    <span className="text-[11px] text-accent-gold">
      Drop to unschedule
    </span>
  </div>
)}
```

For TimeSlot, adapt to:
```typescript
const { setNodeRef, isOver } = useDroppable({
  id: `slot-${time}`,
  data: { zone: "grid-slot", startsAt: time },
});
```

---

### `frontend/src/components/GridBlock.tsx` (component, event-driven)

**Analog:** `frontend/src/components/DraggableTaskChip.tsx`

**useDraggable pattern** (lines 26-30):
```typescript
const { attributes, listeners, setNodeRef, transform, isDragging } =
  useDraggable({
    id: dragId,
    data: dragData,
  });

const style = transform
  ? {
      transform: CSS.Translate.toString(transform),
      opacity: isDragging ? 0.5 : 1,
    }
  : undefined;
```

**Card styling conventions** (lines 48-54):
```typescript
className={`bg-bg-card border rounded cursor-grab active:cursor-grabbing transition-colors ${
  isSuggestion
    ? "border-accent-gold-pale border-l-2 border-l-accent-gold"
    : isOverdue
      ? "border-border-default border-l-2 border-l-accent-red"
      : "border-border-default"
} ${isDragging ? "opacity-50" : ""}`}
```

---

### `frontend/src/components/TaskRail.tsx` (component, rendering + event-driven)

**Analog:** `frontend/src/components/JarvisTasksRail.tsx`

**Rail structure** (lines 249-341 for idle state):
```typescript
return (
  <div className="flex flex-col h-full">
    <div className="px-6 py-5">
      <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
        Jarvis
      </div>
      <p className="text-[13px] text-text-muted">Planning your week</p>
    </div>

    <div className="flex-1 overflow-y-auto px-6" ref={setBacklogDropRef}>
      {/* Section header */}
      <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
        Backlog &middot; {backlog.length} tasks
      </div>

      {/* Empty state */}
      {backlog.length === 0 && (
        <p className="text-[11px] text-text-dim italic">
          Backlog is empty &mdash; add tasks to get started.
        </p>
      )}

      {/* Task chips */}
      <div className="space-y-1.5">
        {overdueTasks.map(({ task, overdueDays }) => (
          <DraggableTaskChip
            key={task.id}
            task={task}
            dragId={`backlog-${task.id}`}
            dragData={{ type: "backlog", task }}
            overdueDays={overdueDays}
            onClick={() => handleChipClick(task)}
          />
        ))}
      </div>
    </div>
  </div>
);
```

**Urgency tier grouping** (lines 56-76 for overdue logic):
```typescript
const overdueTasks = useMemo(() => {
  return backlog
    .filter(
      (t) =>
        t.status === "scheduled" &&
        t.scheduled_date &&
        t.scheduled_date < today,
    )
    .map((t) => ({
      task: t,
      overdueDays: Math.floor(
        (new Date().getTime() -
          new Date(t.scheduled_date + "T00:00:00").getTime()) /
          (1000 * 60 * 60 * 24),
      ),
    }));
}, [backlog, today]);
```

---

### `frontend/src/components/PlannerSetupCard.tsx` (component, rendering)

**Analog:** `frontend/src/pages/Guidelines.tsx` (lines 211-236)

**Empty state card pattern:**
```typescript
<div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
  <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
    Set up your Guidelines
  </h2>
  <p className="text-sm text-text-muted mb-5">
    Tell Jarvis your time budgets and scheduling rules so it can plan
    your days within them.
  </p>
  <div className="flex justify-center gap-3">
    <button
      type="button"
      onClick={() => openCreateModal("time_budget")}
      className="text-xs text-accent-gold hover:underline"
    >
      + Add a budget
    </button>
  </div>
</div>
```

**Also reference:** `GCalReauthBanner.tsx` for the CTA button styling:
```typescript
<button
  type="button"
  onClick={handleReconnect}
  className="flex-shrink-0 px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
>
  Reconnect
</button>
```

---

### `frontend/src/hooks/useDayPlan.ts` (hook, request-response)

**Analog:** `frontend/src/hooks/useWeekTasks.ts`

**Simple React Query hook pattern:**
```typescript
import { useQuery } from "@tanstack/react-query";
import { listWeekTasks } from "../api/tasks";

export function useWeekTasks(weekStart: string) {
  const {
    data: tasks = [],
    isLoading: loading,
    refetch,
  } = useQuery({
    queryKey: ["weekTasks", weekStart],
    queryFn: () => listWeekTasks(weekStart),
  });

  return { tasks, loading, refresh: refetch };
}
```

**Also reference `useGCalConnection.ts`** for staleTime/refetch options:
```typescript
export function useGCalConnection() {
  return useQuery({
    queryKey: ["gcal", "connection"],
    queryFn: getConnection,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
  });
}
```

---

### `frontend/src/hooks/usePlannerSlots.ts` (hook, CRUD mutations)

**Analog:** `frontend/src/hooks/useScheduleTask.ts`

**Optimistic mutation with rollback pattern** (lines 18-51):
```typescript
const schedule = useMutation({
  mutationFn: ({ task, date, time }: ScheduleVars) =>
    scheduleTask(task.id, date, time),

  onMutate: async ({ task, date }) => {
    await queryClient.cancelQueries({ queryKey: ["backlog"] });
    await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

    const prevBacklog = queryClient.getQueryData<Task[]>(["backlog"]);
    const prevWeek = queryClient.getQueryData<Task[]>(["weekTasks", weekStart]);

    queryClient.setQueryData<Task[]>(["backlog"], (old = []) =>
      old.filter((t) => t.id !== task.id),
    );
    queryClient.setQueryData<Task[]>(["weekTasks", weekStart], (old = []) => [
      ...old.filter((t) => t.id !== task.id),
      { ...task, scheduled_date: date, status: "scheduled" },
    ]);

    return { prevBacklog, prevWeek };
  },

  onError: (_err, _vars, context) => {
    if (context?.prevBacklog) {
      queryClient.setQueryData(["backlog"], context.prevBacklog);
    }
    if (context?.prevWeek) {
      queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
    }
  },
});
```

**Also reference `useGuidelines.ts`** for the cancel + optimistic + onSettled invalidation pattern (lines 34-55):
```typescript
const update = useMutation<Guideline, Error, { id: string; patch: GuidelinePatch }, { previous: Guideline[] | undefined }>({
  mutationFn: ({ id, patch }) => updateGuideline(id, patch),
  onMutate: async ({ id, patch }) => {
    await queryClient.cancelQueries({ queryKey: QUERY_KEY });
    const previous = queryClient.getQueryData<Guideline[]>(QUERY_KEY);
    queryClient.setQueryData<Guideline[]>(QUERY_KEY, (old) =>
      (old ?? []).map((g) => (g.id === id ? { ...g, ...patch } : g)),
    );
    return { previous };
  },
  onError: (_err, _vars, context) => {
    if (context?.previous) {
      queryClient.setQueryData(QUERY_KEY, context.previous);
    }
  },
  onSettled: invalidate,
});
```

---

### `frontend/src/api/planner.ts` (API module, CRUD)

**Analog:** `frontend/src/api/tasks.ts`

**API module structure** (lines 1-11, 37-39):
```typescript
import type { /* types */ } from "../types/api";
import api from "./client";

export async function listWeekTasks(date: string): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/week", { params: { date } });
  return res.data;
}

export async function scheduleTask(
  id: string,
  scheduledDate: string,
  scheduledTime?: string,
): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}/schedule`, {
    scheduled_date: scheduledDate,
    scheduled_time: scheduledTime,
  });
  return res.data;
}
```

For planner, endpoints will be:
- `GET /api/planner/day?date=YYYY-MM-DD` -> `DayPlan`
- `POST /api/planner/slots` -> create slot
- `PATCH /api/planner/slots/:id` -> update slot (move/resize)
- `DELETE /api/planner/slots/:id` -> cancel slot

---

### `frontend/src/components/ReasoningRail.tsx` (component, rendering)

**Analog:** `frontend/src/components/CompanionRail.tsx` (lines 60-113)

**Rail aside styling:**
```typescript
<aside
  className={`shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col relative w-full`}
  style={{ maxWidth: `${railWidth}px` }}
>
```

**Section content with pinned footer (guidelines progress):**
```typescript
<div className="flex flex-1 flex-col">
  <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
    {/* main content */}
  </div>
  <div className="px-6 py-4 border-t border-border-subtle">
    {/* pinned bottom content */}
  </div>
</div>
```

---

### Modified: `frontend/src/App.tsx` (add route)

**Pattern** (lines 49-58):
```typescript
<Route path="/" element={<Today />} />
<Route path="/journal" element={<Journal />} />
<Route path="/goals" element={<Goals />} />
<Route path="/guidelines" element={<Guidelines />} />
<Route path="/progress" element={<Progress />} />
<Route path="/weekly-summary" element={<WeeklySummary />} />
<Route path="/tasks" element={<Tasks />} />
<Route path="/fitness" element={<Fitness />} />
<Route path="/settings" element={<Settings />} />
```

Add: `<Route path="/planner" element={<Planner />} />` with lazy import at top.

---

### Modified: `frontend/src/components/AppShell.tsx` (PATH_TO_PAGE + conditional layout)

**PATH_TO_PAGE pattern** (lines 20-28):
```typescript
const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today",
  "/journal": "journal",
  "/goals": "goals",
  "/progress": "progress",
  "/weekly-summary": "weekly_summary",
  "/tasks": "tasks",
  "/settings": "settings",
};
```

Add: `"/planner": "planner"` entry.

**Conditional layout** — the planner page breaks out of the standard `<main> + <CompanionRail>` shell (UI-SPEC says "Breaks standard AppShell pattern"). The planner route should render `PlannerShell` instead of the default flex layout. Approach: check `location.pathname === "/planner"` and render alternate layout branch.

---

### Modified: `frontend/src/components/TopNav.tsx` (add Planner nav link)

**VERBS structure** (lines 13-38):
```typescript
const VERBS = [
  {
    label: "Reflect",
    defaultPath: "/journal",
    items: [
      { label: "Journal", path: "/journal" },
      { label: "Weekly summary", path: "/weekly-summary" },
    ],
    matchPaths: ["/journal", "/weekly-summary"],
  },
  {
    label: "Track",
    defaultPath: "/goals",
    items: [
      { label: "Goals", path: "/goals" },
      { label: "Progress", path: "/progress" },
      { label: "Fitness", path: "/fitness" },
    ],
    matchPaths: ["/goals", "/progress", "/fitness"],
  },
  {
    label: "Plan",
    defaultPath: "/tasks",
    items: [{ label: "Tasks", path: "/tasks" }],
    matchPaths: ["/tasks"],
  },
];
```

Add `{ label: "Planner", path: "/planner" }` to the "Plan" verb's items and `"/planner"` to its matchPaths.

---

### Modified: `frontend/src/types/api.ts` (add PageId + DayPlan types)

**PageId union pattern** (lines 212-220):
```typescript
export type PageId =
  | "today"
  | "journal"
  | "goals"
  | "progress"
  | "weekly_summary"
  | "tasks"
  | "settings"
  | "fitness";
```

Add `| "planner"`.

---

## Shared Patterns

### DndContext Integration (AppShell-level)
**Source:** `frontend/src/components/AppShell.tsx` lines 51-68
**Apply to:** All planner drag interactions (TimeSlot droppables, GridBlock draggables, TaskRail chips)
```typescript
const [activeDragData, setActiveDragData] = useState<Record<string, unknown> | null>(null);

function handleDragStart(event: DragStartEvent) {
  setActiveDragData(event.active.data.current as Record<string, unknown>);
}

function handleDragEnd(event: DragEndEvent) {
  setActiveDragData(null);
  onDragEnd?.(event);
}

const sensors = useSensors(
  useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
);
```

### Page Store Pattern (cross-component communication)
**Source:** `frontend/src/stores/tasksPageStore.ts`
**Apply to:** Planner page needs its own store (or extends tasksPageStore) for `onDragEnd` registration
```typescript
import type { DragEndEvent } from "@dnd-kit/core";
import { useSyncExternalStore } from "react";

interface TasksPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: Task) => void) | null;
  removeSuggestion: ((taskId: string) => void) | null;
}

let state: TasksPageState = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null };
const listeners = new Set<() => void>();

function emit() { listeners.forEach((l) => l()); }

export const tasksPageStore = {
  register(handlers: Partial<TasksPageState>) {
    state = { ...state, ...handlers };
    emit();
  },
  clear() { state = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null }; emit(); },
  getSnapshot: () => state,
  subscribe: (listener: () => void) => { listeners.add(listener); return () => listeners.delete(listener); },
};

export function useTasksPageStore() {
  return useSyncExternalStore(tasksPageStore.subscribe, tasksPageStore.getSnapshot);
}
```

### Optimistic Mutation + Rollback
**Source:** `frontend/src/hooks/useScheduleTask.ts` lines 18-51
**Apply to:** `usePlannerSlots.ts` — all slot CRUD (create, move, resize, delete)
```typescript
// Pattern: cancel queries -> snapshot previous -> optimistic update -> return snapshot
// On error: restore snapshot
// On settled: invalidate to get server truth
onMutate: async (vars) => {
  await queryClient.cancelQueries({ queryKey: QUERY_KEY });
  const previous = queryClient.getQueryData(QUERY_KEY);
  queryClient.setQueryData(QUERY_KEY, (old) => /* optimistic transform */);
  return { previous };
},
onError: (_err, _vars, context) => {
  if (context?.previous) queryClient.setQueryData(QUERY_KEY, context.previous);
},
onSettled: () => queryClient.invalidateQueries({ queryKey: QUERY_KEY }),
```

### Tailwind v4 Token Usage
**Source:** `frontend/src/index.css` (full file)
**Apply to:** All new components
- Page background: `bg-bg-page` (#faf7f2)
- Rail background: `bg-bg-rail` (#f6f2ea)
- Card surface: `bg-bg-card` (#ffffff)
- Borders: `border-border-default`, `border-border-subtle`
- Text: `text-text-primary`, `text-text-muted`, `text-text-dim`
- Accent: `text-accent-gold`, `border-accent-gold`, `bg-accent-gold-pale`
- Destructive: `text-accent-red`, `border-accent-red`
- Page title: `font-serif text-[22px] font-normal tracking-tight`
- Uppercase labels: `text-[9px] uppercase tracking-wider text-text-dim`
- Body text: `text-[11px] text-text-primary`

### GCal Reauth Banner
**Source:** `frontend/src/components/GCalReauthBanner.tsx`
**Apply to:** PlannerSetupCard (step 2) and ReasoningRail fallback
```typescript
import { getConnectAuthUrl } from "../api/gcal";
import { useGCalConnection } from "../hooks/useGCalConnection";

// Conditional render based on connection status:
if (connection.data?.status !== "reauth_required") return null;

// CTA button:
<button
  type="button"
  onClick={handleReconnect}
  className="flex-shrink-0 px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
>
  Reconnect
</button>
```

### Error State Pattern
**Source:** `frontend/src/pages/Guidelines.tsx` lines 190-207
**Apply to:** Planner page when API fails
```typescript
{!loading && isError && (
  <div className="bg-bg-card border border-border-default rounded-md p-4">
    <h2 className="text-accent-red font-medium">
      Couldn't load Guidelines
    </h2>
    <p className="text-sm text-text-muted mt-1">
      Check your connection and try again. If this keeps happening, the
      server may be down.
    </p>
    <button
      type="button"
      onClick={() => refetch()}
      className="text-xs text-accent-gold hover:underline mt-2"
    >
      Retry
    </button>
  </div>
)}
```

### Settings Persistence (for setup dismissal)
**Source:** `frontend/src/hooks/useSettings.ts`
**Apply to:** PlannerSetupCard dismissal (`show_planner_setup: false`)
```typescript
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getSettings, updateSettings } from "../api/settings";

export function useSettings() {
  const queryClient = useQueryClient();
  const { data: settings = null, isLoading: loading } = useQuery({
    queryKey: ["settings"],
    queryFn: getSettings,
  });
  const mutation = useMutation({
    mutationFn: (data: UserSettingsUpdate) => updateSettings(data),
    onSuccess: (updated) => {
      queryClient.setQueryData(["settings"], updated);
    },
  });
  return { settings, loading, update: mutation.mutateAsync };
}
```

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `frontend/src/components/ResizeHandle.tsx` | component | event-driven | No vertical resize interaction exists in codebase; novel pointer-event-based drag for bottom-edge resize with 30-min snap |
| `frontend/src/components/TimeBudgetBar.tsx` | component | rendering | No progress bar component exists; build from scratch with `--color-accent-gold` fill, 4px height, rounded |

Both are small, self-contained components. ResizeHandle can reference the general `useDraggable` pattern but implements custom pointer-event logic for vertical resize. TimeBudgetBar is pure rendering (a div with width percentage).

---

## Metadata

**Analog search scope:** `frontend/src/` (pages, components, hooks, api, stores, types)
**Files scanned:** 15 analog candidates read in full
**Pattern extraction date:** 2026-05-26

## Security Notes

---
phase: 10-planner-page-ui-manual-mode
status: secured
threats_total: 12
threats_open: 0
threats_mitigated: 6
threats_accepted: 6
audited: 2026-05-26
---

# Phase 10 Security Verification: Planner Page UI (Manual Mode)

## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| Client → API | Frontend calls GET/POST/PATCH/DELETE planner endpoints with JWT |
| API response → DOM | DayPlan data (event titles, task names, guidelines text) rendered in DOM |
| User interaction → API mutations | Drag/resize/delete trigger mutations with user-controlled time values |
| Settings persistence | show_planner_setup stored server-side |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Status | Evidence |
|-----------|----------|-----------|-------------|--------|----------|
| T-10-01 | Spoofing | planner API calls | mitigate | CLOSED | `api/planner.ts` uses shared `api` client (attaches JWT); unauthorized → 401 |
| T-10-02 | Tampering | optimistic cache | accept | CLOSED | Optimistic updates local-only; onSettled refetches server truth |
| T-10-03 | Info Disclosure | DayPlan response | mitigate | CLOSED | `router.py` uses `get_current_user` on all endpoints; all service calls scoped by `current_user.id` |
| T-10-04 | Info Disclosure | GridBlock GCal titles | mitigate | CLOSED | No `dangerouslySetInnerHTML` in any planner component; React JSX auto-escapes |
| T-10-05 | Tampering | Time-to-pixel formula | accept | CLOSED | Single formula function shared; visual-only impact if misaligned |
| T-10-06 | Info Disclosure | GuidelinesProgress text | mitigate | CLOSED | No `dangerouslySetInnerHTML`; React JSX auto-escapes server strings |
| T-10-07 | DoS | Large task list | accept | CLOSED | User-scoped, realistically < 100; virtualization deferred until needed |
| T-10-08 | Tampering | Slot create/update times | mitigate | CLOSED | Backend validates `starts_at < end_utc`; `get_current_user` enforces ownership on PATCH/DELETE |
| T-10-09 | DoS | Rapid resize events | accept | CLOSED | Single PATCH on pointerUp only; no flood during drag |
| T-10-10 | Repudiation | Block mutations audit | mitigate | CLOSED | `service.py` logs create/update/cancel with slot_id and user_id |
| T-10-11 | Info Disclosure | GCal status check | accept | CLOSED | Current user's own connection status only |
| T-10-12 | Tampering | setup setting bypass | accept | CLOSED | Controls onboarding card visibility only; no security impact |

## Accepted Risks

| Threat ID | Risk | Justification |
|-----------|------|---------------|
| T-10-02 | Stale optimistic data (max ~1s) | onSettled always refetches; no user-facing consequence |
| T-10-05 | Visual misalignment if formula diverges | Single shared function prevents this; cosmetic-only if it happened |
| T-10-07 | Potential slow render with many tasks | Single-user; realistic < 100 items; virtualize later if needed |
| T-10-09 | Rapid resize pointer events | API only called on pointerUp; no amplification vector |
| T-10-11 | GCal status visibility | Own user's data; no cross-user leakage possible |
| T-10-12 | Setup card setting tamperable | No security impact; worst case = card hidden/shown incorrectly |

## Audit Trail

### Security Audit 2026-05-26

| Metric | Count |
|--------|-------|
| Threats found | 12 |
| Closed | 12 |
| Open | 0 |

Method: Verified each `mitigate` disposition against implementation code.

---
*Audited: 2026-05-26*

## Verification Notes

---
phase: 10-planner-page-ui-manual-mode
status: passed
verified: 2026-05-26
method: human-uat + automated-artifact-check
---

# Phase 10 Verification: Planner Page UI (Manual Mode)

## Phase Goal

Build the Planner page with three-column layout, time grid, drag interactions, and onboarding — fully interactive in manual mode (no AI generation yet).

## Must-Haves Verified

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | All planner page requirements verified via manual human testing | PASS | Plan 10-06 UAT approved by user |
| 2 | Three-column layout renders correctly with real data | PASS | Human verified: left rail (240px), center grid, right rail (260px) |
| 3 | All drag interactions function end-to-end | PASS | Human verified: drop-to-schedule, move, resize, delete with fly-back |
| 4 | Empty state onboarding guides new users | PASS | Human verified: setup card overlay with 4 steps, dismiss button |

## Requirement Traceability

| Requirement | Plan | Status |
|-------------|------|--------|
| PLAN-01 | 10-01, 10-02 | Verified — time grid renders with hour blocks |
| PLAN-02 | 10-02 | Verified — grid blocks at correct time positions |
| PLAN-03 | 10-03 | Verified — task rail with urgency tiers |
| PLAN-04 | 10-04 | Verified — drag-to-schedule from rail to grid |
| PLAN-05 | 10-04 | Verified — block move within grid |
| PLAN-06 | 10-04 | Verified — block resize via bottom handle |
| PLAN-07 | 10-04 | Verified — block delete with fly-back animation |
| PLAN-08 | 10-02 | Verified — GCal events as read-only gray blocks |
| PLAN-10 | 10-03 | Verified — reasoning rail with guidelines progress |
| GUIDE-05 | 10-05 | Verified — setup card onboarding for new users |

## Automated Checks

- All 6 plan SUMMARY.md files present
- All key implementation files exist on disk (8/8)
- No self-check failures in any summary
- All commits present in git history

## Human Verification

UAT checkpoint (plan 10-06) approved by user on 2026-05-26. All 13 interactive verification steps confirmed passing.

## Issues

None.

---
*Verified: 2026-05-26*

## Discussion Log

# Phase 10: Planner Page UI (Manual Mode) - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-25
**Phase:** 10-planner-page-ui-manual-mode
**Areas discussed:** Time grid layout, Side panel for unscheduled tasks, Guidelines + empty states rendering

---

## Time Grid Layout

### Visible hour range

| Option | Description | Selected |
|--------|-------------|----------|
| Working hours (8am-10pm) | 14 hours, typical waking day, scrollable for earlier/later | ✓ |
| Dynamic from first event | Auto-detect range based on today's events (min 8am-8pm fallback) | |
| Full 24h always visible | All 24 hours shown, no scrolling surprise | |

**User's choice:** Working hours (8am-10pm)
**Notes:** None

### Grid snap granularity

| Option | Description | Selected |
|--------|-------------|----------|
| 15-minute intervals | Finest useful granularity, 4 rows per hour | |
| 30-minute intervals | Coarser but cleaner visually, most calendar apps default | ✓ |
| 15min snap, 30min visual lines | Google Calendar approach — visual 30min, snap 15min | |

**User's choice:** 30-minute intervals
**Notes:** None

### Page width

| Option | Description | Selected |
|--------|-------------|----------|
| Full-width with 3-panel split | Tasks rail + time grid + companion rail (~280px each side) | |
| Stay within app shell, wider max-width | Keep AppShell, allow ~960px content area | |

**User's choice:** "Let's decide this in sketch phase"
**Notes:** Deferred to visual exploration in sketch phase.

---

## Side Panel for Unscheduled Tasks

### Task ordering

| Option | Description | Selected |
|--------|-------------|----------|
| Priority-first (P1 top, P5 bottom) | Same as compute_day ordering, consistent with board view | |
| Grouped by effort_category | Headers per category, priority within each | |
| Due-date urgency first | Overdue > due-today > due-this-week > no-due-date, priority tiebreaker | ✓ |

**User's choice:** Due-date urgency first, with priority as tiebreaker ("3 then 1?")
**Notes:** Combines urgency tiers with priority sort within tiers.

### Delete UX (task returns to rail)

| Option | Description | Selected |
|--------|-------------|----------|
| Instant return to sorted position | Simple, no animation | |
| Brief fly-back animation | ~200ms visual animation from grid back to rail position | ✓ |

**User's choice:** Brief fly-back animation
**Notes:** Matches drag-in animation direction for spatial continuity.

### Task panel location

| Option | Description | Selected |
|--------|-------------|----------|
| Left sidebar (dedicated planner panel) | Separate ~240-280px left panel for unscheduled tasks | |
| Above the time grid (horizontal list) | Scrollable horizontal row above grid | |
| Decide in sketch | Defer to visual exploration | |

**User's choice:** "In the right rail? Consistent with AI suggesting tasks to be scheduled?"
**Notes:** User wants unscheduled tasks in the existing right companion rail. Consistent app-wide rail experience. Natural transition to AI suggestions in Phase 11.

---

## Guidelines + Empty States Rendering

### Guidelines progress location

| Option | Description | Selected |
|--------|-------------|----------|
| Compact strip below day-strip nav | Horizontal bar between nav and grid | |
| Collapsible section above time grid | Expandable accordion with summary | |
| Right-side summary card (if panel exists) | Guidelines in the companion rail, below task list | ✓ |

**User's choice:** Option 3, but finalize visual treatment in sketch stage
**Notes:** Guidelines progress in the right rail, below unscheduled tasks.

### Empty states composition

| Option | Description | Selected |
|--------|-------------|----------|
| Stacked cards in grid area | Each unsatisfied state as a separate card | |
| Single smart empty state with checklist | One card with 3-item checklist + CTAs per item | ✓ |
| Inline CTAs in respective areas | Each CTA contextual to where content will render | |

**User's choice:** Option 2, but show in sketch
**Notes:** Checklist approach (check/x per item + CTA). Visual treatment deferred to sketch.

---

## Drag Interactions

### Drop target visual

| Option | Description | Selected |
|--------|-------------|----------|
| Highlighted time-slot row | Subtle accent tint on 30-min row under cursor | ✓ |
| Ghost preview block | Semi-transparent preview block at cursor position | |
| Decide in sketch | Defer to visual exploration | |

**User's choice:** Highlighted time-slot row
**Notes:** Simple and intuitive, matches calendar-app patterns.

---

## Claude's Discretion

- Exact pixel widths and proportions (time grid vs rail)
- CSS Grid vs Flexbox for the time-axis layout
- `useDayPlan` hook internals (polling, stale time, optimistic updates)
- Current-time marker styling
- All-day GCal event rendering style
- TypeScript type definitions approach for DayPlan response

## Deferred Ideas

- Page width decision → sketch phase
- Guidelines progress visual treatment → sketch phase
- Empty state card visual design → sketch phase
- Current-time marker style → sketch phase
- AI suggestion chips in rail → Phase 11
- Visual diff overlay for AI proposals → Phase 11
- Telegram replan mutations → Phase 12
