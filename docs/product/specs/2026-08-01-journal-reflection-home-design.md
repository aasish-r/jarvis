# Journal Reflection Home

**Date:** 2026-08-01  
**Status:** Approved design

## Intent

Journal is the one place to write and revisit Jarvis's dated reflections. A selected day always keeps its saved journal entry and any already-generated reflection beneath the editor. Progress no longer duplicates weekly reflection history.

At 10 PM in each user's timezone, Jarvis stores a daily reflection. Sunday also stores that Monday-through-Sunday weekly reflection. At 10 PM on the first day of a month, Jarvis also stores a reflection of the completed prior calendar month.

## Journal experience

Replace the seven-day `DateStrip` with a month calendar. It selects any calendar day and preserves the existing `?date=YYYY-MM-DD` deep-link behavior.

- Do not mark individual daily reflections in the calendar.
- Mark a Sunday only when its persisted weekly reflection exists.
- Mark a first day only when its persisted prior-month reflection exists.
- The selected date remains prominent. Month navigation is keyboard accessible and works at mobile width.
- Journal's editor and save/extract controls stay first.
- Below the editor, render a persisted daily reflection when one exists for the selected date.
- On a selected Sunday, render its persisted weekly reflection after the daily reflection.
- On a selected first day, render the persisted prior-month reflection after the daily reflection.
- If a date happens to be both Sunday and the first, render daily, weekly, then monthly—in that order.
- Missing records show no empty card, warning, or on-demand generation control.

Daily, weekly, and monthly reflections use the same quiet Journal styling: small time-period label, grounded narrative, and italic reflection question. The weekly rendering retains its existing patterns, wins, promises, and optional browser-attention recap. Monthly rendering is narrative and question only for this release.

## Reflection records and generation

The existing `daily_reflections` record and `weekly_summaries` record remain their respective sources of truth. Add a purpose-built `monthly_reflections` table with a unique `(user_id, month_start)` constraint. It stores the calendar month's first date, narrative, reflection question, push level used, and generation time.

The existing minute scheduler remains the single trigger. For each user whose local time is exactly 10:00 PM:

1. Generate the daily reflection for the local date if it is absent.
2. On Sunday, generate the weekly reflection for the Monday-through-Sunday week if it is absent; retain the existing weekly-ready bell notification behavior.
3. On day one, generate the monthly reflection for the immediately preceding calendar month if it is absent.

All three paths are idempotent. A failure for one user or reflection type is logged and does not block other users. Late records do not rewrite already-delivered snapshots. There is no monthly bell notification in this scope.

Monthly generation follows the established AI boundaries: use `LiteLLMClient`, user-scoped source data, the user's push level, LLM audit logging, and a structured result containing narrative plus reflection question. It summarizes only the completed prior calendar month; it does not infer a score or diagnosis.

## Reads and calendar markers

Journal continues to retrieve a selected daily reflection by date and a selected weekly reflection by week start. Add monthly detail and compact monthly-history reads. Reuse the existing compact weekly-history read to derive weekly calendar markers. The calendar only needs persisted weekly and monthly dates, so no new daily-history API is introduced.

All reads filter by `user_id`. `404` for a selected absent reflection remains a normal empty state in the frontend.

## Progress change

Remove `WeeklyReflectionArchive` and its requests from Progress. The weekly-history API remains because Journal's calendar uses it. No reflection archive, trend chart, score, or new dependency replaces it.

## Non-goals

- No on-demand reflection generation on save or page load.
- No marking of daily reflections in the calendar.
- No monthly notification or archive screen.
- No changes to reflection snapshots when late data arrives.
- No generic AI-content table.
- No trends, scores, diagnoses, or causal claims.

## Acceptance criteria

1. Any selected date retains its persisted daily reflection below the Journal editor.
2. A selected Sunday with a stored weekly record renders it directly after the daily reflection.
3. A selected first day with a stored prior-month record renders it directly after the daily reflection; a Sunday-first orders weekly before monthly.
4. The Journal calendar marks only persisted weekly Sundays and monthly firsts, not daily entries.
5. Switching months and dates preserves accessible selection and the Journal deep link.
6. The first-of-month scheduler creates at most one prior-month reflection per user/month after local 10 PM.
7. Progress no longer renders or requests the weekly reflection archive.
8. Existing daily and weekly scheduling, Journal ordering, bell navigation, and user scoping remain intact.
