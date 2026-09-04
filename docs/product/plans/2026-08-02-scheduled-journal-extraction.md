# Scheduled Journal Extraction Implementation Plan

**Goal:** Quietly extract reviewable suggestions from a completed Journal day at 00:10 local time, without per-save LLM calls or a new insight subsystem.

**Architecture:** Reuse `InputSource`, `trigger_extraction`, the current minute scheduler, and the existing suggestions/bell review flow. The only new state is the existing string status value `stale`; no table, API, or frontend review component is added.

## Constraints

- Every query remains user-scoped.
- AI output remains pending review; no automatic materialization.
- The scheduled path uses `LiteLLMClient` and existing audit logging via `trigger_extraction`.
- Scheduled suggestion creation uses the existing Telegram behavior; device-level notification preferences control overnight interruption.
- The established 22:00 daily/weekly/monthly reflection job remains behaviorally unchanged.
- Before committing: `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`.

## File map

| File | Change |
| --- | --- |
| `backend/app/domains/journal/service.py` | Mark changed extracted entries stale; list and run one eligible prior-day entry. |
| `backend/app/core/scheduler.py` | Invoke scheduled Journal extraction at user-local 00:10. |
| `backend/tests/domains/test_journal.py` | Cover stale-on-edit and unchanged-save behavior. |
| `backend/tests/domains/test_gcal_scheduler.py` (or current scheduler test module) | Cover local-time boundaries, eligibility, failure isolation, and existing reflection non-regression. |
| `frontend/src/components/{BellDropdown,BellCard,SuggestionReviewModal}.tsx` and tests | Keep the bell compact and move suggestion detail/review into an accessible modal. |
| `frontend/src/{pages/Journal.tsx,hooks/useJournal.ts}` and tests | Remove today's persistent extraction control; expose historical pending/stale/failed recovery only. |

## Task 1: Preserve the real extraction state

- [x] Add focused tests: an extracted entry changed through `upsert_entry` becomes `stale`; saving identical text remains `extracted`; a new entry remains `pending`.
- [x] Update `upsert_entry` to compare old/new content before setting `stale`.
- [x] Reuse the existing per-user/date Journal lookup, accepting only one non-blank entry with `pending` or `stale` status.
- [x] Run the focused Journal tests.

## Task 2: Reuse the existing extraction behavior

- [x] Call the existing `trigger_extraction` unchanged from the scheduled path, preserving its audit, suggestion judge, and normal Telegram delivery behavior.
- [x] Cover the scheduled call boundary and retain existing manual-extraction suggestion coverage.
- [x] Run the focused Journal/suggestion tests.

## Task 3: Schedule exactly one completed-day attempt

- [x] Add `extract_journal_for_user(user_id, entry_date)` that opens its own DB session, finds the eligible entry, calls `trigger_extraction`, and commits only when there is work.
- [x] Extend `_scheduled_reflections_job` rather than creating a second minute job. At `00:10` local time, pass the preceding local date to the helper.
- [x] Keep the current per-user `try/except`; a Journal failure logs and does not skip later users or daily/weekly/monthly branches.
- [x] Add an Asia/Kolkata local-time boundary test and run scheduler/reflection regression tests.

## Task 4: Make the bell a compact inbox with a review modal

- [x] Write component tests for opening a suggestion from the bell, displaying its type/details, Escape close, focus trapping, and focus return to the bell trigger.
- [x] Create `SuggestionReviewModal` using the repository's existing dialog pattern. Reuse `BellCard`'s `SuggestionDetails`, the existing body-text edit/reparse mutation, and existing health/fitness specialised paths; do not create a generic parsed-data PATCH API.
- [x] Change bell rows from inline expansion to `onOpen`. Opening closes the dropdown and mounts the modal. After approval/dismiss, invalidate existing suggestion queries and return focus to the bell.
- [x] Keep the Journal page unchanged. Browser-check bell review from `/journal` after `/login` at desktop and mobile widths.

## Task 5: Keep Journal writing-first

- [x] Replace today's persistent **Extract insights** button with no extraction action.
- [x] On selected past dates, render a small secondary **Extract now** action only for `pending` or `stale`, and **Retry extraction** only for `failed`; render nothing for `extracted`.
- [x] Retain the existing manual extract mutation and outbound behavior for those recovery actions. Add Journal tests for today and pending states.
- [x] Browser-check a current day and a populated historical pending entry from `/journal` after `/login`.

## Task 6: Verify and release

- [x] Run focused backend tests, the affected full backend tests, `ruff check`, and `ruff format`.
- [x] Run frontend tests, `npm run lint`, typecheck, and build.
- [x] Confirm the 22:00 daily/weekly/monthly scheduler tests remain green.
- [ ] Commit scoped files, push the approved branch, and inspect the CI run for the exact pushed SHA.

## Deliberate V1 ceiling

There is no automatic catch-up after 00:10. Add one only when missed overnight extraction becomes a measured problem; it needs an explicit cutoff and rerun/deduplication UX, not a silent retry that changes prior suggestions unexpectedly.
