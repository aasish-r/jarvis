# Phase 10 Plan 03: Task Rail + Reasoning Rail

> **STATUS: ARCHIVED — completed 2026-05-26**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md](../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md)

---

## Original Plan

---
phase: 10-planner-page-ui-manual-mode
plan: 03
type: execute
wave: 2
depends_on: [10-01]
files_modified:
  - frontend/src/components/TaskRail.tsx
  - frontend/src/components/UrgencySection.tsx
  - frontend/src/components/TimeBudgetBar.tsx
  - frontend/src/components/ReasoningRail.tsx
  - frontend/src/components/GuidelinesProgress.tsx
autonomous: true
requirements: [PLAN-03, GUIDE-05]

must_haves:
  truths:
    - "User can see unscheduled tasks grouped by urgency: Overdue, Due Today, Upcoming (D-04, D-05)"
    - "User can drag task chips from the left rail onto the grid to schedule them"
    - "User can see time budget progress at a glance in the left rail"
    - "User can see Guidelines progress and rule violations in the right rail (D-12)"
    - "User can collapse urgency sections to reduce visual density"
    - "User sees a placeholder for AI reasoning that will be populated in Phase 11"
  artifacts:
    - path: "frontend/src/components/TaskRail.tsx"
      provides: "Left rail: time budget bar + urgency-tiered collapsible sections with draggable chips"
      min_lines: 80
    - path: "frontend/src/components/UrgencySection.tsx"
      provides: "Collapsible section with header chevron + label + count + chip list"
      min_lines: 30
    - path: "frontend/src/components/TimeBudgetBar.tsx"
      provides: "Compact 4px progress bar with category label"
      min_lines: 15
    - path: "frontend/src/components/ReasoningRail.tsx"
      provides: "Right rail: reasoning placeholder + guidelines progress pinned at bottom"
      min_lines: 40
    - path: "frontend/src/components/GuidelinesProgress.tsx"
      provides: "Per-guideline progress bars and rule violation alert lines"
      min_lines: 30
  key_links:
    - from: "frontend/src/components/TaskRail.tsx"
      to: "frontend/src/components/DraggableTaskChip.tsx"
      via: "renders DraggableTaskChip for each unscheduled task"
      pattern: "DraggableTaskChip"
    - from: "frontend/src/components/TaskRail.tsx"
      to: "frontend/src/components/UrgencySection.tsx"
      via: "renders UrgencySection for each tier (overdue, today, upcoming)"
      pattern: "UrgencySection"
    - from: "frontend/src/components/ReasoningRail.tsx"
      to: "frontend/src/components/GuidelinesProgress.tsx"
      via: "renders GuidelinesProgress pinned at bottom of right rail"
      pattern: "GuidelinesProgress"
---

<objective>
Build the left task rail (urgency-tiered draggable task list + time budget progress) and right reasoning rail (AI placeholder + guidelines progress) so the full three-column layout is populated with real data.

Purpose: The left rail is the drag source for scheduling tasks (PLAN-03). Guidelines progress inline (GUIDE-05) renders in the right rail. Both rails receive data from useDayPlan and display it according to the UI-SPEC.

Output: TaskRail (left) with collapsible urgency sections and DraggableTaskChip instances, ReasoningRail (right) with guidelines progress bars and rule violation alerts.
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
<!-- Types from Plan 01 (including due_date on PlannerTaskSummary) -->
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

export interface TimeBudgetProgress {
  category: string;
  target_minutes: number;
  period: "daily" | "weekly";
  current_minutes: number;
  week_start: string | null;
  days_elapsed: number | null;
  days_remaining: number | null;
}

export interface RuleViolation {
  gcal_event_id: string | null;
  time_block_id: string | null;
  summary: string;
  reason: string;
}

export interface GuidelineProgress {
  guideline_id: string;
  kind: "time_budget" | "rule";
  is_hard: boolean;
  dow_applies_today: boolean;
  time_budget: TimeBudgetProgress | null;
  rule: RuleProgress | null;
  rule_violations: RuleViolation[];
}
```

From frontend/src/components/DraggableTaskChip.tsx (reuse):
```typescript
interface Props {
  task: Task;
  dragId: string;
  dragData: Record<string, unknown>;
  overdueDays?: number;
  suggestedTime?: string | null;
  reasoning?: string | null;
  onClick: () => void;
}
```

UI-SPEC left rail structure:
1. Time budget bar (12px padding, border-bottom subtle) -- label "Xh Ym / Zh" + 4px progress bar
2. Collapsible urgency sections (scrollable overflow):
   - Overdue (red label, red left-border chips)
   - Due Today (gold label, gold left-border chips)
   - Upcoming (dim label, no accent border)
3. Section headers: chevron + label + total time + count badge

UI-SPEC right rail:
1. "Jarvis's reasoning" title -- placeholder for Phase 11
2. Empty reasoning message
3. Guidelines progress (pinned to bottom via margin-top: auto)
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: TaskRail with UrgencySection + TimeBudgetBar</name>
  <files>frontend/src/components/TaskRail.tsx, frontend/src/components/UrgencySection.tsx, frontend/src/components/TimeBudgetBar.tsx</files>
  <read_first>
    - frontend/src/components/JarvisTasksRail.tsx (primary analog -- section structure, overdue logic, DraggableTaskChip rendering, empty state)
    - frontend/src/components/DraggableTaskChip.tsx (reuse for rendering task chips -- check Props interface)
    - frontend/src/types/api.ts (Task interface -- check if PlannerTaskSummary is compatible with DraggableTaskChip's task prop)
    - .planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md (left rail structure section, TimeBudgetBar styling)
  </read_first>
  <action>
    Create `frontend/src/components/TimeBudgetBar.tsx`:
    - Props: `category: string`, `currentMinutes: number`, `targetMinutes: number`
    - Render: label line with `text-[11px] text-text-primary` showing `"{category}: {hours}h{minutes > 0 ? ' ' + minutes + 'm' : ''} / {targetHours}h"`
    - Progress bar: 4px height, rounded-full, bg-border-default (track), inner fill with `width: Math.min(100, (current/target)*100)%`
    - Fill color: accent-gold when current <= target, accent-red when over target
    - Container: `px-3 py-2 border-b border-border-subtle`

    Create `frontend/src/components/UrgencySection.tsx`:
    - Props: `label: string`, `labelColor: string`, `count: number`, `totalMinutes: number`, `defaultOpen: boolean`, `children: ReactNode`
    - State: `useState(defaultOpen)` for collapsed toggle
    - Header div: flex row with clickable chevron (rotate on collapse), label text (`text-[9px] uppercase tracking-wider` in `labelColor`), total time badge (`text-[9px] text-text-dim`), count badge (`text-[9px] bg-bg-chip rounded-full px-1.5`)
    - Body: conditionally rendered `div.space-y-1.5` wrapping children
    - Chevron: unicode ">" rotated 90deg when open, 0deg when collapsed, with 150ms transition

    Create `frontend/src/components/TaskRail.tsx`:
    - Props: `unscheduledTasks: PlannerTaskSummary[]`, `guidelines: GuidelineProgress[]`, `selectedDate: string`
    - Urgency computation using `due_date` from PlannerTaskSummary (available from Plan 01 backend extension):
      - Overdue: tasks where `due_date < selectedDate`
      - Due Today: tasks where `due_date === selectedDate`
      - Upcoming: tasks where `due_date > selectedDate` or `due_date === null`
    - Sort within each tier by priority ASC
    - Compute total estimated minutes per tier (sum of estimated_minutes, treating null as 0)
    - Extract time_budget guidelines for the TimeBudgetBar (first one found with `kind === "time_budget"` and `dow_applies_today`)
    - Render: TimeBudgetBar at top (if any time_budget guidelines exist), then scrollable container with UrgencySection for each non-empty tier
    - DraggableTaskChip: For each task, render with `dragId="rail-${task.id}"` and `dragData={ type: "backlog", task }`. Map PlannerTaskSummary to the Task-compatible shape that DraggableTaskChip expects (id, title, priority, effort_category, estimated_minutes).
    - Empty state: when no tasks, show "No tasks yet. Add some tasks and they'll appear here for scheduling." in `text-[11px] text-text-dim italic` with "+ Add a task" link (`text-accent-gold hover:underline`) that navigates to /tasks
    - Overdue chips get `overdueDays` prop calculated from date diff
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit 2>&1 | grep -c "error" | xargs test 0 -eq && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/components/TaskRail.tsx imports and renders DraggableTaskChip for each task
    - frontend/src/components/TaskRail.tsx groups tasks into urgency tiers (overdue/today/upcoming) based on due_date vs selectedDate
    - frontend/src/components/TaskRail.tsx renders TimeBudgetBar at top from guidelines data
    - frontend/src/components/TaskRail.tsx shows empty state with "+ Add a task" link when no tasks
    - frontend/src/components/UrgencySection.tsx has collapsible state with chevron rotation
    - frontend/src/components/UrgencySection.tsx shows label + count badge + total minutes in header
    - frontend/src/components/TimeBudgetBar.tsx renders 4px progress bar with gold (under) or red (over) fill
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>Left rail renders urgency-tiered task list with collapsible sections, time budget progress bar, DraggableTaskChip instances ready for drag-to-schedule, and empty state with CTA.</done>
</task>

<task type="auto">
  <name>Task 2: ReasoningRail + GuidelinesProgress + wire rails into Planner page</name>
  <files>frontend/src/components/ReasoningRail.tsx, frontend/src/components/GuidelinesProgress.tsx, frontend/src/pages/Planner.tsx</files>
  <read_first>
    - frontend/src/components/CompanionRail.tsx (analog for aside styling, pinned footer pattern)
    - frontend/src/pages/Guidelines.tsx (analog for guidelines rendering patterns)
    - frontend/src/pages/Planner.tsx (current state from Plan 01/02 -- replace rail placeholders with real components)
    - .planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md (right rail structure, guidelines progress format, copywriting contract)
  </read_first>
  <action>
    Create `frontend/src/components/GuidelinesProgress.tsx`:
    - Props: `guidelines: GuidelineProgress[]`
    - Filter to guidelines where `dow_applies_today === true`
    - For `kind === "time_budget"` items: render TimeBudgetBar-style display showing `"{category}: {currentH}h / {targetH}h"` with a 4px progress bar (gold fill when under, red when over)
    - For `kind === "rule"` items: render each rule_violation as a line with cross icon (unicode or SVG) + `text-[11px] text-accent-red` violation text using format: `"{violation.summary} violates '{violation.reason}'"` -- per copywriting contract: "{time} {event} violates '{rule_name}'"
    - For rules with zero violations: render checkmark icon + `text-[11px] text-text-dim` rule description (e.g., "No meetings after 2pm -- OK")
    - Empty state: when no active guidelines, show "No guidelines set. Set up time budgets and rules to track your day." with link to /guidelines

    Create `frontend/src/components/ReasoningRail.tsx`:
    - Props: `guidelines: GuidelineProgress[]`
    - Structure (matching CompanionRail aside pattern):
      - Aside with `w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail flex flex-col h-full`
      - Top section (flex-1 overflow-y-auto px-4 py-4):
        - Section header: `text-[10px] uppercase tracking-wider text-accent-gold mb-1` with text "Jarvis"
        - Empty reasoning message: `text-[11px] text-text-muted` with text "Once you schedule tasks, Jarvis will explain why this plan makes sense."
      - Bottom section (pinned via `mt-auto px-4 py-3 border-t border-border-subtle`):
        - Section header: `text-[9px] uppercase tracking-wider text-text-dim mb-2` with text "Guidelines"
        - Render `<GuidelinesProgress guidelines={guidelines} />`

    Update `frontend/src/pages/Planner.tsx`:
    - Replace left rail placeholder with `<TaskRail unscheduledTasks={dayPlan.unscheduled_tasks} guidelines={dayPlan.guidelines} selectedDate={selectedDate} />`
    - Replace right rail placeholder with `<ReasoningRail guidelines={dayPlan.guidelines} />`
    - Import TaskRail and ReasoningRail
    - Remove the left/right placeholder text divs
    - Keep the three-column flex structure: TaskRail (left, 240px) + center (PlannerHeader + TimeGrid) + ReasoningRail (right, 260px)
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/components/GuidelinesProgress.tsx renders time budget progress bars for time_budget guidelines where dow_applies_today
    - frontend/src/components/GuidelinesProgress.tsx renders rule violations as red text lines with cross icon
    - frontend/src/components/GuidelinesProgress.tsx renders rules with no violations as green checkmark lines
    - frontend/src/components/ReasoningRail.tsx renders aside with 260px width, bg-bg-rail, border-l
    - frontend/src/components/ReasoningRail.tsx shows "Jarvis" header + reasoning placeholder text
    - frontend/src/components/ReasoningRail.tsx pins GuidelinesProgress at bottom with mt-auto + border-t
    - frontend/src/pages/Planner.tsx passes dayPlan.unscheduled_tasks to TaskRail
    - frontend/src/pages/Planner.tsx passes dayPlan.guidelines to both TaskRail and ReasoningRail
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>Both rails render real data -- left rail shows urgency-tiered tasks with time budget bar, right rail shows AI reasoning placeholder and pinned guidelines progress. The full three-column Planner layout is populated with live DayPlan data.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| API data -> Rail rendering | Task titles and guideline categories from API rendered in DOM |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-10-06 | Information Disclosure | GuidelinesProgress violation text | mitigate | React JSX auto-escapes; violation.summary and violation.reason are server-generated strings, never user-editable HTML |
| T-10-07 | Denial of Service | Large unscheduled task list | accept | Render all tasks; list is user-scoped and realistically < 100 items; virtualization deferred until performance issue observed |
</threat_model>

<verification>
- `npx tsc --noEmit` passes
- Left rail shows tasks grouped by urgency with collapsible sections
- Right rail shows "Jarvis" header, reasoning placeholder, and guidelines progress at bottom
- When no tasks exist, left rail shows empty state with "+ Add a task" link
- Time budget bars fill gold when under target, red when over
- Rule violations render in red text
</verification>

<success_criteria>
Both side rails are fully populated from DayPlan data. Tasks are draggable chips ready for Plan 04's drag-to-schedule wiring. Guidelines progress is visible inline on the planner page satisfying GUIDE-05.
</success_criteria>

<output>
Create `.planning/phases/10-planner-page-ui-manual-mode/10-03-SUMMARY.md` when done
</output>

---

## Execution Summary

---
phase: 10-planner-page-ui-manual-mode
plan: 03
subsystem: ui
tags: [react, tailwind, dnd-kit, planner, rails]

# Dependency graph
requires:
  - phase: 10-01
    provides: DayPlan types, useDayPlan hook, PlannerTaskSummary with due_date, planner API module
provides:
  - TaskRail component with urgency-tiered unscheduled task list
  - UrgencySection collapsible sections with chevron toggle
  - TimeBudgetBar compact progress bar
  - ReasoningRail with AI reasoning placeholder and guidelines progress
  - GuidelinesProgress with time budget bars and rule violation rendering
  - Planner page wired to useDayPlan with real data flowing to both rails
affects: [10-04, 10-05, 11]

# Tech tracking
tech-stack:
  added: []
  patterns: [PlannerTaskSummary-to-Task mapping for DraggableTaskChip reuse, urgency tier grouping by due_date vs selectedDate]

key-files:
  created:
    - frontend/src/components/TaskRail.tsx
    - frontend/src/components/UrgencySection.tsx
    - frontend/src/components/TimeBudgetBar.tsx
    - frontend/src/components/ReasoningRail.tsx
    - frontend/src/components/GuidelinesProgress.tsx
  modified:
    - frontend/src/pages/Planner.tsx

key-decisions:
  - "Map PlannerTaskSummary to full Task shape for DraggableTaskChip compatibility rather than modifying chip component"
  - "First active time_budget guideline shown in left rail TimeBudgetBar; all active guidelines shown in right rail GuidelinesProgress"

patterns-established:
  - "Urgency tier grouping: due_date < selectedDate = overdue, === selectedDate = today, else = upcoming"
  - "Rail pinned footer: mt-auto + border-t pattern for bottom-anchored content in flex-col container"

requirements-completed: [PLAN-03, GUIDE-05]

# Metrics
duration: 3min
completed: 2026-05-25
---

# Phase 10 Plan 03: Task Rail + Reasoning Rail Summary

**Urgency-tiered left task rail with collapsible sections and time budget bar, plus right reasoning rail with guidelines progress bars and rule violation alerts, wired into Planner page via useDayPlan**

## Performance

- **Duration:** 3 min
- **Started:** 2026-05-25T20:10:22Z
- **Completed:** 2026-05-25T20:13:04Z
- **Tasks:** 2
- **Files modified:** 6

## Accomplishments
- Left rail renders unscheduled tasks grouped into overdue/today/upcoming tiers with DraggableTaskChip instances ready for Plan 04's drag-to-schedule
- Right rail shows "Jarvis" header with reasoning placeholder (Phase 11) and pinned GuidelinesProgress with time budget bars and rule violation alerts
- Planner page uses useDayPlan hook to fetch real data and passes it to both rails with loading state

## Task Commits

Each task was committed atomically:

1. **Task 1: TaskRail with UrgencySection + TimeBudgetBar** - `03dda67` (feat)
2. **Task 2: ReasoningRail + GuidelinesProgress + wire rails into Planner page** - `29c1e55` (feat)

## Files Created/Modified
- `frontend/src/components/TimeBudgetBar.tsx` - Compact 4px progress bar with gold/red fill and category label
- `frontend/src/components/UrgencySection.tsx` - Collapsible section with chevron rotation, label, count badge, total time
- `frontend/src/components/TaskRail.tsx` - Left rail: time budget bar + urgency-tiered DraggableTaskChip list + empty state with CTA
- `frontend/src/components/GuidelinesProgress.tsx` - Time budget bars + rule violations (cross icon) + satisfied rules (checkmark)
- `frontend/src/components/ReasoningRail.tsx` - Right rail aside: AI reasoning placeholder + pinned guidelines progress
- `frontend/src/pages/Planner.tsx` - Wired useDayPlan, passes data to TaskRail and ReasoningRail, loading state

## Decisions Made
- Mapped PlannerTaskSummary to full Task shape via toChipTask() helper rather than modifying DraggableTaskChip to accept a subset type -- preserves existing chip component interface stability
- First applicable time_budget guideline shown in left rail's TimeBudgetBar; all active guidelines rendered in right rail's GuidelinesProgress section
- Right rail reasoning section intentionally left as placeholder text per plan spec; Phase 11 will populate it with AI-generated reasoning

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered
None.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Both rails render real DayPlan data, ready for Plan 04 (drag-to-schedule wiring between TaskRail chips and TimeGrid drop targets)
- DraggableTaskChip instances in TaskRail have dragId/dragData set for dnd-kit integration
- GuidelinesProgress renders inline satisfying GUIDE-05 requirement

## Self-Check: PASSED

All 7 files verified present. Both task commits (03dda67, 29c1e55) found in git log.

---
*Phase: 10-planner-page-ui-manual-mode*
*Completed: 2026-05-25*
