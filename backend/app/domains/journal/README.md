# Journal domain

Owns the daily journal entry and the extraction run that turns it into suggestions. **Legacy path:** there is no `models.py`; entries live in the shared `input_sources` table as `InputSource(type="journal")`, and extraction is driven by the legacy `app.ai.extraction.ExtractionEngine` rather than this domain's own models. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `schemas.py` — `JournalSave`, `JournalSaveResponse`, `JournalEntryResponse`, `ExtractResponse`, `JournalDatesResponse`.
- `service.py` — entry CRUD over `InputSource` plus `trigger_extraction`.
- `diff.py` — `compute_extraction_targets`, the pure seam that decides which parts of an entry a future extraction run may read.
- `router.py` — HTTP surface mounted at `/api/journal`.
- No `models.py` — uses `app.core.models.InputSource` and the legacy AI extraction pipeline.

## Model and invariants

- Exactly one entry per `(user_id, type="journal", date)`, enforced by the `uq_input_sources_user_type_date` partial unique index (`type = 'journal'` — other input-source types such as fitness capture may still hold several rows per day); writes are additionally serialized per `(user_id, date)` by an in-process `asyncio` lock, and the insert itself is conflict-safe (`ON CONFLICT DO NOTHING` then re-select), so two racing writers converge on one row instead of raising or duplicating.
- `content` holds the text and `extraction_status` tracks the run.
- `extracted_content` is the snapshot of `content` taken when extraction last succeeded (nullable: never extracted, or a legacy row). Staleness is a comparison against it: an entry is stale exactly when `content` differs from the snapshot. So an identical rewrite after extraction stays `extracted`, and editing back to the extracted text recovers `extracted` (new, intended).
- `extraction_status` transitions: `extracted` → `stale` when the text diverges from the snapshot; `extracting` while a run is in flight; `failed` when the engine raises.
- Re-extraction replaces prior derived records: it deletes rows linked to this `InputSource` across tasks, fitness, weight, nutrition, sleep, mental, events, goals, learnings, and health occurrences before recreating them.
- `diff.compute_extraction_targets(previously_extracted, current)` says what a run may read: pure appends yield only the new segment (the `---` separator is split off), in-place edits yield the changed lines, removals yield nothing, and an empty result means there is nothing to extract. This ticket only adds the seam — the engine still receives the full text.

## Endpoints (`/api/journal`)

- `PUT /{entry_date}` — upsert the entry for a date; returns `input_source_id` and `saved_at`. Accepts **either** a user JWT **or** a paired wellbeing device token (ADR-0029), resolving to the same user; all writes are scoped by the resolved `user_id`. This is the route the #138 no-loss Android fallback calls.
- `POST /{entry_date}/extract` — run extraction on an existing entry (`404` if none); returns `suggestion_count` of created/updated suggestions.
- `GET /recent?days=1..90` — most recent entries (default 7).
- `GET /dates?from_date=&to_date=` — dates that have entries.
- `GET /{entry_date}` — one entry (`404` if none).

## Behavior and gotchas

- The `PUT` write is the only device-token-reachable route here (ADR-0029): it uses the shared `get_user_from_jwt_or_device` combined dependency (also behind the Conversation API's `get_conversation_user`) so the device-token checks cannot drift; the reads stay JWT-only.
- `append_entry` joins with a `\n\n---\n` separator and, like `upsert_entry`, refreshes staleness against the extracted snapshot so appended text is not mistaken for extracted content. It backs the Assistant's `journal.append` Capability; the Capability does not call extraction itself, though the `stale` flag lets the nightly scheduler re-extract the entry.
- Extraction records `extracted_content = content` (captured when the run started) only when it succeeds; a failed run leaves the previous snapshot in place.
- Extraction runs the `ExtractionEngine` (built from `get_llm_client(settings.extraction_model)`, ADR-0010) with the user's goals as context, then `enrich_meal_extractions`, then dedups new items against existing suggestions with `SuggestionJudge` (built from `get_llm_client(settings.simple_model)`; falls back to dismiss-and-recreate on judge failure).
- On success it auto-completes focus habits from the journal and declares the `journal` and `suggestions` Effects through `write_effect` (ADR-0007). Upserts declare `journal`.
- If the engine raises, the entry is marked `failed` and the error re-raised; partial work is not committed.
- Domain READMEs that materialize these suggestions: `suggestions`, plus e.g. `health/journal.py` for `physical_health_issue` / `mental_health_issue`.

## Frontend

- `frontend/src/pages/Journal.tsx`, `api/journal.ts`, `types/journal.ts`, `hooks/useJournal.ts`, `components/JournalCalendar.tsx`.

## Tests

- `backend/tests/domains/test_journal.py`
- `backend/tests/domains/test_journal_diff.py`
- `backend/tests/domains/test_journal_snapshot_migration.py`
