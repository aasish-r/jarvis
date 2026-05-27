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
