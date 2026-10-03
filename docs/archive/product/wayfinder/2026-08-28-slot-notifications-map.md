# Slot notifications and focus check-ins — Wayfinder map

## Destination

An implementation-ready, low-noise execution loop that sends scheduled planner-slot notifications to enrolled web and Android devices and gathers useful focus-session feedback.

## Notes

Use `feature-delivery`. Reuse the existing notification dispatcher (Web Push and FCM) and planner `SessionFeedback`; preserve `user_id` scoping, local-time scheduling, and the Planner as the canonical slot owner.

## Decisions so far

- [Delivery channels](2026-08-28-slot-notifications/tickets/00-delivery-channels.md) — deliver the same scheduled alert through Web Push for Chrome and FCM for the native Android app.
- [Start notification behavior](2026-08-28-slot-notifications/tickets/01-start-notification-behavior.md) — notify every scheduled slot at its start with Snooze and Cancel; tapping opens the slot in Planner.
- [Focus check-in scope](2026-08-28-slot-notifications/tickets/02-focus-check-in-scope.md) — only focus slots prompt at their end; both ratings and the comment are optional.
- [Snooze semantics](2026-08-28-slot-notifications/tickets/03-snooze-semantics.md) — shift the slot 10 minutes later, retain its duration, and notify again at the new start.
- [Shift conflicts](2026-08-28-slot-notifications/tickets/04-shift-conflicts.md) — allow the shift and show any resulting planner or calendar overlap.
- [Cancel semantics](2026-08-28-slot-notifications/tickets/05-cancel-semantics.md) — cancel the slot with an optional reason and suppress all remaining alerts.
- [Start record](2026-08-28-slot-notifications/tickets/06-start-record.md) — no Start state is recorded or displayed; completion remains separate from the notification action.
- [Ignored focus check-ins](2026-08-28-slot-notifications/tickets/07-ignored-check-ins.md) — expire quietly without reminders or an empty feedback record.
- [Slot-change lifecycle](2026-08-28-slot-notifications/tickets/08-slot-change-lifecycle.md) — schedule alerts for each slot's current start time without alerting on creation or edits; also send a 10-minute heads-up.
- [Lead reminder interaction](2026-08-28-slot-notifications/tickets/09-lead-reminder-interaction.md) — both the 10-minute heads-up and start alert offer Snooze and Cancel.
- [Repeat Snooze limit](2026-08-28-slot-notifications/tickets/10-repeat-snooze-limit.md) — after three Snoozes, recommend Cancel/replan without changing the slot automatically.
- [Android action handoff](2026-08-28-slot-notifications/tickets/11-android-action-handoff.md) — add a minimal native schedule and focus-check-in surface instead of redirecting to Chrome.
- [Android schedule window](2026-08-28-slot-notifications/tickets/12-android-schedule-window.md) — show today's schedule only.
- [Web notification handoff](2026-08-28-slot-notifications/tickets/13-web-handoff.md) — open Planner directly to a compact slot or focus-check-in popover.

## Not yet specified

- None. The route is clear for a feature-design mockup and implementation plan.

## Out of scope

- A new notification transport, a separate mobile app, or automatic changes to scheduled slots.
