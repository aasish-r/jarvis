# One task-creation path; extraction is no longer the canonical write path

## Context

The Conversation bypasses the extraction pipeline ([ADR-0004](0004-conversation-bypasses-extraction.md)):
a turn calls typed Capabilities directly and never fans through the `ExtractionEngine`. That
decision deliberately left `ExtractionEngine` + `input_sources` in place "for Journal and
Telegram until those surfaces retire". Telegram has since been retired
([ADR-0032](0032-retire-telegram-rail.md)), so the Journal is the last customer of the legacy
pipeline. [ADR-0040](0040-journal-extraction-single-source.md) then invested further in it — a
durable extraction backlog, a backfill mode, a second dedupe judge (`SuggestionJudge`) — while
`docs/architecture.md` kept calling the pipeline "legacy, being retired".

That arrangement has a concrete cost, visible in production and in the code:

- **Two task-creation paths.** `POST /api/tasks` and the Assistant's `tasks.create` capability go
  through the tasks create seam and ask `app/ai/task_similarity.py::find_similar_tasks` before
  writing ([ADR-0039](0039-show-similar-task-before-create.md)). The suggestion materializer writes
  tasks through the same dispatcher but never asks that question, and the Journal has its own
  `SuggestionJudge` instead. Two judges, two policies, two failure modes for one product gesture.
- **No shared guard coverage.** The Android device quick-add route and fitness capture create tasks
  without the semantic check at all — a known, documented gap in ADR-0039 — so the same words are
  gated on web/chat and duplicated on the phone or from a fitness capture.
- **Auto-created writes without a receipt.** The materializer's writes had no trust record; T8/#308
  added the extraction receipt, which is the visible/undoable ledger for that path, not a second
  write path.
- **A false documentation signal.** `docs/architecture.md` says the pipeline is "legacy, being
  retired" beside a table that lists it as active, so a reader cannot tell what is canonical.

The retirement decision is now made; this ADR records the boundary. It does not perform the
deletion (that is phase B of #311 and #313), and it does not remove the review-first product.

## Decision

1. **One task-creation service is canonical.** `backend/app/domains/tasks/creation.py` owns every
   question a task create asks: the ADR-0039 semantic duplicate check (`find_similar_tasks`), the
   single `apply_task_action` create dispatch (status default, done-stamp, `repeat` anchor, list
   insert, reminders, `tasks` Effect), and the created-write identity an undo is derived from. Every
   entry point that can manufacture a task calls it: the Assistant's `tasks.create` capability,
   `POST /api/tasks`, the extraction materializer (Journal live extraction and fitness capture;
   backfill is stage-only and never creates) and the Android device quick-add route. The ADR-0039 **policy is unchanged** — same candidates, same
   judge, same conservative "show, don't silently duplicate" outcome, same outage fallback — and a
   create the user has already confirmed (the retry with `confirm_similar`, or approving a staged
   suggestion) does not ask twice. Only T14/#313 refines the open-vs-completed decision and the
   judge tier; this ADR does not.
2. **`ExtractionEngine` + `input_sources` are not the canonical write path.** They remain, for
   now, as a *capture-and-stage* pipeline: an input source produces extracted items, the review
   queue (`Suggestion`) shows them, and the user's approval or the confidence-gated materializer is
   what writes. The materializer writes through the one task-creation service like any other caller;
   it does not carry a private duplicate policy or a private write seam. New AI surfaces do not add
   extraction-side writes.
3. **Review-first extraction is a product surface, not a legacy artifact.** The suggestions bell,
   staged items, the confidence threshold, backfill's stage-only behaviour and the Journal's
   extraction receipts stay. Extraction is being retired as the *write authority*, not as a
   capture-and-review feature; its outputs move onto the shared capability schema in phase B, and
   the second judge is deleted in favour of the one duplicate seam.
4. **The deletion is a separate, explicit step.** Removing `ExtractionEngine`, `input_sources`
   reads/writes, the second judge and the dead prompt modules is phase B of #311 (with #313 for the
   duplicate-policy refinement). It lands with its own migration decision (retire the table or
   leave it inert with an explicit record, keeping historical data readable); no destructive
   migration ships from this ADR.

This supersedes the "Extraction remains in place for Journal and Telegram until those surfaces
retire" clause of ADR-0004 (the retirement condition is now decided, and Telegram is already gone),
and the "invest further in the legacy pipeline" framing of ADR-0040 (its durable-backlog and
stage-only mechanisms survive as review-first behaviour; its second judge does not survive phase
B). ADR-0039's policy, the trust spine ([ADR-0026](0026-destructive-actions-are-confirmed-not-gated.md))
and the T8 receipt contract are unchanged.

## Rejected alternatives

- **Keep the two write paths and only document the difference.** That is the status quo the ticket
  exists to remove: same gesture, different answers, and two judges to keep in sync.
- **Delete the legacy pipeline in the same change as the boundary.** The deletion needs the typed
  extraction schema (phase B) and a migration decision, and a big-bang removal would make the
  review-first behaviour impossible to compare against the old path. The boundary is recorded
  first so the deletion is checked against it.
- **Delete the suggestions bell / review-first extraction.** It is the product's review surface for
  captured items on both clients; retiring the write authority does not remove the bell.
- **Make every caller ask the duplicate question forever, including approvals.** Approving a
  staged suggestion is the user's explicit yes; re-asking would double-prompt and contradict
  ADR-0039. "One policy" means one place decides, not one prompt per gesture.
- **A second service for the device/fitness paths.** Those are the paths that drifted; giving
  them their own seam would preserve exactly the duplication this ADR removes.

## Consequences

- **One duplicate answer per gesture.** The same title, the same existing task and the same
  candidates now produce the same decision whether the create came from chat, the Tasks UI, the
  phone's Today tab, a Journal extraction or a fitness capture. Callers still differ in the envelope
  they render (REST/device `409` with the matches, the Capability's `needs_clarification`, a staged
  bell suggestion for extraction) — that is presentation, not policy.
- **Extraction writes are covered.** Fitness capture, which has no `SuggestionJudge`, now asks the
  shared question before creating a task; a duplicate is staged for review instead of silently
  created. Journal live extraction keeps `SuggestionJudge` through phase A, so its auto-materialized
  task items can pay a second small-model check until phase B deletes the judge; the gate is the one
  the other paths use.
- **The device quick-add can now be blocked by a duplicate.** It returns the same `409`
  `similar_tasks` envelope as the REST route. The Android client has no "create anyway" affordance
  yet, so an intentional repeat typed on the phone is refused visibly rather than duplicated
  silently; a mobile confirmation is a follow-up UI decision, not a policy fork.
- **Documentation tells the truth.** `docs/architecture.md` describes extraction as a
  capture-and-review pipeline that is being retired as the write authority, not as a live second
  create path; the tasks and suggestions READMEs name the one service and the one policy.
- **No behaviour change to task fields, trust spine, effects, undo snapshots, the confidence
  threshold or staged behaviour.** The service centralizes existing behaviour; the effect and audit
  paths and the T8 receipt contract stay where they are.

## Status

Accepted 2026-10-28. Phase A (#311) adds the service and wires the five entry points; phase B
(#311 follow-up) removes the legacy engine/table and the second judge, with #313 refining the
duplicate policy (open vs recently completed, judge tier) on the one seam this ADR establishes.

## Addendum — phase B (2026-10-28): the deletion

Phase B of #311 lands the deletion this ADR scheduled. Two things changed since
the decision above: extraction output is now a typed schema at the model
boundary, and the second dedupe judge is gone. The product surface is unchanged:
review-first extraction, the bell, the confidence threshold, the backfill
stage-only policy and the T8 receipts/undo all stay, and the one task-creation
service is still the only task write path.

### 1. Typed extraction items

- `backend/app/ai/extraction_items.py` is the one extraction-item schema gate.
  Each materializer type's `parsed_data` validates against the **same Pydantic
  input model the Capabilities/domains use** — `TaskCreate`, `NutritionCreate`,
  `NutritionSkipCreate`, `FitnessCreate`, `WeightLogCreate`, `SleepLogCreate`,
  `MentalFitnessLogCreate`, `GenericEventCreate`, `GoalProgressCreate`,
  `LearningCreate`, `EvidenceCreate`, `HealthOccurrenceCreate` — i.e. the T8
  receipt coverage (`task, workout, meal, weight, sleep, mental, event,
  goal_progress, learning, learning_evidence, health`). The suggestion
  materializer delegates its per-type validators to this module, so the shape an
  item is validated against when the model emits it is the shape it is validated
  against when the user approves it. There is one model authority, not two.
- `backend/app/ai/extraction_pipeline.py` replaces the `ExtractionEngine`: one
  triage call plus one extraction call, then `coerce_extracted_items` drops an
  **invented type or malformed payload** with a log line instead of raising. The
  prompt text is unchanged (ADR-0040 owns extraction quality); the meal-only
  parse behind `nutrition.log` survives as `extract_meal_items`. The
  materializer also drops a still-invalid item per item (owned-reference misses,
  health-domain mismatch) rather than aborting the run.
- ADR-0047's tool-shape seam does **not** fit extraction: it is one tool call
  with one argument object, while an extraction response is a batch of items
  across many types. The reuse here is its principle — the Capability's own input
  schema is the shape authority — not its `ToolShape`/`complete_tool_call`
  harness. The two one-shot parses (quick-add, filter bar) keep using that
  harness unchanged.
- `FullExtractionResult`/`ExtractedItem` remain the wire/response models; only
  their `parsed_data` is now gated by the typed input models.

### 2. Deletions (the deletion checklist)

Deleted:

- `backend/app/ai/extraction.py` (`ExtractionEngine` — class and engine seam);
- `backend/app/ai/extractors/` (`generic.py`, `meal.py`; the meal path moved to
  `extraction_pipeline.extract_meal_items`);
- `backend/app/ai/suggestion_judge.py` (the second dedupe judge) and
  `prompts.suggestion_judge_prompt`;
- `schemas.JudgeResult`; `schemas.JudgeDecision` was retargeted into the small
  deterministic `DedupeDecision` in `domains/journal/dedupe.py`;
- the journal reconcile's judge call/retry loop, the `JUDGE_MAX_ATTEMPTS` policy,
  the `judge` `AiAuditLog` row, and the journal's own cross-day `similar_task`
  staging branch (`_pending_similar_task_ids` + `staged_duplicate` counter) —
  that envelope now comes from the one creation service through
  `materialize_or_stage_extracted_item`, so it is written in one place only;
- judge-specific tests (`test_suggestion_judge.py`, the judge unit tests in
  `test_journal_duplicates.py`, the judge-audit/outage tests); their behaviour is
  retargeted, not hidden: deterministic dedupe is pinned by
  `tests/domains/test_journal_dedupe.py`, semantic task dedupe by
  `tests/test_task_similarity.py` and policy parity by
  `tests/test_one_task_creation_path.py`.

**Not deleted — explicitly retained:** `input_sources`
(`backend/app/core/models.py`). See §3.

### 3. Table decision: retain `input_sources` (the ticket-permitted option)

`input_sources` is **not** deleted or migrated. It is the Journal's own entry
storage (one `InputSource(type="journal")` per user/date) and the provenance
link every materialized record points back to (`Task.source_id`,
`NutritionLog.source_id`, `Learning.input_source_id`,
`HealthOccurrence.source_journal_id`, …). Deleting or migrating it would destroy
historical journal text and every derived row's provenance, and would need a
destructive migration with no reconstructable rollback. Per #311's permitted
option it is therefore **retained as the Journal's own storage with this
recorded decision** and a follow-up ticket — #317
(https://github.com/aasish-r/jarvis/issues/317) — covering any future
archive/rename. No Alembic revision ships from phase B; the head remains
`2026_10_28_task_quota_count`.

### 4. Dedupe after the judge

The one question a *write* asks is still ADR-0039's, owned by the creation
service. What remains at extraction is deterministic bookkeeping in
`backend/app/domains/journal/dedupe.py`: a verbatim repeat in one model response,
the entry's own suggestion for the same normalized `(type, body_text)`, and a
record this entry already materialized (matched by the record's own identity
labels). A changed one-per-entry measurement (sleep/weight) replaces that row;
meals/workouts/moods are additive because one entry can name several and the
user can remove a stale row from the day view. A task item that materializes
goes to the creation service, which asks the shared duplicate question and stages
the one `similar_task` review envelope; a staged (low-confidence) task is not a
write, so it is simply reviewed.

Consequences / accepted behaviour deltas:

- **No judge outage path.** Deterministic dedupe does no network call, so the
  old "retry the judge three times then abort with nothing created" path is gone;
  an extraction-model outage still marks the entry `failed` and aborts the run.
- **No judge audit row.** The extraction `AiAuditLog` row remains; the
  `action_type="judge"` row is gone with the judge.
- **Semantic intra-run dedupe moves to write time.** Two differently worded
  versions of one *task* intent in a single response are caught by the creation
  service when the first materializes (the second becomes the review envelope).
  Two *low-confidence* staged task items with different wording are simply two
  cards; there is no silent semantic merge of unresolved proposals.
- **Edited measurements:** sleep/weight replacements are deterministic; an
  edited meal/workout/mood sentence is additive rather than silently replacing a
  previously materialized row the judge used to match semantically.
- Everything else — staging, the bell, confidence threshold, backfill
  stage-only, old-date dropping, receipts, undo, the Assistant reads
  (`journal.read`/`journal.search`, `suggestions.list`) — is unchanged.

## Status

Accepted 2026-10-28. Phase A (#311) added the service and wired the five entry
points; **phase B (#311, branch `feat/t11-legacy-removal`) deletes the legacy
engine/table reads and the second judge**, types the extraction items, and
retains `input_sources` with the recorded decision above (follow-up #317). #313
refines the duplicate policy (open vs recently completed, judge tier) on the one
seam this ADR establishes.
