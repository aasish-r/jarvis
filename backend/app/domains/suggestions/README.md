# Suggestions domain

Owns the review queue ("bell") for AI-extracted items: a staged `Suggestion` is auto-materialized into its owning domain when confident enough, or held `pending` for the user to approve, edit, or dismiss. Journal action items arrive from the LLM extraction engine like every other extracted item — there is no separate miner (ADR-0040). This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Suggestion`.
- `schemas.py` — `SuggestionResponse`, edit and bulk-action payloads.
- `service.py` — extraction staging, per-type materializers (`REGISTRY`), approve/dismiss/bulk, goal-nudge generation.
- `coaching.py` — the coaching bell items (#179): type strings, `parsed_data` builders, creators/dedupe/caps, bell ordering and expiry, deterministic copy.
- `first_run.py` — lazy first-observation staging (#180): `first_run_pending` and the idempotent `ensure_first_observation`, which composes the coaching detector with `create_coaching_offer` and the one-shot signal-state write.
- `router.py` — HTTP surface, mounted at `/api/suggestions`.

## Model and invariants

- `Suggestion.status` is `pending | approved | dismissed`; `resolved_at` is set on approve/dismiss.
- `type` selects a `Materializer` in `REGISTRY`: `task`, `task_action`, `task_update`, `workout`, `meal`, `meal_skip`, `weight`, `sleep`, `mood`/`mental`, `event`, `fitness_milestone`, `goal_progress`, `goal_nudge`, `learning`, `learning_evidence`, `tomorrow_candidate`, `physical_health_issue`, `mental_health_issue`, and the two coaching types below.
- **Coaching types (#179)** are ordinary `Suggestion` rows, never notification kinds or a second inbox. Their type-specific fields live in `parsed_data`:
  - `coaching_check_back` — `task_id` (required), `what`, `due_at`, `expires_at`, `signal_kind="task_overdue"`, `allowed_outcomes` (`done|dropped`), `one_tap_done=true`, `delivery` (`priority_bell` on the first raise, `bell` after an ignore — never a push). Raised by `suggestions/check_backs.py` the day after a task's `due_date` passes (#183); **opened**, never approved (the Conversation seed route). Dismissing hides it without touching the task and is recorded as an `ignored` delivery event, which feeds the signal framework; skipping snoozes the check one day.
  - `coaching_offer` — `signal_kind`, optional `ref_type`/`ref_id`, `what`, `proposal`, `expires_at` (7 days). Approving seeds the planner conversation with the coach's wording; dismissing discards it. Created by detectors via `coaching.create_coaching_offer`; #180's first observation is a ref-less `coaching_offer` with `signal_kind="first_observation"`.
- **Retired types are hidden.** `RETIRED_SUGGESTION_TYPES` (currently only `coaching_candidate`) is filtered out of the pending list and count, so a still-pending row in a database that has not run the retirement migration never renders a dead affordance; the migration dismisses it.
- `confidence >= AUTO_MATERIALIZE_CONFIDENCE` (0.70) with a single resolved target auto-commits; otherwise the item is staged as `pending`.
- `input_source_id` links back to the originating `input_sources` row; `goal_id` links a goal where relevant.
- Orphan `goal_progress` suggestions (no goal) are demoted to `type="event"` with `event_type="reflection"`.
- `task_action` auto-dispatch requires confidence >= 0.70 and at most one candidate target.

## Endpoints (`/api/suggestions`)

- `GET ""`, `GET /count` — pending list and badge count. The list is returned in bell order: `coaching_check_back` → `coaching_offer` → every other suggestion (newest first within a rank); expired coaching items are hidden from both list and count (server-side expiry, no writes on read, except the one-time first-observation evaluation described below).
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

## Journal-derived suggestions

- **One extractor.** Journal action items are extracted by the LLM `ExtractionEngine` (`app/ai/extraction.py`) and staged through `materialize_or_stage_extracted_item` on the live path; there is no deterministic journal miner and no `coaching_candidate` type. #181's heuristic (and its `journal_mine_markers` content-hash table) was deleted because the engine already extracts action items with high precision and recall, while the parallel path produced junk and duplicated the extractor (ADR-0040). One extractor now owns journal action items; the "coaching owns promise extraction" split from #181 is overturned.
- **A live run that materializes leaves a receipt.** The live seam still auto-commits a confident single item through `materialize_or_stage_extracted_item`; the journal domain now records one owned `extraction_receipts` row per run that created records, and the Journal shows it with an Undo (`domains/journal/README.md`). This is the visible/undoable ledger for the silent auto-write path, **not** a second write path and not a change to this domain's contract: `AUTO_MATERIALIZE_CONFIDENCE` (0.70), staging, the low-quality-meal guard and the bell all stay exactly as they are. The receipt lists only created records, counts (never lists) the pending suggestions the same run staged, and an undo of the receipt never approves, dismisses or otherwise resolves a staged suggestion.
- **Durable extraction backlog.** The `journal` domain's nightly per-user pass (`journal.service.extract_journal_backlog_for_user`, invoked by `extract_journal_backlog` in `_scheduled_reflections_job` at the user's local 23:00 after that day's extraction) drains entries whose `extraction_status` is `pending`, `stale` or `failed` and whose `date` is within `journal_backlog_max_age_days` (7) of the user's today, newest entry date first. Journal history is deliberately not replayed; an older entry stays unextracted and the per-entry "Extract insights" rebuild is the explicit way to process it. Caps per pass: `journal_backlog_entries_per_pass` entries (3) and `journal_backlog_items_per_pass` staged items (12; checked between entries). Entries stuck in `extracting` for more than `journal_extraction_stuck_minutes` (30) are reset to `pending` first. The pass commits per entry and logs-and-continues on failure, so one bad entry never aborts it.
- **Backfill mode is stage-only.** An entry older than the user's local today is reconciled in backfill mode (`BACKFILL_MODE`); today's unextracted entry keeps the live path. Backfill stages only `task` items whose `parsed_data.status` is not `done` and whose engine `confidence` is at least `BACKFILL_MIN_CONFIDENCE` (0.6 — historical noise costs more than a missed weak item), and it stages them through `create_suggestion` directly — not the live materialize-or-stage seam — as ordinary **pending** `task` suggestions, so a historical run can never auto-materialize (confidence never promotes one), never creates a done task, and never writes a non-task record type (`meal`, `sleep`, `workout`, health, goal progress, … are filtered before the judge). A `scheduled_date`/`due_date` that resolves earlier than the user's local today is removed from the suggestion and kept as `parsed_data.original_scheduled_date` / `original_due_date`; every backfilled item carries `parsed_data.backfill = true`. Approving one whose date was dropped creates an undated/backlog task through the ordinary `task` materializer. The card shows the engine's clean task title as `body_text`, with the sentence it came from kept in `parsed_data.source_text` as provenance.
- **Dedupe reuses the judge.** Backfill runs the existing `SuggestionJudge` with the source-scoped context: the entry's existing suggestions and the records/tasks already derived from that journal source (any age). In backfill mode a pending or approved match suppresses the item (it is already in the bell or already taken); a *dismissed* row does not veto its clean replacement, because the retired miner's dismissed blob must not swallow the real item it happened to contain. Unlike the live path, no cross-day `similar_task` suggestion is written.
- **The bell does not change.** Backfilled items are ordinary `task` suggestions: reviewed one at a time on the same bell, with no new suggestion type, no new screen and no pagination.

## Behavior and gotchas

- `materialize_or_stage_extracted_item` is the shared staging seam for the live Journal and Fitness capture paths; the backfill path stages through `create_suggestion` directly (see above).
- The Journal extraction stages a **cross-day task duplicate** as an ordinary pending `task` suggestion instead of creating the task again: the item repeats a task from another entry (active, or completed in the last 30 days), so `parsed_data.similar_task` (`id`, `reference_number`, `title`, `status`) names the task it duplicates and the bell shows it for the user to approve or dismiss. Approving it creates the task through the same materializer as any other `task` suggestion.
- Reparse builds its `ExtractionEngine` from `get_llm_client(settings.extraction_model)` and `generate_goal_nudges` builds its `GoalNudgeComposer` from `get_llm_client(settings.simple_model)` (ADR-0010); both resolve the user's local day through `app.core.time.today` (ADR-0008).
- Health extraction types are only accepted when the source `InputSource.type == "journal"`.
- Low-quality meal extractions always stage, even at high confidence (unresolved ingredient / zero-kcal guard).
- Materializers delegate to owning-domain services and emit that domain's Effects; suggestion writes emit the `suggestions` Effect. The `task` materializer routes through the tasks domain's `apply_task_action` create seam, so the dispatcher owns the status default and the done-stamp rather than restating them here.
- `generate_goal_nudges` creates `goal_nudge` suggestions for inactive goals (`parsed_data.action="activate"`) and active goals with no recent `GoalProgress` (`parsed_data.action="park_or_keep"`). It is unprompted coach contact, so it is gated by the user's global push level (#170): below `Initiation.GOAL_NUDGE` (level 4) it returns early and stages nothing, and the composer is told the user's real level.
- **Goal-nudge approve vs dismiss.** Approving either variant is the *keep it active* answer: the goal is set `active`, `finished_at` is cleared, and the `goals` Effect is declared when that changes anything (re-applying is idempotent). Parking is not a goal status and has no approve implementation — a nudge whose action is neither `activate` nor `park_or_keep` raises `ValueError`, so `POST /{id}/approve` returns 400 and the row stays `pending` instead of reporting a no-op as approved. Dismissing is the silent resolution: it marks the suggestion `dismissed` and deliberately leaves goal state untouched. Either resolution sets `resolved_at`, and generation will not stage another nudge for that goal for `GOAL_NUDGE_COOLDOWN_DAYS` (14, matching the default slippage window); after the window a still-stale goal is nudged again. Pending nudges also suppress restaging, as before. (The generic approve guard refuses to mark `ok=False` materializations approved, except `task_action`, whose payload exposes `dispatched` instead.)
- Coaching creators are the only path that creates coaching rows; they write the `suggestions` Effect, never signal state (the raise/ignore bookkeeping belongs to the delivery path in `suggestions/check_backs.py` and `dismiss_suggestion`, #183), and never create a `Notification`. Caps: at most 5 pending coaching items overall (no queue/eviction — a creator returns `None` past the cap), one pending check-back per overdue task, offer dedupe on `(signal_kind, ref_type, ref_id)`.
- **First run (#180):** `GET /api/suggestions`, `GET /api/suggestions/count` and `GET /api/conversation` evaluate `ensure_first_observation` *before* the pending read. If the user has never received a coach-initiated item (no raised coaching signal state, no coaching suggestion of any type) and the coaching detector finds a grounded planner observation, it stages exactly one `coaching_offer` (`signal_kind="first_observation"`) and marks the raise; the route commits and returns the item. No grounded observation/consent off/push level 1 ⇒ nothing is written and the bell is empty. The observation wins before ordinary coaching deliveries because it is created first in that evaluation path. This is the only write a bell read can perform, and it happens at most once per user.
- The check-back seed route is `POST /api/conversation/coaching/check-backs/{id}/seed` (conversation domain); it validates the task is still open, persists the question, leaves the suggestion pending, and appends an `opened` coaching delivery event (#183). The `check_back` metadata block and message-metadata column are still future (M6).
- `tomorrow_candidate` approval materializes nothing — it keeps the reviewed preference on the Journal suggestion for the planner to read.

## Assistant read (T3/#302)

- `suggestions.list` (`app/ai/capabilities/suggestions.py`) reads the pending bell through `service.list_pending`, so it keeps the same filters the UI uses: retired types hidden, expired coaching items hidden, and check-backs whose task is no longer open dropped. It returns the count plus a one-line title/type/created date per item.
- It is a pure read of the same service the bell calls: no approve, dismiss, reparse or generation path is reachable, and it does not run the route-level first-observation evaluation (that write happens at the bell/count route, not in this Capability).
- Owner scoping is the `user_id` filter inside `list_pending`; another user's suggestions never appear.

## Frontend

- `api/suggestions.ts`, `hooks/useSuggestions.ts`, `useApproveSuggestion.ts`, `useUpdateSuggestion.ts`, `usePlanningSuggestions.ts`.
- Bell surfaces: `components/BellDropdown.tsx` (mounted in `AppShell.tsx`), `BellCard.tsx`, `HealthSuggestionCard.tsx`, `SuggestionReviewModal.tsx`.

## Tests

- Backend: `backend/tests/domains/test_journal_receipts.py` (the receipt the live materializer writes, from the Journal side); `backend/tests/domains/test_suggestions.py`, `test_coaching_suggestions.py`, `test_coaching_check_backs.py`, `test_first_run_bell.py`, `test_task_action_materializer.py`; `backend/tests/test_suggestion_judge.py`, `test_goal_nudges.py`, `test_goal_nudge_composer.py`, `test_push_level.py`. The device-token bell read/resolve lives in `backend/tests/test_conversation.py` (it exercises this domain through the Conversation route).
- Frontend: `frontend/src/__tests__/SuggestionReviewModal.test.tsx`, `BellCard.test.tsx`, `components/BellDropdown.test.tsx`, `components/HealthSuggestionCard.test.tsx`, `hooks/useApproveSuggestion.test.tsx`; coaching card ordering/labels/seed-navigation are covered in `BellDropdown.test.tsx`.
