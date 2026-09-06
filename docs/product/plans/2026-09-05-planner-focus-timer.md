# Planner focus timer — implementation plan

## Scope

Implement the approved Planner-header focus timer and finish-to-details-to-check-in flow. No dependency additions.

## Task 1: Persist lifecycle

- Add an Alembic migration making `time_blocks.ends_at` nullable and adding the per-user partial unique in-progress index.
- Extend planner status/types/schemas and response serialization for `in_progress` plus nullable `ends_at`.
- Add service methods and start/finish routes; use server `now`, ownership checks, transactional conflict handling, and notification suppression.
- Tests: start, duplicate start, reload/list visibility, finish, non-owner/non-running failure, and no notifications for in-progress blocks.

## Task 2: Render and control the live block

- Add thin API wrappers and a `useFocusSession` mutation/query helper alongside current Planner hooks.
- Add `Start focus` to `PlannerHeader`; pass a start handler from `Planner`.
- Teach `TimeGrid`/`GridBlock` to render `in_progress` blocks with `Date.now()` as temporary visual end; do not allow resize, drag, delete, or manual editor opening while it runs.
- Tests: start button state, recovered running block, elapsed label, and no per-tick API call.

## Task 3: Finish, detail, check-in

- End calls finish, updates/refetches the day plan, and opens the existing `SlotEditor` for the returned block.
- On successful detail update, open the existing `SessionFeedbackForm` with `mode="focus_checkin"`; retain current optional-rating behavior.
- Tests: finish opens editor, saving details opens check-in, close paths preserve the finished block.

## Verification

- Focused backend tests and affected frontend Vitest tests.
- `cd backend && uv run ruff check . && uv run ruff format .`
- `cd frontend && npm run lint`, typecheck, and production build.
- Authenticated local browser: start, refresh, second-tab recovery, finish/details/check-in, close/retry error, desktop and mobile Planner. Inspect console/network errors and an adjacent Planner editing flow.

## Commit boundary

One scoped feature commit after all checks pass; inspect its pushed CI and deploy separately before claiming release.
