# Learnings domain

Owns a user's distilled lessons and the dated evidence that they were followed, drifted from, or noticed. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Learning` and `LearningEvidence`, with status/polarity check constraints.
- `schemas.py` — CRUD/response models (`LearningCreate`, `LearningUpdate`, `EvidenceCreate`, `EvidenceUpdate`, `LearningDetailResponse`, …).
- `service.py` — all behavior: list/detail, create/update/archive, evidence counts, suggestion materializers, and the AI context builder.
- `router.py` — HTTP surface mounted at `/api/learnings`.

## Model and invariants

- `Learning.status` ∈ `active | archived` (`ck_learnings_status`), default `active`; `tags` is a JSON list; `input_source_id` links the originating journal source when known.
- `LearningEvidence.polarity` ∈ `followed | drifted | noticed` (`ck_learning_evidence_polarity`); evidence carries `occurred_on`, `summary`, optional `quote`.
- Evidence is deleted with its learning (`cascade="all, delete-orphan"` on the relationship).
- Updates are restricted: `_UPDATABLE_LEARNING_FIELDS` (title, lesson, trigger_pattern, reframe, jarvis_reminder, tags, status) and `_UPDATABLE_EVIDENCE_FIELDS` (occurred_on, polarity, summary, quote). Unknown keys are ignored.
- `title` and `lesson` (and evidence `summary`) must be non-blank; `Lifecycle`: `DELETE /learnings/{id}` archives, it does not hard-delete.
- Each evidence create/update/delete touches the parent learning's `updated_at`.

## Endpoints (`/api/learnings`)

- `GET ""` — list learnings (default `status=active`, `?status=` may be `all`); each carries `evidence_counts` for followed/drifted/noticed.
- `POST ""` — create a learning; `GET/PATCH/DELETE /{learning_id}` — detail (with evidence), update, archive.
- `GET /evidence` — dated evidence across all of the user's learnings (archived included) for the progress calendar: `?date=YYYY-MM-DD` for a single day, or `?start=`/`?end=` for an inclusive window; newest first, each row carries its learning's `learning_title`.
- `POST /{learning_id}/evidence` — add evidence; `PATCH/DELETE /{learning_id}/evidence/{evidence_id}`.

## Behavior and gotchas

- `materialize_learning_suggestion` dedups by `(user_id, input_source_id, validated fields)` so re-extraction of the same journal source is idempotent; it normalizes a bare `tags` string to a single-element list.
- `materialize_learning_evidence_suggestion` requires `learning_id` and falls back to a supplied `fallback_date` when `occurred_on` is absent.
- Emits Effect `learnings` on every write.
- `active_learnings_context` feeds the Assistant: up to 8 active learnings (ordered by `updated_at`) with the 3 most recent pieces of evidence each.

## Assistant

- `learnings.create` (write, core) — saves a Learning (title, lesson, tags) from the Conversation; the undo is `learnings.archive`.
- `learnings.list` (read) — active learnings by default, or `all`; each carries its evidence counts.
- `learnings.archive` (write) — hides a Learning from the active list; it is also create's undo target.
- `learnings.create` is in `CORE_TOOL_NAMES` (ADR-0043) because before it existed a production request to "save it as a learning" had no learning tool, so the model filed a Note in a list named "Learning" (2026-10-27). `notes.add` cross-references `learnings__create`, the system prompt forbids filing a learning as a note, and `GLOSSARY.md` defines Learning against Note.
- No `learnings.update` or `learnings.add_evidence` yet: inline edits and evidence stay on the journal-extraction and web-page surfaces.

## Frontend

- `frontend/src/pages/Learnings.tsx`, `api/learnings.ts`, `types/learnings.ts`, `hooks/useLearnings.ts`.

## Tests

- `backend/tests/domains/test_learnings.py`
- `backend/tests/test_capabilities_learnings.py`
- `backend/tests/ai/test_feedback_learning_extractor.py`
