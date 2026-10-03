# Journal domain

Owns the daily journal entry and the extraction run that turns it into suggestions. **Legacy path:** there is no `models.py`; entries live in the shared `input_sources` table as `InputSource(type="journal")`, and extraction is driven by the legacy `app.ai.extraction.ExtractionEngine` rather than this domain's own models. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `schemas.py` — `JournalSave`, `JournalSaveResponse`, `JournalEntryResponse`, `ExtractResponse`, `JournalDatesResponse`.
- `service.py` — entry CRUD over `InputSource` plus `trigger_extraction`.
- `router.py` — HTTP surface mounted at `/api/journal`.
- No `models.py` — uses `app.core.models.InputSource` and the legacy AI extraction pipeline.

## Model and invariants

- One entry per `(user_id, type="journal", date)`; `content` holds the text and `extraction_status` tracks the run.
- `extraction_status` transitions: `extracted` → `stale` when the text is edited after extraction; `extracting` while a run is in flight; `failed` when the engine raises.
- Re-extraction replaces prior derived records: it deletes rows linked to this `InputSource` across tasks, fitness, weight, nutrition, sleep, mental, events, goals, learnings, and health occurrences before recreating them.

## Endpoints (`/api/journal`)

- `PUT /{entry_date}` — upsert the entry for a date; returns `input_source_id` and `saved_at`. Accepts **either** a user JWT **or** a paired wellbeing device token (ADR-0029), resolving to the same user; all writes are scoped by the resolved `user_id`. This is the route the #138 no-loss Android fallback calls.
- `POST /{entry_date}/extract` — run extraction on an existing entry (`404` if none); returns `suggestion_count` of created/updated suggestions.
- `GET /recent?days=1..90` — most recent entries (default 7).
- `GET /dates?from_date=&to_date=` — dates that have entries.
- `GET /{entry_date}` — one entry (`404` if none).

## Behavior and gotchas

- The `PUT` write is the only device-token-reachable route here (ADR-0029): it uses the shared `get_user_from_jwt_or_device` combined dependency (also behind the Conversation API's `get_conversation_user`) so the device-token checks cannot drift; the reads stay JWT-only.
- `append_entry` joins with a `\n\n---\n` separator and, like `upsert_entry`, flips an already-`extracted` entry to `stale` so appended text is not mistaken for extracted content. It backs the Assistant's `journal.append` Capability; the Capability does not call extraction itself, though the `stale` flag lets the nightly scheduler re-extract the entry.
- Extraction runs the `ExtractionEngine` (built from `get_llm_client(settings.extraction_model)`, ADR-0010) with the user's goals as context, then `enrich_meal_extractions`, then dedups new items against existing suggestions with `SuggestionJudge` (built from `get_llm_client(settings.simple_model)`; falls back to dismiss-and-recreate on judge failure).
- On success it auto-completes focus habits from the journal and declares the `journal` and `suggestions` Effects through `write_effect` (ADR-0007). Upserts declare `journal`.
- If the engine raises, the entry is marked `failed` and the error re-raised; partial work is not committed.
- Domain READMEs that materialize these suggestions: `suggestions`, plus e.g. `health/journal.py` for `physical_health_issue` / `mental_health_issue`.

## Frontend

- `frontend/src/pages/Journal.tsx`, `api/journal.ts`, `types/journal.ts`, `hooks/useJournal.ts`, `components/JournalCalendar.tsx`.

## Tests

- `backend/tests/domains/test_journal.py`
