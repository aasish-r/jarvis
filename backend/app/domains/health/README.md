# Health domain

Owns the user's health record: issues and their dated occurrences, visit briefs, shared-profile access, issue merges, and menstrual-cycle context. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `HealthIssue`, `HealthIssueAlias`, `HealthOccurrence`, `HealthOccurrenceAttachment`, `HealthProfileAccess`, `HealthIssueMerge`, `MenstrualCycle`, `VisitBrief`.
- `schemas.py` — request/response models and the category/domain literals.
- `service.py` — occurrence/issue CRUD, ownership guards, access serialization, shared-view redaction.
- `access.py` — profile resolution and the role action sets; `access_router.py` — access HTTP surface.
- `occurrences.py` — quick-add resolution, exact/alias matching, issue summaries, timeline, status transitions.
- `merges.py` / `merge_router.py` — merge and reverse-merge behavior.
- `briefs.py` / `brief_router.py` — visit-brief assembly and CRUD.
- `periods.py` — menstrual-cycle reads, overlap, and cycle context (read-only; `MenstrualCycle` is written by `health_connect`).
- `similarity.py` — LLM quick-add extraction and issue-similarity judgment.
- `journal.py` / `suggestion_router.py` — turning journal health suggestions into occurrences.
- `attachments.py` — claiming comment attachments and GCS cleanup.
- `constants.py` — domains, categories, and name normalization.
- `router.py` — aggregates the five sub-routers below.

## Model and invariants

- `HealthIssue.domain` ∈ `physical | mental`; `status` ∈ `open | resolved`; a non-unique index covers `(user_id, domain, normalized_name)` and service code enforces name matching. Merged issues set `merged_into_id` (chains are followed on read).
- `HealthOccurrence.source_type` ∈ `direct | journal`; `severity` 1–10; `end_date >= start_date`; `source_suggestion_id` is unique so suggestion materialization is idempotent; `recorded_by_user_id` may differ from the owner on shared profiles. Only the health confirm route sets `source_suggestion_id` — the generic suggestion-approve path materializes without it, so the pending-status guard (not this key) is what stops a second occurrence.
- `HealthProfileAccess`: `role` ∈ `viewer | contributor | manager`, `period_role` ∈ `none | viewer | contributor | manager`, `status` ∈ `pending | active`; unique `(owner_user_id, member_user_id)`; revocation is a `revoked_at` stamp.
- `HealthIssueMerge` records the destination's prior name/category for reversal; merges must be reversed newest-first.
- `MenstrualCycle` is constrained to `source_kind='health_connect'` and unique `(source_kind, source_record_id)`.
- `VisitBrief.domain` ∈ `physical | mental | combined`, `date_to >= date_from`, and at least one issue id.

## Endpoints (all under `/api/health`)

- Access: `GET/POST /access`, `PATCH/DELETE /access/{id}`, `GET /access/invitations`, `POST /access/invitations/{id}/accept`, `GET /profiles`.
- Occurrences/issues: `POST /occurrences/extract`, `POST /occurrences`, `PATCH/DELETE /occurrences/{id}`, `PATCH /issues/{id}`, `GET /issues/match`, `GET /issues`, `GET /issues/{id}`, `POST /issues/{id}/resolve|reopen`, `GET /timeline`, `PATCH /occurrence-attachments/{id}`.
- Merges: `GET /issues/{id}/merge-candidates`, `POST /issues/{id}/merge`, `POST /merges/{id}/reverse`.
- Suggestions: `POST /suggestions/{id}/confirm` — one-shot: a `pending` suggestion materializes one occurrence and becomes `approved`; a non-pending row (approved by the generic `/api/suggestions/{id}/approve` route, or dismissed) returns `409 {"error": "already_resolved"}` and writes nothing, matching the generic approve contract. `422` is reserved for invalid request data and `404` for a missing/foreign suggestion.
- Page (`/api/health/page`, #555, ADR-0061): `GET ""` (`?profile_user_id=`) returns the Health page read model (`page/contract.py`): Needs attention, Today, derived cards, hidden, resolved, `day_one`, prompts. `PUT /cards/{key}` with `{pinned?, hidden?}` stores the viewer's Pin/Hide for that record (`204`).
- Briefs (`/api/health/briefs`): `POST ""`, `GET ""`, `GET/PATCH /{id}`, `POST /{id}/regenerate`.

## Behavior and gotchas

- Every route resolves an owner via `resolve_health_profile`; period data additionally requires `resolve_period_profile`. Role actions are `ROLE_ACTIONS` / `PERIOD_ROLE_ACTIONS`.
- Shared (non-owner) responses redact `attachments` and all `source_*` fields, force `include_excerpts` off, and drop period data when the period role lacks access.
- Quick-add: exact name/alias match wins; otherwise an LLM returns `auto_merge | review | separate`. `review` returns HTTP `200` with a candidate (create is `201` on save); only the owner or a `manager` may merge.
- Writing to a merged issue raises `CannotWriteThroughMergedIssueError` → `409`; invalid date ranges → `422`.
- Categories are inferred from keywords (`infer_health_category`) when not supplied; issue names are normalized (casefold + collapse whitespace).
- Attachments are claimed from uploaded, unlinked comment attachments; deleting an occurrence schedules GCS object deletion via a post-commit callback.
- Emits Effect `health` on writes via `write_effect(EffectResource.health)`; `journal.py` marks a confirmed suggestion `approved` only when it was pending, and refuses (raising `HealthSuggestionAlreadyResolvedError`, surfaced as `409 already_resolved`) to materialize from an already resolved suggestion.
- `similarity.py` reads the model through an injected `LLMClient` (default `get_llm_client(model=settings.simple_model)`); quick-add extraction receives `observed_on` from `app.core.time.today` at the router boundary.

## Assistant read (T3/#302)

- `owner_summary(db, owner_id, *, as_of, window_days=30)` in `service.py` is the owner-only read: open, unmerged issues plus their occurrences overlapping the trailing window (merged issue ids are followed so a merged-away occurrence still counts under its canonical issue). It filters `user_id == owner_id` and never consults `HealthProfileAccess`, `resolve_health_profile` or any consent path, so a shared-profile viewer cannot reach another user's record through the Assistant.
- `health.summary` (`app/ai/capabilities/health.py`) renders that read as prose: issue title/domain/status, occurrence count in the window, and the most recent date and severity. It deliberately excludes `note`, `user_context`, `impact`, `things_tried`, `reported_response`, `body_area`, `duration_text` and every `source_*` excerpt, so the Assistant summarises state without restating medically sensitive notes.

## Frontend

- `frontend/src/pages/WholeHealth.tsx`, `MentalHealth.tsx`, `HealthAccess.tsx`, `HealthVisitBrief.tsx`; `contexts/HealthProfileContext.tsx`; `hooks/useHealthApi.ts`, `useHealthIssues.ts`, `useHealthTimeline.ts`, `useHealthCycleRail.ts`; `api/health.ts`, `types/health.ts`; `components/HealthIssueCard.tsx`, `HealthOccurrenceEditor.tsx`, `HealthMergeDialog.tsx`, `HealthSuggestionCard.tsx`, `HealthAccessPanel.tsx`.

## Tests

- `backend/tests/domains/test_health_api.py`, `test_health_occurrences.py`, `test_health_models.py`, `test_health_merges.py`, `test_health_briefs.py`, `test_health_access.py`, `test_health_attachments.py`, `test_health_journal.py`, `test_health_effects.py`, `test_health_history.py`, `test_health_migration.py`
- `backend/tests/test_health.py`, `backend/tests/test_health_capabilities.py`
