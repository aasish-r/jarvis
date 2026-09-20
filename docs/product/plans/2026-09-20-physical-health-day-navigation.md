# Physical — Day Navigation & Page Structure — Plan

> Date: 2026-09-20
> Spec: `docs/product/specs/2026-09-20-physical-health-day-navigation-design.md`
> Mockup: `docs/product/mockups/2026-09-20-physical-health-day-navigation-mockup.html`
> Branch: `feat/physical-day-navigation`

## Goal

Give `/fitness` one day-scoped header (reusing `DateStrip`), group the day blocks under it, move the range charts into a labelled Trends band, add a small `GET /fitness/days` read for the strip's data dots, and remove the buried `MealDatePicker`.

## Dependencies

- Backend: `PhysicalFitnessLog`, `NutritionLog`, `WeightLog` models; existing `get_current_user` and `get_db` dependencies; `date_type.today()` used by the other fitness routes.
- Frontend: `DateStrip` (`frontend/src/components/DateStrip.tsx`), `FitnessHeader`, `useFitnessDashboard`, `useMealsByDate` (all already present).
- No migration, no new Python/JS dependency.

## Commit 1 — backend: `GET /api/fitness/days`

**Files**

- `backend/app/domains/fitness/days.py` (new)
  - `async def list_days_with_data(db, user_id, start, end) -> list[str]`
  - One query each over `NutritionLog`, `PhysicalFitnessLog`, `WeightLog`, each filtered `user_id == user_id`, `status == "confirmed"`, `date >= start`, `date <= end`; select the `date` column only.
  - Union the three date sets, clamp to `[start, end]`, return sorted ISO strings.
- `backend/app/domains/fitness/router.py`
  - Add `@router.get("/days")`:
    ```python
    async def days_route(
        from_: date_type = Query(..., alias="from"),
        to: date_type = Query(...),
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
    ```
  - `422` when `from_ > to` or `(to - from_).days > 366`.
  - Return `{"days": await list_days_with_data(db, current_user.id, from_, to)}`.
  - Read-only: no `emit_effect`, no commit.
- `backend/tests/domains/test_fitness_days.py` (new)
  - Register a user via `/api/auth/register`; seed confirmed rows into `db` (reuse the `sample_user`/`db` fixtures in `backend/tests/conftest.py`, as `test_fitness_charts.py` does).
  - Cases: empty range → `{"days": []}`; meal-only day; workout-only day; weight-only day; a day with all three → one entry; rows outside `[from, to]` excluded; another user's rows excluded; a `pending_review` row excluded; skip log counts as data; `from > to` → 422; span > 366 days → 422; unauthenticated → 401.

**Verify**

```bash
cd backend && uv run pytest tests/domains/test_fitness_days.py -q
cd backend && uv run pytest tests/domains -q
cd backend && uv run ruff check . && uv run ruff format .
```

## Commit 2 — frontend data layer + `DateStrip` callback

**Files**

- `frontend/src/types/fitness.ts`: add `export interface FitnessDaysResponse { days: string[] }`.
- `frontend/src/api/fitness.ts`: `getFitnessDays(from, to)` → `GET /fitness/days` with `params: { from, to }`.
- `frontend/src/hooks/useFitnessDays.ts` (new): `useQuery`, key `["fitness","days",from,to]`, `staleTime: 30_000`.
- `frontend/src/lib/dates.ts`: add `mondayOf(iso: string): string` and `formatDayHeading(selected: string, today: string): string`. `formatDayHeading` returns `"Today · Sunday, Sep 20"`, `"Yesterday · Saturday, Sep 19"`, or `"Tuesday, Sep 16 · 4 days ago"` (falling back to the plain date beyond ~6 days).
- `frontend/src/components/DateStrip.tsx`: add optional `onVisibleWeekChange?: (weekStartIso: string) => void`; call it from a `useEffect` keyed on `weekCenter` (and on mount). No other behaviour changes; the Planner passes nothing.
- Tests:
  - `frontend/src/__tests__/hooks/useFitnessDays.test.tsx` (new): mocked axios response; asserts the request params and that `["fitness","days",from,to]` changes trigger a refetch.
  - `frontend/src/__tests__/lib/dates.test.ts` (new): `mondayOf` on a Monday/Sunday; `formatDayHeading` for today/yesterday/4-days-ago/older.
  - `frontend/src/__tests__/DateStrip.test.tsx` (exists — extend): `onVisibleWeekChange` fires with the visible Monday on mount and after the outer ←/→ week arrows.

**Verify**

```bash
cd frontend && npm run test -- --run src/__tests__/hooks/useFitnessDays.test.tsx src/__tests__/lib/dates.test.ts src/__tests__/DateStrip.test.tsx
cd frontend && npm run lint
```

## Commit 3 — page recomposition

**Files**

- `frontend/src/components/FitnessDayHeader.tsx` (new)
  - Props: `selectedDate`, `today`, `onSelectDate`, `entryDates: Set<string>`, `onVisibleWeekChange`, `digest?: string | null`.
  - Renders a sticky (`sticky top-0 z-10 bg-bg-page border-b border-border-subtle`), reusing `FitnessHeader` for the "Physical" title, then `<DateStrip entryDates selectedDate onSelect={onSelectDate} allNavigable onVisibleWeekChange />`, then the day line (`formatDayHeading` + digest).
- `frontend/src/components/FitnessCaptureBox.tsx`: add optional `dateLabel?: string`; render `Saving to <b>{dateLabel}</b>` beside the submit button when set.
- `frontend/src/pages/Fitness.tsx`:
  - Import `FitnessDayHeader`, `useFitnessDays`, `DayWorkoutsList`, `WorkoutHeatmap` (already), `ViewComponentHost` (already); remove `MealDatePicker`.
  - Track `weekStart` state (seed `mondayOf(selectedDate)`), feed `useFitnessDays(weekStart, addDays(weekStart, 6))`, build `entryDates`.
  - Render `FitnessDayHeader` first (after the profile banner), then capture + pending + stats + steps + workouts + meals, then a Trends band (`bg-bg-rail border-y border-border-subtle`) containing the weight trend, deficit, diet and movement sections under a serif "Trends" heading and the "own ranges" line.
  - Pass `dateLabel={formatShort(selectedDate)}` (e.g. `"Sun, Sep 20"`) to the capture box.
  - `DayMealsList` no longer receives `headerControl` (the picker is gone); its existing heading carries the date.
- Delete `frontend/src/components/MealDatePicker.tsx`.
- `frontend/src/__tests__/pages/Fitness.test.tsx`: replace the "Pick meal date" interaction with a click on `[data-testid="date-<iso>"]`; keep asserting `getDashboard(iso)` and capture submission to the selected date. Add a case asserting the Trends band is present and the day controls do not affect chart requests.
- `frontend/src/__tests__/components/FitnessDayHeader.test.tsx` (new): renders the title, day line, and a dot for a day in `entryDates`; "Back to today" appears only when off today.

**Verify**

```bash
cd frontend && npm run lint
cd frontend && npm run test -- --run src/__tests__/pages/Fitness.test.tsx src/__tests__/components/FitnessDayHeader.test.tsx src/__tests__/components/DayWorkoutsList.test.tsx src/__tests__/components/DayMealsList.test.tsx
cd frontend && npm run build
```

## Browser checks

Use the local-browser-testing skill (start at `/login` with the test credentials in `.env.test.local`; use `localhost:5173` if `127.0.0.1:5173` does not bind).

1. `/fitness` today: header shows "Today · …", stats/workouts/meals match today, dots render for logged days.
2. Click a previous day with data: stats, steps, workouts and meals all change together; the trends charts do not; the day line reads the relative label.
3. Keyboard ←/→ move the selection; the outer arrows move the week; "Back to today" returns and clears `?date=`.
4. Navigate to a week with no data: strip navigates, no dots, blocks show quiet empty states.
5. Capture on a past day: the button row reads "Saving to <that day>" and the entry lands on that date.
6. Adjacent route `/mental-health`: unchanged. `/planner`: week strip still behaves (regression check for the new `DateStrip` prop).
7. Desktop and mobile widths (the strip should not overflow at 375px).

## Rollback

Each commit is independently revertable. Reverting commit 3 restores the previous page (drops the header and Trends band, re-adds `MealDatePicker` if that file is restored). Commit 1 adds only a read endpoint, safe to leave deployed.
