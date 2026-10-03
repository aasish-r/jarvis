# Physical — Day Navigation & Page Structure — Design

> Date: 2026-09-20
> Status: approved for implementation
> Mockup: `docs/product/mockups/2026-09-20-physical-health-day-navigation-mockup.html`
> Scope: the `/fitness` page ("Physical"). Re-compose the page around one day-scoped header, group the day blocks, and move the range charts into a labelled Trends band. Unify date navigation on the existing `DateStrip` week strip.

## 1. Product intent

A person opening **Physical** should immediately know *which day they are looking at* and be able to move to another day without scrolling. Everything that describes a single day should sit together under that day; everything that describes a trend over time should be visibly separate and state its own range.

Today the only date control is buried inside the last block and labelled "Pick meal date", yet it silently drives the stat cards, steps and workouts near the top as well. The range charts sit between the day-scoped blocks, so the page has no single mental model. This design gives the page one clear spine: **one day up top, trends in their own band.**

## 2. Problem statement

Reading `frontend/src/pages/Fitness.tsx` top to bottom, twelve blocks are rendered with three different time scopes:

- **Day-scoped but with no visible date**: capture box (03), pending meal cards (04), stat row (05), steps (06), workouts (07), meals (12).
- **Range-scoped**: weight trend 30d/90d/1y (08), deficit fixed 7d (09), diet 7d/30d/90d (10), movement heatmap fixed 12w (11).
- **No scope**: header (01), profile banner (02).

Specific defects:

1. **Control buried and mislabelled.** `MealDatePicker` (`frontend/src/components/MealDatePicker.tsx`) renders in the `DayMealsList` header at `Fitness.tsx:158`. Its `aria-label` is "Pick meal date" (`MealDatePicker.tsx:48`), but `selectedDate` also feeds `useFitnessDashboard(selectedDate)` and `DayWorkoutsList`. To change the day you scroll past six charts.
2. **Interleaved scopes.** Day blocks (03–07) and range blocks (08–11) alternate, then a day block (12) returns. Changing the day moves the top and bottom while the middle stays fixed.
3. **No page-level date.** Only the meals and workouts headings carry a date; the stat row never does. There is no "you are viewing a past day" signal.
4. **Capture can mis-file silently.** On a past day the capture box still reads "Log a meal, weight, workout…" and files the entry to that old date with no indication.
5. **Three date-nav idioms.** `PlannerHeader` uses `DateStrip` (week strip with keyboard arrows and data dots); Physical uses a raw `<input type="date">`; `MentalHealth` uses a "Day" input. Same job, three looks.
6. **No data-presence signal.** You cannot see which recent days were logged.

## 3. Approach

### 3.1 One day header, using the existing week strip

A new `FitnessDayHeader` composes the existing primitives instead of inventing a control:

- The serif **"Physical"** title (reuse `FitnessHeader`).
- The existing **`DateStrip`** (`frontend/src/components/DateStrip.tsx`) — same component the Planner uses. Keyboard ←/→ moves a day, the outer arrows move a week, clicking the selected non-today day returns to today, and "Back to today" appears only when off today. Pass `allNavigable` so any day is selectable.
- A **day line** beneath it: `Today · Sunday, Sep 20` or `Tuesday, Sep 16 · 4 days ago`, followed by a one-line digest derived from the already-fetched dashboard (`1,840 kcal eaten · 1 workout`).
- The header is **sticky** (`sticky top-0 z-10 bg-bg-page`), mirroring `PlannerHeader`.

`selectedDate` continues to live in the URL (`?date=YYYY-MM-DD`) exactly as today (`Fitness.tsx:38-53`); the strip writes to it through the same `setSelectedDate`.

### 3.2 Data-presence dots

`DateStrip` already accepts an `entryDates: Set<string>` and draws a filled state for days with entries. Feed it the set of days in the **visible week** that have any of: a confirmed `NutritionLog` (including skips), a confirmed `PhysicalFitnessLog`, or a confirmed `WeightLog`. This requires the visible week's bounds.

`DateStrip` currently owns its visible week internally (`weekCenter`). Add one optional prop, `onVisibleWeekChange?: (weekStartIso: string) => void`, emitted on mount and whenever `weekCenter` changes. `FitnessDayHeader` tracks that `weekStart`, requests `[weekStart, weekStart+6]`, and passes the returned dates as `entryDates`. The `key={selectedDate}` remount already in `DateStrip` guarantees the callback re-fires when the selection moves to another week.

### 3.3 Regrouped page

New render order in `Fitness.tsx`:

1. `FitnessDayHeader` (title + week strip + day line), sticky.
2. Profile setup banner (unchanged, conditional).
3. Capture box, now reading **"Saving to Sun, Sep 20"** next to the button.
4. Pending meal cards (unchanged).
5. Stat row (unchanged).
6. Steps line (unchanged).
7. `DayWorkoutsList` (unchanged).
8. `DayMealsList` — its own heading ("Today's meals" / "Meals · Tue, Sep 16") already carries the date; the `MealDatePicker` is removed from its header.
9. **Trends band**: a tinted section (`bg-bg-rail`, top/bottom border) with a serif "Trends" heading, the line *"These charts have their own ranges — they don't follow the day above."*, then `WeightTrendView`, `DeficitView`, `DietChart`, `WorkoutHeatmap` in that order, each keeping its own window toggles.

The `MealDatePicker` component and its import are deleted; the date control now exists only in the header.

### 3.4 Capture context

Add an optional `dateLabel?: string` to `FitnessCaptureBox`. When provided, render `Saving to <b>{dateLabel}</b>` to the left of the submit button. When omitted, render nothing, so existing tests and other call sites are unaffected. On a past day the same text appears, making a retro-log intentional.

## 4. API / data / migration

### 4.1 New read endpoint

`GET /api/fitness/days?from=YYYY-MM-DD&to=YYYY-MM-DD`

- Auth-scoped by `current_user.id`.
- Returns `{"days": ["2026-09-16", "2026-09-18", ...]}`, ascending, unique — every date in `[from, to]` with at least one confirmed `NutritionLog`, `PhysicalFitnessLog`, or `WeightLog`.
- `from`/`to` are required ISO dates bound to `Query(alias="from")` / `Query(alias="to")` (`from` is a Python keyword).
- Validation: `422` when `from > to` or the span exceeds 366 days (`to - from <= 366`).

No schema change, no migration, no writes, no new effects. The service function `list_days_with_data(db, user_id, start, end)` lives in a new `backend/app/domains/fitness/days.py`.

### 4.2 Frontend additions

- `frontend/src/api/fitness.ts`: `getFitnessDays(from, to)`.
- `frontend/src/types/fitness.ts`: `FitnessDaysResponse { days: string[] }`.
- `frontend/src/hooks/useFitnessDays.ts`: `useQuery({ queryKey: ["fitness","days",from,to], staleTime: 30_000 })`.
- `frontend/src/lib/dates.ts`: `formatDayHeading(selected, today)` → `"Today · Sunday, Sep 20"` / `"Tuesday, Sep 16 · 4 days ago"`, and a `mondayOf(iso)` helper used to seed the initial visible week.
- `frontend/src/components/FitnessDayHeader.tsx`.
- Optional prop on `DateStrip` and `FitnessCaptureBox`; `headerControl` on `DayWorkoutsList` is **not** needed — existing headings already carry the date.

## 5. Validation and error handling

- The days endpoint returns `{"days": []}` (not an error) for a range with no data; the strip simply shows no dots.
- If the days query errors or is loading, `FitnessDayHeader` renders the strip with an empty `entryDates` set — navigation still works, dots appear when the query resolves.
- Invalid or future `?date=` values keep clamping to today, exactly as `Fitness.tsx:40-43` does now.
- The capture context label is purely presentational; a failure to load the dashboard does not block capture.

## 6. Non-goals

- Changing `GET /fitness/dashboard` or `GET /fitness/meals` contracts.
- Changing chart windows or their toggles; the charts keep their own ranges.
- Backfilling or altering existing meal/workout/weight data.
- Unifying Mental's "Day" input or refactoring `DateStrip`/`JournalCalendar` into one shared calendar in this change (noted as a follow-up).
- Tabs, routing changes, or a new navigation shell.

## 7. Acceptance criteria

1. The Physical page shows the selected day in a header at the top; no date control appears anywhere else on the page.
2. Changing the day in the header updates the stat row, steps, workouts and meals together; the trends charts do not change.
3. The week strip shows a dot for each day in view with logged meals, workouts, or weight.
4. Keyboard ←/→ moves between days; the header offers "Back to today" only when off today.
5. The capture box states the date it will save to.
6. The trends charts are inside a visually distinct band that states they do not follow the selected day.
7. `GET /api/fitness/days` returns only the user's own dates and validates the range.
8. `MealDatePicker` is removed and no longer referenced.
9. All existing Physical tests pass (with the date-selection test migrated to the strip); `ruff` and `npm run lint` are clean.

## 8. Consequences and risks

- **Test migration.** `frontend/src/__tests__/pages/Fitness.test.tsx` drives date changes through the "Pick meal date" input; those assertions move to the strip's `date-<iso>` buttons.
- **One extra request per visible week.** `useFitnessDays` refetches only when the visible week changes, keyed by `[from, to]`.
- **`DateStrip` gains a callback.** Optional and additive; the Planner is unaffected.
- **Scope of "data".** Including skipped meals as "data" intentionally matches the "tracked" notion used elsewhere (e.g. deficit math treats skips as tracked main meals). Documented in the service.
