# Slot notifications and focus check-ins — Design

## Intent

Close the gap between a planned day and doing it. Jarvis sends a quiet, actionable reminder 10 minutes before and at the actual start of every future Planner slot through enrolled Chrome Web Push and Android FCM channels. Focus slots receive one end-of-slot reflection prompt.

## User flow

1. Creating or editing a future slot silently creates or refreshes its alerts. The user is never notified at edit time.
2. Every slot gets a heads-up at `starts_at - 10 minutes` and a start alert at `starts_at`. Both contain **Snooze** and **Cancel**.
3. Snooze moves both `starts_at` and `ends_at` 10 minutes later, retains duration, increments the slot's snooze count, regenerates all pending alerts, and permits overlaps. On the third snooze, Jarvis recommends Cancel/replan; it never changes another slot or calendar event.
4. Cancel marks the slot cancelled, records an optional reason, and cancels all pending alerts. A cancelled focus slot never receives the end check-in.
5. At a focus slot's actual end, one notification opens a compact check-in. Focus quality (1–5), work done (1–5), and note are all optional; closing or ignoring it creates no data and sends no repeat.

## Surfaces

- **Web:** the service worker renders action buttons; any notification tap/action opens `/planner` with a slot-specific compact popover. The authenticated page performs the mutation and refreshes the grid.
- **Android:** extend the existing native wellbeing app with a minimal Jarvis-styled Today schedule. It lists today's slots only and has no editing or multi-day navigation. Notification actions call the same device-scoped endpoints; notification taps and focus check-ins open the relevant native screen.
- **Feedback:** reuse `planner.SessionFeedback`; remove the existing Done/Missed gate for this notification-driven check-in. Existing historical feedback remains valid.

## Data and API

- Add `TimeBlock.snooze_count` (default `0`) and a small optional cancellation reason. Keep TimeBlock as the canonical state; do not create a session-state or notification-history table.
- Reuse `notifications.Notification` with stable `(kind, ref_id)` rows: `slot_lead`, `slot_start`, and `focus_checkin`, keyed by slot id. Slot changes silently upsert/cancel those rows.
- Add device-token-protected Planner endpoints for Android Today schedule, snooze, cancel, and focus feedback. Reuse the existing wellbeing device-token verifier; every query is filtered by the linked device's `user_id`.
- Add the equivalent authenticated web actions. Each validates that the slot belongs to the user and is still actionable; stale action links resolve harmlessly with a user-visible “already changed” state.

## Non-goals

- No Start/complete action or inferred completion.
- No reminders for ignored focus check-ins, no task-slot check-ins, no automatic compensating slots, and no automatic movement of conflicting Planner or Google Calendar blocks.
- No Android Planner editing, multi-day schedule, new notification vendor, or separate mobile application.

## Validation and errors

- Never schedule lead alerts in the past; if a slot is created fewer than 10 minutes ahead, schedule only the start alert.
- Recalculate all alerts from the latest slot time after Snooze or any ordinary slot edit. Deleting/cancelling cancels pending rows.
- Dispatch remains restart-safe through the existing minute scheduler and idempotent rows. A channel failure does not prevent delivery to another channel.
- Ratings validate to 1–5 when supplied; empty values and an empty note are accepted. All API writes are user/device scoped.

## Acceptance criteria

- Enrolled Chrome and Android clients receive lead/start alerts for every future scheduled slot.
- Both alerts can Snooze or Cancel; Snooze preserves duration, shifts 10 minutes, permits visible overlaps, and reissues alerts at the new times.
- A focus slot gets exactly one end prompt at its latest end time; optional feedback persists only when saved.
- Web opens a Planner popover; Android opens its minimal Today/feedback UI.
- Slot creation/editing is silent, and cancellation/deletion suppresses pending alerts.
