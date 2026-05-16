# Calorie chart redesign — Fitness page

**Date:** 2026-05-16
**Status:** Design
**Owner:** Aasish
**Visual reference:** Paper file `Jarvis`, artboard `15 · Fitness · Calorie chart` (also see `docs/superpowers/mockups/2026-05-16-kcal-chart-mockup.html` for an HTML rendering of the same design).

## 1 · Problem

The current `KcalChart` (`frontend/src/components/KcalChart.tsx`) overlays three signals on one SVG with no labels, axes, legend, or tooltip:

1. Daily kcal eaten (gray bars)
2. Daily kcal target (dashed gold line)
3. Cumulative deficit (thin gold path) — drawn against a **second, hidden y-axis** so its visual height has no honest relationship to the bars

Result: a user with no prior context can't tell what the bars mean, what "good" looks like, or what the gold line tracks. Reported feedback: *"I don't understand what the calorie graph is trying to say."*

## 2 · Goals

- A user looking at the chart for the first time understands at a glance:
  - what the bars are (daily intake)
  - what the dashed line is (daily target / ceiling)
  - which direction is "good" (under target)
  - how this week is going overall (one summary number)
- Stay within the existing Tailwind v4 `@theme` tokens and the visual register of `WeightChart` and `WorkoutHeatmap`. No new colors, no new typefaces.

## 3 · Non-goals

- No bar-level tooltips or hover interactions in this iteration. (Considered, deferred.)
- No color-coding of bars (under vs over target). Stays single neutral color, matching `WeightChart`'s aesthetic restraint.
- No export of the running deficit to other domains.

## 4 · Design

### 4.1 · Layout

A single section on the Fitness page in this top-down order:

1. **Eyebrow** — `CALORIES`, uppercase, `text-xs tracking-wide text-text-dim`. Same as today and as `WeightChart`.
2. **Window toggle** — `7d · 30d · 90d` on the right of the eyebrow row. Same component-shape and styling as `WeightChart`. Default `7d`.
3. **Title** — `Eaten vs target this week`. Fraunces 22px / 500 / `text-text-primary`. Title swaps based on selected window: `… this week` (7d), `… last 30 days` (30d), `… last 90 days` (90d).
4. **Caption** — italic Fraunces 14px / `text-text-muted`. Format:
   `<status> · ≈ <fat> kg of fat <saved|gained>` where `<status>` is one of:
   - `Under target by N kcal` (running cumulative deficit > 0)
   - `Over target by N kcal` (running cumulative deficit < 0)
   - `On target` (within ±100 kcal cumulative)
   The status fragment is `text-text-secondary` (slightly darker) and not italic, to anchor the line.
   When `< 50%` of the days in the window have intake logged, append a muted `· some days missing` clause and use the *measured* deficit (do not impute). The `≈ kg of fat` clause is omitted when `|deficit| < 1000 kcal` (signal too small to round meaningfully).
5. **Chart** — the SVG (see 4.2).
6. **Legend** — under the chart: `■ eaten`, `╌ daily target (ceiling)`, `□ no log`. Inter 11px / `text-text-muted`.

### 4.2 · Chart SVG

- Plot area with **labeled left y-axis**: ticks at `0`, `target × 0.33`, `target × 0.67`, `target`, `target × 1.24` (so the highest tick lives ~25% above target — matches today's max heuristic but with named ticks so a user can read magnitudes).
- Faint horizontal gridlines at each y-tick, `border-subtle` (`#f0ebe2`).
- One bar per day in the window, single `text-secondary` fill, `rounded-sm` (2px), bar-width = `(plotWidth / N) × 0.55`.
- Days with **no logged intake** render as a short empty-state bar (height = `0.1 × plotHeight`) filled `bg-chip` with a `border-default` dashed outline, so the missing day is *visible* rather than collapsed.
- **Dashed target line** in `accent-gold`, full-width, with an inline label `target · 2,100` left-aligned just above the line.
- **No second y-axis. No cumulative-deficit line.** That signal lives entirely in the caption.
- X-axis: short day labels (Mon/Tue/…) for `7d`. For `30d` and `90d`, render every Nth label so the axis stays legible (e.g. weekly ticks for `30d`, monthly ticks for `90d`).

### 4.3 · Empty state

When the window has zero confirmed meals across all days, render only the header (eyebrow + window toggle + title) followed by italic Fraunces caption: *"Calories show up here once you log a meal."* — same register as today's empty caption.

## 5 · Data and code changes

### 5.1 · Backend (`backend/app/domains/fitness/charts.py`)

`kcal_chart` already returns `points[]` with `kcal`, `target`, `deficit_day`, `deficit_cum`. The frontend will compute the caption from these existing fields — **no backend schema change**. The cumulative deficit at the last point of the window is the running total the caption needs.

Optional: the same response is also consumed by the frontend's caption logic. To keep the per-point response lean and avoid recomputing on the client, we *could* add a top-level `summary` block: `{ deficit_kcal: number, days_logged: number, days_total: number }`. **Decision: skip the new field.** Frontend already iterates `points`; computing the summary client-side is cheap and avoids a backend roundtrip just for derived data.

### 5.2 · Frontend (`frontend/src/components/KcalChart.tsx`)

Rewrite the component (small file, ~95 lines today). Structure:

```
KcalChart
├── Header (eyebrow, window toggle)         // unchanged styling
├── Title (Fraunces, window-aware text)     // new
├── Caption (computed from points)          // new
├── Chart SVG                               // simplified (no deficit path, no second axis)
│   ├── Y-axis ticks + labels               // new
│   ├── Gridlines                           // new
│   ├── Target line + inline label          // refined
│   ├── Bars                                // unchanged data, refined missing-day style
│   └── X-axis ticks                        // new
└── Legend                                  // new
```

Caption logic (pure function, unit-testable):
```ts
function buildCaption(points: KcalPoint[]): {
  status: "under" | "over" | "on";
  deficitKcal: number;
  fatKg: number | null;       // null when |deficit| < 1000
  someDaysMissing: boolean;
}
```
- `deficitKcal = points.at(-1)?.deficit_cum ?? 0`
- `fatKg = |deficitKcal| >= 1000 ? round1(deficitKcal / 7700) : null` (7,700 kcal ≈ 1 kg of body fat — well-known approximation; a comment in code links to the source)
- `someDaysMissing = points.filter(p => p.kcal > 0).length / points.length < 0.5`
- `status` = `"on"` when `|deficitKcal| < 100`, else `"under"` when positive, `"over"` when negative

### 5.3 · Tests (`frontend/src/__tests__/components/KcalChart.test.tsx`)

Existing test asserts bars/target-line/deficit-cum testids and missing-day rendering. Update:

- **Remove** the `kcal-deficit-cum` assertion (signal is gone).
- **Keep** `kcal-bars`, `kcal-target-line`, `data-missing` assertions.
- **Add**: title text `Eaten vs target this week` for the default `7d` window.
- **Add**: caption text `Under target by 2,300 kcal` when fixture has cumulative deficit ≈ 2300.
- **Add**: caption text `On target` when fixture has cumulative deficit within ±100.
- **Add**: caption text `Over target by 500 kcal` when fixture has cumulative deficit ≈ -500.
- **Add**: caption appends `some days missing` when fewer than half the points have `kcal > 0`.
- **Add**: empty-state caption `Calories show up here once you log a meal.` when `points` is empty.
- Pure-function unit tests for `buildCaption` covering each branch.

## 6 · Acceptance criteria

A user opening `/fitness` sees a chart where, **without hovering or reading docs**:
- They can name what the dark bars represent (daily kcal eaten).
- They can name what the dashed gold line represents (daily target).
- They can read off the y-axis approximately how many kcal a given bar is.
- They can state, in plain language, how the week is going (under or over target, by roughly how much).
- The visual restraint matches `WeightChart` and `WorkoutHeatmap` on the same page.

## 7 · Out of scope / deferred

- **Bar-level tooltips** — useful but the static chart now answers the main "what does this say?" question. Add later if users still ask "what was Wednesday?".
- **Color-coding bars under vs over** — explored in mockup as Option B; the user chose neutral (Option A). Revisit if the chart needs to telegraph "good day vs bad day" without reading the line.
- **Per-window summary in copy** — current caption uses "this week" for any window length. If `30d`/`90d` users find it odd, parameterize.
- **Cumulative-deficit visualization** — the line itself is gone; only the running total remains in the caption. If we ever want trajectory back, add it as a separate small sub-chart, not as a second y-axis on this chart.

## 8 · Self-review

- **Placeholders:** none.
- **Internal consistency:** caption logic, test list, and chart structure all reference the same `KcalPoint` fields and `deficit_cum` semantics from `charts.py`.
- **Scope:** one component, no schema changes, ~6 new test cases. Single-PR shaped.
- **Ambiguity:** the `<saved|gained>` choice in the caption is explicit; the `< 1000 kcal` threshold for the `kg of fat` clause is explicit; `< 50%` threshold for the missing-data clause is explicit.
