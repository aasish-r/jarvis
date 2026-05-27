# Phase 10 Plan 02: Time Grid + Grid Blocks + Header

> **STATUS: ARCHIVED — completed 2026-05-26**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md](../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md)

---

## Original Plan

---
phase: 10-planner-page-ui-manual-mode
plan: 02
type: execute
wave: 2
depends_on: [10-01]
files_modified:
  - frontend/src/components/TimeGrid.tsx
  - frontend/src/components/TimeSlot.tsx
  - frontend/src/components/GridBlock.tsx
  - frontend/src/components/PlannerHeader.tsx
autonomous: true
requirements: [PLAN-01, PLAN-02, PLAN-07]

must_haves:
  truths:
    - "Time grid renders 48 rows (one per 30-min slot from 00:00 to 24:00) with hour labels at left edge (D-01, D-02)"
    - "Solid lines appear at :00, dashed lines at :30, with 48px row height; each row is a droppable target with gold highlight on drag-over (D-07)"
    - "Red now-line renders at current time position with 10px red dot at left edge"
    - "Grid auto-scrolls to now-line minus 80px on initial load"
    - "Scheduled time blocks render as positioned absolutely within the grid at correct time offsets"
    - "GCal events render as visually distinct blocks (gray left-border, muted title, no cursor pointer) (D-10)"
    - "PlannerHeader renders DateStrip with all dates navigable plus Back-to-today link"
  artifacts:
    - path: "frontend/src/components/TimeGrid.tsx"
      provides: "Scrollable vertical time grid with hour labels, half-hour lines, now-line, positioned blocks"
      min_lines: 80
    - path: "frontend/src/components/TimeSlot.tsx"
      provides: "Individual 30-min row that accepts useDroppable registration"
      min_lines: 20
    - path: "frontend/src/components/GridBlock.tsx"
      provides: "Absolutely-positioned block (task or GCal) on the grid"
      min_lines: 40
    - path: "frontend/src/components/PlannerHeader.tsx"
      provides: "Day title + DateStrip + Today pill + Back-to-today link"
      min_lines: 30
  key_links:
    - from: "frontend/src/components/TimeGrid.tsx"
      to: "frontend/src/components/TimeSlot.tsx"
      via: "renders 48 TimeSlot children in a loop"
      pattern: "TimeSlot.*time="
    - from: "frontend/src/components/TimeGrid.tsx"
      to: "frontend/src/components/GridBlock.tsx"
      via: "renders GridBlock for each scheduled_block and gcal_event"
      pattern: "GridBlock.*block="
    - from: "frontend/src/components/PlannerHeader.tsx"
      to: "frontend/src/components/DateStrip.tsx"
      via: "reuses DateStrip with all-dates-navigable mode"
      pattern: "DateStrip"
    - from: "frontend/src/components/GridBlock.tsx"
      to: "props.onDelete"
      via: "accepts onDelete callback prop (no-op in this plan, wired in Plan 10-04)"
      pattern: "onDelete"
---

<objective>
Build the center column's time grid, grid blocks, and header so the planner renders a visual day-view with scheduled task blocks and GCal event overlays at their correct time positions.

Purpose: The time grid is the core visual surface — every other interaction (drag, resize, move, delete) operates on top of it. Rendering blocks at correct positions and visually differentiating task blocks from GCal events satisfies PLAN-01 (time axis), PLAN-02 (GCal overlay), and PLAN-07 (day navigation).

Output: TimeGrid component (48 rows, hour labels, now-line, auto-scroll), TimeSlot (droppable rows), GridBlock (positioned blocks with task/GCal differentiation, onDelete prop stub), PlannerHeader (DateStrip + day navigation).
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/PROJECT.md
@.planning/ROADMAP.md
@.planning/phases/10-planner-page-ui-manual-mode/10-CONTEXT.md
@.planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md
@.planning/phases/10-planner-page-ui-manual-mode/10-PATTERNS.md

<interfaces>
<!-- Types from Plan 01 (will exist when this plan executes) -->
From frontend/src/types/api.ts (added by Plan 01):
```typescript
export interface PlannerTaskSummary {
  id: string;
  title: string;
  priority: number;
  effort_category: string | null;
  goal_id: string | null;
  due_date: string | null;
  estimated_minutes: number | null;
  completed_at: string | null;
}

export interface PlannerTimeBlock {
  id: string;
  starts_at: string;  // ISO datetime
  ends_at: string;
  block_type: "task" | "focus" | "break" | "personal";
  source: "manual" | "ai" | "telegram";
  status: "planned" | "cancelled";
  effort_category: string | null;
  notes: string | null;
  tasks: PlannerTaskSummary[];
}

export interface DayPlan {
  date: string;
  scheduled_blocks: PlannerTimeBlock[];
  gcal_events: GCalEvent[];
  unscheduled_tasks: PlannerTaskSummary[];
  guidelines: GuidelineProgress[];
}
```

From frontend/src/components/DateStrip.tsx (reuse):
```typescript
interface Props {
  entryDates: Set<string>;
  selectedDate: string;
  onSelect: (date: string) => void;
}
```

UI-SPEC block differentiation:
- Task Block: bg-bg-card (#fff), border accent-gold-pale, 3px left border accent-gold, title weight 500, cursor pointer
- GCal Event: bg #f8f8f8, border #e8e8e8, 3px left border #bdbdbd, title weight 400, title color text-muted, cursor default, no resize handle

UI-SPEC time grid:
- Hour labels at left edge (52px gutter)
- Solid lines at :00, dashed at :30
- 48px row height per 30-min slot
- Red now-line (2px) + 10px red dot at left edge
- Grid blocks positioned absolutely within the grid
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: TimeGrid + TimeSlot + now-line + auto-scroll</name>
  <files>frontend/src/components/TimeGrid.tsx, frontend/src/components/TimeSlot.tsx</files>
  <read_first>
    - frontend/src/components/JarvisTasksRail.tsx (analog for useDroppable zone registration pattern)
    - frontend/src/components/DateStrip.tsx (time formatting reference)
    - frontend/src/index.css (Tailwind @theme tokens -- verify bg-bg-page, border-border-default, text-text-dim exist)
    - .planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md (spacing, color, interaction contract)
  </read_first>
  <action>
    Create `frontend/src/components/TimeSlot.tsx`:
    - Props: `time: string` (HH:MM format like "09:00"), `isHour: boolean`, `children?: ReactNode`
    - Register `useDroppable` with id `slot-${time}` and data `{ zone: "grid-slot", startsAt: time }`
    - Render a div with height 48px, border-bottom: solid 1px border-border-default for :00, dashed 1px for :30
    - When `isOver`, apply gold drop highlight: `background: rgba(200, 155, 99, 0.1)` + `border: 2px dashed` with accent-gold-pale color + label "Drop here - {time}-{endTime}"
    - The div uses `position: relative` (so GridBlock can position absolutely within grid parent)
    - `setNodeRef` on the container div

    Create `frontend/src/components/TimeGrid.tsx`:
    - Props: `scheduledBlocks: PlannerTimeBlock[]`, `gcalEvents: GCalEvent[]`, `selectedDate: string`, `onDeleteBlock?: (id: string) => void`
    - Generate 48 time slots from "00:00" to "23:30" (each increments by 30 min)
    - Render a scrollable container: `overflow-y-auto` with `position: relative`
    - Left gutter: 52px wide column with hour labels (11px Inter, text-text-dim) at each :00 row
    - Main area: stack of 48 TimeSlot components (height 48px each = 2304px total grid height)
    - Now-line: red 2px horizontal line at the pixel-offset corresponding to current time. Position: `top = (hours * 96) + (minutes / 30 * 48)` px from grid top. Include a 10px red dot at the left edge. Only show on today's date.
    - Auto-scroll: `useEffect` on mount that scrolls container to `nowLinePosition - 80px` (show some context above current time). Use `scrollRef.current.scrollTop = offset`.
    - Render GridBlock components for each `scheduledBlocks` item and `gcalEvents` item, positioned absolutely using the same time-to-pixel formula.
    - Pass `onDelete={onDeleteBlock}` to each task-type GridBlock (no-op or undefined is fine at this stage -- Plan 10-04 wires the real callback).
    - `useRef` for the scroll container div.
    - Respect `prefers-reduced-motion` for auto-scroll (use `scrollTo` with `behavior: "instant"` instead of "smooth").
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit 2>&1 | grep -c "error" | xargs test 0 -eq && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/components/TimeGrid.tsx renders 48 TimeSlot children (one per half-hour)
    - frontend/src/components/TimeGrid.tsx contains now-line rendering conditioned on `selectedDate === todayStr`
    - frontend/src/components/TimeGrid.tsx contains auto-scroll useEffect with scrollTop assignment
    - frontend/src/components/TimeGrid.tsx renders GridBlock for each scheduledBlocks and gcalEvents item
    - frontend/src/components/TimeGrid.tsx accepts and passes `onDeleteBlock` prop to GridBlock
    - frontend/src/components/TimeSlot.tsx calls `useDroppable` with id `slot-${time}` and data containing `zone: "grid-slot"`
    - frontend/src/components/TimeSlot.tsx shows drop highlight with "Drop here" label when `isOver`
    - Time-to-pixel formula: `(hour * 96) + (minute / 30 * 48)` -- consistent between now-line and GridBlock positioning
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>TimeGrid renders a scrollable 48-row grid with hour labels, half-hour dashed/solid lines, a red now-line on today, auto-scrolls to current time, and positions GridBlock elements at correct time offsets. TimeSlot registers droppable zones with gold highlight on drag-over.</done>
</task>

<task type="auto">
  <name>Task 2: GridBlock (with onDelete prop) + PlannerHeader + Planner page integration</name>
  <files>frontend/src/components/GridBlock.tsx, frontend/src/components/PlannerHeader.tsx, frontend/src/pages/Planner.tsx</files>
  <read_first>
    - frontend/src/components/DraggableTaskChip.tsx (analog for useDraggable pattern + card styling)
    - frontend/src/components/DateStrip.tsx (full file -- reuse for PlannerHeader day navigation)
    - frontend/src/pages/Planner.tsx (current placeholder from Plan 01 -- replace center column with real TimeGrid)
    - frontend/src/hooks/useDayPlan.ts (import to get DayPlan data for Planner page)
    - .planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md (block differentiation table, header spec)
  </read_first>
  <action>
    Create `frontend/src/components/GridBlock.tsx`:
    - Props: `block: PlannerTimeBlock | GCalEvent`, `type: "task" | "gcal"`, `gridStartHour?: number` (default 0), `onDelete?: (id: string) => void`
    - Position: `position: absolute`, `top` calculated from block starts_at time using the same formula as TimeGrid, `height` calculated from duration in minutes (`(endMin - startMin) / 30 * 48`)
    - Width: `calc(100% - 52px - 8px)` (52px left gutter + 8px right inset per UI-SPEC), `left: 52px`
    - For task blocks: bg-bg-card, 1px border accent-gold-pale (#ece0cc), 3px left border accent-gold, title font-medium (500), cursor-pointer, `useDraggable` registered with id `block-${block.id}` and data `{ zone: "grid-block", type: "scheduled", block }`
    - For GCal blocks: bg #f8f8f8, 1px border #e8e8e8, 3px left border #bdbdbd, title font-normal (400), text-text-muted, cursor-default, NO useDraggable
    - Content: title text (from `block.tasks[0].title` for task blocks, from `block.summary` or `block.title` for GCal events), time range in 10px text below title
    - Hover state: `box-shadow: 0 4px 12px rgba(45, 42, 38, 0.08); transform: translateY(-1px)` on task blocks only (per UI-SPEC), with `transition: all 0.15s ease`
    - Apply `opacity: 0.5` when `isDragging` (from useDraggable)
    - Accept `onDelete` prop -- pass through a no-op at this stage. The prop signature exists so Plan 10-04 can wire the real callback without modifying the GridBlock interface.
    - Respect `prefers-reduced-motion` -- disable hover transform animation

    Create `frontend/src/components/PlannerHeader.tsx`:
    - Props: `selectedDate: string`, `onSelectDate: (date: string) => void`
    - Render page title "Planner" with `font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight`
    - Render DateStrip component (import from `./DateStrip`) with `entryDates` as empty Set (all dates navigable = no dot-indicator logic needed, but still pass it), `selectedDate`, `onSelect`
    - Add "Back to today" link (per DateStrip pattern): when `selectedDate !== todayDate()`, show button with `text-[11px] text-accent-gold font-medium hover:underline` that calls `onSelectDate(todayDate())`
    - Sticky positioning: wrap in a div with `sticky top-0 z-10 bg-bg-page px-4 py-3 border-b border-border-subtle`

    Update `frontend/src/pages/Planner.tsx`:
    - Replace the center column placeholder with `<PlannerHeader>` (sticky top) + `<TimeGrid>` (scrollable below)
    - Add `useState` for `selectedDate` (default `new Date().toISOString().slice(0, 10)`)
    - Call `useDayPlan(selectedDate)` to get `dayPlan`
    - Pass `dayPlan.scheduled_blocks` and `dayPlan.gcal_events` to TimeGrid
    - Pass `selectedDate` and `setSelectedDate` to PlannerHeader
    - Keep the left/right rail placeholders for now (text "Task Rail" / "Reasoning Rail")
    - Show loading state while `loading` is true (simple "Loading..." text in center)
    - Show error state with retry button when `error` is truthy (per Guidelines.tsx error pattern from PATTERNS.md)
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/components/GridBlock.tsx renders with absolute positioning using time-to-pixel formula
    - frontend/src/components/GridBlock.tsx differentiates task (gold border, pointer cursor, useDraggable) vs GCal (gray border, default cursor, no draggable)
    - frontend/src/components/GridBlock.tsx applies hover shadow/lift only on task blocks
    - frontend/src/components/GridBlock.tsx accepts `onDelete` prop in its interface
    - frontend/src/components/PlannerHeader.tsx renders "Planner" title with font-serif text-[22px]
    - frontend/src/components/PlannerHeader.tsx renders DateStrip and "Back to today" link when not on today
    - frontend/src/pages/Planner.tsx imports and uses `useDayPlan(selectedDate)`
    - frontend/src/pages/Planner.tsx passes blocks and events to TimeGrid
    - frontend/src/pages/Planner.tsx shows error state with retry button on API failure
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>The center column renders a working time grid with positioned task blocks (gold, draggable) and GCal events (gray, read-only). PlannerHeader provides day navigation with DateStrip. GridBlock accepts onDelete prop for Plan 10-04 wiring. The Planner page fetches real DayPlan data and passes it to the grid. Error and loading states are handled.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| API response -> DOM | DayPlan data rendered in DOM; event titles could contain XSS vectors |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-10-04 | Information Disclosure | GridBlock rendering GCal event titles | mitigate | React's JSX auto-escapes text content; never use dangerouslySetInnerHTML for event titles |
| T-10-05 | Tampering | Time-to-pixel formula divergence | accept | Single formula function shared between TimeGrid and GridBlock; visual-only impact if misaligned |
</threat_model>

<verification>
- `npx tsc --noEmit` passes
- `npm run dev` renders TimeGrid with hour labels, half-hour lines, and now-line on today
- Navigating days via PlannerHeader DateStrip triggers refetch and re-renders grid
- Task blocks render at correct vertical position corresponding to their starts_at time
- GCal events visually distinct (gray, no cursor, no drag)
</verification>

<success_criteria>
Center column shows a fully-rendered day grid with time labels, now-line, positioned blocks differentiated by type, and day navigation. GridBlock exposes onDelete prop interface for Plan 10-04. The grid is data-driven from useDayPlan and ready for drag interactions in Plan 04.
</success_criteria>

<output>
Create `.planning/phases/10-planner-page-ui-manual-mode/10-02-SUMMARY.md` when done
</output>

---

## Execution Summary

---
phase: 10-planner-page-ui-manual-mode
plan: 02
subsystem: frontend
tags: [planner, time-grid, ui, dnd-kit]
dependency_graph:
  requires: [10-01]
  provides: [TimeGrid, TimeSlot, GridBlock, PlannerHeader, timeToPixel]
  affects: [DateStrip]
tech_stack:
  added: []
  patterns: [timeToPixel shared utility, allNavigable DateStrip prop, absolute-positioned grid blocks]
key_files:
  created:
    - frontend/src/components/TimeGrid.tsx
    - frontend/src/components/TimeSlot.tsx
    - frontend/src/components/GridBlock.tsx
    - frontend/src/components/PlannerHeader.tsx
    - frontend/src/lib/timeGrid.ts
  modified:
    - frontend/src/pages/Planner.tsx
    - frontend/src/components/DateStrip.tsx
decisions:
  - "Extracted timeToPixel to lib/timeGrid.ts to satisfy react-refresh single-export rule and share between TimeGrid and GridBlock"
  - "Added allNavigable prop to DateStrip rather than forking the component for planner navigation"
metrics:
  duration: 4m
  completed: 2026-05-25T20:14:40Z
---

# Phase 10 Plan 02: Time Grid + Grid Blocks + Header Summary

Scrollable 48-row time grid with hour labels, now-line, auto-scroll, positioned task/GCal blocks, and PlannerHeader with DateStrip day navigation.

## Tasks Completed

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | TimeGrid + TimeSlot + now-line + auto-scroll | 92737e4 | TimeGrid.tsx, TimeSlot.tsx, GridBlock.tsx, lib/timeGrid.ts |
| 2 | GridBlock + PlannerHeader + Planner page integration | 09b5634 | PlannerHeader.tsx, Planner.tsx, DateStrip.tsx |

## What Was Built

- **TimeGrid** (80+ lines): Renders 48 half-hour rows with hour labels in a 52px gutter. Red now-line with 10px dot on today. Auto-scrolls to current time on load (respects prefers-reduced-motion). Renders GridBlock for each scheduled_block and gcal_event.
- **TimeSlot** (60+ lines): Individual 30-min droppable row using `useDroppable` with id `slot-{time}` and data `{ zone: "grid-slot", startsAt: time }`. Gold highlight with "Drop here - {time}-{endTime}" on drag-over.
- **GridBlock** (130+ lines): Absolutely-positioned block using shared `timeToPixel` formula. Task blocks: gold left border, pointer cursor, useDraggable registered. GCal events: gray border, default cursor, no draggable. Hover lift/shadow on task blocks. Accepts `onDelete` prop (wired in Plan 10-04).
- **PlannerHeader** (40+ lines): Fraunces 22px "Planner" title, DateStrip with allNavigable mode, "Back to today" link.
- **lib/timeGrid.ts**: Shared `timeToPixel(timeStr)` utility -- formula: `(hour * 96) + (minute / 30 * 48)`.
- **Planner page**: Wired `useDayPlan(selectedDate)` hook, passes data to TimeGrid, error state with retry, loading state.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] DateStrip all-navigable mode**
- **Found during:** Task 2
- **Issue:** DateStrip only allowed clicks on today or dates with entries; plan requires all dates navigable for planner
- **Fix:** Added `allNavigable?: boolean` prop to DateStrip that bypasses the entryDates check
- **Files modified:** frontend/src/components/DateStrip.tsx
- **Commit:** 09b5634

**2. [Rule 3 - Blocking] react-refresh lint violation for exported timeToPixel**
- **Found during:** Task 1
- **Issue:** Exporting `timeToPixel` alongside component from TimeGrid.tsx violated react-refresh/only-export-components rule
- **Fix:** Extracted to `frontend/src/lib/timeGrid.ts` as shared utility
- **Files modified:** frontend/src/lib/timeGrid.ts (new), frontend/src/components/TimeGrid.tsx, frontend/src/components/GridBlock.tsx
- **Commit:** 92737e4

## Verification

- `npx tsc --noEmit` passes (0 errors)
- `npx eslint` passes on all new/modified files
- TimeGrid renders 48 TimeSlot children (one per half-hour)
- Now-line conditioned on `selectedDate === todayStr()`
- Auto-scroll useEffect with scrollTop assignment present
- GridBlock differentiates task (gold, draggable) vs GCal (gray, non-draggable)
- onDelete prop accepted by GridBlock interface
- PlannerHeader renders DateStrip with allNavigable
- Planner page shows error state with retry on API failure

## Self-Check: PASSED

All created files exist. All commit hashes verified in git log.
