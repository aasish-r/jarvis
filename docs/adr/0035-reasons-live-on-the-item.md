# Reasons live on the item; no disposition layer

## Context

[ADR-0034](0034-one-status-one-gesture.md) made the gesture the record: the tick
completed an item and the X cancelled it. It kept one piece of the old model —
the `coaching_dispositions` row — as the annotation of that gesture so the
Android client and the Assistant could keep resolving items, and it kept `moved`
and a stored `missed` for compatibility. That row duplicates facts the item
already holds: a cancelled block already stores a `cancellation_reason`, and a
skipped task already logs its reason on the task event. Keeping it alive means a
second write path, a cross-domain resolver API and a table whose lifetime is set
by one client.

## Decision

1. **No disposition layer.** Drop `coaching_dispositions`, its model, its write
   service, `/api/coaching/dispositions` and the `coaching.disposition`
   capability. Day items read the outcome and reason from the item itself:
   a cancelled block's `cancellation_reason`, a skipped task's event reason.
   No `resolution_day`, no `destination`, no separate record.
2. **No `moved`.** Moving is a plan edit (reschedule); it is not an outcome and
   records nothing. The Android Move option goes away with the vocabulary.
3. **No stored `missed`.** The status leaves the schema, the feedback
   `missed_reason`, the missed-reason mix signal's input and the
   `mark_session_missed`/`mark_missed_session_done`/session-missed endpoints.
   A planned block whose end passed is derived "unanswered" at read time.
4. **One resolver for the clients that need one.** `POST /api/coaching/resolve`
   (`done | dropped`, optional reason, optional day) applies the write through
   the planner/tasks services and returns the next step and day line. It stores
   nothing beyond the item; it is the API the Android cards and the Assistant
   use, not a workflow the web surfaces.
5. **Deferral is task-level.** `tasks.defer_task` is how the product defers
   something to another day. Blocks have no deferral concept: reschedule is a
   plan edit, snooze is a nudge, and a block that does not happen is cancelled.
6. **The tick opens the focus check-in.** Completing a focus block opens the
   existing ratings/note form (skippable), so the check-in no longer depends on
   a resolution sheet.

## Consequences

- The day loop, day line, weekly review and device-today read status + reason
  from planner/tasks; coaching owns no resolution state.
- One migration drops the table, backfills `missed` to `planned`, tightens the
  block status constraint and drops `session_feedback.missed_reason`.
- Android calls the resolver instead of the disposition route, has no Move
  option, and may drop without a reason.
- Deferral analytics are task-level only; a moved block is indistinguishable
  from any other reschedule, which is the point.
- The missed-reason mix signal reads cancel/skip reasons instead of
  session-feedback missed reasons.

## Status

Accepted 2026-10-24. Supersedes the disposition-row half of ADR-0034; the
gesture/derived-missed/optional-reason decisions there stand.
