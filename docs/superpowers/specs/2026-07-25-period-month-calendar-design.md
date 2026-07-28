# Period month calendar design

## Scope

Replace the Period tab's one-day-at-a-time DateStrip flow with a month-at-a-glance calendar. Logging remains limited to today and past dates. This is a frontend-only change: the existing per-day period endpoints already persist flow and notes.

## Interface

- The tab shows a seven-column month grid with previous and next month controls. Next is disabled when it would show a month after the current month.
- Each past or current day is a button. Future days are visibly muted and disabled.
- Recorded bleeding days use one warm-red fill scale: spotting is the lightest and heavy is the darkest. A note is indicated with a small dot.
- Selecting a day opens a compact, anchored popover in the existing warm Jarvis card style. It contains No bleeding, four labelled intensity swatches, and a note field.
- Choosing an intensity saves the day immediately. No bleeding deletes that day's stored record. Editing a note uses the existing explicit Save note action and is only enabled for a recorded day.

## Data flow

- `PeriodTab` owns the displayed month and selected day.
- `usePeriod` queries the first through last day of the displayed month and continues to expose the existing save and remove mutations.
- The grid maps returned `BleedDay` values by ISO date. No client-side prediction or cycle tracking is introduced.
- Existing `PUT /api/health/period/{date}` and `DELETE /api/health/period/{date}` calls, validation, and period-overlap behavior are unchanged.

## Error handling and accessibility

- Failed saves retain the existing inline error message and do not claim success.
- Day buttons have an accessible date label, with flow and note status where present. Disabled future dates remain non-interactive.
- The popover can be closed without changing a record; clearing a record also clears its unsaved note draft.

## Verification

- Update the Period tab tests to cover month rendering, past/current selection, disabled future days, flow upsert/replacement, clearing, and note persistence.
- Run the relevant frontend test, `npm run lint`, and the repository-required backend Ruff checks before committing.

## Deliberate exclusions

- No menstrual-cycle prediction, bulk paint/brush interaction, backend schema changes, or changes to health-overlap calculations.
