# Journal next-day planning — implementation plan

**Goal:** Deliver a 23:00 local Journal-to-Calendar planning handoff with reviewable task updates, tomorrow preferences, one bell reminder, and bounded tradeoff questions.

**Constraints:** Reuse existing Journal extraction, `compute_day()`, task update, notification upsert, Planner proposal UI, and Reasoning Rail. Every write is user-scoped. No accepted block may change without an explicit pending suggestion. Before any commit run the required backend Ruff checks and frontend lint.

## 1. Planning suggestion contract

Files: `backend/app/ai/{schemas,extraction}.py`, `backend/app/domains/suggestions/{schemas,service,router}.py`, `backend/tests/domains/test_suggestions.py`.

- Reuse `Suggestion` and its input-source deduplication; do not add a table or migration. Model only `task_update` and `tomorrow_candidate` with structured `parsed_data`.
- Add a narrow planning-filtered list/edit contract; validate priority 1–5, target task ownership, dates, and `prefer_tomorrow`.
- Extend approval to call the existing task-update service for task updates. Test source deduplication, cross-user rejection, edit-before-approve, ambiguous target selection, and idempotent dismissal.

## 2. Extract and schedule the planning handoff

Files: `backend/app/domains/journal/service.py`, `backend/app/core/scheduler.py`, `backend/app/domains/notifications/{service,router}.py`, notification tests, Journal tests.

- Extend the existing extraction output and journal service to create/update planning suggestions without disturbing ordinary suggestion deduplication.
- Replace the proposed 00:10 job with a per-user 23:00 job. Extract non-empty current-day Journal entries, isolate per-user failures, and always upsert the tomorrow reminder.
- Keep manual **Extract insights**. Reopen the notification only when its planning rows changed.
- Generalize the inbox allowlist so the new notification displays and can be marked read.
- Test timezone boundary, empty-entry reminder, one reminder per tomorrow, late manual refresh, and no duplicate extraction/reminder.

## 3. Planning review modal

Files: new `frontend/src/components/NextDayPlanningReviewModal.tsx`; `frontend/src/components/BellDropdown.tsx`; `frontend/src/api/{planningSuggestions,notifications}.ts`; `frontend/src/hooks/usePlanningSuggestions.ts`; `frontend/src/types/api.ts`; focused Vitest tests.

- Launch the modal from `next_day_plan` bell items; do not redirect to Journal or show unrelated suggestions.
- Provide editable task-change fields, approve/dismiss controls, close-without-mutation behavior, and a disabled Continue button until all relevant rows resolve.
- Continue navigates to tomorrow's planner with the Journal source id. Test focus restoration, mobile layout, resume behavior, and empty-Journal path.

## 4. Calendar context, one question, and protected replan

Files: `backend/app/domains/planner/{schemas,router,service}.py`, `backend/app/ai/day_planner.py`, `backend/tests/test_day_planner.py`, `frontend/src/{api/planner.ts,hooks/useAiPlan.ts,pages/Planner.tsx,components/ReasoningRail.tsx}` plus focused tests.

- Add approved tomorrow preferences to the day-planner prompt/context without changing task due dates.
- Detect material tradeoffs and return at most one structured question before generation. The response is part of the next generation request, not a freeform global chat.
- Exclude accepted blocks from automatic moves. Convert any requested conflict into a pending planning suggestion.
- On `from=journal`, generate immediately; render the question in Reasoning Rail or the existing editable proposal.
- Test preference inclusion, no-question happy path, one-question tradeoff, answer-to-proposal, and accepted-block protection.

## 5. Verify and release

- Run focused backend tests for planning suggestions, Journal scheduling, notifications, and day planner; then `cd backend && uv run ruff check . && uv run ruff format .` and the relevant full backend suite.
- Run Planner, Bell, modal, and Journal Vitest coverage; then `cd frontend && npm run lint`, typecheck, and build.
- Browser-check login, empty and populated Journal, 23:00 reminder state, edit/approve/dismiss/resume, tomorrow navigation, tradeoff and non-tradeoff drafts, accepted-block conflict, and mobile modal/Planner rail.
- Commit only scoped files, push only after approval, and report the exact-sha CI and deployment outcomes separately.
