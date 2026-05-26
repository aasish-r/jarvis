---
phase: 11-ai-day-planner-validator-proposal-ui
plan: 04
subsystem: frontend
tags: [reasoning-rail, feedback-modal, bidirectional-highlight, strategy-card, timeline]

# Dependency graph
requires:
  - phase: 11-ai-day-planner-validator-proposal-ui
    plan: 03
    provides: ProposedBlock, PlanMyDayButton, useAiPlan hook, TimeGrid proposal rendering
provides:
  - StrategyCard showing AI plan_summary with gold-tinted card
  - ReasoningTimeline with vertical gold dots and per-block reasoning
  - TimelineItem with bidirectional hover-highlighting and scrollIntoView
  - SkippedTasksSection showing "Not scheduled" list with per-task reasoning
  - GuidelinesProjection calculating if-accepted time budget progress
  - FeedbackModal capturing optional reject reasons
  - ReasoningRail transformed from placeholder to active proposal state
  - Planner.tsx wired with FeedbackModal intercept and full proposal data to rail
affects: []

# Tech tracking
tech-stack:
  added: []
  patterns: [conditional-mount-for-state-reset, bidirectional-hover-via-shared-index]

key-files:
  created:
    - frontend/src/components/StrategyCard.tsx
    - frontend/src/components/TimelineItem.tsx
    - frontend/src/components/ReasoningTimeline.tsx
    - frontend/src/components/SkippedTasksSection.tsx
    - frontend/src/components/GuidelinesProjection.tsx
    - frontend/src/components/FeedbackModal.tsx
  modified:
    - frontend/src/components/ReasoningRail.tsx
    - frontend/src/pages/Planner.tsx

key-decisions:
  - "FeedbackModal uses conditional mount/unmount instead of visible prop to avoid set-state-in-effect and ref-during-render lint violations"
  - "ReasoningRail fully owns PlanMyDayButton (moved from Planner.tsx aside wrapper) and conditionally renders proposal content"
  - "GuidelinesProjection calculates projected minutes by summing proposed block durations matching effort_category"

patterns-established:
  - "Conditional mount for state reset: mount component only when active; natural state reset on unmount"
  - "Bidirectional highlight via shared index: parent owns highlightedBlockIndex, passes to both grid and rail"

requirements-completed: [AIPLAN-04, AIPLAN-06]

# Metrics
duration: 4min
completed: 2026-05-26
---

# Phase 11 Plan 04: Reasoning Rail + Feedback Modal Summary

**Companion rail transforms from placeholder to active proposal view with strategy card, per-block reasoning timeline, skipped tasks, guidelines projection, and optional reject-reason feedback modal with bidirectional hover-highlighting between grid and rail**

## Performance

- **Duration:** 4 min
- **Started:** 2026-05-26T12:48:10Z
- **Completed:** 2026-05-26T12:52:53Z
- **Tasks:** 2
- **Files modified:** 8

## Accomplishments
- Built StrategyCard with gold-tinted styling, sparkle prefix, and plan_summary display
- Built TimelineItem with 8px gold dot, 2px connector line, status-aware coloring (green for accepted, opacity-50 for rejected), data-block-id attribute, scrollIntoView on highlight, and bidirectional hover
- Built ReasoningTimeline rendering TimelineItem for each block with "Schedule reasoning" label and task title resolution
- Built SkippedTasksSection rendering only when skipped tasks exist, showing task title + italic reasoning
- Built GuidelinesProjection calculating projected minutes from proposed blocks and showing if-accepted progress bars
- Built FeedbackModal with role="dialog", aria-modal="true", auto-focus textarea, Escape to skip, and "Why did you reject this?" + "Optional -- helps Jarvis learn" copy per UI-SPEC
- Transformed ReasoningRail from placeholder to full proposal state with StrategyCard + ReasoningTimeline + SkippedTasksSection + GuidelinesProjection, integrating PlanMyDayButton at top
- Wired Planner.tsx: FeedbackModal intercepts reject flow before calling rejectBlock, all proposal-related props passed to ReasoningRail, bidirectional highlighting via shared highlightedBlockIndex

## Task Commits

Each task was committed atomically:

1. **Task 1: StrategyCard + TimelineItem + ReasoningTimeline + SkippedTasksSection + GuidelinesProjection** - `f6216b8` (feat)
2. **Task 2: FeedbackModal + ReasoningRail transformation + Planner.tsx wiring** - `557b7e7` (feat)

## Files Created/Modified
- `frontend/src/components/StrategyCard.tsx` - Gold-tinted card with sparkle prefix showing AI plan_summary
- `frontend/src/components/TimelineItem.tsx` - Individual reasoning entry with gold dot, connector, status styling, hover, scrollIntoView
- `frontend/src/components/ReasoningTimeline.tsx` - Vertical timeline with "Schedule reasoning" label, renders TimelineItem per block
- `frontend/src/components/SkippedTasksSection.tsx` - "Not scheduled" section with per-task skip reasoning
- `frontend/src/components/GuidelinesProjection.tsx` - Projects if-accepted guidelines progress from proposed blocks
- `frontend/src/components/FeedbackModal.tsx` - Optional "Why did you reject this?" modal with text input, Skip/Send buttons
- `frontend/src/components/ReasoningRail.tsx` - Transformed: conditionally renders proposal content or placeholder, owns PlanMyDayButton, bottom shows GuidelinesProjection when active
- `frontend/src/pages/Planner.tsx` - Passes all proposal props to ReasoningRail, FeedbackModal intercepts reject, removed PlanMyDayButton direct render

## Decisions Made
- FeedbackModal mounted only when feedbackTarget !== null (conditional rendering), avoiding ESLint set-state-in-effect and refs-during-render violations while naturally resetting state on each open
- ReasoningRail now owns PlanMyDayButton placement (previously rendered inline in Planner.tsx aside), making the rail a self-contained unit
- GuidelinesProjection sums proposed block durations by effort_category and adds to current_minutes for projected display

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed ESLint set-state-in-effect and refs-during-render violations in FeedbackModal**
- **Found during:** Task 2
- **Issue:** Initial implementation used useEffect to reset state on visibility change, triggering react-hooks/set-state-in-effect; then ref-based approach triggered react-hooks/refs (cannot access ref during render)
- **Fix:** Removed visible prop, made parent conditionally mount/unmount the component so state resets naturally
- **Files modified:** frontend/src/components/FeedbackModal.tsx, frontend/src/pages/Planner.tsx
- **Commit:** 557b7e7

## Issues Encountered
None beyond the auto-fixed item above.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Phase 11 all 4 plans complete: full AI day planner pipeline from backend generation through proposal UI overlay through reasoning rail display and feedback capture
- Ready for Phase 12 (Telegram Day-Replan) which builds on the ai-plan endpoints and proposal infrastructure

## Self-Check: PASSED
