# Historical meals view on /fitness

**Date:** 2026-05-17
**Status:** Design — stub (awaiting brainstorm)
**Owner:** Aasish

## 1 · Problem

`/fitness` only shows **today's** meals. The list at the bottom is literally labeled `TODAY'S MEALS` (see `~/.dev-browser/tmp/fitness-populated.png`). There's no way to:

- See what was eaten yesterday or earlier in the week without leaving the page.
- Browse historical meals by date.
- Audit/correct an old meal log.

User feedback (`2026-05-17`): *"I don't see what meals I had yesterday or a little before that. Also not able to track historical meals like what I had yesterday."*

## 2 · What already exists

- Backend: `GET /api/fitness/dashboard?date=YYYY-MM-DD` — already supports past dates.
  - Hook: `useFitnessDashboard(today)` in `frontend/src/hooks/useFitnessDashboard.ts`
  - Page: `frontend/src/pages/Fitness.tsx` hardcodes `today = todayIso()`.
- `DateStrip` component exists (used on `/journal`) — could be reused.
- `DayMealsList` already accepts a list of meals — agnostic to which day.

The change is mostly frontend.

## 3 · Goals

- A user on `/fitness` can pick a date (today or any past day with data) and see meals + calorie totals for that day.
- Default landing date = today (no behavior change for the common case).
- URL reflects selected date (`/fitness?date=2026-05-15`) for shareable/back-button-able state.
- Stat row + charts continue showing what they show today (today's stats); only the meals list moves with the date picker. (Or: should everything follow the date? Open question.)

## 4 · Non-goals

- No edit/delete for historical meals (separate concern).
- No multi-day/weekly aggregation view — single-day only.

## 5 · Open questions

- Date picker idiom: reuse `DateStrip` (horizontal week scroll) or a popover calendar (`DatePickerPopover` exists)?
- Does the entire fitness dashboard (charts + stat row) follow the selected date, or only the meals list? My instinct: **only the meals list** — charts are time-series and already show context. The stat row should show *that day's* stats so the page is internally consistent.
- Do we surface "no meals logged" empty state per-day?

## 6 · Next step

Brainstorm. Likely small enough to skip a separate design session and go straight to a plan once questions are answered.
