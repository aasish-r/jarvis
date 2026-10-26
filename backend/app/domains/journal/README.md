# Journal domain

Owns the daily journal entry and the extraction run that turns it into suggestions. **Legacy path:** there is no `models.py`; entries live in the shared `input_sources` table as `InputSource(type="journal")`, and extraction is driven by the legacy `app.ai.extraction.ExtractionEngine` rather than this domain's own models. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `schemas.py` — `JournalSave`, `JournalSaveResponse`, `JournalEntryResponse`, `ExtractResponse`, `JournalDatesResponse`.
- `service.py` — entry CRUD over `InputSource` plus `trigger_extraction` (delta), `rebuild_extraction` (manual full rebuild), the per-entry `extraction_lock`, and the debounced-scheduling hook on every write.
- `diff.py` — `compute_extraction_targets`, the pure seam that decides which parts of an entry a future extraction run may read.
- `router.py` — HTTP surface mounted at `/api/journal`.
- No `models.py` — uses `app.core.models.InputSource` and the legacy AI extraction pipeline.

## Model and invariants

- Exactly one entry per `(user_id, type="journal", date)`, enforced by the `uq_input_sources_user_type_date` partial unique index (`type = 'journal'` — other input-source types such as fitness capture may still hold several rows per day); writes are additionally serialized per `(user_id, date)` by an in-process `asyncio` lock, and the insert itself is conflict-safe (`ON CONFLICT DO NOTHING` then re-select), so two racing writers converge on one row instead of raising or duplicating.
- `content` holds the text and `extraction_status` tracks the run.
- `extracted_content` is the snapshot of `content` taken when extraction last succeeded (nullable: never extracted, or a legacy row). Staleness is a comparison against it: an entry is stale exactly when `content` differs from the snapshot. So an identical rewrite after extraction stays `extracted`, and editing back to the extracted text recovers `extracted` (new, intended).
- `extraction_status` transitions: `extracted` → `stale` when the text diverges from the snapshot; `extracting` while a run is in flight; `failed` when the engine (or the dedup judge) raises and the run aborts. A cheap single-flight guard returns early when a run is already `extracting`; the debounced scheduler and the per-entry extraction lock below are the real scheduling layer.
- Extraction is delta-based: `diff.compute_extraction_targets(previously_extracted, current)` decides what a run may read. A pure append yields only the new segment (the `---` separator is split off), an in-place edit yields the changed lines, removals yield nothing, and an empty result means the entry is unchanged — the run is a no-op and makes **no LLM call at all** (an already-`stale` entry is reset to `extracted`).
- The engine receives the full entry as context but only the target segments as extraction targets, so references like "same as this morning" still resolve without re-extracting old text. `ExtractionEngine.run(..., targets=[...])` renders a `FULL ENTRY (context only)` block plus numbered `### SEGMENT n` targets; without `targets` (the fitness-capture path) the prompt is unchanged.
- A re-extraction never blanket-deletes derived records. Each new item is deduped against **all** prior outputs of the day: existing suggestions, records already materialized for this journal day (tasks, fitness, weight, nutrition, sleep, mental, events, goal progress, learnings, health) and — for task items — the user's tasks from any day that are **active or were completed in the last 30 days**. The judge returns `match_id` for a suggestion, `matched_record` (`{kind, id}`) for a day record or a task from another entry, `duplicate_of_new_index` for a repeat of an earlier item in the same batch, or nothing. A duplicate is skipped; an edited measurement (sleep, weight, meal, workout, mood) with a fresher value is replaced in place (the old row is re-fetched, re-checked against the user and this source, then deleted and re-materialized). A **cross-day task** duplicate is the exception: instead of creating the task again (or silently dropping it) the run stages a pending `task` suggestion whose `parsed_data.similar_task` names the existing task (`id`, `reference_number`, `title`, `status`), so the bell shows it for review. The automatic path never clears; only the manual rebuild below calls `_clear_direct_records_for_journal_source`.
- Verbatim repeats within one engine response are deduped by `(type, normalized body_text)` before the judge runs, and semantic repeats are caught by the judge: it runs for **any multi-item batch**, even when nothing pre-exists, and a validated `duplicate_of_new_index` (strictly earlier item) skips the later wording while the earlier one is materialized or staged. This is what stops one run from emitting "Finalise maid" and "Finish the maid work" as two tasks.
- A judge failure is retried up to three attempts total; if all fail the entry is marked `failed` and the error re-raised with **nothing created** (there is no dismiss-and-recreate fallback).

## Scheduling extraction

- Every content-changing write — web autosave, the Android `PUT`, the Assistant's `journal.append` — schedules a one-shot run ~90s after the *last* write via `schedule_journal_extraction` (`app/core/scheduler.py`, `JOURNAL_EXTRACT_DEBOUNCE_SECONDS`). The job id is `journal_extract:{user_id}:{entry_date}` and is rescheduled in place (`replace_existing=True`), so a burst of saves produces one run, not one per keystroke/save. A write that leaves `content` equal to the `extracted_content` snapshot (an identical rewrite) schedules nothing, and an empty entry is never scheduled.
- The hook lives in `service.py` (`_schedule_extraction_if_needed`) and runs outside the write lock; a scheduling failure is logged and swallowed, so it can never fail a save. The nightly sweep is the backstop.
- The job (`_run_journal_extraction_job`) re-reads the entry, skips it when a run is already `extracting`, skips it when the entry is `extracted` with `content == extracted_content`, and otherwise extracts and commits. After the commit it **refreshes the entry and re-checks**: if a write landed mid-run, `content` is ahead of the snapshot and the job reschedules itself after another debounce rather than losing the delta.
- `extraction_lock(user_id, entry_date)` in `service.py` serializes runs per entry (the debounced job and the nightly sweep both hold it), so two runs never interleave. Writes do **not** take it — a save must never queue behind an LLM call — and `trigger_extraction` itself stays lock-free and commit-free.
- The nightly sweep (`extract_journal_for_user` in `app/core/scheduler.py`) is **today-only**: the caller passes the user's local date, there is no multi-day sweep. It runs entries whose status is `pending`, `stale` or `failed` (a failed run keeps its pre-run snapshot, so it retries the same delta) and skips `extracting`. It commits on the failure path too, so a `failed` marker survives the run instead of being rolled back with the job session.

## Manual rebuild

- `POST /{entry_date}/extract` is a deterministic full rebuild, not a delta run. It holds `extraction_lock` for the entry, then `rebuild_extraction` (`service.py`) runs the engine over the whole entry **first**, clears this entry's derived rows (`_clear_direct_records_for_journal_source`), replays the approved suggestions whose item (or, for a journal-mined candidate, whose quote) is still present from their stored `parsed_data` (no LLM), and finally reconciles the remaining items exactly like a normal run.
- Replay is what keeps approved work alive: a task created from an approved proposal would otherwise be cleared and never re-created, because the judge only stages proposals. An approved **extraction** proposal is replayed only while its `(type, normalized body_text)` still extracts, so deleting a paragraph takes its derived row with it, and `task_action`/`task_update` are never replayed — they mutate an existing row that the rebuild does not own.
- Journal-mined `coaching_candidate` suggestions replay by a different rule, because mining is a separate pipeline whose candidate copy ("You wrote: … — add this as a task?") never equals an extracted item's body text. An approved candidate is replayed through the same approve seam (re-creating its one task via `parsed_data`) while its stored `parsed_data.quote` still appears in the entry (whitespace/case-normalized); a candidate whose sentence the user deleted stays deleted, and a retried rebuild never doubles the task because each approved candidate is replayed exactly once after the clear.
- Rows that came straight from extraction (high confidence, no proposal) are cleared and re-materialized, which means a rebuild can hand them a new id. The automatic path never does this; only the explicit rebuild does.
- A failure anywhere in the rebuild rolls the whole transaction back (the clear and the replay included), then records `extraction_status = "failed"` and re-raises, so a failed rebuild loses nothing. The rebuild declares the `journal` Effect for the cleared rows, plus whatever the replayed materializers declare (e.g. `tasks`).
- The button is available whenever the entry has text and its status is `pending`, `stale` or `failed`, at any hour of any day — no nightly gate, no polling and no live status chip.

## Endpoints (`/api/journal`)

- `PUT /{entry_date}` — upsert the entry for a date; returns `input_source_id` and `saved_at`. Accepts **either** a user JWT **or** a paired wellbeing device token (ADR-0029), resolving to the same user; all writes are scoped by the resolved `user_id`. This is the route the #138 no-loss Android fallback calls.
- `POST /{entry_date}/extract` — manual **full rebuild** of an existing entry (`404` if none); returns `suggestion_count` of newly created/updated suggestions. See below.
- `GET /recent?days=1..90` — most recent entries (default 7).
- `GET /dates?from_date=&to_date=` — dates that have entries.
- `GET /{entry_date}` — one entry (`404` if none).

## Behavior and gotchas

- The `PUT` write is the only device-token-reachable route here (ADR-0029): it uses the shared `get_user_from_jwt_or_device` combined dependency (also behind the Conversation API's `get_conversation_user`) so the device-token checks cannot drift; the reads stay JWT-only.
- `append_entry` joins with a `\n\n---\n` separator and, like `upsert_entry`, refreshes staleness against the extracted snapshot so appended text is not mistaken for extracted content; both write paths then schedule the debounced extraction run. It backs the Assistant's `journal.append` Capability, which therefore gets extraction without calling it itself.
- The job and the nightly sweep both commit the `failed` marker that `trigger_extraction` writes before re-raising, so a failed run is durably retryable instead of vanishing with the session teardown.
- Extraction records `extracted_content = content` (captured when the run started) only when it succeeds; a failed run leaves the previous snapshot in place.
- Extraction runs the `ExtractionEngine` (built from `get_llm_client(settings.extraction_model)`, ADR-0010) with the user's goals as context and the computed delta `targets`, then `enrich_meal_extractions`, then dedups every item with `SuggestionJudge` (built from `get_llm_client(settings.simple_model)`) against this entry's suggestions, the day's materialized records, and the user's active or recently completed (30 days) tasks. A judge failure is retried (three attempts total) and then aborts the run; there is no fallback that recreates everything.
- On success it auto-completes focus habits from the journal and declares the `journal` and `suggestions` Effects through `write_effect` (ADR-0007). Upserts declare `journal`.
- If the engine or the judge raises, the entry is marked `failed` and the error re-raised; nothing from that run is created, and the previous `extracted_content` snapshot is kept so a retry targets the same delta.
- Domain READMEs that materialize these suggestions: `suggestions`, plus e.g. `health/journal.py` for `physical_health_issue` / `mental_health_issue`.

## Frontend

- `frontend/src/pages/Journal.tsx` — the editor and the "Extract insights" button, which is ungated (any day, any hour) and calls the rebuild endpoint; `api/journal.ts`, `types/journal.ts`, `hooks/useJournal.ts`, `components/JournalCalendar.tsx`.

## Tests

- `backend/tests/domains/test_journal.py`
- `backend/tests/domains/test_journal_scheduling.py`
- `backend/tests/domains/test_journal_diff.py`
- `backend/tests/domains/test_journal_snapshot_migration.py`
- `backend/tests/test_journal_duplicates.py` — intra-batch and cross-day semantic dedupe
