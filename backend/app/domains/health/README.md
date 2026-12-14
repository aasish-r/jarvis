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

## Soft delete (#576)

`HealthIssue.deleted_at` (migration `2026_12_14_soft_delete_health_goals_notes`) hides a condition: `DELETE /issues/{id}` (`204`, `manage_records`) stamps it and `POST /issues/{id}/restore` clears it. Nothing else is touched: the condition's episodes (and their attachments) stay in the table, so Undo restores everything, and while hidden the issue is absent from `GET /issues`, `GET /issues/{id}` (404), the timeline, resolve/reopen, quick-add matching (logging the same name again starts a fresh condition), similarity candidates, the Assistant's `owner_summary` and the Health page. There is no purge job. Resolve/reopen are the Done and Reopen of the page; Hide (Archive) is the viewer's card placement, not a delete.

## Endpoints (all under `/api/health`)

- Access: `GET/POST /access`, `PATCH/DELETE /access/{id}`, `GET /access/invitations`, `POST /access/invitations/{id}/accept`, `GET /profiles`.
- Occurrences/issues: `POST /occurrences/extract`, `POST /occurrences`, `PATCH/DELETE /occurrences/{id}`, `PATCH /issues/{id}`, `DELETE /issues/{id}` + `POST /issues/{id}/restore` (soft delete, above), `GET /issues/match`, `GET /issues`, `GET /issues/{id}`, `POST /issues/{id}/resolve|reopen`, `GET /timeline`, `PATCH /occurrence-attachments/{id}`.
- Merges: `GET /issues/{id}/merge-candidates`, `POST /issues/{id}/merge`, `POST /merges/{id}/reverse`.
- Suggestions: `POST /suggestions/{id}/confirm` — one-shot: a `pending` suggestion materializes one occurrence and becomes `approved`; a non-pending row (approved by the generic `/api/suggestions/{id}/approve` route, or dismissed) returns `409 {"error": "already_resolved"}` and writes nothing, matching the generic approve contract. `422` is reserved for invalid request data and `404` for a missing/foreign suggestion.
- Page (`/api/health/page`, #555, ADR-0061): `GET ""` (`?profile_user_id=`) returns the Health page read model (`backend/app/health_page/contract.py`): Needs attention, Today, derived cards, hidden, resolved, `day_one`, prompts. `PUT /cards/{key}` with `{pinned?, hidden?}` stores the viewer's Archive (hidden) arrangement for that record (`204`); `resolved` lists `{id, title}` so the page can offer Reopen. The page no longer offers Pin ("Move to top"); the stored `pinned` field is unused by the UI.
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

## Health page read model (#555, ADR-0061)

The read model lives in `backend/app/health_page/`, outside `app/domains`, because it composes fitness, nutrition, sleep, health, goals and settings (keeping it out of the domain import graph); its router is mounted in `main.py`. Cards are computed on every read; nothing about a card is stored except the viewer's Pin/Hide. `registry.py` runs the builders (`everyday.py`, `conditions.py`), then `assemble.py` turns their output into the page:

- **Everyday cards** (`everyday.py`, owner-only): Weight (30-day line; the chart draws a date axis, low/high/latest, the target and a 7-day average, and a click or Enter opens it large with a 30 days / 90 days / 1 year control), Food (14 daily kcal bars vs the fitness dashboard's daily target; footer protein vs 1.2 g/kg and fiber vs 25 g), Sleep (14 nights vs 7h 30m), Steps & workouts (12×7 heatmap; footer this week's workouts). Each card's headline is a trend, never one day's figure (#581): Weight the latest weigh-in, Food the average kcal over its logged days of the last 14, Sleep the 14-night average, Steps & workouts the active days over the days its 12-week heatmap covers (78–84, as it starts on a Monday). The protein, fiber and sleep targets are constants until the profile carries its own. Each card exists only with data; sentences are computed from the numbers.
- **Conditions and Cycle** (`conditions.py`): one card per open, unmerged issue (13 weekly episode bars, Body/Mind chip, visit-brief link); resolved titles go to the Resolved line; the Cycle card needs imported cycles and period access. Shared viewers get these only. Each condition card shows its **notes** (the episode `note` text, newest first: the latest 3, "N earlier notes" expands in place, "Show fewer"; "Add a note" creates an episode dated today carrying the note), and its footer carries `Episodes ▾` (link `episodes:<issue_id>`), which opens in place inside the card: the condition's ten most recent episodes, newest first (day, severity), read through `GET /health/issues/{id}`. Where the viewer may manage records (owner or manager grant), each episode opens the occurrence editor to edit or delete, and the condition can be merged into another; the card's ⋯ menu offers Done (resolve), Archive (hide) and Delete (soft delete with an Undo toast, no confirmation); a view-only viewer sees the list only. The writes emit the `health` Effect, so the card, its chart and Needs attention refresh without a reload. An episode recorded under a condition merged into this one is listed without edit controls (writes through a merge are refused). Reopen is on the "Resolved:" line; reversing a merge and editing attachment captions have no surface on the page yet.
- **Prompts** (`prompts.py`): up to three for the owner, at most one a tip; a tip is skipped on the visit after it was shown and retires once its capability is used. `reply_tip()` is offered to the Assistant as `tip_you_may_add` on the tool result of a related logging write (`ai/assistant.py`): the third confirmed weigh-in carries the health-goal tip, the first episode `health.log_episode` records carries the report tip.
- **Goals** (`health_page/goals.py`): each active goal with a `measure` links to one card (`weight` → Weight, `sleep` → Sleep, `steps`/`workouts` → Steps & workouts, `kcal` → Food; the soonest deadline wins when two goals share a card). It sets the card's `goal` (name, progress such as "1.7 of 4.1 kg lost", pace `on|behind`, and the goal's Habits with this week's done/planned from the goals commitments read) and, for weight, sleep and kcal, the chart's `target`. A goal whose measure has no data yet still adds its card, with `empty_line` "Log a weigh-in to start tracking toward 70 kg". Goals are owner-only: a shared viewer's page has none.
  - Progress reads the same `goals/measures.py` number the Goals page shows. Weight progress runs from the last weigh-in before the goal's start day (else its first since). Pace: weight against the straight line from that baseline to the deadline (0.5 kg slack; no deadline, no pace); steps/workouts against the share of the week already past; sleep against the target (15 min slack); kcal has no pace.
- **Needs attention** (max 3, in this order): a visit brief whose appointment is within 7 days (only for a viewer who may manage briefs; its conditions' cards are flagged); an active health goal behind pace; an open, unmerged condition with more episodes this week than last week (local Monday weeks). Builder-supplied rows come first; duplicates collapse; a row whose card is hidden is dropped. A row's card gets `needs_attention`.
- **Pin/Hide**: hidden cards move to `hidden[]`; pinned cards carry `pinned`.
- **Order**: pinned, then goal-linked, then needs attention, then most recent `last_activity`.
- **Health day** (`day.py`, `GET /api/health/page/day?day=YYYY-MM-DD`, #581): the Day card under the week strip. `day` defaults to the record's today; a future day is a 422. `week` is the 7 days ending on `today − 7k` (k = whole weeks back), each `logged` when it has a meal, a resolved sleep night, steps, a workout, a weigh-in or an episode overlapping it. The response carries the day's kcal and protein totals, the night that ended that morning, steps, weight, episodes (under the surviving issue's card key after a merge), `cycle_line` with period access, and `kinds` (the owner's everyday kinds with a card, so the page can say "No weigh-in"). Meals and workouts are listed from their own per-day reads, keeping their delete and Undo. A shared viewer gets only episodes and, with period access, the cycle line; their `logged` flags count only those. The day query sits under the page's query key, so every Effect that refreshes the page refreshes the day. The page has no Today line and no Day ▾ panels.
- **Day one**: for the owner, when no builder returns a card or a resolved condition and there is no health goal, the page is only `day_one: true` plus prompts (every other section empty). Hiding every card is not day one.

## Assistant read and write (T3/#302, #555 T10, ADR-0062)

- `owner_summary(db, owner_id, *, as_of, window_days=30)` in `service.py` is the owner-only read: open, unmerged issues plus their occurrences overlapping the trailing window (merged issue ids are followed so a merged-away occurrence still counts under its canonical issue). It filters `user_id == owner_id` and never consults `HealthProfileAccess`, `resolve_health_profile` or any consent path, so a shared-profile viewer cannot reach another user's record through the Assistant.
- `health.summary` (`app/ai/capabilities/health.py`) renders that read as prose: issue title/domain/status, occurrence count in the window, and the most recent date and severity. It deliberately excludes `note`, `user_context`, `impact`, `things_tried`, `reported_response`, `body_area`, `duration_text` and every `source_*` excerpt, so the Assistant summarises state without restating medically sensitive notes.
- `health.log_episode` is the Assistant's one health write (ADR-0062): `condition`, `domain` (`physical | mental`), optional `date` (default today, the receipt's day), `severity` 1–10, `note`, and `issue_id` / `merge_resolution` only to answer a review. `service.log_owner_episode` runs `create_occurrence` with the chatting user as both owner and actor, so matching, auto-merge and the review candidate are quick-add's, and nothing reaches a shared profile. A review candidate records nothing and returns `recorded: false` with the candidate's id and name. A recorded episode's receipt reads `Health log episode · <condition> · for today, Wed Dec 2` and offers Undo.
- Undo (`health.undo_episode`, hidden) calls `service.undo_owner_episode`: it reverses an auto-merge the call caused when it still can (merges reverse newest first), deletes the episode (also when its own auto-merge can no longer be reversed), and deletes the condition the call created when no other episode or merged issue uses it, even if the episode was already deleted on the page. An episode whose condition the owner merged since is kept, like journal undo. A review answer with `issue_id` takes that condition's domain. Editing, deleting, resolving and merging stay on the Health page.

## Frontend

- `frontend/src/pages/Health.tsx` (`/health`, #555, #581: one column, Needs attention, the Health day (week strip `WeekStrip.tsx` and `DayCard.tsx`, from `useHealthDay`), Trends: the Health cards from `useHealthPage`, Hidden and Resolved lines, day one), `components/health/HealthCard.tsx`, `HealthCardChart.tsx` (measures its width; `lib/healthChart.ts` holds the scales), `HealthChartDialog.tsx`, `HealthCardMenu.tsx` (Done / Archive / Delete), `ConditionNotes.tsx`, `HealthSurfaceViews.tsx` (views added with "Add to Health"), `HealthPageSections.tsx`, `ConditionEpisodes.tsx` (Episodes ▾); the composer's Health prompts `components/HealthPrompts.tsx`. `/fitness` redirects to `/health`; the old Mental page is `/focus` (`MentalHealth.tsx`, `/mental-health` redirects). Still here: `HealthAccess.tsx`, `HealthVisitBrief.tsx`, `contexts/HealthProfileContext.tsx`, `components/HealthProfileSelector.tsx` (the profile pill), `HealthOccurrenceEditor.tsx`, `HealthMergeDialog.tsx`, `HealthSuggestionCard.tsx`, `HealthAccessPanel.tsx`; `hooks/useHealthPage.ts`, `useHealthApi.ts`; `api/healthPage.ts`, `api/health.ts`; `types/healthPage.ts`, `types/health.ts`.

## Tests

- `backend/tests/domains/test_health_api.py`, `test_health_occurrences.py`, `test_health_models.py`, `test_health_merges.py`, `test_health_briefs.py`, `test_health_access.py`, `test_health_attachments.py`, `test_health_journal.py`, `test_health_effects.py`, `test_health_history.py`, `test_health_migration.py`
- `backend/tests/test_health.py`, `backend/tests/test_health_capabilities.py`, `backend/tests/domains/test_health_log_episode.py` (the Assistant's episode write through a real turn)
- Soft delete: `backend/tests/domains/test_soft_delete_undo.py`, `test_soft_delete_migration.py`
- Health page: `backend/tests/domains/test_health_page_contract.py` (shape, Pin/Hide storage), `test_health_page_assemble.py` (order, goals, Needs attention, Today, day one)
