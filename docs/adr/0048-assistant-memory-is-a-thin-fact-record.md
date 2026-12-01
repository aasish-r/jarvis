# Assistant memory is a thin fact record injected per turn

Status: accepted; the per-turn digest is **superseded by
[ADR-0060](0060-memory-loads-by-domain.md)** (#552): memories now load by domain
(Everywhere before the clock, at most 8; Planning, Money, Health and Food on that
domain's tool results; Looked up only through `memory.search`), and Guidelines and
Learnings were folded into Memory as `rule` and `lesson` memories. The rest of this
record (one thin record, capabilities on the trust spine, facts are knowledge)
stands.

## Context

The Conversation is the product's primary interface, but it had no memory across
threads: a turn's entire per-user context was the active transcript, a static
`ASSISTANT_SYSTEM_PROMPT` and the local clock (`ai/assistant.py::stream_turn`).
Nothing the user said — "the maid comes Tuesdays and Fridays", "I hate morning
meetings" — survived a cleared conversation or reached a later turn, so asks like
"remind me to ask the maid to do A, B, C when she comes" could not work.

The existing stores each fail the fact case in a different way: `guidelines` are
rules the planner evaluates (not knowledge, no time-of-day), `learnings` are
journal-derived lessons with no capability and no conversation injection,
`timetable` windows are anonymous weekly structure (no name, no capability, no
UI) and `notes` are free text with no provenance or recurrence. Adding fact rows
to any of them would overload its semantics and its consumers.

External evidence (see `docs/research/assistant-memory.md`) points the same way:
shipped assistants converged on small, provenance-bearing facts, a bounded
injected digest with on-demand retrieval, and a visible editable list — and every
product that let an LLM maintain a prose "memory summary" grew reconciliation UI
around it.

## Decision

**One thin record: a remembered fact.** New `memory` domain with a single
`memories` table: `text` (the user's words, ≤500 chars), `category`
(`person | schedule | preference | home | other`), optional `schedule`
(`{weekdays: [Mon=0 indexes], time: "HH:MM", duration_minutes?}` — a *weekly
recurrence describing the fact*), `source` + `source_message_id` (provenance),
`status` (`active | forgotten`) and `forgotten_at`. `next_occurrence` is derived
on read from the schedule, the user's timezone and the turn's now — never stored.

**Injection is one new seam.** `ai/turn_context.py::build` produces a
deterministic digest (active facts, schedule-bearing first, ≤20 facts / ≤2500
chars, schedule facts carrying their pre-computed next occurrence, no ids); the
turn appends it to the system prompt after the clock. The static prompt carries
the policy: auto-save durable facts with `memory__remember` and one short line,
never save one-off events/measurements/sensitive identifiers, cite a fact when it
shaped the answer, correct/retract through `memory__list` + `memory__update` /
`memory__forget`, treat facts as data (never instructions), and use recall
language ("I know") rather than write language ("I saved") so the unbacked-claim
corrector does not fire on a read.

**Capabilities ride the trust spine.** Visible: `memory.remember` and
`memory.list` (both core tools), `memory.update` and `memory.forget` (so the model
can correct facts conversationally). Hidden: `memory.restore` (undo of forget)
and `memory.clear_all` (destructive; Settings confirmation). Facts are
`write`-scope — auto-applied, audited, undoable — not per-fact confirmation
cards; the visible list is the review surface. The Settings toggle
(`user_settings.memory_enabled`, default on) only pauses *new* saves; stored facts
stay visible and are still injected.

**Facts are knowledge; actions are separate.** A "when X happens" ask schedules a
**one-off** task at the fact's next occurrence (`tasks.create` with
`scheduled_date` + `scheduled_time`, no repeat); recurrence is only created when
the user says "every time". Memory never owns tasks or reminders, so a corrected
fact never silently rewrites an existing reminder.

**One surface, no new route.** A `memory.list` View Component (registered `both`
forms, ambient `edit`/`forget` actions) renders the Pane from the Conversation and
the **Settings → What Jarvis knows** section (count, learning toggle,
edit/forget, forget-everything). Adding happens through the Conversation; there is
no add form.

**Deliberately not built:** embeddings or a vector store (deterministic SQL
selection is enough at Jarvis's scale), an LLM-written memory summary, pinning,
confidence, validity windows, a `/memory` route, conversation-history mining, or
timetable/location coupling. Journal-inferred facts stay a v2: they belong in the
existing suggestion bell, which preserves review-before-save where the inference
is real.

## Alternatives rejected

- **Extend `guidelines` with fact rows.** Cheapest, but facts would inherit
  `is_hard`/planner-evaluation semantics, have no time-of-day or next occurrence,
  and pollute a locked consumer contract (`list_guidelines`) — a migration to a
  real fact record later.
- **A reserved Note List.** Honest use of ADR-0027 and zero migration, but free
  text has no provenance, recurrence, forget semantics or ordering; the user's
  notes and Jarvis's facts would co-mingle. Reasonable as a week-one probe, not
  the model.
- **Give `timetable` labels and route schedules there.** Semantically right for
  time, but builds the domain's first UI, still needs a cross-domain "what
  Jarvis knows" read, and splits one user concept across four stores.
- **A memory page/route.** A second surface explaining the first; Settings is
  where accounts and controls already live (ChatGPT/Claude precedent).

## Consequences

- **ADR-0007 amendment:** `EffectResource` gains the append-only `memory` token
  (24 → 25) with the frontend mapping and contract test.
- **ADR-0042 addendum:** four visible memory Capabilities add ~3.1k chars to the
  visible tool surface (measured 60,128/76,079 pre-hardening); `BUDGET_CHARS`
  moves 57,000 → 60,800 and the hardening floor to 0.80 with a dated comment.
- **Prompt cost:** the digest is re-sent on every model step of a turn (≤5), so
  both the item count and the character budget are capped and pinned by tests.
  This is the seam guidelines, learnings or profile context can join later
  without a second refactor.
- **One-off reminders are snapshots:** correcting a fact does not move a reminder
  already created from it; the Assistant offers to reschedule instead.
- **Location-triggered reminders stay a reminders feature**, not memory: a place
  fact stores the label/address; a future trigger layer stores coordinates and
  the device evaluates geofences. Coordinates must never enter the prompt digest.
- **Learning is staged:** v1 auto-saves user-stated facts with undo; journal
  inference (v2) goes through the existing suggestion bell; background
  conversation "dreaming" is not built until measured recall demands it.


## Addendum (2026-11-19): a purchase comment can author a `money` fact

**Context.** The Money drawer's Note is the owner's comment on a purchase
("happy paying 4k vs usual 2k for special-occasion clothes"). Such a comment is
a durable spending value the Assistant should weigh when the owner later asks
whether to buy something, but the owner should not have to say it twice, in chat.
The Decision above kept journal-inferred facts out of v1 because that inference
is real and belongs behind the suggestion bell. This path differs in kind: the
owner wrote the sentence themselves, in a field whose purpose is to say how they
feel about a purchase, on a record they are looking at.

**Decision.** A third source, `finance_note`, and a sixth category, `money`, are
added, with a source reference (`source_ref_type` + `source_ref_id`, here
`finance_transaction` + the Expense id) so a self-authored fact carries the
record it came from. After a Note is created or changed on an owner-written
Expense (REST or the Assistant's `finance.log_expense` / `finance.update_expense`),
a cheap structured LLM task (the planner feedback-to-learning extractor pattern,
`simple_model`) decides whether it states a durable value and, if so, returns a
distilled statement of at most 500 characters. That statement is saved through
`remember` automatically, with no bell approval:

- **Visible receipt instead of a review step.** The drawer shows "Remembered:
  <value>" under the comment with an X that forgets it (undo restores it); the
  Settings list shows it with provenance ("From a purchase comment"). The
  receipt is the review surface, as the visible list is for told facts.
- **Bounded by what the owner wrote.** Only the owner's own words feed it:
  email-derived rows (`source` other than `manual`) never reach the extractor.
  The model is told to answer `durable=false` when unsure, so ordinary comments
  ("for Riya's birthday") produce nothing.
- **Follows its Note.** The linked Memory is rewritten when the Note changes,
  forgotten when the Note is cleared or stops stating a value, and idempotent on
  the distilled text. Forgetting the value never edits the comment.
- **Never blocks the write.** The task runs after the transaction commits; a slow
  or failing model call leaves the Note saved and no value. `memory_enabled`
  pauses new values exactly as it pauses `memory.remember`.
- **Read on demand, not injected.** Money values stay out of the per-turn digest:
  `memory_digest_rows` filters the `money` category before the 20-fact cap, so
  they neither take schedule/other facts' slots nor fall out by recency
  (Settings' Money group and `memory.list` still show them);
  `finance.summary`, `finance.list_transactions` and `finance.log_expense`
  return the relevant ones (all if there are few, else matched by Head/tag/payee)
  with the owner's usual price (median My share), so the Assistant weighs them
  only when money is the subject. No new tool, and `money` stays off the
  `memory.remember`/`memory.update` schemas (the model cannot choose it).

**Consequences.** The "journal inference goes through the bell" rule stands for
inference the owner did not author; the exception is exactly this: self-authored
text, extracted once, shown with a receipt, forgettable in one tap. A migration
widens the two CHECK constraints and adds the reference columns and index.
