# Missed occurrences auto-close after a two-day grace

## Context

[ADR-0034](0034-one-status-one-gesture.md) removed the auto-miss sweep: the gesture that ends an
item writes the record, a planned block whose end passed is displayed as missed/unanswered
**derived** and never stored, and no state is machine-guessed.
[ADR-0035](0035-reasons-live-on-the-item.md) removed the separate disposition layer for the same
reason.

Recurring tasks add a case ADR-0034 did not have: a rule creates one task row per scheduled day, so
an untouched occurrence is a real plan row rather than a moving card. The user's directive for the
feature was explicit: unmarked occurrences should be marked skipped after about two days, so a
miss is visible evidence instead of an infinite backlog of open cards or a silent roll-forward.

That is a machine-written outcome, which is exactly what ADR-0034 forbade. This decision makes a
**narrow, visible exception** rather than reopening the rule.

## Decision

1. **Two full days of grace.** An occurrence still open (not `done`/`skipped`) and dated on or
   before the user's local today minus two full days is closed by the system. Concretely, Monday's
   occurrence is open Monday and Tuesday and Missed at Wednesday's user-local run.
2. **The status vocabulary does not change.** The row becomes `skipped`; there is no `missed`
   status and no second layer. A new provenance timestamp is set only by the system, so a read can
   derive `missed` and a user's own skip (timestamp `NULL`) remains "Skipped".
3. **The write is complete and legible.** The close sets the status, the provenance instant,
   cancels a pending reminder, and logs a task event with the reason "not marked within 2 days" plus
   auto-skip metadata. It is idempotent. The `tasks` effect is declared only when the caller asks for
   it (the hourly job does) and only if a row changed; lazy read-path passes apply the rule with no
   effect token, so a GET cannot start an invalidation loop.
4. **Copy stays witness-first.** The UI shows a quiet "Missed · no entry within 2 days" in muted
   text: no red, no counts, no streaks, never a push. The mark exists to witness, not to score.
5. **Scope is only rule-created occurrences.** One-off tasks keep the existing no-machine-guess
   behavior exactly: never auto-missed, never auto-skipped. Planner blocks are untouched.
6. **Completion behavior is honest in both directions.** Completing inside the grace window is a
   normal `done` with no late marker. Completing an already-Missed row later writes `done`, clears
   the provenance, and leaves the auto-skip event in the row's history; undoing that late completion
   restores the provenance mark through the completion undo snapshot.
7. **It runs where rows exist.** The hourly per-user-local job (a write) and the end of every lazy
   materialization pass apply the rule, so a long absence backfills old days as Missed rather than
   leaving a pile of open cards. The job's pass declares `tasks` when a row changed; the read-path
   passes emit no effect token, exactly as they do for materialization.

Rejected alternatives:

- **A stored `missed` status or a disposition row.** Reintroduces the second vocabulary and layer
  that ADR-0035 deleted; the status stays one closed outcome (`skipped`) with provenance.
- **Leaving every missed day open.** An unbounded backlog of identical open cards, which the user
  experience and the user's directive both reject; it also puts shaming pressure on the board.
- **Silently rolling the occurrence forward.** Hides the miss, which defeats the reason for
  materialized rows, and rewrites a day the user never touched.
- **Not marking at all.** Faithful to ADR-0034 but explicitly not what the user asked for.

## Consequences

- The product now stores exactly one kind of machine-written outcome. It is deliberately narrow and
  must remain so: eligible rows are rule-created occurrences only, the reason and provenance are
  visible, and the label is distinct from a user's choice.
- ADR-0034 still governs everything else — planner blocks and one-off tasks remain derived-missed
  and never auto-closed. This ADR does not reopen the auto-miss sweep.
- The per-day occurrence rows this rule closes are the shape decided in
  [ADR-0037](0037-recurring-tasks-are-per-day-occurrences.md); the two decisions ship together.
- Provenance makes honest "how many days did I miss" questions answerable later without adding a
  score, streak or push mechanism.
- A completed-then-undone late completion round-trips the Missed mark because the provenance
  column is in the completion action's restorable set.
- No notification kind, client contract or scheduler kind was added beyond the existing hourly
  job.

## Status

Accepted 2026-10-25. Implemented and shipped on main by #247 with the recurring-tasks feature (#238).
A narrow amendment to [ADR-0034](0034-one-status-one-gesture.md) for recurring occurrences only; the
no-machine-guess rule stands everywhere else.
