# Suggestions domain

Owns the review queue ("bell") for AI-extracted items: a staged `Suggestion` is auto-materialized into its owning domain when confident enough, or held `pending` for the user to approve, edit, or dismiss. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Suggestion`.
- `schemas.py` — `SuggestionResponse`, edit and bulk-action payloads.
- `service.py` — extraction staging, per-type materializers (`REGISTRY`), approve/dismiss/bulk, goal-nudge generation.
- `coaching.py` — the coaching bell items (#179): type strings, `parsed_data` builders, creators/dedupe/caps, bell ordering and expiry, deterministic copy.
- `first_run.py` — lazy first-observation staging (#180): `first_run_pending` and the idempotent `ensure_first_observation`, which composes the coaching detector with `create_coaching_offer` and the one-shot signal-state write.
- `router.py` — HTTP surface, mounted at `/api/suggestions`.

## Model and invariants

- `Suggestion.status` is `pending | approved | dismissed`; `resolved_at` is set on approve/dismiss.
- `type` selects a `Materializer` in `REGISTRY`: `task`, `task_action`, `task_update`, `workout`, `meal`, `meal_skip`, `weight`, `sleep`, `mood`/`mental`, `event`, `fitness_milestone`, `goal_progress`, `goal_nudge`, `learning`, `learning_evidence`, `tomorrow_candidate`, `physical_health_issue`, `mental_health_issue`, and the three coaching types below.
- **Coaching types (#179)** are ordinary `Suggestion` rows, never notification kinds or a second inbox. Their type-specific fields live in `parsed_data`:
  - `coaching_check_back` — `task_id` (required), `what`, `due_at`, `expires_at`, `signal_kind="task_overdue"`, `allowed_outcomes` (`done|dropped`), `one_tap_done=true`, `delivery` (`priority_bell` on the first raise, `bell` after an ignore — never a push). Raised by `suggestions/check_backs.py` the day after a task's `due_date` passes (#183); **opened**, never approved (the Conversation seed route). Dismissing hides it without touching the task and is recorded as an `ignored` delivery event, which feeds the signal framework; skipping snoozes the check one day.
  - `coaching_candidate` — `quote`, `what`, `due_at`, `source_date`, `signal_kind="journal_candidate"`, `expires_at` (14 days). Approving creates one ordinary **task** through the tasks domain's create seam (title=`what`, `due_date`=`due_at`, `source_id`=the journal source); dismissing discards it. Created by #181's journal mining via `coaching.create_coaching_candidate` for both explicit and ambiguous intentions — mining never creates a task silently.
  - `coaching_offer` — `signal_kind`, optional `ref_type`/`ref_id`, `what`, `proposal`, `expires_at` (7 days). Approving seeds the planner conversation with the coach's wording; dismissing discards it. Created by detectors via `coaching.create_coaching_offer`; #180's first observation is a ref-less `coaching_offer` with `signal_kind="first_observation"`.
- `confidence >= AUTO_MATERIALIZE_CONFIDENCE` (0.70) with a single resolved target auto-commits; otherwise the item is staged as `pending`.
- `input_source_id` links back to the originating `input_sources` row; `goal_id` links a goal where relevant.
- Orphan `goal_progress` suggestions (no goal) are demoted to `type="event"` with `event_type="reflection"`.
- `task_action` auto-dispatch requires confidence >= 0.70 and at most one candidate target.

## Endpoints (`/api/suggestions`)

- `GET ""`, `GET /count` — pending list and badge count. The list is returned in bell order: `coaching_check_back` → `coaching_candidate` → `coaching_offer` → every other suggestion (newest first within a rank); expired coaching items are hidden from both list and count (server-side expiry, no writes on read, except the one-time first-observation evaluation described below).
- `GET /planning`, `PATCH /{id}/planning` — journal-scoped `task_update` / `tomorrow_candidate` suggestions for day planning.
- `PATCH /{id}` — reparse free text through the extraction engine; health-issue types are rejected.
- `POST /{id}/approve` — materialize into the owning domain (409 if already resolved, 400 on invalid data; a `coaching_check_back` returns `409 {"error":"opened_not_approved"}`).
- `POST /{id}/dismiss` — mark dismissed.
- `POST /bulk` — approve/dismiss in one call; invalid entries are skipped.

These are JWT-only. The Android bell reaches the same pending list and the same
approve/dismiss behaviour through the device-token-reachable Conversation API
(ADR-0029, #142): `GET /api/conversation` embeds the pending list as
`pending_suggestions`, and `POST /api/conversation/pending-actions/{id}/approve|reject`
delegates back to `approve_suggestion` / `dismiss_suggestion` here.

## Behavior and gotchas

- `materialize_or_stage_extracted_item` is the shared staging seam for the Journal and Fitness capture paths.
- The Journal extraction stages a **cross-day task duplicate** as an ordinary pending `task` suggestion instead of creating the task again: the item repeats a task from another entry (active, or completed in the last 30 days), so `parsed_data.similar_task` (`id`, `reference_number`, `title`, `status`) names the task it duplicates and the bell shows it for the user to approve or dismiss. Approving it creates the task through the same materializer as any other `task` suggestion.
- Reparse builds its `ExtractionEngine` from `get_llm_client(settings.extraction_model)` and `generate_goal_nudges` builds its `GoalNudgeComposer` from `get_llm_client(settings.simple_model)` (ADR-0010); both resolve the user's local day through `app.core.time.today` (ADR-0008).
- Health extraction types are only accepted when the source `InputSource.type == "journal"`.
- Low-quality meal extractions always stage, even at high confidence (unresolved ingredient / zero-kcal guard).
- Materializers delegate to owning-domain services and emit that domain's Effects; suggestion writes emit the `suggestions` Effect. The `task` materializer routes through the tasks domain's `apply_task_action` create seam, so the dispatcher owns the status default and the done-stamp rather than restating them here.
- `generate_goal_nudges` creates `goal_nudge` suggestions for inactive goals (`parsed_data.action="activate"`) and active goals with no recent `GoalProgress` (`parsed_data.action="park_or_keep"`). It is unprompted coach contact, so it is gated by the user's global push level (#170): below `Initiation.GOAL_NUDGE` (level 4) it returns early and stages nothing, and the composer is told the user's real level.
- **Goal-nudge approve vs dismiss.** Approving either variant is the *keep it active* answer: the goal is set `active`, `finished_at` is cleared, and the `goals` Effect is declared when that changes anything (re-applying is idempotent). Parking is not a goal status and has no approve implementation — a nudge whose action is neither `activate` nor `park_or_keep` raises `ValueError`, so `POST /{id}/approve` returns 400 and the row stays `pending` instead of reporting a no-op as approved. Dismissing is the silent resolution: it marks the suggestion `dismissed` and deliberately leaves goal state untouched. Either resolution sets `resolved_at`, and generation will not stage another nudge for that goal for `GOAL_NUDGE_COOLDOWN_DAYS` (14, matching the default slippage window); after the window a still-stale goal is nudged again. Pending nudges also suppress restaging, as before. (The generic approve guard refuses to mark `ok=False` materializations approved, except `task_action`, whose payload exposes `dispatched` instead.)
- Coaching creators are the only path that creates coaching rows; they write the `suggestions` Effect, never signal state (the raise/ignore bookkeeping belongs to the delivery path in `suggestions/check_backs.py` and `dismiss_suggestion`, #183), and never create a `Notification`. Caps: at most 5 pending coaching items overall (no queue/eviction — a creator returns `None` past the cap), one pending check-back per overdue task, candidate dedupe on `(journal source, quote)`, offer dedupe on `(signal_kind, ref_type, ref_id)`.
- **First run (#180):** `GET /api/suggestions`, `GET /api/suggestions/count` and `GET /api/conversation` evaluate `ensure_first_observation` *before* the pending read. If the user has never received a coach-initiated item (no raised coaching signal state, no coaching suggestion of any type) and the coaching detector finds a grounded planner observation, it stages exactly one `coaching_offer` (`signal_kind="first_observation"`) and marks the raise; the route commits and returns the item. No grounded observation/consent off/push level 1 ⇒ nothing is written and the bell is empty. The observation wins before ordinary coaching deliveries because it is created first in that evaluation path. This is the only write a bell read can perform, and it happens at most once per user.
- The check-back seed route is `POST /api/conversation/coaching/check-backs/{id}/seed` (conversation domain); it validates the task is still open, persists the question, leaves the suggestion pending, and appends an `opened` coaching delivery event (#183). The `check_back` metadata block and message-metadata column are still future (M6).
- `tomorrow_candidate` approval materializes nothing — it keeps the reviewed preference on the Journal suggestion for the planner to read.

## Frontend

- `api/suggestions.ts`, `hooks/useSuggestions.ts`, `useApproveSuggestion.ts`, `useUpdateSuggestion.ts`, `usePlanningSuggestions.ts`.
- Bell surfaces: `components/BellDropdown.tsx` (mounted in `AppShell.tsx`), `BellCard.tsx`, `HealthSuggestionCard.tsx`, `SuggestionReviewModal.tsx`.

## Tests

- Backend: `backend/tests/domains/test_suggestions.py`, `test_coaching_suggestions.py`, `test_coaching_check_backs.py`, `test_first_run_bell.py`, `test_task_action_materializer.py`; `backend/tests/test_suggestion_judge.py`, `test_goal_nudges.py`, `test_goal_nudge_composer.py`, `test_push_level.py`. The device-token bell read/resolve lives in `backend/tests/test_conversation.py` (it exercises this domain through the Conversation route).
- Frontend: `frontend/src/__tests__/SuggestionReviewModal.test.tsx`, `BellCard.test.tsx`, `components/BellDropdown.test.tsx`, `components/HealthSuggestionCard.test.tsx`, `hooks/useApproveSuggestion.test.tsx`; coaching card ordering/labels/seed-navigation are covered in `BellDropdown.test.tsx`.
