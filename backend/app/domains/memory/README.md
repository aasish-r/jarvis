# Memory domain

Owns the user's **durable facts** — the "what Jarvis knows" record. One row is one
atomic fact in the user's own words ("The maid comes Tuesdays and Fridays around
10"), optionally with a weekly recurrence that describes when the fact happens.
Facts are recalled across conversations by the Assistant (turn-context digest),
corrected/forgotten through Capabilities, and reviewed on the Settings surface.
This README is the living record of what the domain does; update it when behavior
changes.

## Files

- `models.py` — `Memory` (owned row, `memories` table), category/source/status
  vocabularies, check constraints.
- `schemas.py` — create/update/list/clear schemas and the `MemorySchedule`
  validator (weekdays Mon=0, 24-hour `HH:MM`).
- `service.py` — CRUD, idempotent `remember`, soft forget/restore, clear-all,
  `next_occurrence`, and the bounded `memory_digest_rows` the Assistant prompt
  consumes.
- `router.py` — HTTP surface, mounted at `/api/memories`.

## Model and invariants

- `text` (≤500) is stored whitespace-normalized. `remember` is **idempotent on
  the normalized text** of an active fact: re-telling the same fact updates it
  instead of duplicating it. Semantic near-duplicates are accepted in v1 and
  resolved by the user via edit/forget.
- `category` is one of `person | schedule | preference | home | other`; it drives
  display grouping only.
- `schedule` is **nullable weekly recurrence only**:
  `{"weekdays": [1, 4], "time": "10:00", "duration_minutes": 60}` with Monday=0
  (task/planner convention). It describes the *fact*, never an action — a
  capability may resolve "when she comes" to the fact's next occurrence, but only
  the user's explicit "every time" makes an action repeat.
- `source` is `user_stated | journal_extracted` (v1 writes only `user_stated`);
  `source_message_id` is provenance, the user message that taught the fact when
  known (FK `messages.id`).
- `status` is `active | forgotten`. Forget is a soft delete: the row stays,
  disappears from lists and the digest, `forgotten_at` is stamped, and restore
  clears it. Hard delete/purge is not exposed.
- `next_occurrence` is **derived, never stored** (same stance as the clock,
  ADR-0008): the first occurrence **at or after** the user-local now. Asking
  Monday → Tuesday; Tuesday 09:00 → that same Tuesday 10:00; Tuesday 11:00 →
  Friday. It is DST-safe: fall-back ambiguity resolves to the first occurrence at
  or after now, and a spring-forward gap resolves to the transition instant (the
  first valid local time, when the clock passes the nominal time).
- Every write emits `EffectResource.memory` (`write_effect`); services flush,
  routers commit.

## Endpoints (`/api/memories`, JWT, owner-scoped)

- `GET ""` — `{memories, total, enabled}`. Default `status=active`;
  `?status=forgotten` or `?status=all` widen it. Rows carry the derived,
  tz-aware `next_occurrence` (ISO) or `null`. `enabled` mirrors
  `UserSettings.memory_enabled`; facts stay visible and injected when it is off.
- `POST ""` — create `{text, category?, schedule?}`; returns the row.
- `GET/PATCH/DELETE /{memory_id}` — read; partial edit of `text`/`category`/
  `schedule` (`schedule: null` clears it); soft forget.
- `POST /{memory_id}/restore` — undo a forget.
- `DELETE ""` — forget every active fact; returns `{ok, forgotten}`.

## Behavior and gotchas

- `memory_digest_rows(db, user_id, now, *, limit=20)` is the Assistant's digest
  input: `{"text", "category", "next"}` rows, schedule-bearing first, then most
  recently updated, capped at 20, **no ids** (the model calls `memory.list` when
  it needs one). `next` is pre-formatted `"Tue 28 Oct, 10:00"` so the model never
  does date math.
- `next_occurrence(schedule, now, tz)` is pure; invalid/empty schedules return
  `None`. Timezone comes through `core/time.user_tz` (ADR-0008).
- `GET ""` reads the settings toggle through the read-only
  `settings.service.get_memory_enabled` (default on, no write on read).
- Forget hides a fact from every surface immediately; the Assistant tells the
  user and offers undo.
- v1 deliberately has no confidence, embeddings, tags, validity windows, hard
  delete, manual add form or assistant write path here — capabilities live in
  `app/ai/capabilities/memory.py`.

## Capabilities and surfaces (T2)

- Visible: `memory.remember` (core, undo → `memory.forget`), `memory.list`
  (core, renders the `memory.list` View Component with the same payload it
  returns), `memory.update` (undo restores the previous values) and
  `memory.forget` (undo → `memory.restore`).
- Hidden: `memory.restore` (undo-only) and `memory.clear_all` (`destructive`,
  Settings confirmation card). Hidden names never appear in prompt/description
  prose — `test_assistant_prompt_coherence.py` enforces that.
- `remember` refuses without writing when `UserSettings.memory_enabled` is
  false (`settings.service.get_memory_enabled`) and tells the model why.
- `memory.list` payload: `{groups: [{key, label, items: [{id, text, category,
  provenance, next}]}], total, enabled}`. Groups are `people_home`
  (person + home), `rhythms` (schedule), `preferences`, `other`; empty groups are
  omitted, and `provenance` / `next` are preformatted strings. The View Component
  is `form="both"` with ambient `edit` → `memory.update` and `forget` →
  `memory.forget` actions.
- Tool budget: four visible capabilities cost ~3.1k chars; the deliberate
  `test_tool_surface_budget.py` raise (2026-10-27, #290) records the measured
  60,128-char surface (still 21% below the pre-hardening surface). `memory.list`
  is in the always-on core alongside `memory.remember`.

## Frontend

- Settings → "What Jarvis knows" section + the `memory.list` View Component Pane
  (T4). No new route or nav noun.

## Tests

- Backend: `backend/tests/domains/test_memory.py`,
  `backend/tests/domains/test_memory_migration.py` (both migrations up/down),
  `backend/tests/test_capabilities_memory.py` (capabilities, undo chain,
  exposure, view payload, pause toggle).
- Frontend: T4 — Settings "What Jarvis knows" section and the `memory.list`
  View Component Pane.
