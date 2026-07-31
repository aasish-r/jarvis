# Scheduled Daily and Weekly Reflections

**Date:** 2026-07-31
**Status:** Draft for review

## Intent

Jarvis preserves the user’s own account of the day before offering an AI interpretation. Replace the live Today narration with stored end-of-day reflections:

- generate one daily reflection at **10:00 PM in the user’s timezone**;
- generate one weekly reflection at **10:00 PM every Sunday in the user’s timezone**;
- show both in Journal below the user’s writing area;
- notify through the existing bell when the Sunday weekly reflection is ready;
- use Progress only to browse weekly-reflection history.

Today remains a lightweight cross-domain orientation surface. It does not make an on-demand LLM call and does not duplicate Journal’s reflections.

## Journal flow

Journal remains a normal date-addressable editor. The editor and save/extract controls always appear first. Once a reflection exists for the selected date, Journal renders it below those controls:

1. `Your day` — the stored daily reflection, generated at 10 PM local time.
2. On Sunday only, `Your week` — the stored weekly reflection for that Monday-through-Sunday week, generated at 10 PM local time.

Both sections show grounded narrative and their reflective questions. The weekly section keeps the existing patterns, wins, and optional browser-attention recap.

This ordering deliberately avoids priming or steering the user’s journal entry with Jarvis’s interpretation. The user writes first, then can compare it with the AI’s reading.

If a selected past date has no daily reflection, or it is today before 10 PM, the editor remains fully usable and no empty-state warning is shown.

## Today

Remove the current live narration API call and its greeting, affirmation, question, and tending section from Today. Today becomes a quiet orientation page and remains available for future finance, health, planner, and other time-relevant signals without becoming a full retrospective dashboard.

This feature does not add those future cards. Its only Today change is removing the on-demand AI generation.

## Weekly notification and archive

At Sunday 10 PM, after successfully creating the weekly reflection, add `Your weekly reflection is ready` to the existing bell feed. It is informational—not a suggestion—and has no approve or dismiss controls. Selecting it opens Journal on that Sunday with the matching weekly reflection in view.

The bell remains one chronological feed. It includes information items and pending suggestions together; suggestion controls remain only on suggestion cards. The in-app item exists regardless of whether an enrolled device or Telegram channel receives the external notification.

Remove the standalone Weekly Summary destination from navigation and routing. Progress gains a `Weekly reflections` archive below its existing transformation calendar:

- show exactly the two newest week rows by default;
- clicking a row opens its full stored reflection inline;
- a week-range selector loads one older reflection at a time;
- never render every historical reflection expanded at once.

The archive is for reading. It does not add trend charts, invented scores, or a charting dependency.

## Data and API

The existing `weekly_summaries` model remains the weekly source of truth and retains its unique `(user_id, week_start)` constraint.

Add a purpose-built persisted daily-reflection record keyed by `(user_id, date)`. It stores the generated daily narrative, reflective question, generation time, and push level. It is not a generic AI-content framework.

Add a read-only weekly-history endpoint returning week ranges and compact narrative previews, newest first. Existing weekly detail endpoints provide a selected full reflection.

Use the existing `notifications` table for weekly-ready events. Add only the user-scoped read state required to display and clear an in-app item. Weekly-ready items are listable independently of external delivery status.

Journal receives the selected day’s daily reflection and, when applicable, the selected day’s weekly reflection. The bell deep link passes the relevant Sunday date/week identifier so the correct Journal view is opened.

## Scheduled generation

Replace the Saturday journal-triggered weekly generation. A reflection must not depend on whether the user writes a journal entry.

Add scheduler jobs that find users whose local time has reached 10 PM:

1. Every day, create that local date’s daily reflection from data available at the cutoff.
2. On Sunday, create that week’s Monday-through-Sunday reflection from data available at the same cutoff, then create the weekly-ready notification.

10 PM is the fixed cutoff. Records logged afterward remain in their source domains and are not automatically used to revise delivered reflections. Manual regeneration, if retained for an administrative/debug flow, must not create a second weekly-ready notification.

Runs are idempotent per user/date and per user/week. One user’s generation or delivery failure must be logged without blocking other users.

## Boundaries and non-goals

- No on-demand LLM generation on Today or Journal page load.
- No daily or weekly reflection above the journal editor.
- No changes to the weekly-summary prompt or existing weekly-summary persistence.
- No trend charts, generic analytics layer, or new dependency.
- No requirement for a device or Telegram notification channel.
- No automatic rewrite when late data arrives after the 10 PM cutoff.
- All reads and writes remain scoped by `user_id`.

## Validation and acceptance criteria

1. Each user receives at most one stored daily reflection for a local date after 10 PM.
2. Each user receives at most one stored weekly reflection and one weekly-ready bell item for a local week after Sunday 10 PM.
3. The Journal editor remains first; daily reflection follows it, and Sunday weekly reflection follows daily reflection.
4. Before 10 PM or when no record exists, Journal shows no reflection warning or blank card.
5. Today renders without calling the narration endpoint or invoking an LLM.
6. The bell mixes weekly information and suggestions chronologically, gives the weekly item no approval controls, and opens the associated Journal date.
7. Progress initially shows two weekly rows and expands/loads only one selected older reflection.
8. The standalone weekly-summary route and navigation entry are removed.
9. Focused backend, frontend, scheduler, and browser coverage covers daily/weekly cutoff, missing data, Journal placement, bell navigation, and Progress archive selection.
