# Recurring tasks are per-day occurrences over an internal series anchor

## Context

Some of what a user needs to do comes back around — work out every day, meditate every day, pay
rent on the 1st. A task was a one-off unit of action, so a routine had to be re-created daily and a
single rolling card could not answer "did I work out on Tuesday?". The product's second attempt at
this started from the user's directive: **every scheduled day gets its own task**, so adherence is
visible per day, and an unmarked occurrence is marked skipped after about two days.

The design is constrained by the decisions that removed the old commitment object: no universal
commitment noun, no second lifecycle inside `tasks`, and no provenance flag on tasks (#205). It also
had to keep the product's one user-visible noun — task — and the existing one-gesture lifecycle
([ADR-0034](0034-one-status-one-gesture.md)), shared task filter
([ADR-0024](0024-one-task-filter.md)), soft delete
([ADR-0023](0023-task-deletion-is-soft.md)) and user-local clock
([ADR-0008](0008-user-local-clock-contract.md)).

The Planner already ships exactly this shape for calendar slots: an internal series anchor holding
the rule plus ordinary, materialized occurrence rows, with a watermark instead of future-time
guessing. That precedent is why the shape is familiar to the codebase even though this decision is
about tasks.

## Decision

1. **The rule lives on an internal anchor.** A `TaskSeries` row (user-owned, no status lifecycle,
   never shown as a noun) stores the repeat rule, the template fields each occurrence copies, an
   end marker for "stop repeating", and a materialization watermark. Occurrences link back through
   a nullable `series_id`; a `NULL` link means a one-off task, and existing rows are untouched.
2. **One ordinary task per scheduled day.** Every occurrence is a task in every respect — status,
   reference number, reminders, soft delete, undo. The first occurrence is the first rule date **on
   or after** the creation day (so "rent on the 1st" created on the 20th starts on the 1st), and a
   rule whose first date is in the future creates no task row at all.
3. **Never a future row.** Materialization stops at the user's local today. This is what keeps the
   board from flooding, keeps "edit from now" honest, and makes the watermark a cheap monotone
   date. Look-ahead is out of scope and would be a separate decision.
4. **Materialization is lazy and self-healing, not a batch of the future.** It runs on series
   creation and on the reads that answer "today" (the board read, the Tasks week read, the
   plannable-day read) — those read paths declare no data effect, following the Planner's
   materializer — and in one hourly per-user-local job that declares `tasks`. One call is capped at
   366 days and drops retroactive dates older than 60 days; the watermark still advances, so there
   is no retry loop. One occurrence per `(series, scheduled day)` is a unique index that
   deliberately includes soft-deleted rows, so a removed day can never be resurrected while
   purging older rows stays safe.
5. **Editing is from now.** A rule edit changes future materialization; a template-field edit on an
   open occurrence writes the anchor so future days inherit it; a resolved row edits its own
   history only. "Remove repeat" sets the anchor's end marker and is undoable through a hidden
   series restore; a from-now template edit's undo is a hidden composite row + anchor restore.
   Deleting one occurrence removes one day and is not a stop; a defer that collides with another
   date of the same series is rejected rather than silently dropped.
6. **The read contract stays on the existing surfaces.** Responses add the read-only series
   identity, the repeat rule, a human repeat label and the derived Missed flag; the one Task Filter
   gains `recurring`. No new user-visible noun, page, view component or capability is added; the
   only new capabilities are hidden undo adapters, and the single repeat control is the editor the
   Planner already ships.

Rejected alternatives, in order of how tempting they were:

- **One rolling open occurrence** (create the next when the current resolves). Smallest to build,
  but it cannot show per-day adherence — the exact thing the user asked for — and it was
  superseded by the user's directive.
- **Rule columns on task rows with a designated head task.** A head row is a task with a special
  meaning: deleting it loses the rule and the watermark, and editing/lookup become ambiguous.
  That is a lifecycle and a flag inside `tasks`, the concern #205 raised, not a series anchor.
- **Materializing future rows.** Floods THIS WEEK/SOMEDAY and makes a rule edit ambiguous about
  which already-created rows it should rewrite; also violates the no-future-rows commitment.
- **A user-visible series object.** A second noun and a second place to look; the product keeps
  one noun (task).

## Consequences

- Recurring occurrences are ordinary rows: Android, the Planner, the board, reminders, reference
  numbers, soft delete and goal links all work with no client or domain change.
- Row volume is accepted (~365 rows/year for a daily habit, ~12/year for a monthly bill) because
  the rows are the evidence the user asked for. Resolved rows are filtered out of open reads; a
  deleted row purges after 30 days and the watermark prevents it being re-created.
- The anchor is invisible in the product. Any future surface that would expose a "series" must be
  treated as a new noun decision.
- Goal effort counts each completed occurrence once and never counts open or Missed rows.
- The Missed close is a separate decision: [ADR-0038](0038-missed-occurrences-auto-close.md), which
  carries the deliberate exception to [ADR-0034](0034-one-status-one-gesture.md).
- Hidden undo capabilities (`tasks.restore_series`, `tasks.restore_occurrence`, and
  `tasks.discard_series` for undoing a repeating create) are the only new capability surface; they
  exist because an open occurrence edit can rewrite the anchor.

## Status

Accepted 2026-10-25. Implemented and shipped on main by #239–#248 (spec #238: recurring tasks — one
task per scheduled day). The earlier draft decision (one open occurrence at a time, no materializer)
was superseded before implementation.
