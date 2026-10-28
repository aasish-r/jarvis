# Show an existing same-intent task before creating a duplicate

## Context

Production showed three identical "Finalise maid" tasks (#1105, #1116, #1127; P3, ~30m,
personal). The 2026-10-26 daily backup tells the story:

- #1105 and #1116 share the same journal `source_id` (`eb68a9e5…`), the same
  `created_at` second (2026-10-03 17:30:08) and the same title/estimate; the run's
  extract audit row records `item_count: 23`, and 21 task rows were materialized from that one
  entry. The entry is a to-do list with food-ish lines ("Make food for the week", "Eat healthy
  food today"), so the extraction engine fanned out to the meal-only extractor **and** the generic
  extractor. Both render the same shared `extraction_prompt`, which always documents the `task`
  schema; the meal extractor did not filter its response to meal types, so the same task intents
  came back twice with different `body_text` and different inferred estimates.
- #1127 was created a week later (2026-10-10 17:30:05) from a different entry (`575dbb82…`) that
  re-mentioned "Maid finalise" while #1116 was still an active task.

At the incident dates the tree (HEAD before `c15df2ea`, 2026-10-22) had no semantic duplicate
handling to stop either case: extraction did not compare items inside one engine response, and the
judge compared a re-extraction only against suggestions from the same entry — no cross-day task
list at all. The current tree's judge added same-entry/active-task context later, but it still
(a) only ran when prior context existed, so a first extraction batch could self-duplicate, and
(b) saw only *active* tasks, so a completed item could be recreated. The Assistant's
`tasks.create` and the Tasks UI's `POST /api/tasks` had no duplicate check in either era.

The user's directive: when a task is about to be created from the journal, from chat, or from the
Tasks UI, detect a semantically similar existing task and **show it to the user instead of silently
creating another one**; use semantic similarity, not a regex or exact text match.

## Decision

1. **Semantic duplicate checks on the user-facing create surfaces.** The REST create route (Tasks
   UI) and the Assistant's `tasks.create` capability both ask
   `app/ai/task_similarity.py::find_similar_tasks` before writing. Candidates are the user's
   non-deleted active tasks plus tasks completed in the last 30 days, ranked and capped at 40; an
   LLM judge decides whether the new task means the same thing. Deterministic code only bounds and
   ranks candidates — the one exception is the judge-outage fallback below. Journal extraction keeps
   its own semantic judge (`SuggestionJudge`) because it already judges every output type; this ADR
   extends that path rather than duplicating the seam there.
2. **The user is the decider.** No path silently creates a second same-intent task:
   - **Tasks UI:** `POST /api/tasks` responds `409` with the matches; the QuickAdd modal lists them
     (`#1116 Finalise maid`) and offers "Create anyway" (retry with `confirm_similar: true`) or
     opening the existing task.
   - **Assistant/chat:** `tasks.create` writes nothing and returns `needs_clarification: true` with
     `similar_tasks` and a question, following the existing clarification contract. The Assistant
     names the match and asks; only the user's yes retries with `confirm_similar: true`.
   - **Journal:** the judge now runs for any multi-item batch even when nothing pre-exists, so one
     engine response cannot materialize the same intent twice ("Finalise maid" / "Finish the maid
     work"): a validated `duplicate_of_new_index` points at the earlier item and the later wording is
     skipped. Its cross-day context now includes tasks completed in the last 30 days, not only active
     tasks. A cross-day task duplicate is neither created nor silently dropped: it is staged as a
     pending `task` suggestion whose `parsed_data.similar_task` names the existing task, so the bell
     shows it for review.
3. **Semantic, not lexical.** The judge compares intent and is instructed to be conservative:
   related, broader, or loosely similar tasks are not matches. The deterministic layer only keeps
   the prompt small and ranks candidates.
4. **An outage fails safely, not silently.** If the judge raises, the UI/chat seam falls back to an
   exact-normalised-title (or near-total token-overlap) match so the obvious duplicate is still
   surfaced; a paraphrased duplicate can still be created while the model is down, which is called
   out here rather than hidden. Journal extraction keeps its stricter policy: judge retries then
   aborts the run with nothing created.
5. **The meal extractor only returns meals.** `MealExtractor.extract` filters its response to
   `meal`/`meal_skip`; the shared prompt stays shared, and a nutrition-only run can no longer
   materialize task items.
6. **Duplicates are prevented by construction, not cleaned up later.** Intra-batch duplicates are
   collapsed; a cross-day duplicate becomes a reviewable suggestion; UI/chat creations require an
   explicit confirmation. Historical duplicate rows are not backfilled or merged.

Rejected alternatives:

- **Exact/regex matching.** The user explicitly asked for semantic similarity, and the production
  duplicates included paraphrases and re-inferred fields.
- **Embeddings service.** No embeddings infrastructure exists; the repo already reaches a small
  model for this kind of judgment (`SuggestionJudge`, limitations merge), and a candidate list of
  task titles is cheap.
- **Always asking before any task creation.** Adds friction to ordinary capture (especially chat)
  and differs from the request: the confirmation exists only when something similar exists.
- **Silently skipping the duplicate (all surfaces).** Hides the match from the user, which is what
  they asked to see; in the journal the staged suggestion is the affordable "show" surface.
- **Merging or deleting existing duplicates automatically.** Destroys user-owned records; recovery
  semantics are not worth inventing for this feature.

## Consequences

- Every task-create call through the REST route or the Assistant capability can cost one extra
  small-model call when the user has candidate tasks; a user with no tasks pays nothing. Journal
  extraction now makes one judge call for every multi-item batch, even with no prior context —
  that call is what catches the 2026-10-03 class of duplicate.
- The failure policy differs by path: UI/chat fall back to an exact-title check; journal extraction
  stages nothing on a judge outage and retries/aborts instead.
- Journal re-mentions of an existing task leave at most one pending similar-task suggestion per task
  (a re-extraction sees the pending suggestion and skips staging), instead of a new task row.
- `TaskCreate.confirm_similar` is a request-only flag, never a task column; suggestion approval and
  the materializer still write through the ordinary dispatcher without re-asking (the user already
  approved).
- **Not covered by this change:** the Android device quick-add route
  (`POST /api/planner/device/tasks`) and fitness capture still create tasks directly without the
  semantic check. They are recorded as a known gap, not silently claimed as protected.
- Historical duplicates remain; this decision is about preventing new ones and making the match
  visible when it happens.

## Status

Accepted 2026-10-26. Implemented across `tasks` (REST + Assistant capability), `journal` extraction
and the Tasks UI. Filed as #252; the production evidence is the 2026-10-26 daily backup query
described above.

Amended 2026-10-28 (#311 phase A, [ADR-0051](0051-one-task-creation-path.md)): the coverage gap
above is closed. The Android device quick-add route, the extraction/fitness materializer and
journal extraction now ask the same question through the one tasks creation service
(`domains/tasks/creation.py::create_task_request`), so the same words produce the same decision on
every surface. The REST/device routes return the same `409 similar_tasks` envelope, the Capability
returns `needs_clarification`, and an extracted task duplicate is staged for the bell. The Android
client has no "create anyway" affordance yet, so an intentional repeat typed on the phone is
refused visibly rather than duplicated silently (a follow-up UI decision). This amendment changes
only *where* the policy runs and which paths it covers; the policy recorded above is unchanged.
T14/#313 refines the open-vs-completed decision and the judge tier on that one seam.

**Amended by [ADR-0051](0051-one-task-creation-path.md) phase B (2026-10-28):** the Journal's second dedupe judge (`SuggestionJudge`) and its own task-duplicate staging branch were deleted, so `find_similar_tasks` through the one creation service is now the only semantic duplicate question any task create asks — including Journal extraction. This ADR's policy (candidates, conservative "show, don't silently duplicate", outage fallback, approval does not re-ask) is unchanged.
