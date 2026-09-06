# Planner focus timer — Wayfinder map

## Destination

Let someone begin a focus session with one click in Planner, see it grow until they end it, then record what they worked on and complete the existing optional focus check-in.

## Notes

Use the Planner's `TimeBlock` as the canonical session record. A running session is persisted but has no end time; the browser derives the live elapsed display from the recorded start. Do not add a timer service, interval writes, presets, notifications, or a new screen.

## Decisions

- [Session lifecycle](2026-09-05-focus-timer/tickets/00-session-lifecycle.md) — one user may have one persisted `in_progress` focus block, which ends exactly once.
- [Planner control](2026-09-05-focus-timer/tickets/01-planner-control.md) — Option 1: start beside the Planner title and end inside the growing block.
- [Finish flow](2026-09-05-focus-timer/tickets/02-finish-flow.md) — finish first records the true end time, then shows details and the existing optional check-in.

## Out of scope

Pomodoro modes, breaks, duration presets, automatic task selection, timer notifications, Android controls, history/analytics, or multiple concurrent timers.
