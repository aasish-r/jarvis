# Android Today refresh — Design

## Intent

Make the native Android companion pleasant and reliable for the capabilities it already owns: pairing, usage sync, today’s schedule, Snooze/Cancel, and a focus end check-in. It is not a mobile Planner.

## Evidence and decision

The existing check-in places five platform buttons in one horizontal row, making ratings 4 and 5 unreachable or visually clipped on common phone widths. The live 2026-09-02 backup contains a persisted 4/4 `session_feedback` row, confirming the server accepts the values. A second POST for that slot correctly returns 409 `Feedback already exists`; the Android client currently presents that as a generic failure.

Keep the one-feedback-per-slot API invariant. Treat HTTP 409 from this endpoint as a quiet completed state, not a retryable error.

## User flow

1. An unpaired person sees one compact setup card: server address, pairing code, Pair, and usage-access link.
2. A paired person sees a restrained Today header, connection/sync status, and today’s slots. Empty and network-failure states are explicit and calm.
3. Actionable slots retain Snooze and Cancel. No Start or completion control is added.
4. Tapping an end-of-focus notification opens an inline check-in card. Each rating is a full-width five-column chip row, so every 1–5 target is at least 44dp tall and reachable.
5. Save disables while in flight. A successful response closes the card and refreshes Today. A 409 replaces it with “Already saved” confirmation. Other failures stay visible with the server’s safe message and a Retry action; entered ratings/note remain intact.

## Visual language

Use the web tokens in `2026-04-29-ui-design-system.md`: warm `#faf7f2` background, white bordered cards, `#2d2a26` primary action, `#f0ebe2` quiet controls, `#c89b63` selection state, Inter for operational UI, and serif only for reflective check-in wording. Cards, no default shadows, 4–8dp radii, and 44dp minimum touch targets are the native translation of the web UI—not a second design system.

## Technical approach

Keep the single `MainActivity` and existing device endpoints. Add small local view/style helpers only where repeated styling makes the existing programmatic UI readable. `TodayApi` will expose an HTTP-status-bearing exception so `saveFeedback` can distinguish a duplicate 409 from a network/server error. No backend migration, route, dependency, account model, new Android screen, or schedule editing is needed.

## Non-goals

- Android Planner editing, multi-day browsing, task CRUD, authentication changes, or new notification delivery.
- Updating existing feedback, automatic retries, or another feedback record for a slot.
- Changing the existing server validation or API contract.

## Acceptance criteria

- Focus quality and work done allow every value from 1 through 5 on a narrow phone.
- Selected values have a clear accessible visual state.
- A saved 4/5 feedback submission persists; duplicate saves present “Already saved,” not “Feedback failed.”
- The UI covers only existing supported flows and visually follows Jarvis’s warm web language.
- Existing Today, Snooze, Cancel, pairing, and sync behavior remains functional.
