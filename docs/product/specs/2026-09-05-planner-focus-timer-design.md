# Planner focus timer

**Date:** 2026-09-05

## Intent

Record unplanned focused work without forcing details before work begins. The Planner remains the one place where the session starts, grows, finishes, and is reflected on.

## Approved flow

1. On today's Planner header, `Start focus` creates a persisted `Focus session` immediately.
2. It appears as an in-progress focus block, ending visually at the current time. The elapsed label updates locally each second.
3. `End` records server time, makes the block `done`, and opens the existing slot editor.
4. Saving details opens the existing optional focus check-in for that block.

The mock is [2026-09-05-focus-timer-mockup.html](../mockups/2026-09-05-focus-timer-mockup.html).

## Data and API

- Add `in_progress` to planner session status and make `time_blocks.ends_at` nullable only while a block is in progress.
- Add a partial unique index for one `in_progress` block per `user_id`.
- Add authenticated `POST /api/planner/focus-sessions/start` and `POST /api/planner/focus-sessions/{slot_id}/finish` actions. They own timestamps, ownership, transition validation, and conflict responses.
- Include an in-progress block in its start-date `GET /api/planner/day` result. `ends_at` is nullable in frontend/backend response types.
- `sync_slot_notifications` skips in-progress blocks. Existing scheduled-focus notification behavior is unchanged.

## UI

Reuse `PlannerHeader`, `TimeGrid`, `GridBlock`, `SlotEditor`, `SessionFeedbackForm`, and the existing query cache. The header action is disabled while start/finish is pending. The time grid uses `Date.now()` on an interval only for its live presentation; the query cache is updated from the start/finish responses and invalidated afterward. A recovered active block renders on page load.

## Validation and failure handling

- Only `focus` blocks may be started by this flow.
- Start returns the current session rather than creating a duplicate if another tab already started one.
- Finish rejects a non-owner, unknown, or non-running slot with the existing 404/409 conventions.
- A failed finish leaves the visual session running and shows an inline retryable error.
- A closed detail editor/check-in leaves the completed generated-title slot intact.

## Acceptance criteria

1. A refresh and a second Planner tab show the same running session and elapsed time.
2. Only one running focus session can exist for a user.
3. Stopping stores the true server end time once and opens detail editing.
4. Saving details opens the existing optional focus check-in for the completed focus block.
5. No focus timer write occurs while time is merely passing; it creates once and finishes once.
6. Existing manual slots, scheduled-slot notifications, check-ins, and Planner editing keep working.
