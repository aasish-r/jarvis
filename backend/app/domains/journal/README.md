# Journal domain

Owns the daily journal entry and the extraction run that turns it into suggestions. **Capture path (not the canonical write path, ADR-0051):** entries live in the shared `input_sources` table as `InputSource(type="journal")` — the table is retained as the Journal's own storage (phase-B decision, ADR-0051 addendum; follow-up #317) — and extraction is driven by the typed pipeline in `app/ai/extraction_pipeline.py`. The pipeline returns items whose `parsed_data` is validated against the same Capability/domain input models the materializers use (`app/ai/extraction_items.py`). Extraction is a capture-and-review pipeline, not the write authority: a materialized task is created through the tasks domain's one creation service (`domains/tasks/creation.py`), and the legacy `ExtractionEngine` + second dedupe judge were deleted in phase B of #311. The domain's one own table is the extraction receipt (`ExtractionReceipt`), which records what a run auto-created so the Journal can show it and undo it. The typed LLM pipeline is the **single** journal extractor (ADR-0040): there is no deterministic mining path, and recent missed entries are extracted by the durable backlog below (journal history is deliberately not replayed). This README is the living record of what the domain does; update it when behavior changes.

## Files

- `schemas.py` — `JournalSave`, `JournalSaveResponse`, `JournalEntryResponse` (with `auto_added`), `ExtractResponse`, `JournalDatesResponse`, and the receipt-undo payloads.
- `models.py` — `ExtractionReceipt`: the one owned row per extraction run that materialized records (see below).
- `receipts.py` — `create_receipt` / `get_active_receipt` / `receipt_payload` / `undo_receipt`: the receipt book, the read summary, and the per-entity-type reversal registry that deletes through each owning domain's service.
- `service.py` — entry CRUD over `InputSource` plus the read helpers (`get_entry`, `list_recent`, `list_entry_dates`, `list_entries`, `search_entries`), `trigger_extraction` (delta), `rebuild_extraction` (manual full rebuild), the durable `extract_journal_backlog_for_user` pass (with `_recover_stuck_extractions` and the backfill staging policy), the per-entry `extraction_lock`, and the debounced-scheduling hook on every write. `_extract_items` runs the typed pipeline; `_reconcile_items` applies the deterministic dedupe decisions and writes the receipt in the same transaction as the rows it created.
- `dedupe.py` — the deterministic extraction dedupe that replaced the second judge: verbatim repeats, the entry's own suggestions, and records this entry already materialized (`DedupeDecision`).
- `diff.py` — `compute_extraction_targets`, the pure seam that decides which parts of an entry a future extraction run may read.
- `diff.py` — `compute_extraction_targets`, the pure seam that decides which parts of an entry a future extraction run may read.
- `router.py` — HTTP surface mounted at `/api/journal`.

## Model and invariants

- Exactly one entry per `(user_id, type="journal", date)`, enforced by the `uq_input_sources_user_type_date` partial unique index (`type = 'journal'` — other input-source types such as fitness capture may still hold several rows per day); writes are additionally serialized per `(user_id, date)` by an in-process `asyncio` lock, and the insert itself is conflict-safe (`ON CONFLICT DO NOTHING` then re-select), so two racing writers converge on one row instead of raising or duplicating.
- `content` holds the text and `extraction_status` tracks the run.
- `extracted_content` is the snapshot of `content` taken when extraction last succeeded (nullable: never extracted, or a legacy row). Staleness is a comparison against it: an entry is stale exactly when `content` differs from the snapshot. So an identical rewrite after extraction stays `extracted`, and editing back to the extracted text recovers `extracted` (new, intended).
- `extraction_status` transitions: `extracted` → `stale` when the text diverges from the snapshot; `extracting` while a run is in flight; `failed` when the extraction pipeline raises and the run aborts. A cheap single-flight guard returns early when a run is already `extracting`; the debounced scheduler and the per-entry extraction lock below are the real scheduling layer.
- Extraction is delta-based: `diff.compute_extraction_targets(previously_extracted, current)` decides what a run may read. A pure append yields only the new segment (the `---` separator is split off), an in-place edit yields the changed lines, removals yield nothing, and an empty result means the entry is unchanged — the run is a no-op and makes **no LLM call at all** (an already-`stale` entry is reset to `extracted`).
- The pipeline receives the full entry as context but only the target segments as extraction targets, so references like "same as this morning" still resolve without re-extracting old text. `extraction_pipeline.extract_items(..., targets=[...])` renders a `FULL ENTRY (context only)` block plus numbered `### SEGMENT n` targets; without `targets` (the fitness-capture path) the prompt is unchanged.
- A re-extraction never blanket-deletes derived records. Each new item is deduped deterministically (`dedupe.py`) against this entry's prior outputs: an existing suggestion with the same normalized `(type, body_text)`, the records already materialized for this journal day (matched by each record's own identity labels: task title, meal description, workout name, event/learning title, …), and a verbatim repeat of an earlier item in the same batch. There is **no second LLM judge** (deleted in phase B of #311): the task duplicate *question* belongs to the one creation service, so a materialized task item is checked there and, on a match, the materializer stages the one `parsed_data.similar_task` review envelope (`id`, `reference_number`, `title`, `status`) instead of creating the task — except an item whose `parsed_data.status` is `done` that matches a task the user completed earlier the **same local day**: that is the win the board already records, so the create service writes nothing at all (`already_recorded`; no row, no bell row) and the entry cannot put the same crossed-off task on the board twice. A changed one-per-entry measurement (sleep, weight) re-extracted for the same entry replaces the derived row in place (re-fetched, re-checked against the user and this source, then deleted and re-materialized); meals/workouts/moods are additive because one entry can name several. The automatic path never clears; only the manual rebuild below calls `_clear_direct_records_for_journal_source`.
- Verbatim repeats within one model response are deduped by `(type, normalized body_text)` before anything is written, so one run never stages or materializes the same item twice. Differently-worded repeats of one *task* intent are caught by the one creation service when the first item materializes (the second becomes the `similar_task` review envelope); staged low-confidence items are not semantically merged.
- An extraction-pipeline failure marks the entry `failed` and re-raises with **nothing created** from that run; a retry targets the same delta. Deterministic dedupe cannot fail, so the old judge-retry path is gone.

## Extraction receipts and undo

A run that materializes at least one record writes exactly **one** owned
`extraction_receipts` row (never one per item), in the same transaction as the
records it created:

- `source` — `journal`; `input_source_id` — the entry the run read.
- `items` — the created rows as `{entity_type, entity_id, label}`. `entity_type`
  names the row's kind (`task`, `workout`, `meal`, `weight`, `sleep`, `mental`,
  `event`, `goal_progress`, `learning`, `learning_evidence`, `health`), so undo
  resolves the row that was actually written: a `fitness_milestone` records as an
  `event` and an orphaned `goal_progress` as an `event` reflection.
- `suggestion_count` — how many pending suggestions the same run staged. Pending
  suggestions are **counted, never listed as created**, and never resolved by an
  undo: the bell is the user's to review.
- `undone_at` — set when the user undoes the receipt.

A materializer that hands back a pre-existing row (a manual same-day weight log
already confirmed, an identical learning) created nothing, so it is not
recorded: the receipt only claims rows that did not exist before the run and
hang off this entry. **Backfill** mode never materializes records, so it writes
no receipt. A manual "Extract insights" rebuild is an extraction run too — it
clears and re-materializes rows and writes a fresh receipt, so the receipt on the
read is always the newest active one.

`GET /api/journal/{date}` includes `auto_added: {receipt_id, count, items,
suggestion_count}` when an active receipt exists for the entry, and nothing when
there is none. `POST /api/journal/receipts/{id}/undo` reverses the created rows
through their owning domain services (soft-deleting tasks, deleting logs through
the domain delete seams, declaring those domains' Effects) and sets
`undone_at`. It is owner-scoped (another user's id is a `404`) and idempotent (a
second call answers `already_undone`). The response lists each item as
`removed`, `kept`, `missing` or `unsupported` plus `removed` / `kept` / `failed`
counts: a task the user completed, a record they edited since extraction, or a
health occurrence that gained attachments is **kept** and reported rather than
force-deleted. Undo flags of the day's records are the ordinary domain effects,
plus `journal` for the line itself.

The confidence threshold and the staged-suggestion behaviour are unchanged
(ADR-0040): a receipt explains and reverses auto-writes, it does not make
extraction more eager. The legacy engine itself was retired in phase B of #311 (ADR-0051 addendum); this receipt contract did not change.

## Scheduling extraction

- Every content-changing write — web autosave, the Android `PUT`, the Assistant's `journal.append` — schedules a one-shot run ~90s after the *last* write via `schedule_journal_extraction` (`app/core/scheduler.py`, `JOURNAL_EXTRACT_DEBOUNCE_SECONDS`). The job id is `journal_extract:{user_id}:{entry_date}` and is rescheduled in place (`replace_existing=True`), so a burst of saves produces one run, not one per keystroke/save. A write that leaves `content` equal to the `extracted_content` snapshot (an identical rewrite) schedules nothing, and an empty entry is never scheduled.
- The hook lives in `service.py` (`_schedule_extraction_if_needed`) and runs outside the write lock; a scheduling failure is logged and swallowed, so it can never fail a save. The nightly sweep and the backlog are the backstop.
- The job (`_run_journal_extraction_job`) re-reads the entry, skips it when a run is already `extracting`, skips it when the entry is `extracted` with `content == extracted_content`, and otherwise extracts and commits. After the commit it **refreshes the entry and re-checks**: if a write landed mid-run, `content` is ahead of the snapshot and the job reschedules itself after another debounce rather than losing the delta.
- `extraction_lock(user_id, entry_date)` in `service.py` serializes runs per entry (the debounced job, the nightly sweep and the backlog all hold it), so two runs never interleave. Writes do **not** take it — a save must never queue behind an LLM call — and `trigger_extraction` itself stays lock-free and commit-free.
- The nightly sweep (`extract_journal_for_user` in `app/core/scheduler.py`) is **today-only**: the caller passes the user's local date. It runs entries whose status is `pending`, `stale` or `failed` (a failed run keeps its pre-run snapshot, so it retries the same delta) and skips `extracting`. It commits on the failure path too, so a `failed` marker survives the run instead of being rolled back with the job session. Older entries are the durable backlog's job, below.

### Durable extraction backlog (ADR-0040)

The today-only sweep could not recover an entry it had missed: one that was
`pending`/`stale`/`failed` on an older date stayed that way forever. The nightly
per-user backstop closes that gap. `extract_journal_backlog_for_user(db,
user_id, *, today=None)` in `service.py` is the pass; `extract_journal_backlog`
in `app/core/scheduler.py` calls it from `_scheduled_reflections_job` at the
user's local 23:00, **after** that day's extraction:

- **Selection.** Entries whose `extraction_status` is `pending`, `stale` or
  `failed` and whose `date` is within `journal_backlog_max_age_days` (7) of the
  user's today, newest entry date first. **Journal history is not replayed:**
  an older entry stays unextracted (the per-entry "Extract insights" rebuild is
  the explicit way to process it). Each is re-read under
  `extraction_lock` before running, so the debounced job finishing it first
  makes the backlog skip it. An empty entry (or one with no extractable delta)
  is marked `extracted` with no LLM call.
- **Stuck recovery.** A *recent* entry left in `extracting` for more than
  `journal_extraction_stuck_minutes` (30) is reset to `pending` before the pass
  (its `updated_at` is the in-flight mark), so a crashed run cannot pin it
  forever. Entries outside the age window are never touched.
- **Caps.** At most `journal_backlog_entries_per_pass` entries (3) and
  `journal_backlog_items_per_pass` staged items (12) per user per night, so a
  long absence drains gradually instead of flooding the bell. The item cap is
  checked between entries, so one unusually large entry can overshoot it.
- **Isolation.** Each entry commits on its own; a failure is logged and the pass
  continues (the `failed` marker is committed first), so one bad entry never
  costs the rest. The pass returns `{entries, staged, recovered}` for the job
  log.
- **Mode split.** An entry older than the user's local today is reconciled in
  **backfill mode** (`BACKFILL_MODE`); today's unextracted entry keeps the live
  path (`LIVE_MODE`), so the current day is treated exactly as before. A
  backfill also skips the live run's focus-habit completion.
- **Backfill is stage-only.** Only `task` items whose `parsed_data.status` is
  not `done` and whose engine confidence is at least `BACKFILL_MIN_CONFIDENCE`
  (0.6) reach staging; each becomes an ordinary **pending** `task` suggestion
  via `create_suggestion` (not the live materialize-or-stage seam). The card's
  `body_text` is the engine's clean task title; the source sentence is kept in
  `parsed_data.source_text`.
  Nothing is auto-materialized, however confident the item; no done task and no
  non-task record is created. Non-task item types — meals, sleep, workouts,
  weight, mood, events, health, goal progress — are **not** automatically
  backfilled; the manual "Extract insights" rebuild below is how those are
  materialized deliberately.
- **Old dates are dropped.** A `scheduled_date`/`due_date` that resolves before
  the user's local today is removed from the staged item, so approving it never
  creates a task that is instantly overdue. It is preserved as
  `parsed_data.original_scheduled_date` / `original_due_date`, and the item
  carries `parsed_data.backfill = true`. Approving it creates an
  undated/backlog task.
- **Dedupe is deterministic and source-scoped.** The entry's existing
  suggestions and the records it already derived (matched by each record's own
  identity labels, at any age) are compared with the item's normalized
  `(type, body_text)`. A pending or approved match suppresses the item: it is
  already in the bell or already taken. A *dismissed* row with different
  wording does not veto the clean replacement of the item it mentioned; an
  identical dismissed item is not resurrected, so a nightly pass cannot nag the
  user with it. Backfill never writes a `similar_task` suggestion and never
  materializes, so no task duplicate check runs.

Backfilled items are ordinary bell `task` suggestions — no new suggestion type,
surface or pagination (see the Suggestions README).

## Manual rebuild

- `POST /{entry_date}/extract` is a deterministic full rebuild, not a delta run. It holds `extraction_lock` for the entry, then `rebuild_extraction` (`service.py`) runs the typed pipeline over the whole entry **first**, clears this entry's derived rows (`_clear_direct_records_for_journal_source`), replays the approved suggestions whose item is still present from their stored `parsed_data` (no LLM), and finally reconciles the remaining items exactly like a normal run.
- Replay is what keeps approved work alive: a task created from an approved proposal would otherwise be cleared and never be re-created, because extraction only stages proposals. An approved **extraction** proposal is replayed only while its `(type, normalized body_text)` still extracts, so deleting a paragraph takes its derived row with it, and `task_action`/`task_update` are never replayed — they mutate an existing row that the rebuild does not own.
- The rebuild also materializes **non-task** items the backlog deliberately skipped: it extracts the whole entry like the live path, so a deliberate "Extract insights" on an old entry can produce its meals, sleep, workouts and other records. Nothing does that automatically. Legacy journal-mined `coaching_candidate` rows are inert history now (the type and miner are deleted, ADR-0040); a rebuild treats the entry like any other and lets the typed pipeline find what is still there.
- Rows that came straight from extraction (high confidence, no proposal) are cleared and re-materialized, which means a rebuild can hand them a new id. The automatic path never does this; only the explicit rebuild does.
- A failure anywhere in the rebuild rolls the whole transaction back (the clear and the replay included), then records `extraction_status = "failed"` and re-raises, so a failed rebuild loses nothing. The rebuild declares the `journal` Effect for the cleared rows, plus whatever the replayed materializers declare (e.g. `tasks`).
- The button is available whenever the entry has text and its status is `pending`, `stale` or `failed`, at any hour of any day — no nightly gate, no polling and no live status chip.

## Endpoints (`/api/journal`)

- `PUT /{entry_date}` — upsert the entry for a date; returns `input_source_id` and `saved_at`. Accepts **either** a user JWT **or** a paired wellbeing device token (ADR-0029), resolving to the same user; all writes are scoped by the resolved `user_id`. This is the route the #138 no-loss Android fallback calls.
- `POST /{entry_date}/extract` — manual **full rebuild** of an existing entry (`404` if none); returns `suggestion_count` of newly created/updated suggestions. See below.
- `POST /receipts/{receipt_id}/undo` — undo one extraction receipt (see above). Owner-scoped, idempotent, per-item honest result.
- `GET /recent?days=1..90` — most recent entries (default 7).
- `GET /dates?from_date=&to_date=` — dates that have entries.
- `GET /{entry_date}` — one entry (`404` if none), including `auto_added` for its newest active extraction receipt.

## Behavior and gotchas

- The `PUT` write is the only device-token-reachable route here (ADR-0029): it uses the shared `get_user_from_jwt_or_device` combined dependency (also behind the Conversation API's `get_conversation_user`) so the device-token checks cannot drift; the reads stay JWT-only.
- `append_entry` joins with a `\n\n---\n` separator and, like `upsert_entry`, refreshes staleness against the extracted snapshot so appended text is not mistaken for extracted content; both write paths then schedule the debounced extraction run. It backs the Assistant's `journal.append` Capability, which therefore gets extraction without calling it itself.
- The job, the nightly sweep and the backlog all commit the `failed` marker that `trigger_extraction` writes before re-raising, so a failed run is durably retryable instead of vanishing with the session teardown.
- Extraction records `extracted_content = content` (captured when the run started) only when it succeeds; a failed run leaves the previous snapshot in place.
- Extraction runs the typed pipeline (`app/ai/extraction_pipeline.py`, built from `get_llm_client(settings.extraction_model)`, ADR-0010) with the user's goals as context and the computed delta `targets`, then `enrich_meal_items`, then validates the enriched items against the typed item schema (`ai/extraction_items.py`) and dedups them deterministically (`dedupe.py`). A malformed or invented item is logged and dropped, never raised — one bad item cannot abort the entry's run. A `task` item that materializes goes through the tasks creation service, which applies the same duplicate policy as every other create entry point (ADR-0039/ADR-0051): an **open** same-intent task stages the pending `similar_task` suggestion instead of creating the task, while a task the user **completed** in the last 30 days is context only and the new item is created (#313). There is no second judge and therefore no judge retry/outage path; a pipeline failure still marks the entry `failed` and re-raises.
- The pipeline's output is filtered to the item-type vocabulary the prompt offered (`EXTRACTION_ITEM_TYPES` in `app/ai/prompts.py`) and validated against the typed item schema (`ai/extraction_items.py`): an item with any other `type` — e.g. a triage flag the model echoed back as a type (prod 2026-10-26: `journal_reflection`) — or one whose `parsed_data` fails its Capability/domain input model is logged and dropped, so one hallucinated or malformed item can no longer abort the entry's run. The surviving items reconcile normally. The prompt's "Domains to extract" line is a domain hint and never prints a bare triage flag as if it were a type.
- On success a **live** run auto-completes focus habits from the journal (a backfill never does) and declares the `journal` and `suggestions` Effects through `write_effect` (ADR-0007). Upserts declare `journal`.
- If the extraction pipeline raises, the entry is marked `failed` and the error re-raised; nothing from that run is created, and the previous `extracted_content` snapshot is kept so a retry targets the same delta.
- Domain READMEs that materialize these suggestions: `suggestions`, plus e.g. `health/journal.py` for `physical_health_issue` / `mental_health_issue`.

## Assistant reads (T2/#301)

- `journal.read` (`app/ai/capabilities/journal.py`) answers "what did I write?" for **one local date** or an inclusive **window of at most 31 days** (the default is `CapabilityContext.today`). It returns the same shape the Journal page shows — date, content, `extraction_status` — and nothing else from `input_sources`. `service.list_entries` is the window read (oldest first); `service.get_entry` backs the single date.
- `journal.search` is a case-insensitive substring search over the user's entries, newest first, capped at 20 results, each with the date and a bounded snippet (never the whole entry). `service.search_entries` owns the query; `autoescape` keeps `%`/`_` literal instead of LIKE wildcards.
- Both are pure reads: they never call `trigger_extraction`, `rebuild_extraction` or the scheduler, so reading an entry cannot start extraction or change `extraction_status`. Both filter by `user_id` in the domain query.
- Tool-surface note: the two reads add the `journal.read`/`journal.search` Capabilities; the write (`journal.append`) is unchanged.

## Frontend

- `frontend/src/pages/Journal.tsx` — the editor, the "Extract insights" button, and the one quiet receipt line under the extraction status ("Jarvis added 2 items · 1 suggestion waiting · Undo"). The line is server state from the journal read; Undo calls `POST /journal/receipts/{id}/undo`, re-reads the entry, and reports the per-item outcome in the existing toast. `api/journal.ts`, `types/journal.ts`, `hooks/useJournal.ts`, `components/JournalCalendar.tsx`.

## Tests

- `backend/tests/domains/test_journal.py`
- `backend/tests/domains/test_journal_scheduling.py`
- `backend/tests/domains/test_journal_diff.py`
- `backend/tests/domains/test_journal_snapshot_migration.py`
- `backend/tests/domains/test_journal_receipts.py` — extraction receipt per run (created rows listed, staged suggestions counted), the `auto_added` read, undo of every materializer kind, partial undo that keeps completed/edited work, owner scoping, and idempotency.
- `backend/tests/domains/test_journal_receipts_migration.py` — the receipts migration up/down and the single alembic head.
- `backend/tests/domains/test_journal_backlog.py` — durable backlog and backfill mode (ADR-0040): newest-first per-pass caps, stuck-`extracting` recovery, per-entry failure isolation, today's entry on the live path, stage-only backfill with past dates dropped, `done`/non-task items skipped, and dedupe against what the entry already produced.
- `backend/tests/test_journal_duplicates.py` — intra-batch and cross-day duplicate behaviour on the one-policy path (retargeted from the judge-era tests)
- `backend/tests/domains/test_journal_dedupe.py` — the deterministic dedupe decisions (verbatim repeat, own suggestion, already-materialized row, sleep/weight replacement, backfill stage-only)
- `backend/tests/ai/test_extraction_items.py` — the typed item boundary: capability input models per materializer type, invented/malformed items dropped
- `backend/tests/test_extraction.py` — the typed pipeline (two calls, triage domain selection, delta targets, reparse, prompt rules)
