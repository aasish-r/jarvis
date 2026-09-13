# Conversation UI regression recovery plan

## Continuation status

- [x] **1. Production evidence — done.** `jarvis.service` and Caddy are healthy; production logs show no API/frontend exception matching these reports. This is a frontend product/layout regression.
- [x] **2. Root-cause audit — done.** Two independent audits traced the relevant commits and current render paths.
- [x] **3. Design and scoped plan — done.** This file and the paired design record are the handoff point.
- [x] **4. Implement shared sizing and remove unwanted health surfaces — done.**
- [x] **5. Restore Planner and Tasks workspace behavior — done.**
- [ ] **6. Validate locally, commit, push, and verify the replacement CI/deploy — in progress.** Focused tests, frontend lint/build, backend Ruff, and desktop/mobile browser layout checks are complete; commit/push/CI/deploy remain.

## Constraints

- Work on `main`; preserve unrelated changes.
- Reuse `frontend/src/ui` tokens and primitives; run frontend lint before committing.
- This is visual-only recovery: do not alter API contracts, persistent health/sleep data, or planner slot behavior.
- Do not claim a production fix until the replacement SHA has passed CI, deployed, and the live routes are checked.

## 4. Shared sizing and unwanted health surfaces

### 4.1 Make every workspace consume the right zone

**File:** `frontend/src/components/AppShell.tsx`

In `SidePanel`, wrap the workspace `Outlet` in a `div` with `flex-1 min-w-0` (or the exact equivalent). The enclosing `aside` is already a flex row; the route must be an explicit growing child. Do not restore old shell-wide padding.

**Why:** Journal (`max-w-[640px]`) and WholeHealth (`max-w-6xl`) were not changed by the conversation commits. Their parent sizing changed, so this one shared repair fixes the root cause without per-page patches.

**Test:** extend `AppShell.test.tsx` to assert the workspace wrapper grows and does not constrain the `Outlet`.

### 4.2 Keep one Fitness capture path

**Files:**

- `frontend/src/viewComponents/WeightTrendView.tsx`
- `frontend/src/viewComponents/DeficitView.tsx`
- `frontend/src/viewComponents/NutritionLogView.tsx`
- `frontend/src/viewComponents/index.ts`
- matching frontend tests

Remove the three UI-only inline form/action renderings and their view-action metadata introduced by `2850c21`. Keep the read-only views and the existing `FitnessCaptureBox` on `/fitness` as the sole free-text capture surface. Do not remove backend capabilities unless a caller search proves they are exclusively dead UI metadata.

**Test:** Pane view tests confirm no separate capture textbox/action is rendered; Fitness test confirms `FitnessCaptureBox` remains.

### 4.3 Remove unwanted Mood and Sleep user surfaces

**Files:**

- `frontend/src/pages/MentalHealth.tsx`
- `frontend/src/pages/Sleep.tsx` (delete)
- `frontend/src/App.tsx`
- `frontend/src/components/TopNav.tsx`
- affected route/navigation/page tests

Remove the `mental.mood` query and section while preserving `MentalFocusDashboard`. Remove the Sleep import, route, navigation item, match path, page, and its dedicated frontend tests. Do not delete sleep records or backend endpoints.

**Test:** Mental page has no Mood landmark/component; TopNav has no Sleep link; `/sleep` is no longer an app route.

## 5. Planner and Tasks recovery

### 5.1 Let Planner fit its host and protect the grid

**Files:** `frontend/src/pages/Planner.tsx`, `frontend/src/components/TaskRail.tsx`, `frontend/src/components/ReasoningRail.tsx`, related planner tests.

Replace planner-owned `h-[calc(100vh-56px)]` with `h-full min-h-0` for loading and root states. At the width where the conversation leaves a constrained right zone, collapse/hide the 240px task and 260px reasoning rails so `TimeGrid` is the only required wide panel. Keep the rails at full workspace width and preserve TimeGrid row sizing/slot DnD.

**Test:** 1280px desktop with conversation expanded and collapsed: the time grid has positive usable width, no outer clipping, and its scroll surface remains internal.

### 5.2 Restore Tasks rather than tuning a broken replacement

**Files:** `frontend/src/pages/Tasks.tsx` and its tests; reuse the parent of commit `9e3a573` for the proven Week/Board implementation; preserve necessary `TasksWorkspaceContext`/`WorkspaceDnd` adaptations.

Restore the former Week + Board default, WeekStrip, goal/life-area filters, and URL semantics. Do not retain the unrequested List/Backlog/Today replacement simply because it exists. Replace its nested viewport-height calculation with inherited `h-full min-h-0` for the Board.

**Test:** default Tasks opens Week; filters operate; Board remains reachable, horizontally scrollable, and DnD works.

## 6. Verification and release

1. Run the affected Vitest suites (AppShell, Journal, WholeHealth, Fitness/view components, MentalHealth, TopNav/App, Sleep removal, Tasks, Planner).
2. Run `cd frontend && npm run lint`, frontend typecheck/build, plus required backend Ruff commands if backend metadata/tests change.
3. Use authenticated local browser validation at desktop and mobile widths for `/journal`, `/fitness`, `/mental-health`, `/health`, `/tasks`, and `/planner`; check both expanded and collapsed conversation states for planner/tasks.
4. Commit only these scoped files, push, inspect the exact replacement CI, then monitor its deployment and check live routes.

## Evidence for the next agent

- Shared flex regression: current `AppShell.tsx` workspace branch; introduced by the conversation shell (`7ea4155` / `ee057e5`).
- Unwanted Mood/Sleep: `dd6b2ca`.
- Separate inline fitness forms: `2850c21`.
- Tasks replacement: `9e3a573`; its parent contains the prior Week/Board UI.
- Production status audit: service restarted successfully at 12:38 UTC on 2026-09-13; no matching application error in logs.
