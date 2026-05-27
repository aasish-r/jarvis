---
phase: 10-planner-page-ui-manual-mode
plan: 05
subsystem: frontend/planner, backend/settings
tags: [onboarding, empty-state, setup-card, settings]
dependency_graph:
  requires: [10-02, 10-03]
  provides: [planner-setup-card, show_planner_setup-setting]
  affects: [frontend/src/pages/Planner.tsx, backend/app/domains/settings/]
tech_stack:
  added: []
  patterns: [useCallback-dismiss, ref-guard-auto-dismiss, overlay-with-opacity-fade]
key_files:
  created:
    - frontend/src/components/PlannerSetupCard.tsx
    - backend/alembic/versions/36ea396680cc_add_show_planner_setup_to_user_settings.py
  modified:
    - frontend/src/types/api.ts
    - frontend/src/pages/Planner.tsx
    - backend/app/domains/settings/models.py
    - backend/app/domains/settings/schemas.py
decisions:
  - "show_planner_setup as explicit boolean column (not JSON blob) for queryability"
  - "Auto-dismiss uses useRef guard to prevent repeated triggers on re-renders"
  - "Step 3 CTA dismisses overlay (grid already visible behind) rather than navigating away"
metrics:
  duration: 5m
  completed: 2026-05-25
  tasks_completed: 2
  tasks_total: 2
  files_created: 2
  files_modified: 4
---

# Phase 10 Plan 05: Planner Setup Card (Onboarding Overlay) Summary

**One-liner:** 4-step onboarding checklist overlay with real-state-driven completion, fade animation, and server-side dismissal persistence via show_planner_setup setting.

## What Was Built

1. **Backend `show_planner_setup` setting** -- Added a boolean column to `UserSettings` (default `True`) with Alembic migration, exposed through GET/PATCH /api/settings. New users see the setup card; dismissal persists server-side.

2. **PlannerSetupCard component** -- A centered overlay card with 4 numbered steps:
   - Step 1 (Account): Always complete (user is logged in)
   - Step 2 (GCal): Checks `useGCalConnection` hook for "connected" status
   - Step 3 (Schedule task): Checks `hasScheduledBlocks` prop (any blocks in day plan)
   - Step 4 (Guidelines): Checks `useGuidelines` for non-empty array

   Step icons reflect state: gold checkmark (done), gold-bordered number (active), disabled number (pending). CTA button shown only for the active step. Dismiss link at bottom persists to settings.

3. **Planner page integration** -- Grid renders at 25% opacity behind the setup card. Once dismissed or all steps complete, the card fades out (opacity + scale(0.96) + translateY(-8px) over 300ms) and the grid becomes fully interactive.

## Commits

| # | Hash | Message |
|---|------|---------|
| 1 | 15a6186 | feat(10-05): add show_planner_setup setting for onboarding card dismissal |
| 2 | 465843d | feat(10-05): add PlannerSetupCard onboarding overlay with 4-step checklist |

## Deviations from Plan

None -- plan executed exactly as written.

## Verification

- TypeScript `tsc --noEmit` passes with zero errors
- ESLint passes with zero errors/warnings
- Backend settings module imports cleanly
- Ruff check + format pass for settings domain

## Self-Check: PASSED

All created files exist. Both commits verified in git log.
