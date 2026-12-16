# Deleting a slot is not cancelling it

## Context

A planner slot could only be cancelled. `DELETE /api/planner/slots/{id}` and
the Assistant's `planner.delete_slot` both ended in `cancel_slot`, which marks
the block `cancelled`: a **drop** with an optional reason, counted by the coach
as a miss (ADR-0035). That is the right record when a slot did not happen. It
is the wrong one when the slot should never have existed: a focus session the
Assistant logged by mistake, or a duplicate. Those had no way out. A `done`
session cannot be cancelled in the web UI, so a mislogged session stayed in the
day, the focus trends and momentum for good, and undoing an Assistant-logged
session turned it into a drop the coach then held against the owner.

Production showed both halves. On 2026-12-14 "Delete this focus session" staged
`planner.delete_slot` twice; the owner never saw the card and the session
stayed (had it been approved, it would have become a drop). On 2026-12-15
"Delete this small focus session" ended in `assistant.report_limitation`: the
tool search for the request did not return `planner.delete_slot`, so the model
concluded it had no such tool.

## Decision

1. **Two jobs, two writes.** *Cancel* (drop) stays exactly as it was: the slot
   did not happen, it stays in the record with its reason. *Delete* means the
   slot should never have existed: it leaves every surface — the day grid,
   the coaching day loop and day review, focus trends and the Focus page,
   momentum and Progress, the phone's day — for any status: planned, running,
   done or already dropped.
2. **A deleted slot is a tombstone row with `status = 'deleted'`.** The status
   check gains `deleted`; `status_before_delete` keeps the status Undo puts
   back and is set only while the row is deleted. Almost every read already
   lists the statuses it wants, so a deleted row is excluded without being
   named. The reads that did not filter by status were changed to exclude it:
   `get_slot` (so every route, capability and pane action sees a deleted slot
   as not found), session feedback, the focus facts behind trends, the coach's
   history check, the pause attribution and the coaching resolver.
3. **Undo is a restore, not a re-insert.** `POST /slots/{id}/restore` and the
   hidden `planner.restore_deleted_slot` put the status back, reschedule the
   reminders and keep the task links and check-in, because nothing was removed.
   A session deleted while it ran comes back running unless another session has
   started since (then `409`; the one-running invariant holds).
4. **A deleted series occurrence never comes back.** The tombstone keeps its
   `(series_id, starts_at)`, so the materializer's existing-start check and
   `uq_time_blocks_series_start` skip it. The materializer also skips any local
   day that holds a deleted occurrence of the series, so a later "all" edit that
   moves the series' time does not bring the deleted day back at the new time,
   and a "following" split carries the old series' tombstones onto the new
   series. `following` and `all` deletes keep the series semantics the cancel
   gesture already had (end the repeat there / remove it) and also delete the
   occurrence itself. They are not undoable: the series row and its future
   occurrences are gone, and the confirmation says so.
5. **The Assistant gets both tools.** `planner.delete_slot` is the real delete
   (still `destructive`, so it is confirmed; its card now names the slot and
   time). `planner.cancel_slot` (a write, undoable) carries the drop the
   Assistant used to reach through the delete. Undoing a create — a slot or a
   logged focus session — now deletes it (a repeating slot's whole series)
   instead of leaving a drop. Tool search ranks a tool that matches more of the
   query's words first, so "delete focus session" finds the delete tool.

## Considered

- **Hard delete with a snapshot for Undo.** The web Undo is a bare
  `POST /restore`, so the server must keep the data; a re-insert also loses the
  check-in, and a hard-deleted occurrence is re-materialized as soon as the
  watermark is rewound (any timing edit does that).
- **A `deleted_at` column beside the existing status.** It matches tasks, goals
  and notes, but here every status-filtered read (`status == 'done'` for
  momentum, `in_progress` for the running session, …) would include deleted
  rows until each one was taught otherwise, and the running-session index
  would need rebuilding. A status is excluded by default; a column is included
  by default. For a table read from eight domains, failing closed wins.
- **One delete tool with a "drop or delete" switch.** A mode on one tool is
  the kind of surface `AGENTS.md` rules out, and two plainly named tools are
  easier for the model to choose between.

## Consequences

- A new read of `time_blocks` that does not list statuses must exclude
  `deleted` itself (`DELETED_STATUS` in `planner/models.py`).
- Tombstones are never purged. A purge could come later for one-off rows, but a
  series occurrence's tombstone must stay while the series can still
  materialize that day.
- A lesson memory saved from a deleted session's check-in note stays: it is the
  owner's own words about how they work, not part of the slot.
- Downgrading the migration removes deleted rows for good (an older build
  cannot hide them).
- The web confirmation card is not shown on module routes such as `/planner`
  (the Pane gives way to the workspace and the transcript hides confirmation
  chips), which is why the owner saw no card on 2026-12-14. That is a frontend
  fix tracked separately; it affects every destructive Assistant action, not
  just this one.
