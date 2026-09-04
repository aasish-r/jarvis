---
date: 2026-05-09
status: approved
topic: journal-reextract-dedup
---

# Journal Re-Extract Dedup

## Problem

When a user edits a journal entry and re-runs extraction, every previously-pending suggestion is dismissed and all suggestions are re-generated from the full journal text. The user sees the review rail flood with items they already saw — often slightly reworded — and any approved or dismissed decisions from the prior pass still live in the suggestions table but are irrelevant to the duplicates appearing now.

The desired behavior: re-extract should surface only **genuinely new** items. Items the user has already approved or dismissed should stay that way. Items still pending should be left in place — unless the new extraction has better info, in which case the existing pending suggestion should be enriched in place.

## Scope

Modify `trigger_extraction` in `backend/app/domains/journal/service.py` so that newly-extracted items are routed through an LLM judge that compares them against existing suggestions from the same journal entry (all statuses — pending, approved, dismissed). The judge decides which new items duplicate existing ones and whether the new or existing version has better information. Service logic applies the decisions: create genuinely new, update pending in place when beneficial, skip duplicates of approved/dismissed.

## Non-goals

- Cross-source dedup (journal vs. quick-add or other `InputSource` types).
- Auto-dismissing stale suggestions when their journal mention is removed — by design, users manage removals manually.
- Delta-only extraction (parsing only newly-appended text) — not needed with the judge approach.
- Schema changes — this is a pure service-layer change.
- Feature flag rollout — the fallback path is today's behavior, so there's no worse-case regression to gate on.

## Data model

No changes. The design reuses:

- `Suggestion.input_source_id` — existing FK from suggestion to the journal entry that produced it.
- `Suggestion.status` — existing enum (`pending`, `approved`, `dismissed`).
- `Suggestion.body_text` and `Suggestion.parsed_data` — existing fields, used as-is for both display and structured matching.

## Architecture

### New module: `backend/app/ai/suggestion_judge.py`

A single-responsibility wrapper around `LiteLLMClient` that decides duplicate relationships between new and existing suggestions.

```python
class SuggestionJudge:
    def __init__(self, llm: LiteLLMClient): ...

    async def judge(
        self,
        existing: list[Suggestion],
        new_items: list[ExtractedItem],
    ) -> list[JudgeDecision]:
        ...
```

Behavior:

1. Filter `existing` and `new_items` to the intersection of types present on both sides. Types that appear on only one side skip the judge — items of those types are returned as "no match" (new items become new suggestions).
2. If either side is empty after filtering, return `[]` (all new items become new suggestions).
3. Build the judge prompt with full `body_text` and full `parsed_data` for every item on both sides. Call the LLM using `settings.simple_model` (the cheap model already used by `GoalNudgeComposer`).
4. Validate the LLM response against known ids and indices. Hallucinated or missing entries are treated as "no match" for the corresponding new item.

### New schemas in `backend/app/ai/schemas.py`

```python
class JudgeDecision(BaseModel):
    new_index: int
    match_id: str | None
    merge_preferred: Literal["new", "existing"] | None = None

class JudgeResult(BaseModel):
    decisions: list[JudgeDecision]
```

### New prompt in `backend/app/ai/prompts.py`

A `suggestion_judge_prompt(existing, new_items) -> (system, user)` function. The system prompt instructs the LLM to:

- Treat two items as the same if they refer to the same underlying intent/activity, even if reworded.
- Only match items of the same `type`.
- Prefer the version with more/better information as `merge_preferred` — richer `parsed_data`, more specific scheduling, clearer title, etc.
- Never invent ids or indices. Every new item must appear exactly once in `decisions`.

### Modified: `trigger_extraction` in `backend/app/domains/journal/service.py`

The current `dismiss_by_input_source + create everything` block (lines 109–124) is replaced with:

```python
existing = await list_by_input_source(db, user_id, entry.id)

try:
    judge = SuggestionJudge(
        LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)
    )
    decisions = await judge.judge(existing, result.items)
except Exception:
    logger.warning(
        "Judge failed for entry=%s user=%s; falling back to dismiss-and-recreate",
        entry.id, user_id,
    )
    await dismiss_by_input_source(db, user_id, entry.id)
    decisions = [
        JudgeDecision(new_index=i, match_id=None, merge_preferred=None)
        for i in range(len(result.items))
    ]

# Index decisions by new_index so we can look up by position, not rely on list order
decisions_by_index = {d.new_index: d for d in decisions}

for i, item in enumerate(result.items):
    decision = decisions_by_index.get(i)
    if decision is None:
        # Validation inside the judge should guarantee a decision for every
        # new_index; if it doesn't, treat the item as new (fail-open).
        decision = JudgeDecision(new_index=i, match_id=None, merge_preferred=None)

    match = next((s for s in existing if s.id == decision.match_id), None)

    if match is None:
        await create_suggestion(db, user_id, {
            "input_source_id": entry.id,
            "type": item.type,
            "body_text": item.body_text,
            "parsed_data": item.parsed_data,
            "goal_id": item.goal_id,
        })
        continue

    if match.status in ("approved", "dismissed"):
        continue

    if decision.merge_preferred == "new":
        await update_suggestion(db, match, {
            "body_text": item.body_text,
            "parsed_data": item.parsed_data,
            "goal_id": item.goal_id,
        })
```

`dismiss_by_input_source` is no longer called from the happy path. It remains in the suggestions service — used only by the fallback branch above.

### New helper: `list_by_input_source` in `backend/app/domains/suggestions/service.py`

The existing `dismiss_by_input_source` queries pending-only. We need the same shape across all statuses:

```python
async def list_by_input_source(
    db: AsyncSession, user_id: str, input_source_id: str
) -> list[Suggestion]:
    # same query as dismiss_by_input_source but without the status filter
```

## Behavior

### Match outcomes

| New item matches existing (same type)        | Action                                                            |
| -------------------------------------------- | ----------------------------------------------------------------- |
| No match                                     | Create new suggestion.                                            |
| Match → pending, `merge_preferred="new"`     | Update existing in place (`body_text`, `parsed_data`, `goal_id`). |
| Match → pending, `merge_preferred="existing"` or `None` | Skip new item; existing pending suggestion untouched.  |
| Match → approved                             | Skip. Never resurrect or mutate; the `Task`/`Workout`/etc. row is already materialized. |
| Match → dismissed                            | Skip. Respect the dismissal.                                      |

### Updates preserve identity

When updating a pending suggestion in place, `id`, `created_at`, and `input_source_id` are never touched. This keeps the review rail stable — the item doesn't reshuffle.

### Edge cases

- **Empty `result.items` (triage found nothing):** No judge call, no suggestion changes. Matches today's behavior.
- **First extract on a fresh entry (`existing == []`):** Judge short-circuits, all items become new suggestions.
- **Rapid re-extracts:** Each call sees suggestions from the previous one. Idempotent by design; no locking.
- **Hand-edited suggestion (via reparse) followed by re-extract:** The judge compares against the live (post-edit) `parsed_data`, not the original extraction. Falls out of the design naturally.
- **Judge hallucinates a `match_id` that doesn't exist in `existing`:** Validation rejects it; new item is treated as no match.
- **Judge returns fewer decisions than new items, or duplicates a `new_index`:** Missing indices fall back to no match; duplicate indices are rejected beyond the first.
- **Judge matches a new task to an existing workout (cross-type):** Pre-filtered out before the LLM call.

## Observability

### Audit log

One `log_llm_call` entry per `trigger_extraction` with action `"judge"`:

```python
await log_llm_call(
    db, user_id,
    "judge",
    f"{len(existing)} existing, {len(new_items)} new",
    {
        "decisions": len(decisions),
        "new_created": ...,
        "updated_in_place": ...,
        "skipped_pending": ...,
        "skipped_approved": ...,
        "skipped_dismissed": ...,
    },
    settings.simple_model,
    source_id=entry.id,
)
```

### Structured log line

At `INFO` after applying decisions:

```
Extraction complete entry=<id> user=<id> created=<n> updated=<n> skipped_pending=<n> skipped_approved=<n> skipped_dismissed=<n>
```

`updated_in_place` is the most interesting signal — it measures how often journal edits are genuinely enriching existing suggestions vs. just re-phrasing them.

## Testing

New tests in `backend/tests/test_extraction.py` (or a dedicated `test_suggestion_judge.py`). LLM calls stubbed via existing `LiteLLMClient` test patterns.

1. No existing suggestions → judge not called; all items create new suggestions.
2. New item duplicates a pending suggestion, judge returns `merge_preferred="existing"` → no new suggestion; existing untouched.
3. New item duplicates a pending suggestion, judge returns `merge_preferred="new"` → no new suggestion; existing `body_text`/`parsed_data` updated in place; `id` and `created_at` unchanged.
4. New item duplicates an approved suggestion → no new suggestion; approved row untouched (regardless of `merge_preferred`).
5. New item duplicates a dismissed suggestion → no new suggestion (dismissal respected).
6. Judge returns a hallucinated `match_id` → treated as no match; new suggestion created.
7. Judge returns fewer decisions than `new_items` → missing indices fall back to no match.
8. Type mismatch (judge attempts task↔workout match) → filtered out before LLM call.
9. Judge call raises → fallback branch: `dismiss_by_input_source` runs, all new items become new suggestions.

## Rollout

- No feature flag. The change is internal to `trigger_extraction`, invisible to the frontend. The fallback path matches today's behavior exactly; worst case is a regression to the current state, not worse than it.
- No backfill. Only future extractions are affected. Existing pending suggestions from prior re-extracts remain; users clean them up manually.
- Manual verification before merge:
  1. Fresh journal entry → extract → N suggestions appear.
  2. Edit, append a new sentence → re-extract → only the new items appear; prior pending items unchanged.
  3. Edit, reword an existing sentence with more detail → re-extract → the existing pending suggestion is updated in place; no duplicate.
  4. Approve a suggestion → edit journal to still mention it → re-extract → no new suggestion; approved task untouched.
  5. Dismiss a suggestion → edit journal to still mention it → re-extract → dismissal respected; no resurrection.

## Open questions

None blocking. Future iterations may consider:

- Collapsing the judge into the extraction prompt itself (saves one LLM call; couples concerns — revisit if latency becomes an issue).
- Cross-source dedup for cases where a journal mention and a quick-add produce overlapping items.
- An explicit "the journal no longer mentions X" flow, if users report clutter from stale pending suggestions.
