---
phase: 11-ai-day-planner-validator-proposal-ui
plan: 03
subsystem: frontend
tags: [proposal-ui, proposed-block, accept-reject, bulk-approve, loading-overlay, error-card]

# Dependency graph
requires:
  - phase: 11-ai-day-planner-validator-proposal-ui
    plan: 02
    provides: useAiPlan hook, proposalStore, generateAiPlan API, TypeScript types
provides:
  - ProposedBlock component with striped gradient + AI badge + hover-reveal accept/reject
  - AcceptRejectControls with 24px circular buttons and 150ms reveal animation
  - BulkApproveBar with sticky positioning, counter pill, approve-all/reject-all
  - PlanMyDayButton with gold CTA / spinner / Replan outline states
  - PlanLoadingOverlay with z-15 centered spinner card
  - PlanErrorCard with persistent error display and Try again button
  - TimeGrid extended with proposedBlocks rendering
  - Planner.tsx fully wired generation-to-approval flow
affects: [11-04-reasoning-rail-approval-flow]

# Tech tracking
tech-stack:
  added: []
  patterns: [derived-state-over-effect, asFragment-prop-for-embedded-components, css-custom-properties-for-shadows]

key-files:
  created:
    - frontend/src/components/AcceptRejectControls.tsx
    - frontend/src/components/ProposedBlock.tsx
    - frontend/src/components/PlanMyDayButton.tsx
    - frontend/src/components/PlanLoadingOverlay.tsx
    - frontend/src/components/PlanErrorCard.tsx
    - frontend/src/components/BulkApproveBar.tsx
  modified:
    - frontend/src/components/TimeGrid.tsx
    - frontend/src/components/ReasoningRail.tsx
    - frontend/src/pages/Planner.tsx
    - frontend/src/index.css

key-decisions:
  - "Derived aiPlanError state instead of setState-in-effect (avoids react-hooks/set-state-in-effect lint rule)"
  - "ReasoningRail gets asFragment prop to embed inside parent aside (Plan 04 will refactor fully)"
  - "ProposedBlock uses inline style for striped gradient (not Tailwind class) since repeating-linear-gradient needs dynamic opacity"

patterns-established:
  - "asFragment prop pattern: component renders content without outer wrapper when embedded in a parent container"
  - "Derived error state: derive from mutation result + dismissed flag rather than syncing via useEffect"

requirements-completed: [AIPLAN-01, AIPLAN-04, AIPLAN-07]

# Metrics
duration: 6min
completed: 2026-05-26
---

# Phase 11 Plan 03: Proposal UI Overlay Components Summary

**Six new proposal interaction components (ProposedBlock, AcceptRejectControls, BulkApproveBar, PlanMyDayButton, PlanLoadingOverlay, PlanErrorCard) wired into Planner.tsx via useAiPlan hook with TimeGrid extended for proposed block rendering**

## Performance

- **Duration:** 6 min
- **Started:** 2026-05-26T12:39:15Z
- **Completed:** 2026-05-26T12:45:22Z
- **Tasks:** 2
- **Files modified:** 10

## Accomplishments
- Built ProposedBlock with striped gold gradient background, AI badge, hover-reveal accept/reject controls, keyboard navigation, and accept/reject animations
- Created AcceptRejectControls with circular 24px checkmark/X buttons, 150ms opacity reveal, scale(1.1) hover
- Created PlanMyDayButton with three states: gold "Plan my day" CTA, 14px spinner during generation, and "Replan" outline when proposal exists
- Created PlanLoadingOverlay with z-[15], semi-transparent backdrop, centered card with 32px spinner and copy from UI-SPEC
- Created PlanErrorCard with role="alert", 3px red left border, violation details, Try again button, and dismiss X
- Created BulkApproveBar with sticky top-0 z-10, gold gradient background, "N blocks proposed" text, counter pill with aria-live, Approve All and Reject All buttons
- Extended TimeGrid with proposedBlocks/blockStatuses props to render ProposedBlock overlay
- Wired full flow in Planner.tsx: useAiPlan hook, PlanMyDayButton in right rail, loading overlay, error card, bulk bar, and proposal data passed to TimeGrid
- Added --shadow-sm, --shadow-lg, --transition-proposal CSS tokens to index.css @theme

## Task Commits

Each task was committed atomically:

1. **Task 1: ProposedBlock + AcceptRejectControls + PlanMyDayButton + PlanLoadingOverlay + PlanErrorCard** - `6330e48` (feat)
2. **Task 2: BulkApproveBar + TimeGrid extension + Planner.tsx wiring** - `12e3d5d` (feat)

## Files Created/Modified
- `frontend/src/components/AcceptRejectControls.tsx` - Two circular 24px buttons with hover states and aria-labels
- `frontend/src/components/ProposedBlock.tsx` - Striped gold gradient block with AI badge, accept/reject animations, keyboard nav
- `frontend/src/components/PlanMyDayButton.tsx` - Gold CTA / spinner / Replan outline based on state
- `frontend/src/components/PlanLoadingOverlay.tsx` - z-15 overlay with 32px spinner card
- `frontend/src/components/PlanErrorCard.tsx` - Persistent error card with violations and retry
- `frontend/src/components/BulkApproveBar.tsx` - Sticky bar with counter pill and bulk actions
- `frontend/src/components/TimeGrid.tsx` - Extended with proposedBlocks rendering via ProposedBlock component
- `frontend/src/components/ReasoningRail.tsx` - Added asFragment prop for embedding without aside wrapper
- `frontend/src/pages/Planner.tsx` - Full integration: useAiPlan, loading overlay, error card, bulk bar, PlanMyDayButton
- `frontend/src/index.css` - Added --shadow-sm, --shadow-lg, --transition-proposal tokens

## Decisions Made
- Used derived state for aiPlanError (from generateError + generateResult + dismissed flag) instead of useState + useEffect to avoid react-hooks/set-state-in-effect lint violation
- Added `asFragment` prop to ReasoningRail so it can render content-only inside a parent aside (Planner wraps it with PlanMyDayButton above)
- ProposedBlock uses inline style for striped gradient since repeating-linear-gradient with dynamic opacity cannot be expressed as a static Tailwind class
- Error card hidden during isGenerating to avoid showing stale errors during retry

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed react-hooks/set-state-in-effect lint violation**
- **Found during:** Task 2
- **Issue:** ESLint flagged `setAiPlanError()` inside useEffect as a lint error
- **Fix:** Replaced with derived state computation (aiPlanError derived from generateError + generateResult + dismissed flag + isGenerating)
- **Files modified:** frontend/src/pages/Planner.tsx
- **Commit:** 12e3d5d

**2. [Rule 3 - Blocking] ReasoningRail wrapper duplication**
- **Found during:** Task 2
- **Issue:** Planner needed to add PlanMyDayButton above ReasoningRail content, but ReasoningRail renders its own aside wrapper. Wrapping it in another container would duplicate width/border/background.
- **Fix:** Added `asFragment` prop to ReasoningRail to render content without outer aside when embedded in a parent container
- **Files modified:** frontend/src/components/ReasoningRail.tsx, frontend/src/pages/Planner.tsx
- **Commit:** 12e3d5d

## Issues Encountered
None beyond the auto-fixed items above.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Full proposal UI flow operational: Plan my day -> loading -> proposed blocks on grid (or error card)
- Plan 04 (reasoning rail + approval flow) can build on this foundation:
  - ReasoningRail already has asFragment prop for Plan 04 to refactor its content
  - Highlight state (highlightedBlockIndex) is wired and ready for bidirectional linking
  - proposalStore block reasoning available for rail rendering

## Self-Check: PASSED
