---
date: 2026-05-06
status: approved
topic: goal-reasons
---

# Goal Reasons (the "why")

## Problem

Goals today capture *what* the user is working toward (`name`, `description`), but not *why* it matters. Without the motivation, the coaching layer can only remind the user of the goal itself, not reconnect them to the reason behind it. When a user starts slipping on a goal, the most useful thing we can do is quote their own reason back — loss aversion, identity, commitment — but we don't have it stored.

## Scope

Add a dedicated `why` field to goals. Capture it on create, edit it inline on the goal card, and make it available to the AI layer everywhere goals already flow in as context. Use it specifically in two coaching surfaces:

1. **Weekly summary** — the LLM weaves the `why` into wins and reflection questions when relevant.
2. **Goal nudges** (slippage / reactivation) — nudge body text becomes LLM-composed, with the `why` as an input.

## Non-goals

- Structured reasons-over-time (`goal_reasons` table) — deferred as YAGNI.
- Cadence column on goals — dropped once reinforcement moved to the weekly summary.
- Reinforcement outside the weekly summary (ambient, on-card, milestone-triggered).
- AI-prompted capture of missing `why` ("you haven't told me why this matters").
- Config knobs for reinforcement window/min-entries/cooldown — no longer needed.
- Capturing `description` in `CreateGoalForm` — the existing form only collects `name`; that stays as-is. Description remains editable on the card (via the new inline edit) and through the API.

## Data model

Add one column to `goals`:

| Column | Type | Nullable | Default |
| --- | --- | --- | --- |
| `why` | `Text` | `False` | `""` |

Mirrors the existing `description` column. Non-null with empty-string default keeps queries and templates simple — "no reason provided" is an empty string, not `None`.

Alembic migration adds the column with `server_default=""`, marks `nullable=False`. Rollback drops the column. No backfill needed beyond the server default.

Pydantic schema changes in `backend/app/domains/goals/schemas.py`:

- `GoalCreate` — add `why: str = ""`
- `GoalUpdate` — add `why: str | None = None` (matches the existing optional-update pattern)
- `GoalResponse` — add `why: str`

No changes to `GoalProgress`, `Suggestion`, or any other model.

## AI context enrichment

Four sites currently build a `goals_context` list of `{id, name, description}` dicts and pass it to the LLM. Each gains `why`:

- `backend/app/domains/journal/service.py` (journal extraction)
- `backend/app/domains/tasks/router.py` (task parsing)
- `backend/app/domains/suggestions/service.py::reparse_suggestion`
- `backend/app/domains/weekly_summaries/service.py::generate`

Each is a one-line change to the dict comprehension. The LLM prompts themselves don't need to be updated for the first three — having `why` in the context is enough for the model to use it opportunistically. Only the weekly summary prompt gets explicit guidance (see next section).

## Weekly summary

The weekly summary already receives active goals + progress + journal entries and produces `narrative`, `patterns`, `wins`, `promises`, `reflection_question`. This is the right surface for reinforcement because:

- The LLM call is already paid for — no new per-day LLM spend.
- The summary already has full visibility into the week's activity per goal (no need to configure rolling windows or cadence).
- `push_level` is already threaded through and can modulate how forcefully the `why` is invoked.

Update `weekly_summary_prompt` in `backend/app/ai/prompts.py` to include guidance along the lines of:

> Each goal has an optional `why` — the user's reason for caring about it. When acknowledging progress on a goal, weave the `why` into the win or reflection naturally — do not parrot it verbatim. When a goal the user cares about shows slippage, use the `why` to frame the reflection question ("you said this mattered because ___ — is that still true?"). Do not mention the `why` for every goal every week; surface it only when it meaningfully sharpens the narrative, a win, or the reflection question.

The `WeeklySummaryResult` schema does **not** change. `why` influences existing fields; it does not introduce a new one.

## Goal nudges

Today `generate_goal_nudges` (in `backend/app/domains/suggestions/service.py`) builds nudge body text via string concatenation for two triggers: reactivation and slippage. Approach 2 replaces concatenation with an LLM call per triggered nudge.

New file: `backend/app/ai/goal_nudge_composer.py`, modeled on `backend/app/ai/goal_decomposer.py`:

- Accepts an injected `LiteLLMClient`.
- Exposes a single `async def compose(goal_name, why, trigger, last_progress_date, push_level) -> NudgeBody`.
- `NudgeBody` is a Pydantic model with one field: `body_text: str`.
- Trigger enum: `"slippage"`, `"reactivate_inactive"`, `"activate_after_completion"`.
- Prompt stays short and focused on producing a single sentence.

Integration in `generate_goal_nudges`:

- When a trigger fires, call the composer with the relevant inputs.
- On success, use the composed text as `Suggestion.body_text`.
- On any exception, fall back to the existing string template (preserves the guarantee that nudges never silently disappear because of an LLM hiccup).
- Log each composer call via `log_llm_call` with category `"goal_nudge_compose"`.

## Configuration

Add one setting to `backend/app/config.py`:

```python
goal_slippage_window_days: int = 14   # nudge if no progress in this many days
```

Env var override: `GOAL_SLIPPAGE_WINDOW_DAYS`. Replace the hardcoded `timedelta(days=14)` in `generate_goal_nudges` with `timedelta(days=settings.goal_slippage_window_days)`.

Reinforcement has no config — it rides on the weekly summary prompt.

## Frontend

**`CreateGoalForm`** grows a second textarea below the name field:

- Label/placeholder: "Why does this matter?"
- ~2 rows, optional.
- Submit button remains disabled only when `name` is blank; `why` may be empty.
- On submit, the form posts `{name, why}` (description can stay out of this phase; it's already supported by the API if we want to add it later).

**`GoalCard`** gains inline expand-to-edit, triggered by the card's existing `onClick` (currently a no-op):

- Collapsed state: `name` heading, `description` under it (unchanged), then `why` rendered as a quiet italic quote on its own line, e.g. `<p class="text-xs italic text-text-muted">— {goal.why}</p>`. When `why` is empty, show a subtle prompt `<p class="text-xs italic text-text-dim">Why does this matter?</p>` in its place.
- Click → card morphs into an edit form with two textareas (`name`, `why`). Save/Cancel buttons. Save calls the API; Cancel discards edits. Only one card can be expanded at a time (handled by lifting `expandedGoalId` state into the parent).
- Existing hover "Deactivate" button stays on the collapsed card (not the edit form).
- Subtle-prompt click behavior: clicking the prompt is the same as clicking the card (opens edit mode and focuses the `why` field).

**API client** (`frontend/src/api/goals.ts`): add `updateGoal(id, patch: {name?: string; description?: string; why?: string})` that PATCHes `/goals/{id}`. The existing `updateGoalStatus` call stays as-is.

**Types** (`frontend/src/types/api.ts`): add `why: string` to the `Goal` type.

## Testing

### Backend

- `tests/test_goals.py` — `why` persists on create and update; defaults to `""` when omitted; PATCH can update `why` alone without altering other fields.
- `tests/test_goal_nudges.py` (exists, extend):
  - Slippage threshold reads from `settings.goal_slippage_window_days` — monkeypatch to a smaller value, assert nudge fires where it wouldn't have at 14 days.
  - Composer integration — stub `LiteLLMClient` to return a fixed sentence, assert nudge `body_text` matches.
  - Composer failure fallback — stubbed LLM raises, nudge is still created with the existing string-template body.
- `tests/test_weekly_summary.py` — assert `why` is included in the goals payload passed to `weekly_summary_prompt`. Do not assert on generated LLM output content.
- A targeted test (or additions to existing tests) covering each of the four `goals_context` builder sites — assert `why` is present in the context dict they emit.

### Frontend

- `CreateGoalForm.test.tsx` — renders both fields; submits `{name, why}`; submit disabled only when name is blank; Escape cancels.
- `GoalCard.test.tsx` — renders `why` as italic quote when present; renders subtle prompt when empty; clicking card opens edit form; Save calls `updateGoal` with patched values; Cancel discards.

## Rollout

Single PR. Migration + backend + AI prompt + composer + frontend all ship together. No feature flag. Existing goals have `why=""` (set by server default) and all code paths handle empty `why`.

## Implementation order

1. Alembic migration, `Goal` model, Pydantic schemas.
2. Enrich `goals_context` at all four sites.
3. Update `weekly_summary_prompt` with the `why` guidance.
4. Add `goal_nudge_composer.py`; integrate into `generate_goal_nudges` with fallback.
5. Add `goal_slippage_window_days` setting; swap the hardcoded threshold.
6. Frontend: `updateGoal` API client, `CreateGoalForm` second field, `GoalCard` inline edit + empty-state prompt.
7. Tests alongside each step.
