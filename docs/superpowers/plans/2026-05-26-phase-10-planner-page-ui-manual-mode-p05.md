# Phase 10 Plan 05: Planner Setup Card (Onboarding Overlay)

> **STATUS: ARCHIVED — completed 2026-05-26**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md](../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md)

---

## Original Plan

---
phase: 10-planner-page-ui-manual-mode
plan: 05
type: execute
wave: 3
depends_on: [10-02, 10-03]
files_modified:
  - frontend/src/components/PlannerSetupCard.tsx
  - frontend/src/pages/Planner.tsx
  - frontend/src/types/api.ts
  - backend/app/core/settings_service.py
autonomous: true
requirements: [PLAN-08, PLAN-10]

must_haves:
  truths:
    - "When planner has no GCal connected, no tasks scheduled, and no guidelines set, a setup card overlay appears (D-13)"
    - "Setup card shows 4 numbered steps: account (always done), GCal, schedule task, guidelines (D-11)"
    - "Each step has a checkmark when completed, a CTA button when active, and is disabled when pending"
    - "Dismiss link ('I'll set this up later') fades the card and persists dismissal in user settings"
    - "Once all 4 steps are completed, the card auto-dismisses with the same fade animation"
    - "The grid renders at 25% opacity behind the setup card"
  artifacts:
    - path: "frontend/src/components/PlannerSetupCard.tsx"
      provides: "Centered onboarding overlay with 4-step checklist and dismiss behavior"
      min_lines: 60
    - path: "frontend/src/types/api.ts"
      provides: "show_planner_setup field in UserSettings + UserSettingsUpdate"
  key_links:
    - from: "frontend/src/components/PlannerSetupCard.tsx"
      to: "frontend/src/hooks/useSettings.ts"
      via: "reads show_planner_setup, calls update to persist dismissal"
      pattern: "useSettings"
    - from: "frontend/src/components/PlannerSetupCard.tsx"
      to: "frontend/src/hooks/useGCalConnection.ts"
      via: "checks GCal connection status for step 2 completion"
      pattern: "useGCalConnection"
    - from: "frontend/src/pages/Planner.tsx"
      to: "frontend/src/components/PlannerSetupCard.tsx"
      via: "renders setup card overlay when conditions met"
      pattern: "PlannerSetupCard"
---

<objective>
Build the onboarding setup card (three empty states expressed as a single checklist overlay) and wire the show_planner_setup setting, so new users see clear guidance and never encounter a blank grid.

Purpose: PLAN-08 mandates three explicit empty states with CTAs -- never a blank grid. The setup card is the user's first experience. The backend due_date field needed for urgency tiers was already added in Plan 10-01.

Output: PlannerSetupCard component with step logic and dismissal persistence, backend settings extension for show_planner_setup, and wiring into the Planner page.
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
<!-- Settings interface -->
From frontend/src/types/api.ts:
```typescript
export interface UserSettings {
  id: string;
  push_level: number;
  enabled_widgets: string[];
  rail_collapsed_by_page: Record<string, boolean>;
  telegram_chat_id: string | null;
  telegram_linked: boolean;
}

export interface UserSettingsUpdate {
  push_level?: number;
  enabled_widgets?: string[];
  rail_collapsed_by_page?: Record<string, boolean>;
}
```

From frontend/src/hooks/useSettings.ts:
```typescript
export function useSettings(): {
  settings: UserSettings | null;
  loading: boolean;
  update: (data: UserSettingsUpdate) => Promise<UserSettings>;
}
```

From frontend/src/hooks/useGCalConnection.ts:
```typescript
export function useGCalConnection(): UseQueryResult<{
  status: "connected" | "reauth_required" | "not_connected";
  // ...
}>
```

UI-SPEC empty state contract:
- Setup card centered over faded 25% opacity grid
- 4 steps: account (always done), GCal, schedule task, guidelines
- Step icon states: Done (gold bg + white checkmark), Active (chip bg + gold border), Pending (chip bg + disabled text)
- Dismiss: "I'll set this up later -- show me the planner" footer link
- Fade animation: opacity 0, scale(0.96) translateY(-8px), 300ms ease
- Card: bg-bg-card, 1px border-border-default, rounded-lg, padding 28px 32px, max-w 400px, shadow
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: Backend show_planner_setup setting + frontend type updates</name>
  <files>backend/app/core/settings_service.py, frontend/src/types/api.ts</files>
  <read_first>
    - backend/app/core/settings_service.py (check how user settings are stored -- need to add show_planner_setup field)
    - backend/app/core/models.py (UserSettings model if separate from service)
    - frontend/src/types/api.ts (add show_planner_setup to UserSettings/UserSettingsUpdate)
  </read_first>
  <action>
    1. In `backend/app/core/settings_service.py` (or wherever user settings are managed):
       - Add `show_planner_setup: bool = True` as a new settings field (defaults to True for new users)
       - Ensure GET /settings includes it and PATCH /settings can update it

    2. In `frontend/src/types/api.ts`:
       - Add `show_planner_setup: boolean` to `UserSettings` interface
       - Add `show_planner_setup?: boolean` to `UserSettingsUpdate` interface
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/backend && python -c "from app.core.settings_service import *; print('OK')" && cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - Backend settings endpoint accepts and returns `show_planner_setup` field
    - frontend/src/types/api.ts UserSettings has `show_planner_setup: boolean`
    - frontend/src/types/api.ts UserSettingsUpdate has `show_planner_setup?: boolean`
    - `npx tsc --noEmit` passes in frontend
  </acceptance_criteria>
  <done>Backend settings include show_planner_setup for dismissal persistence. Frontend types updated to match.</done>
</task>

<task type="auto">
  <name>Task 2: PlannerSetupCard component + Planner page integration</name>
  <files>frontend/src/components/PlannerSetupCard.tsx, frontend/src/pages/Planner.tsx</files>
  <read_first>
    - frontend/src/pages/Guidelines.tsx (lines 211-236 -- analog for empty state card styling)
    - frontend/src/components/GCalReauthBanner.tsx (CTA button styling reference)
    - frontend/src/hooks/useSettings.ts (read show_planner_setup, call update to dismiss)
    - frontend/src/hooks/useGCalConnection.ts (check step 2 completion)
    - frontend/src/hooks/useGuidelines.ts (check step 4 completion -- any guideline exists)
    - frontend/src/pages/Planner.tsx (current state -- add setup card overlay)
    - .planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md (empty state contract section)
  </read_first>
  <action>
    Create `frontend/src/components/PlannerSetupCard.tsx`:
    - Props: `hasScheduledBlocks: boolean`, `onDismiss: () => void`
    - Internal hooks: `useGCalConnection()` for step 2, `useGuidelines()` for step 4
    - Step completion logic:
      - Step 1 (Account): always complete (user is logged in)
      - Step 2 (GCal): complete if gcalConnection.data?.status === "connected"
      - Step 3 (Schedule task): complete if `hasScheduledBlocks` is true
      - Step 4 (Guidelines): complete if guidelines array has length > 0
    - Active step: first incomplete step (step 2, 3, or 4)
    - Step icon rendering:
      - Done: `w-7 h-7 rounded-full bg-accent-gold flex items-center justify-center` + white checkmark SVG
      - Active: `w-7 h-7 rounded-full bg-bg-chip border-[1.5px] border-accent-gold-pale flex items-center justify-center` + gold number
      - Pending: `w-7 h-7 rounded-full bg-bg-chip flex items-center justify-center` + `text-text-disabled` number
    - Step content: label + description + optional CTA button (only for active step)
      - Step 2 CTA: "Connect Google Calendar" button navigates to /settings (where GCal OAuth flow lives)
      - Step 3 CTA: "Schedule your first task" button just dismisses card (grid is visible behind)
      - Step 4 CTA: "Set up Guidelines" button navigates to /guidelines
    - CTA button styling: `px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover`
    - Dismiss footer: "I'll set this up later -- show me the planner" link with `text-[11px] text-text-muted hover:text-text-primary`
    - On dismiss: call `onDismiss()` which triggers the settings update
    - Auto-dismiss: when all 4 steps complete, trigger dismiss after 500ms delay
    - Fade animation: wrapper div with state-driven class. On dismiss, add class that applies `opacity: 0; transform: scale(0.96) translateY(-8px); transition: all 300ms ease; pointer-events: none`. After 300ms, remove from DOM.
    - Card container CSS: `bg-bg-card border border-border-default rounded-lg shadow-[0_4px_12px_rgba(45,42,38,0.08)]` with padding `p-7` (28px), `max-w-[400px] w-full`
    - Title: "Get started with your planner" in `font-serif text-[18px] font-normal text-text-primary mb-4`
    - Steps list: `space-y-4`

    Update `frontend/src/pages/Planner.tsx`:
    - Import PlannerSetupCard
    - Determine whether to show setup card: `settings?.show_planner_setup !== false` AND NOT all steps are already complete
    - When showing setup card:
      - Wrap the three-column layout in a `relative` container
      - Render the grid at `opacity-25` (Tailwind class)
      - Render PlannerSetupCard in an `absolute inset-0 flex items-center justify-center z-20` overlay
    - On dismiss: call `settingsUpdate({ show_planner_setup: false })`
    - Pass `hasScheduledBlocks={dayPlan.scheduled_blocks.length > 0}` to PlannerSetupCard
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/components/PlannerSetupCard.tsx renders 4 steps with correct completion logic
    - frontend/src/components/PlannerSetupCard.tsx step 1 is always marked complete
    - frontend/src/components/PlannerSetupCard.tsx step 2 checks GCal connection status
    - frontend/src/components/PlannerSetupCard.tsx step 3 checks hasScheduledBlocks prop
    - frontend/src/components/PlannerSetupCard.tsx step 4 checks guidelines array length
    - frontend/src/components/PlannerSetupCard.tsx shows CTA button only on active step
    - frontend/src/components/PlannerSetupCard.tsx dismiss link triggers onDismiss callback
    - frontend/src/components/PlannerSetupCard.tsx fade animation uses opacity + scale + translateY over 300ms
    - frontend/src/pages/Planner.tsx renders grid at opacity-25 when setup card is visible
    - frontend/src/pages/Planner.tsx persists dismissal via settingsUpdate({ show_planner_setup: false })
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>Setup card overlay appears for new users with 4-step checklist. Each step reflects real state (GCal connected, tasks scheduled, guidelines set). Dismiss persists to settings. Grid visible behind at 25% opacity.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| Settings persistence | show_planner_setup stored server-side, read on page load |
| GCal status check | Setup card reads connection status to determine step 2 |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-10-11 | Information Disclosure | PlannerSetupCard GCal status check | accept | GCal connection status is the current user's own data; no cross-user leakage |
| T-10-12 | Tampering | show_planner_setup setting bypass | accept | Setting only controls onboarding card visibility; no security impact if tampered |
</threat_model>

<verification>
- Frontend `npx tsc --noEmit` passes
- Backend settings service accepts show_planner_setup field
- Setup card renders correctly with step completion logic
- Dismiss persists across page refreshes
</verification>

<success_criteria>
The onboarding setup card provides clear guidance for new users. Three empty states (GCal, tasks, guidelines) are expressed as a single checklist with CTAs. Dismissal persists server-side.
</success_criteria>

<output>
Create `.planning/phases/10-planner-page-ui-manual-mode/10-05-SUMMARY.md` when done
</output>

---

## Execution Summary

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
