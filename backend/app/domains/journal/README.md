# Journal domain

Owns the daily journal entry, the debounced **read** that hands an entry's new lines to the Assistant, and the **Journal margin notes** that show what Jarvis took from it. Entries live in the shared `input_sources` table as `InputSource(type="journal")` (the table is retained as the Journal's own storage, ADR-0051 addendum). Since #549 ([ADR-0059](../../../../docs/adr/0059-the-assistant-reads-the-journal.md)) the Assistant reads the journal: `app/ai/journal_reader.read_entry` runs one silent Assistant turn in a hidden per-day journal thread, with the Conversation's Capabilities and trust spine. The typed extraction pipeline, its bell suggestions, its dedupe and its receipt writes are retired for the journal (the pipeline stays for fitness capture only). This README is the living record of what the domain does; update it when behavior changes.

## Files

- `schemas.py` — entry payloads, the notes / prompts API shapes.
- `models.py` — `ExtractionReceipt` (history) and `JournalNote` (the margin; state machine documented there).
- `service.py` — entry CRUD over `InputSource`, the read helpers (`get_entry`, `list_recent`, `list_entry_dates`, `list_entries`, `search_entries`), `trigger_extraction` (the delta read), `read_past_entry` (the explicit "Read this entry"; `rebuild_extraction` is its old name), the durable `extract_journal_backlog_for_user` pass, the per-entry `extraction_lock`, and the debounced-scheduling hook on every write. The names keep "extraction" because they are status/snapshot vocabulary (`extraction_status`, `extracted_content`) on the entry.
- `notes.py` — `list_notes` (the margin read) and `choose` (a tapped one-tap choice).
- `diff.py` — `compute_extraction_targets`, the pure seam that decides which lines a read may act on.
- `asked_lines.py` — the plain-text "Jarvis asked" line format (the reader never treats one as a target).
- `router.py` — HTTP surface mounted at `/api/journal`.

## Model and invariants

- Exactly one entry per `(user_id, type="journal", date)` (`uq_input_sources_user_type_date`, a partial unique index); writes are serialized per `(user_id, date)` by an in-process lock and the insert is conflict-safe.
- `content` holds the text; `extraction_status` tracks the read (`pending` → `extracting` → `extracted` | `failed`; `stale` when text diverges from the snapshot).
- `extracted_content` is the snapshot of `content` taken when a read last succeeded (nullable: never read, or legacy). An entry is stale exactly when `content` differs from it, so an identical rewrite stays `extracted` and editing back to the read text recovers `extracted`.
- **Delta only.** `diff.compute_extraction_targets(snapshot, current)` decides what a read may act on: an append yields the new segment, an edit yields the changed lines, removals yield nothing. The service then drops "Jarvis asked" lines from the targets (`asked_lines.owner_lines`); the reader gets the full entry as context.
- **No targets, no call (AC13).** An unchanged entry, an entry with only asked lines, or an empty entry makes no reader call and changes nothing; the snapshot just advances (a `stale` entry resets to `extracted`).
- **Lessons are memories, not learnings (#552).** A lesson the owner states in an entry reaches Memory through `memory.remember` (kind `lesson`, quote from the entry); on the extraction path it is a staged `lesson` suggestion (see the suggestions README). `receipts.MEMORY` undoes a memory a receipt created (forgets it unless edited since); the `learning` and `learning_evidence` entity types are gone, and a margin note for a `memory.*` write records `ref_type="memory"`.
- **Today vs a past day (AC15).** A past day applies nothing: every change the Assistant would make is a `needs_ok` note. The debounced job and the nightly sweep read an entry as its own day when it is the user's local today **or** its last write (`updated_at`, in the user's timezone) happened on that day, so a read that fires just after midnight still treats late-night writing as that day's; writing added to yesterday's page after midnight is a past day. The backlog and "Read this entry" pass an explicit today: any other day is a past day. A read ticks nothing: focus habits and their journal auto-completion were removed (#557).
- **The journal rule: done, intention, or nothing (AC5/AC6).** A line stated as done or decided ('ran 5k before lunch') is applied through the trust spine with a `done` note. A line that names a concrete action the owner means to take (an object, a person or a time: 'Should call Mum this weekend', 'need to book the dentist') is an *intention*: a plan, never applied silently. The reader calls `journal__ask_owner` with one-tap choices (which day, plus 'Leave it'), or asks once to confirm when nothing is missing ('Add Call Mum for Sunday?'). The test is the concrete action, not a keyword such as 'should'. Wishes, venting, self-talk and vague aspirations ('I wish I could skip Monday', 'I should quit the gym, ugh') change nothing and leave no note. The rule lives in `JOURNAL_READ_PROMPT`; `test_journal_reader.py` pins it.
- **The entry's day rides on every write.** A Capability that declares `day_param` (the logs: workout, weigh-in, meal, sleep, quota, expense) gets the entry's date in that field when the model left it out, for a write that runs now and for a choice stored on a note. A past-day "Do it" tapped on Tuesday for Monday's run logs Monday.
- A reader failure rolls the whole read back (it runs in a savepoint), marks the entry `failed` and re-raises, keeping the old snapshot so a retry targets the same delta. Callers commit the `failed` marker, which is then all the failed read leaves: a write it applied before the failing model step is gone, so the retry cannot apply it twice.
- **Calm.** A read posts nothing into the Conversation and stages no bell `Suggestion` (AC16). The `journal` Effect is declared only when a read changed something the page shows.

## Scheduling the read

- Every content-changing write — web autosave, the Android `PUT`, the Assistant's `journal.append` — schedules a one-shot run ~90s after the *last* write via `schedule_journal_extraction` (`app/core/scheduler.py`, `JOURNAL_EXTRACT_DEBOUNCE_SECONDS`), job id `journal_extract:{user_id}:{entry_date}`, rescheduled in place. An identical rewrite or an empty entry schedules nothing. A scheduling failure is logged and swallowed; the nightly sweep is the backstop.
- The job re-reads the entry under `extraction_lock`, skips an `extracting` entry or one already read, otherwise calls `trigger_extraction` and commits. After the commit it re-checks: a write that landed mid-run reschedules the job after another debounce.
- `extraction_lock(user_id, entry_date)` serializes reads per entry (the job, the nightly sweep, the backlog and "Read this entry" all hold it). Writes never take it: a save must not queue behind a model call.
- The nightly sweep (`extract_journal_for_user`) is **today-only** (the caller passes the user's local date) and reads `pending`, `stale` and `failed` entries; the failed marker is committed so the next run retries.

### Durable backlog (ADR-0040)

`extract_journal_backlog_for_user(db, user_id, *, today=None)` runs after the nightly sweep at the user's local 23:00:

- **Selection.** `pending`/`stale`/`failed` entries within `journal_backlog_max_age_days` (7), newest first. History beyond the window is not replayed.
- **Stuck recovery.** A recent entry `extracting` for more than `journal_extraction_stuck_minutes` (30) resets to `pending`.
- **Caps.** At most `journal_backlog_entries_per_pass` (3) entries, and it stops once `journal_backlog_items_per_pass` (12) notes have been created, settled or corrected.
- **Isolation.** Each entry commits on its own; a failure is logged after committing the `failed` marker and the pass continues.
- **Past days.** An entry older than the user's today reads as a past day, so the backlog only ever adds `needs_ok` notes for it.

## Journal margin notes

`journal_notes` rows are written by the reader; this domain lists them and runs the owner's taps. Undo and approve/reject reuse the Conversation's routes (`/api/conversation/actions/{id}/undo`, `/pending-actions/{id}/approve|reject`); there is no second undo ledger. Those routes stay **quiet** for the journal (ADR-0059 §6): an action recorded in a hidden journal thread, or a pending action staged there or held by a note, is applied, undone or dropped in that thread and posts no result line ("Deleted …", "Undone — …", "Okay, I won't do that.") and no owner-act event into the user's Conversation (`message_id` is null); an approved delete still records its undo. The notes read **derives** what those routes did:

- a `done` note whose `AssistantAction` was undone reads as `undone`;
- a `needs_ok` note whose staged `PendingAction` was answered reads from that row's own `resolution`: `approved` → `resolved`, `rejected` → `declined`; expired unanswered (or a row that no longer exists) → `declined`. The derived state is saved on the note;
- the label reads the live record (`ref_type`/`ref_id`; tasks read `Task: <title>`, a deleted record falls back to the stored label), so a change agreed in Discuss shows on the same note.

`choose` runs the tapped choice's capability through `trust.execute` exactly as a Conversation turn would, in the day's hidden journal thread (never the active Conversation; the thread is created if no read has made it yet, so the recorded `AssistantAction` or staged `PendingAction` always carries it and a later undo or approve from the margin stays quiet): a write applies at once and records an `AssistantAction` (note → `done`, with Undo); a destructive capability is staged as a `PendingAction` (note stays `needs_ok` with Approve/Reject, `choices` cleared); a choice with no capability ("leave it") runs nothing (note → `declined`). A choice can be tapped once (`409` otherwise); an unknown choice is `400`; another user's note is `404`. A capability that rejects the choice is a `422` with its message (`409` when the record it names is gone); nothing it wrote is kept and the note stays `needs_ok`.

A note settled by later writing records that writing on `settled_line` (nullable; the line the model names in `journal__settle_note`'s `source_line`, else the read's first target line). The reader's DONE NOTES context lists it ("from line X, settled by line Y"), so editing *either* line corrects the same action ('Sunday' → 'Saturday' moves the task, never a second task or note). The margin stays anchored to `source_line`; a correction moves `source_line` onto the edited line and clears `settled_line`.

A later read that corrects a `done` note (its line was edited) rewrites the note in place but keeps its **original** `assistant_action_id`, so Undo reverses what the note first did: a corrected new task is removed, not moved back to its first date. A read that settles an open note with its "leave it" choice moves it to `declined` and counts as a change (the `journal` Effect fires).

## Settling a note from the rail (`journal.settle_note`)

The Journal's Discuss button puts a reference to a note (number, label, source line and `note id …`) into the rail's composer. The owner then tells Jarvis what to do, and Jarvis calls the write Capability `journal.settle_note` (`ai/capabilities/journal.py`, logic in `notes.settle`): **accept** runs the note's choice (the only one, or `choice_id`) with any `changes` merged over its params (edit-then-accept), **dismiss** leaves the note alone. It reuses the choose rules (open note, known choice, valid params) but records one `AssistantAction` for the whole settle: the inner write's own undo is carried in the hidden `journal.restore_note`, which reverses that write and puts the note back as it was (state, choices, refs). So the rail reply carries exactly one Undo. A missing note, an already settled one, a note waiting on Approve/Reject (staged destructive), a destructive choice, or an accept with several choices and no `choice_id` changes nothing and says why in plain words. The one undo-ref helper is `notes.ref_from_output` (also used by the reader).

## Receipts (removed)

The receipt routes, the `auto_added` field and `receipts.py` are gone (nothing has written a receipt since #549). The `extraction_receipts` table and its model stay as inert history; no code reads them and no migration drops them.

## Endpoints (`/api/journal`)

- `PUT /{entry_date}` — upsert the entry; accepts a user JWT **or** a paired wellbeing device token (ADR-0029), the route the #138 Android no-loss fallback calls.
- `GET /{entry_date}` — one entry (`404` if none).
- `GET /{entry_date}/notes` — the day's margin notes, oldest first (`JournalNotesResponse`).
- `POST /notes/{note_id}/choose` — tap a `needs_ok` note's choice (`JournalNoteChooseRequest`) → the updated note.
- `POST /{entry_date}/extract` — **"Read this entry"**, for a *past* day only: the Assistant reads the entry as a past day and only proposes `needs_ok` notes; returns `suggestion_count` = notes created. Lines that already carry a note (any state) are not sent again, so asking twice never duplicates a note or offers a second "Do it"; with every line noted it makes no call. `404` if there is no entry; `409` for today's entry (the read is automatic).
- `GET /dates?from_date=&to_date=` — the days that have an entry (the week strip's dots).

## Assistant reads (T2/#301)

- `journal.read` answers "what did I write?" for one local date or a window of at most 31 days (date, content, `extraction_status`); `journal.search` is a case-insensitive substring search, newest first, capped at 20 with bounded snippets. Both are pure reads: they never trigger a read of the entry or change `extraction_status`, and both filter by `user_id`.

## Frontend

- `frontend/src/pages/Journal.tsx` renders the editor, the prompts and the margin (T5 of #549); `api/journal.ts`, `types/journal.ts`, `hooks/useJournal.ts`.

## Tests

- `backend/tests/domains/test_journal.py` — entry CRUD, staleness against the snapshot, write scheduling.
- `backend/tests/domains/test_journal_scheduling.py` — the debounce seam, the job body (delta read, no call when unchanged, asked lines never targets, past-day routing including the just-after-midnight rule, mid-run write, failure, lock) and the nightly sweep. The reader is mocked at `read_entry`, except the partial-failure test, which runs the real reader with a model that fails after one write.
- `backend/tests/domains/test_journal_backlog.py` — newest-first caps, stuck recovery, failure isolation, past-day routing, the window.
- `backend/tests/domains/test_journal_notes.py` — the notes API (list, live label, choose, destructive staging, approve/reject read from the pending row, capability errors as 4xx, undo), "Read this entry" (no duplicate notes on a second ask; a past-day "Do it" logs on the entry's day) and the no-bell/no-receipt guarantee.
- `backend/tests/test_journal_read_e2e.py` — the whole read path end to end (journal `PUT` → captured debounced job → real service and reader with a scripted model → `GET …/notes` and `GET /api/coaching/digest/prompts`): a stated run is done with Undo, an unclear call waits with choices, a delete is staged and approved from the margin, an unchanged entry makes no call, later writing settles the open note and retires the answered prompt, and nothing reaches the Conversation (AC4, AC7, AC10, AC13).
- `backend/tests/test_journal_pending_quiet.py` — approve/reject of a journal-staged action through the Conversation's routes posts nothing and creates no Conversation; a Conversation-staged one still gets its reply.
- `backend/tests/domains/test_journal_settle_note.py` — `journal.settle_note`: accept, edit-then-accept, dismiss, one Undo restoring the note, settled/missing/ambiguous say so, the one undo-ref helper.
- `backend/tests/test_extraction.py` — a mood mention extracts nothing (the prompt no longer offers `mood`/`mental`, and an invented one is dropped at the typed boundary) while meals and workouts still extract (#550).
- `backend/tests/domains/test_journal_diff.py`, `test_journal_asked_lines.py`, `test_journal_snapshot_migration.py`, `test_journal_notes_migration.py`, `test_journal_receipts_migration.py` (history), `test_journal_settled_line_migration.py`.
