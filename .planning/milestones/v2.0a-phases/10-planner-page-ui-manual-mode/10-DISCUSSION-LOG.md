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
