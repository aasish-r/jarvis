# Weekly Reflections on Today and Progress

**Date:** 2026-07-31
**Status:** Draft for review

## Intent

Make the weekly reflection arrive in the natural end-of-week moment rather than behind a separate page:

- Generate one reflection at **9:00 PM on Sunday in the user's timezone**.
- Show it below the normal Sunday-evening narration on Today.
- Put a normal informational notification in the existing bell feed.
- Keep Progress as the place to browse past reflections without loading every week at once.

The existing `weekly_summaries` record remains the source of truth. This feature changes when it is generated and where it is read; it does not replace the summary model.

## Product Flow

### Sunday evening

At 9:00 PM local time, Jarvis creates the Monday-through-Sunday reflection for each eligible user. The 9:00 PM run is the reflection cutoff: entries recorded after that time remain in their daily records, but do not silently rewrite the reflection that was delivered.

Today continues to render the ordinary narration first. On Sunday, after a summary is available, it renders a distinct `Your week` section below that narration with:

- week range;
- narrative;
- patterns and wins when present;
- browser-attention recap when present;
- reflection question.

The section is reflective, not evaluative: no streaks, scores, warning colors, or forced next action.

### Bell

After the summary is created, Jarvis adds `Your weekly reflection is ready` to the existing bell feed. It is informational, not a pending suggestion, and needs no approve/dismiss controls. Selecting it opens Today with that week’s reflection in view.

The bell remains one chronological feed. Suggestions retain their existing controls; informational items render as links with their timestamp. It must not be split into separate notification and suggestion sections.

The existing device/Telegram notification path also delivers the same message to enrolled channels. A user without an enrolled channel still sees the in-app bell item.

### Progress history

Remove the standalone Weekly Summary destination from navigation and routing. Add `Weekly reflections` to Progress below the existing transformation calendar.

Progress initially displays exactly the latest two reflection rows, newest first. Each row shows the week range and a short narrative preview. Clicking one opens its complete stored reflection inline.

Below the two recent rows, a week selector lists all available week ranges. Selecting one opens that one full reflection; it does not expand every historical summary. The selected historical reflection is displayed below the selector while the two recent rows stay compact above it.

This first version is an archive, not a new trend dashboard. Written AI reflections are not a reliable numeric time series. Real trend visualizations can be added only after a stable, intentionally defined set of measures is chosen.

## Data and API

`weekly_summaries` stays unchanged, including its unique `(user_id, week_start)` constraint.

Add a read-only summary-history endpoint that returns entries ordered by `week_start` descending. Each entry exposes only the fields required for the compact Progress rows: `week_start` and a narrative preview. The existing detail endpoints remain the source for a selected full summary.

Use the existing `notifications` table for the weekly-ready event. Add only the state needed for an in-app item to be marked read, scoped to the owning user. Its presence in the bell cannot depend on successful external delivery.

The bell API returns the user’s unread and recent informational notifications alongside its existing pending suggestions, ordered by creation time. It never turns a weekly reflection into a suggestion.

## Generation and scheduling

Replace the current Saturday journal-triggered generation path. It makes delivery dependent on a user writing a journal entry and can generate an incomplete week.

Add one scheduler job that runs frequently enough to find users whose local time has reached Sunday 9:00 PM. For each such user it:

1. computes the Monday `week_start` in that user’s timezone;
2. generates the summary using data present at the cutoff;
3. creates the in-app weekly-ready notification with a deep link to Today and the week identifier;
4. schedules/sends external notifications through the existing notification service where channels are enrolled.

The job is idempotent for a user and week. Re-runs must not create duplicate weekly-ready items. Failures for one user are logged and must not prevent other users from being processed.

## Frontend boundaries

Extract the existing WeeklySummary page body into a reusable, read-only reflection display used by Today and Progress. This preserves the current rendering of patterns, wins, wellbeing, and the question without duplicating it.

Today only fetches and displays the current Sunday’s summary once available, or the specific week requested through the bell deep link. It remains usable when no reflection exists.

Progress owns archive selection state. It fetches the compact history list first and fetches a full summary only when the user selects a row or week.

## Non-goals

- Changing the weekly-summary prompt or persistence schema.
- Showing historical summaries all at once.
- Creating trend charts or a charting dependency.
- Requiring a notification channel for in-app bell delivery.
- Turning informational notifications into approval work.
- Revising a delivered reflection from late Sunday data.

## Validation and error handling

- A missing weekly summary leaves Today’s normal narration untouched and shows no empty warning card.
- A history fetch error leaves the existing Progress calendar usable and shows a quiet inline retry state for the archive.
- A failed full-summary fetch leaves the selected row intact and offers retry.
- A failed external notification never prevents the in-app bell item from being created.
- All summary and notification reads/writes remain scoped by `user_id`.

## Acceptance criteria

1. At 9:00 PM local Sunday, one weekly reflection is generated for the just-ending Monday–Sunday week and one in-app bell item is created.
2. The generated reflection uses only data available by the 9:00 PM cutoff and is not automatically revised afterward.
3. The Sunday Today page shows normal narration followed by the complete weekly reflection.
4. The bell presents the weekly-ready item in the same chronological feed as suggestions, with no approval controls, and opens the associated reflection.
5. Progress shows exactly two recent reflection rows by default and can open one older reflection selected by week range.
6. The Weekly Summary nav entry and standalone route are removed.
7. Existing weekly summary detail rendering, including optional wellbeing content, remains intact.
8. Scheduler, API, Today, Progress, and bell behavior have focused automated coverage; browser checks cover Sunday/reflection, empty/history, and bell navigation states.
