# Memory domain

Owns the user's **durable facts** — the "what Jarvis knows" record. One row is one
atomic fact in the user's own words ("The maid comes Tuesdays and Fridays around
10"), optionally with a weekly recurrence that describes when the fact happens.
Each memory has a **domain** that decides when it reaches the model (scoped memory,
#552, ADR-0060), is corrected/forgotten through Capabilities, and reviewed on the
Settings surface.
This README is the living record of what the domain does; update it when behavior
changes.

## Files

- `models.py` — `Memory` (owned row, `memories` table), category/source/status
  vocabularies, check constraints.
- `schemas.py` — create/update/list/clear schemas and the `MemorySchedule`
  validator (weekdays Mon=0, 24-hour `HH:MM`).
- `service.py` — CRUD, idempotent `remember`, soft forget/restore, clear-all,
  `memories_by_ids` (owner-scoped, any status: the conversation's "Saved under …" markers, #556),
  `next_occurrence`, scoped loading (`everywhere_memories`, `domain_memories`,
  `search_memories`, `describe_schedule`), the `EverywhereFull` refusal, and the
  private-fact context block and value masking (below).
- `private.py` — private facts (#543): the only reader and writer of a value.
- `router.py` — HTTP surface, mounted at `/api/memories`.

## Model and invariants

- `text` (≤500) is stored whitespace-normalized. `remember` is **idempotent on
  the normalized text** of an active fact: re-telling the same fact updates it
  instead of duplicating it. Semantic near-duplicates are accepted in v1 and
  resolved by the user via edit/forget.
- `category` is one of `person | schedule | preference | home | money | other | private`; it
  drives display grouping only (`private` is the private-fact kind, below). `money` is written only by the purchase-comment extractor
  (below) and is not offered on the `memory.remember`/`memory.update` schemas.
- `domain` is `everywhere | planning | money | health | food | looked_up` (scoped
  memory, below). `kind` is `fact | preference | rule | lesson | private`, the display
  label; `private` mirrors `category = private`. `category` stays beside them as the
  private-fact discriminator and legacy grouping (ADR-0060). A row whose writer names
  no domain or kind gets them from its category (`models.default_domain` /
  `default_kind`: money -> money, schedule -> planning, the rest looked_up;
  preference -> preference, private -> private, the rest fact).
- `source_quote` (≤1000, nullable, whitespace-normalized) is the owner's own words
  the memory came from.
- `schedule` is **nullable weekly recurrence only**:
  `{"weekdays": [1, 4], "time": "10:00", "duration_minutes": 60}` with Monday=0
  (task/planner convention). `time` is optional: `{"weekdays": [0, 1, 2, 3, 4]}` is a
  valid Monday-to-Friday rule, with no `next_occurrence`. It describes the *fact*, never an action — a
  capability may resolve "when she comes" to the fact's next occurrence, but only
  the user's explicit "every time" makes an action repeat. The Everywhere block
  shows a schedule clock-free ("Tue, Fri at 10:00") so it caches; a memory attached
  to a tool result also carries `[next: Tue 28 Oct, 10:00]`, and `memory.list`
  gives `next` for an Everywhere one.
- `source` is `user_stated | journal_extracted | finance_note`; the Assistant and REST write
  `user_stated`, the purchase-comment extractor writes `finance_note`.
  `source_message_id` is provenance, the user message that taught the fact when
  known (FK `messages.id`). `source_ref_type` + `source_ref_id` (nullable, no FK, indexed
  with `user_id`) name the record a self-authored fact was distilled from
  (`finance_transaction` + the Expense id); `service.active_by_source_refs` is the
  owner-scoped reverse lookup and `remember(..., source_ref=(type, id))` sets it
  (re-remembering identical text points the fact at the latest record).
- `status` is `active | forgotten`. Forget is a soft delete: the row stays,
  disappears from lists and every load, `forgotten_at` is stamped, and restore
  clears it. Restoring an Everywhere memory while Everywhere already holds 8 is
  refused like any other ninth (`EverywhereFull`, 400). Hard delete/purge is not exposed.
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
- `POST ""` — create `{text, category?, schedule?, domain?, kind?, source_quote?}`;
  returns the row. Rows carry `domain`, `kind` and `source_quote`.
- `GET/PATCH/DELETE /{memory_id}` — read; partial edit of `text`/`category`/
  `schedule`/`domain`/`kind`/`source_quote` (`schedule: null` clears it; a new
  `domain` moves the memory, and moving into a full Everywhere answers 400 with
  "Everywhere already holds 8 memories; …"); soft forget. `kind: private` is a 422.
- `POST /{memory_id}/restore` — undo a forget (400 when it would be a ninth Everywhere memory).
- `DELETE ""` — forget every active fact; returns `{ok, forgotten}`.
- `PUT /private` — `{field, scope?, value}` replaces (or sets) one private fact; returns
  the new row. Errors name the field and never echo the value (below).

## Behavior and gotchas

- `next_occurrence(schedule, now, tz)` is pure; invalid/empty schedules return
  `None`. Timezone comes through `core/time.user_tz` (ADR-0008).
- `GET ""` reads the settings toggle through the read-only
  `settings.service.get_memory_enabled` (default on, no write on read).
- Forget hides a fact from every surface immediately; the Assistant tells the
  user and offers undo.
- v1 deliberately has no confidence, embeddings, tags, validity windows, hard
  delete, manual add form or assistant write path here — capabilities live in
  `app/ai/capabilities/memory.py`.

## Scoped memory (#552, ADR-0060)

A memory's `domain` decides when the model sees it. Nothing loads by recency any more:
the old 20-fact per-turn digest is gone.

- **Everywhere** — `everywhere_memories(db, user_id)`: active, non-private, oldest
  first (created_at, id), never more than `EVERYWHERE_LIMIT = 8`.
  `ai/turn_context.build` renders them (`- [kind] text (Mon–Fri)`; a plain fact has
  no tag) under the "WHAT YOU KNOW ABOUT THIS USER" header, and the Assistant puts
  that block (and the private-fact block) **before** the clock, so two turns with no
  memory change share the system prompt up to the clock (AC7). Nothing in the block
  depends on the clock: schedules render through `describe_schedule` ("Tue, Fri at
  10:00"), never as a next date.
- **Planning / Money / Health / Food** — `domain_memories(db, user_id, domain)`:
  active, non-private, oldest first. A Capability tagged with `memory_domain` (a
  domain, or a function of its params returning one or `None`) carries them on its
  first successful result in a turn under `memory_context: {note, domain, items}`;
  each domain loads once per turn (`assistant.MemoryAttach`). The note says they are
  context, not permission.
- **Looked up** — never loaded. `search_memories(db, user_id, query, limit=10)` is a
  plain word search (words of 3+ letters or digits, common words dropped,
  case-insensitive substring of text or quote) over active, non-private memories of
  every domain, ranked by words matched then recency.
- **Writing** — `remember(db, user_id, {text, category?, schedule?, source?, domain?,
  kind?, source_quote?}, ...)`. No domain: from the category, except a `preference`,
  which goes Everywhere while there is room and Looked up after. Naming `everywhere`
  when 8 are there raises `EverywhereFull` (a `ValueError`; `.current` lists the
  eight) and writes nothing; re-telling one of the eight is not a ninth.
  `update_memory` applies the same cap when `domain` moves into Everywhere.
- **Private facts** are never in any of these reads (`category = private`, domain
  looked_up, kind private) and behave exactly as before.

## Purchase comments become `money` facts (ADR-0048 addendum)

An Expense's Note (the drawer's multi-line Comment) can state a durable spending value.
`app/domains/finance/money_values.py` owns the flow; this domain only stores the result.

- After an owner-written Note is created or changed (REST `POST`/`PATCH`,
  `finance.log_expense`, `finance.update_expense`) the finance service marks the Expense;
  `JarvisSession.commit` then runs the keyed post-commit hook (`core/db.add_post_commit_hook`),
  so the Note is already safe when the model is called and a failing call is swallowed.
- `ai/money_value_extractor.py` (an `LLMTask` on `simple_model`, mirroring
  `feedback_learning_extractor`) returns `{durable, value}`; `value` is capped at 500 chars.
  Not durable returns nothing (ordinary comments produce no memory).
- Durable: `remember` with `category=money`, `source=finance_note`,
  `source_ref=("finance_transaction", expense_id)`, idempotent on the text. If the Expense
  already has a linked active fact it is rewritten in place instead. A cleared Note, or one
  that stops stating a value, forgets the linked fact (no model call when cleared). Deleting the
  Expense forgets it too, and restoring the Expense revives only facts that delete forgot
  (`forgotten_at` equals the Expense's `deleted_at`); an owner-forgotten fact stays forgotten.
  `memory_enabled=false` skips new values (an already-linked fact still follows its Note).
- Email-derived rows never feed it: only `source == "manual"` rows and owner edits.
- The Money transaction API returns `remembered: {id, text} | null`; the drawer's receipt
  forgets through the ordinary `DELETE /api/memories/{id}` (undo is `POST .../restore`).
- Settings -> What Jarvis knows lists these under a **Money** group with the provenance
  "From a purchase comment · 12 Oct".
- These facts have domain `money`, so they are never in the system prompt: they ride on
  the finance reads (`finance.summary`, `finance.list_transactions`) as that turn's Money
  attachment, once per turn. Those reads no longer return their own `money_values`;
  `finance.log_expense` (untagged) still does.

## Capabilities and surfaces (T2)

- Visible: `memory.remember` (core, undo → `memory.forget`), `memory.search` (core),
  `memory.list` (core, renders the `memory.list` View Component with the same payload
  it returns), `memory.update` (undo restores the previous values) and
  `memory.forget` (undo → `memory.restore`).
- Hidden: `memory.restore` (undo-only) and `memory.clear_all` (`destructive`,
  Settings confirmation card). Hidden names never appear in prompt/description
  prose — `test_assistant_prompt_coherence.py` enforces that.
- `remember` refuses without writing when `UserSettings.memory_enabled` is
  false (`settings.service.get_memory_enabled`) and tells the model why.
- `memory.remember` takes `domain`, `kind` and `quote`. The quote must appear in the
  current user message; otherwise the whole message is stored as `source_quote`. The
  output names the group (`saved_under: "Planning"`). A ninth Everywhere memory
  returns `saved: false` with the current eight `{id, text}` so Jarvis can ask which
  one moves. `memory.update` takes `domain` and `kind` (same refusal) and sets both
  explicitly when it changes `category`.
- `memory.search` is a plain word search over active, non-private memories; it is how
  a Looked up memory reaches the model.
- `memory.list` payload: `{groups: [{key, label, used_when, items: [{id, text,
  category, kind, provenance, next}]}], total, enabled}`. Groups are keyed by domain
  in the order Everywhere, Planning, Money, Health, Food, Looked up; empty groups
  are omitted, and `provenance` / `next` are preformatted strings. The View Component
  is `form="both"` with ambient `edit` → `memory.update` and `forget` →
  `memory.forget` actions.
- The Conversation door (#556): the action marker under a `memory.remember` reply
  reads "Saved under <group>" and is a button. Tapping it reads memories through the
  same REST read Settings uses, builds the payload with `lib/memoryGroups`, and replaces
  the Panel Set with `memory.list` carrying `focus_memory_id`; `MemoryListView` marks
  that row (`aria-current="true"`) and scrolls to it. Edit, moving group and Forget there
  are the ambient `memory.update` / `memory.forget` actions. A private save reads
  "Saved privately", is plain text, and never carries its value; a memory no longer
  active is plain text too.
- Tool budget: four visible capabilities cost ~3.1k chars; the deliberate
  `test_tool_surface_budget.py` raise (2026-10-27, #290) records the measured
  60,128-char surface (still 21% below the pre-hardening surface). `memory.list`
  is in the always-on core alongside `memory.remember`.

## Frontend

- Settings → "What Jarvis knows" section + the `memory.list` View Component Pane
  (T4). No new route or nav noun.
- Both group by domain (#552): Everywhere ("n of 8"), Planning, Money, Health, Food,
  Looked up, each under its one-line "used when" heading; empty groups are hidden.
  Group order, labels and copy live in `MEMORY_GROUP_SPECS` (`types/memories.ts`).
  Each row shows its kind label and provenance (and the owner's quote in Settings).
  Edit has a "Used when" group picker; saving moves the row, and a full Everywhere
  keeps the form open with the server's message.

## Tests

- Private facts: `backend/tests/domains/test_memory_private.py` (storage, validation,
  migration shapes), `backend/tests/domains/test_memory.py` (`PUT /private`, list,
  forget/restore, masking patterns, context block),
  `backend/tests/test_capabilities_memory.py` (chat saves),
  `backend/tests/test_private_fact_leaks.py` (no value on any surface),
  `backend/tests/domains/test_memory_reveal.py` (`POST /{id}/reveal`: value, no-store,
  the alike 404s, no value in the list, logs or context block).
- Backend: `backend/tests/domains/test_finance_money_values.py` (purchase-comment values,
  the extractor with the LLM faked, receipts, forget/undo, `memory_enabled`, owner scoping),
  `backend/tests/domains/test_memory.py` (also domains, the Everywhere cap, search,
  REST domain/kind/quote),
  `backend/tests/domains/test_memory_migration.py` (every memory migration up/down,
  including the scoped-memory backfill),
  `backend/tests/test_assistant_memory_context.py` (Everywhere before the clock, AC7,
  the attach seam with stub capabilities),
  `backend/tests/test_capabilities_memory.py` (capabilities, undo chain,
  exposure, view payload, pause toggle).
- Frontend: T4 — Settings "What Jarvis knows" section and the `memory.list`
  View Component Pane.

## Private facts (#543, ADR-0058)

A **private fact** is a detail Jarvis uses only in code, to open the owner's locked
statements: a Memory row with `category = "private"`.

- **Vocabulary** (`models.PRIVATE_FIELDS`): `first_name`, `last_name`, `date_of_birth`,
  `pan`, `mobile` (unscoped); `card_last4` (scope: card account id), `customer_id` (scope:
  institution name), `statement_password` (scope: account id, or `cas:depository` /
  `cas:rta`). One active row per owner, field and scope (partial unique index).
- **Storage**: `text` is a non-secret label ("Date of birth", "HDFC Regalia card");
  the value lives only in `value_encrypted` (Fernet, `app.core.secrets`).
  `private.py` validates and normalizes on write (`set_private`; PAN upper-cased, mobile
  to ten digits, date of birth stored ISO and refused when not before the owner's local today (`app.core.time.today`, not the server date); it is read day first as people type it in India —
  `07/04/1990`, `07-04-1990`, `07041990`, `7 Apr 1990`, `April 7, 1990` or ISO — and a
  two-digit year is refused), and is the only module that decrypts
  (`private_values` -> `PrivateFacts`, whose `repr`/`str`/`format` hide everything).
  `private_state` lists labels and set-flags and decrypts nothing.
- **Replacing** a fact forgets the previous row and inserts a new one, so restoring
  the old row is the Undo; `restore_memory` of a private row forgets its active
  successor. A private row is never edited (`PATCH` answers 400) and no fact moves in
  or out of the `private` category. `POST ""`/`remember` refuse the category.
- **Endpoints**: `GET ""` lists private rows like any memory, with
  `private: {field, scope, scope_label, set: true}` and never a value.
  `PUT /private` replaces one. Its route reads the body itself, so a 422 lists only
  `loc`/`msg`/`type` (never `input`), and a refusal is 400 with `"<field> is not
  valid."`. Forget (`DELETE /{id}`) and restore work as for any memory; a forgotten
  fact is simply not in `private_values`, so the next locked statement that needs it
  asks for it again in the bell (AC12).
- **Show on tap** (#547, ADR-0058 addendum): `POST /{id}/reveal` returns
  `{value}` (`PrivateFactReveal`), the one fact's value as stored (PAN upper case, date
  of birth `YYYY-MM-DD`, mobile ten digits), for the owner's own tap on Show in
  Settings › Memory. It answers only the signed-in owner's own **active** row with
  `category = "private"`; another owner's id, a forgotten row, a non-private row, an
  unknown id and a value that no longer decrypts all answer the same
  `404 {"detail": "Memory not found"}` as a missing memory, so a caller cannot tell
  them apart. It decrypts through `private.reveal_private` (the shared `_decrypted`
  seam `private_values` also uses). A 200 carries `Cache-Control: no-store` (no
  `Pragma`: every client Jarvis serves honours `no-store`). It logs only
  `user`, `id` and `field`, never the value. No capability, view or coverage entry
  reaches it: the model never sees a value.
- **Loading rule**: `everywhere_memories`, `domain_memories`, `search_memories` and
  `memory.list` exclude private rows. The
  Assistant's per-turn system prompt instead carries `private_context_block`: a
  "PRIVATE DETAILS THE USER HAS SAVED" header and one `- <label>: known` line per fact
  (`- Date of birth: known`, `- Card's last 4 digits for HDFC Regalia card: known`).
  The header also tells the model that, when the user asks to see a saved value, it
  says it cannot read it and points to Show on that row in Settings › Memory (What
  Jarvis knows), never guessing or repeating one.
- **Stated in chat**: when the owner tells Jarvis their own first or last name, date
  of birth, PAN or mobile, the model calls `memory.remember` with `private=<field>` and
  `text=<value>` (DOB as `YYYY-MM-DD`). The capability writes it through
  `set_private` (undo: forget, or restore of the replaced row) and returns the label,
  `private: true` and a reason telling the model to confirm "saved privately" without
  repeating the value. Scoped fields are not taken in chat (the bell and What Jarvis
  knows take them). Memory paused in Settings refuses this like any save.
- **Masking in chat** (AC10): the value is masked as `••••` everywhere the turn keeps
  it. `RememberMemoryInput` serializes `text` as the mask and hides it in `repr` and
  validation errors, so the stored `AssistantAction.params` and the audit row carry
  the mask. After the save, `assistant.stream_turn` masks the value in the current
  turn only: the stored user message that stated it, the model's in-turn history and
  tool-call arguments from that message on, streamed tokens and the persisted reply.
  Earlier turns are never rewritten, so later turns' history never carries it.
  `service.private_value_patterns` matches exactly: a name as whole words,
  case-insensitive; a PAN as its exact token (case-insensitive, spaces only between
  its 5-4-1 groups); a mobile as its ten digits, `98765 43210` / `98765-43210`, with an
  optional `+91` / `91` / `0`; a date of birth only in forms with a separator
  ("07/04/1990", "1990-04-07"), a month word ("7th April 1990") or all eight digits
  ("07041990"), so "will" or "₹7490" is never masked; anything else as its exact text.
- **Logs**: nothing logs a value; refusals (`InvalidPrivateFact`) name the field only.
  `backend/tests/test_private_fact_leaks.py` seeds sentinel values and proves none
  reaches any memory or Conversation response, turn context, stored message, action
  or audit row, or captured log.
