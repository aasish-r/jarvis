---
phase: 11-ai-day-planner-validator-proposal-ui
plan: 02
subsystem: frontend, backend
tags: [fastapi, react-query, localStorage, useSyncExternalStore, proposal-state]

# Dependency graph
requires:
  - phase: 11-ai-day-planner-validator-proposal-ui
    plan: 01
    provides: DayPlanner class, ProposedDayPlan schema, validator
provides:
  - POST /api/planner/ai-plan endpoint triggering DayPlanner.generate()
  - POST /api/planner/ai-plan/feedback endpoint logging user actions
  - generateAiPlan and submitAiPlanFeedback frontend API functions
  - proposalStore with localStorage persistence and useSyncExternalStore
  - useAiPlan hook managing full proposal lifecycle
affects: [11-03-proposal-ui, 11-04-approval-flow]

# Tech tracking
tech-stack:
  added: []
  patterns: [localStorage-backed-proposal-store, fire-and-forget-feedback-logging, block-to-slot-conversion]

key-files:
  created:
    - frontend/src/stores/proposalStore.ts
    - frontend/src/hooks/useAiPlan.ts
  modified:
    - backend/app/domains/planner/router.py
    - frontend/src/types/api.ts
    - frontend/src/api/planner.ts

key-decisions:
  - "Endpoint returns 200 for both success and generation failure (not 4xx for validator fails)"
  - "Uses settings.planning_model for LLM instantiation (supports model override via env)"
  - "Feedback logging is fire-and-forget in frontend (non-blocking UX)"
  - "proposalStore uses useSyncExternalStore pattern (matches plannerPageStore)"

patterns-established:
  - "AI endpoint returns domain-level error in 200 response body (not HTTP error codes)"
  - "localStorage proposal keyed by user+date with hydrate/persist lifecycle"
  - "Block-to-slot conversion: HH:MM times + date prefix = ISO datetime for createSlot"

requirements-completed: [AIPLAN-05, AIPLAN-07]

# Metrics
duration: 3min
completed: 2026-05-26
---

# Phase 11 Plan 02: Endpoint + Feedback Router + Frontend Hooks Summary

**Two backend POST endpoints wiring DayPlanner to the API layer, plus full frontend state management (types, API client, localStorage-backed proposal store, useAiPlan hook) connecting generation to slot CRUD**

## Performance

- **Duration:** 3 min
- **Started:** 2026-05-26T12:33:06Z
- **Completed:** 2026-05-26T12:36:04Z
- **Tasks:** 2
- **Files modified:** 5

## Accomplishments
- Extended planner router with POST /ai-plan (triggers DayPlanner.generate, returns 200 for success and failure alike) and POST /ai-plan/feedback (logs to ai_audit_logs)
- Added ProposedBlock, SkippedTask, ProposedDayPlan, AiPlanResponse, AiPlanFeedback TypeScript interfaces
- Created proposalStore with full lifecycle: setProposal, acceptBlock, rejectBlock, approveAll, rejectAll, clear, hydrate — persisted to localStorage keyed by user+date
- Created useAiPlan hook managing generate mutation, block acceptance (creates time_blocks via createSlot with source='ai'), rejection, bulk approve/reject, and query invalidation

## Task Commits

Each task was committed atomically:

1. **Task 1: Backend router endpoints for AI plan generation + feedback** - `7082e8e` (feat)
2. **Task 2: Frontend types + API + useAiPlan hook + proposalStore** - `035156f` (feat)

## Files Created/Modified
- `backend/app/domains/planner/router.py` - Extended with POST /ai-plan and POST /ai-plan/feedback, plus AiPlanRequest/AiPlanFeedbackRequest Pydantic models
- `frontend/src/types/api.ts` - Added ProposedBlock, SkippedTask, ProposedDayPlan, AiPlanResponse, AiPlanFeedback interfaces
- `frontend/src/api/planner.ts` - Added generateAiPlan() and submitAiPlanFeedback() API functions
- `frontend/src/stores/proposalStore.ts` - localStorage-backed proposal state with useSyncExternalStore pattern
- `frontend/src/hooks/useAiPlan.ts` - Full lifecycle hook: generate, accept/reject individual blocks, approve/reject all

## Decisions Made
- Backend endpoint returns 200 with `{error: true, violations: [...]}` for validation failures rather than 4xx — the request is valid, the generation just could not produce a valid plan
- Used `settings.planning_model` (with env override support) rather than hardcoded `settings.llm_model` for the DayPlanner LLM call
- Feedback submission in frontend is fire-and-forget (no await blocking UX) since it's advisory logging
- proposalStore.hydrate() loads from localStorage on hook mount; clear() removes on date change

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- useAiPlan hook ready for consumption by Plan 03 Proposal UI (Planner.tsx and ReasoningRail)
- proposalStore provides all state needed for overlay rendering (blocks + statuses)
- generateAiPlan API function provides the trigger for "Plan my day" button

---
*Phase: 11-ai-day-planner-validator-proposal-ui*
*Completed: 2026-05-26*
