# Health Connect cycle context and Physical imports

## Intent

Make periods factual context for the Wholistic Health concern timeline, never a concern and never an asserted cause of physical or mental symptoms. Replace manual period tracking with imported Android Health Connect data. Import steps and workouts into Physical, while leaving food import out of scope.

## User experience

### Wholistic Health

- The concern feed contains only physical and mental concerns.
- A full-height, date-aligned `Cycle context` rail sits to the right of the feed on desktop and below it on mobile.
- A recorded period is a solid thin line spanning its recorded start through end date, labelled at its start with its date range only.
- An estimate is a dashed thin line spanning the expected period window, labelled `Estimated from recorded history`.
- After the estimated start passes without an imported record, the rail says `Estimated start passed by N days`. This is a factual comparison only.
- No copy claims a period caused, explains, diagnoses, treats, or predicts a health concern. When a concern does not overlap a shown period, the rail may state its factual distance from the recorded or estimated period (for example, `2 days before estimated period`). It does not repeat cycle context inside the concern card; an overlap is apparent from the aligned spans.
- With no Health Connect period data, the rail is empty except for a quiet `Connect Health Connect for cycle context` action. There is no manual period form, calendar, button, or notification.

### Physical

- The existing `/fitness` Physical dashboard shows the Health Connect daily step total and source-labelled imported workouts alongside existing manual workouts.
- Imported workouts retain their source-provided type, duration, time, and supplied activity calories. They are not merged with a same-looking manual workout.
- Steps are a daily aggregate. They do not create concern records or make causal health claims.
- Health Connect nutrition/food records, food calories, meal detail, and macro import are explicitly excluded.

### Connection and history

- A user connects from Jarvis Android, accepts only period, step, and workout read permissions, and sees exactly those three categories in the connection summary.
- Sync happens from the authenticated Android app and is automatic after connection. The app may retry in the background only after the user grants the platform's background-read permission.
- Disconnect immediately stops future uploads. Previously imported server history remains visible under the existing period-access and profile-sharing rules; its technical source metadata is not shown in the cycle rail.
- Imported period data uses the existing independent period-access role. A viewer without period access sees neither the rail nor cycle-derived text.

## Data and API design

The Android app is the Health Connect reader; the backend never holds Health Connect credentials.

- Add a per-user Health Connect connection/sync record: connected/disconnected timestamps, last successful sync time, and a sync cursor/version.
- Add source metadata to imported menstrual-cycle and fitness-workout rows: source kind (`health_connect`), immutable source record ID, source app/package label when available, and imported timestamp. Enforce one imported row per user/source record ID.
- Add a user/date Health Connect daily-activity table for step totals and source metadata. An upload replaces the same user's same-date aggregate from that source.
- Add one authenticated Android sync endpoint that accepts normalized period intervals, workouts, and daily step totals. It upserts only Health Connect-sourced rows and never alters manual workouts.
- The Android client reads only approved Health Connect record types, uses platform aggregation for daily steps, sends stable Health Connect record IDs for periods/workouts, and uploads the source label.
- The web API provides connection status and read models for the cycle rail and Physical dashboard. It does not offer manual period writes or per-concern cycle text.

## Migration and deletion

- Before releasing the new UI, delete all existing `menstrual_cycles` and bleed-day records as explicitly approved; no customer data relies on this feature.
- Remove the manual period and bleed-day endpoints, client hooks, types, forms, and tests. Do not retain a hidden manual fallback.
- Preserve existing manual Physical workouts. Add imported workouts alongside them.
- Migrate/seed no estimates: estimates begin only once at least two Health Connect period starts have been imported.

## Estimation rules

- Estimate only from imported recorded period starts.
- Use the median of the latest up to seven intervals, as the current cycle logic does.
- The expected start is the latest recorded start plus that median interval.
- The estimated display window is the expected start through the median recorded period duration. If duration history is not available, do not draw an end window; show only the expected-start marker.
- Recalculate from source records on every sync. An actual imported period immediately supersedes its estimate visually.

## Validation and errors

- Reject malformed dates, inverted intervals, missing stable record IDs, invalid sources, duplicate IDs belonging to another user, and values outside allowed step/workout bounds.
- A period interval must have an end no earlier than its start. Overlapping imported period records are retained only when they have distinct source IDs; the rail coalesces overlapping visual spans rather than inventing a clinical interpretation.
- A failed sync leaves previously imported data untouched and reports a retryable status in Android.
- Revoked Health Connect permission stops the corresponding category's imports without deleting history. Revoked Jarvis period access hides all period data, estimates, and rail context from that viewer.

## Non-goals

- No fertility, ovulation, pregnancy, diagnosis, treatment, or causal analysis.
- No manual period logging, reminders, notifications, or food/nutrition import.
- No Apple Health, Google Fit, Fitbit/Google Health API, or generic external-source connector in this release.
- No automated reconciliation of manual workouts with imported workouts.

## Acceptance criteria

1. Wholistic Health has no period cards, manual period controls, or cycle text inside concern cards; its right rail renders solid recorded and dashed estimated date-spanning lines only when period access permits.
2. The rail presents recorded/estimated/late and non-overlap date-distance context using neutral, non-causal wording, and disappears completely for `period_role=none`.
3. All prior manual period/bleed records are deleted by the release migration; no manual period API remains reachable.
4. Android can connect Health Connect with only period, steps, and workout permissions, sync each category idempotently, and retain imported history after disconnect.
5. Physical displays source-labelled steps and imported workouts alongside manual workouts; food records are neither requested nor imported.
6. Shared-profile privacy, web/mobile layouts, empty/permission-revoked/error states, backend tests, frontend tests, Android tests, and browser checks cover the changed paths.
