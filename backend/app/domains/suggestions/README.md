# Suggestions domain

Owns the review queue ("bell") for AI-extracted items: a staged `Suggestion` is auto-materialized into its owning domain when confident enough, or held `pending` for the user to approve, edit, or dismiss. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Suggestion`.
- `schemas.py` — `SuggestionResponse`, edit and bulk-action payloads.
- `service.py` — extraction staging, per-type materializers (`REGISTRY`), approve/dismiss/bulk, goal-nudge generation.
- `router.py` — HTTP surface, mounted at `/api/suggestions`.

## Model and invariants

- `Suggestion.status` is `pending | approved | dismissed`; `resolved_at` is set on approve/dismiss.
- `type` selects a `Materializer` in `REGISTRY`: `task`, `task_action`, `task_update`, `workout`, `meal`, `meal_skip`, `weight`, `sleep`, `mood`/`mental`, `event`, `fitness_milestone`, `goal_progress`, `goal_nudge`, `learning`, `learning_evidence`, `tomorrow_candidate`, `physical_health_issue`, `mental_health_issue`.
- `confidence >= AUTO_MATERIALIZE_CONFIDENCE` (0.70) with a single resolved target auto-commits; otherwise the item is staged as `pending`.
- `input_source_id` links back to the originating `input_sources` row; `goal_id` links a goal where relevant.
- Orphan `goal_progress` suggestions (no goal) are demoted to `type="event"` with `event_type="reflection"`.
- `task_action` auto-dispatch requires confidence >= 0.70 and at most one candidate target.

## Endpoints (`/api/suggestions`)

- `GET ""`, `GET /count` — pending list and badge count.
- `GET /planning`, `PATCH /{id}/planning` — journal-scoped `task_update` / `tomorrow_candidate` suggestions for day planning.
- `PATCH /{id}` — reparse free text through the extraction engine; health-issue types are rejected.
- `POST /{id}/approve` — materialize into the owning domain (409 if already resolved, 400 on invalid data).
- `POST /{id}/dismiss` — mark dismissed.
- `POST /bulk` — approve/dismiss in one call; invalid entries are skipped.

These are JWT-only. The Android bell reaches the same pending list and the same
approve/dismiss behaviour through the device-token-reachable Conversation API
(ADR-0029, #142): `GET /api/conversation` embeds the pending list as
`pending_suggestions`, and `POST /api/conversation/pending-actions/{id}/approve|reject`
delegates back to `approve_suggestion` / `dismiss_suggestion` here.

## Behavior and gotchas

- `materialize_or_stage_extracted_item` is the shared staging seam for the Journal and Fitness capture paths.
- Reparse builds its `ExtractionEngine` from `get_llm_client(settings.extraction_model)` and `generate_goal_nudges` builds its `GoalNudgeComposer` from `get_llm_client(settings.simple_model)` (ADR-0010); both resolve the user's local day through `app.core.time.today` (ADR-0008).
- Health extraction types are only accepted when the source `InputSource.type == "journal"`.
- Low-quality meal extractions always stage, even at high confidence (unresolved ingredient / zero-kcal guard).
- Materializers delegate to owning-domain services and emit that domain's Effects; suggestion writes emit the `suggestions` Effect. The `task` materializer routes through the tasks domain's `apply_task_action` create seam, so the dispatcher owns the status default and the done-stamp rather than restating them here.
- `generate_goal_nudges` creates `goal_nudge` suggestions for inactive goals and active goals with no recent `GoalProgress`; approval can re-activate a goal, which also declares the `goals` Effect. It is unprompted coach contact, so it is gated by the user's global push level (#170): below `Initiation.GOAL_NUDGE` (level 4) it returns early and stages nothing, and the composer is told the user's real level.
- `tomorrow_candidate` approval materializes nothing — it keeps the reviewed preference on the Journal suggestion for the planner to read.

## Frontend

- `api/suggestions.ts`, `hooks/useSuggestions.ts`, `useApproveSuggestion.ts`, `useUpdateSuggestion.ts`, `usePlanningSuggestions.ts`.
- Bell surfaces: `components/BellDropdown.tsx` (mounted in `AppShell.tsx`), `BellCard.tsx`, `HealthSuggestionCard.tsx`, `SuggestionReviewModal.tsx`.

## Tests

- Backend: `backend/tests/domains/test_suggestions.py`, `test_task_action_materializer.py`; `backend/tests/test_suggestion_judge.py`, `test_goal_nudges.py`, `test_goal_nudge_composer.py`, `test_push_level.py`. The device-token bell read/resolve lives in `backend/tests/test_conversation.py` (it exercises this domain through the Conversation route).
- Frontend: `frontend/src/__tests__/SuggestionReviewModal.test.tsx`, `BellCard.test.tsx`, `components/BellDropdown.test.tsx`, `components/HealthSuggestionCard.test.tsx`, `hooks/useApproveSuggestion.test.tsx`.
