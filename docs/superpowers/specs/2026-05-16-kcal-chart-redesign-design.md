# Calorie chart redesign — Diet + Deficit two-chart layout

**Date:** 2026-05-16 (revised same day)
**Status:** Design — committed direction
**Owner:** Aasish
**Visual reference:** Paper file `Jarvis`, artboard **17 · Fitness · Diet + Deficit (committed)**. Earlier exploratory artboards (15, 16) are kept on canvas for context but not the build target.

## 1 · Problem

The current `KcalChart` (`frontend/src/components/KcalChart.tsx`) overlays three signals on one SVG with no labels, axes, legend, or tooltip: daily kcal eaten (bars), daily kcal target (dashed gold line), and cumulative deficit (thin gold path on a hidden second y-axis). A user reading it for the first time can't tell what the bars mean, what "good" looks like, or what the gold line tracks.

A second, deeper problem surfaced during design: the daily target was computed as `BMR × activity_multiplier` (`activity_level` from the user profile, e.g. `moderate = 1.55`). The activity multiplier *already* accounts for typical exercise frequency. So if we ever add logged-workout calories on top of that target, we'd be double-counting. We want to show workout impact on the chart — so the target itself has to change.

## 2 · Goals

- A user looking at the page for the first time understands at a glance:
  - what they ate vs their target (a *food* question)
  - how much fat-burn progress they banked, and from which lever (food vs movement)
- The two questions live in **two separate charts**, stacked, so neither chart has to multiplex meanings.
- The math is honest: workout calories are not credited against eating budget; they show up only where they belong (deficit accounting).
- Stay within the existing Tailwind v4 `@theme` tokens. No new typefaces.

## 3 · Non-goals

- No bar-level tooltips or hover interactions in v1.
- No steps domain. The fitness backend has no `step_count` model today; introducing one is a separate project. Spec is shaped to add it later as a third deficit-source segment without rework.
- No backwards-compat for the cumulative-deficit line on the diet chart — it's gone.
- No HealthKit/Google Fit integration. Workout kcal come from `PhysicalFitnessLog.calories_burned`, which is already populated by the existing AI workout-calorie estimator (`backend/app/ai/workout_calories.py`).

## 4 · Energy model change

### 4.1 · BMR + NEAT baseline

Switch `daily_kcal_target` (`backend/app/ai/tdee.py`) from TDEE-based (`BMR × activity_multiplier − pace_delta`) to **BMR + NEAT baseline** (`BMR × 1.2 − pace_delta`).

- `1.2` is the conventional sedentary multiplier — covers non-exercise activity thermogenesis (NEAT) but no logged workouts.
- The pace_delta logic (`KCAL_PER_KG_FAT * 0.5 / 7` ≈ 550 kcal/day for goal-weight loss) is unchanged.
- `activity_level` is removed in this same task. See §8.4 for the cleanup checklist.

### 4.2 · Earned-kcal source

Per-day workout kcal are summed from `PhysicalFitnessLog.calories_burned` for confirmed entries on that date. The field is already populated by the workout-calorie estimator that landed in commit `1e1f86c` and `12c04b2`.

### 4.3 · Per-day deficit formula

For day `d`:
```
diet_savings(d)    = max(0, target − eaten)        # eating under target
diet_surplus(d)    = max(0, eaten − target)        # eating over target
workout_burn(d)    = sum(calories_burned)          # all confirmed workouts that day
net_deficit(d)     = (target − eaten) + workout_burn(d)
                   = diet_savings − diet_surplus + workout_burn
```

The deficit chart visualizes this per day:
- When `net_deficit > 0`: stacked bar above zero. Lower segment = `diet_savings`, upper segment = `workout_burn`. (When `eaten > target` but workouts more than cover it, the diet_savings segment is 0 and the workout_burn segment is `workout_burn − diet_surplus`.)
- When `net_deficit < 0`: single red bar below zero, magnitude = `|net_deficit|`. Surplus exceeded any workout offset.
- When `eaten = 0` (no log): missing-day treatment, not zero. Per §6.2.

### 4.4 · Migration impact

Existing users will see their target drop overnight by 200–550 kcal (`activity_multiplier` was 1.375–1.9, dropping to 1.2). This is *intentional* — their old target was overestimated by the activity bonus that's now an explicit chart line. Communicate via a one-time banner on the Fitness page (§6.4).

## 5 · Layout

The Fitness page replaces the single `KcalChart` section with two stacked sections. Sibling charts (`WeightChart`, `WorkoutHeatmap`) remain unchanged.

```
Fitness page
├── … existing header / capture box / pending suggestions
├── FitnessStatRow                    (unchanged)
├── WeightChart                       (unchanged)
├── DietChart                         (was KcalChart, now simplified)
├── DeficitChart                      (NEW)
├── WorkoutHeatmap                    (unchanged)
└── DayMealsList                      (unchanged)
```

## 6 · Diet chart

### 6.1 · Composition

Top-down per the artboard:

1. **Eyebrow** — `DIET`, uppercase, `text-xs tracking-wide text-text-dim`. (Renamed from `CALORIES` because both new charts are about calories.)
2. **Window toggle** — `7d · 30d · 90d` on the right. Same as `WeightChart`. Default `7d`.
3. **Title** — `Eaten vs target this week` (and the 30d/90d variants). Fraunces 22px / 500 / `text-text-primary`.
4. **Caption** — italic Fraunces 14px / `text-text-muted`. Format: `Ate <N> kcal under target across the week` or `Ate <N> kcal over target across the week`. If any single day in the window crossed the target, append `(Wed went over by 250)` style aside in `text-text-dim` showing the worst-offending day.
5. **Chart SVG** — bars vs target line. No workout overlay.
6. **(No legend.)** The chart is simple enough that legend lives in the title's "vs target" phrase; the dashed line has an inline label `target · 1,800` next to it.

### 6.2 · Chart SVG specifics

- Y-axis ticks at `0`, `target × 0.33`, `target × 0.67`, `target`, `target × 1.34` so the highest tick has headroom for surplus days. Faint horizontal gridlines at each tick (`border-subtle`).
- One bar per day, single `text-secondary` fill, `rounded-sm` (2px), bar-width = `(plotWidth / N) × 0.55`.
- **Missing-day bars** (no logged meals): height = `0.1 × plotHeight`, fill `bg-chip` with `border-default` dashed outline. Visible but muted.
- Dashed target line in `accent-gold`. Inline label `target · 1,800` left-aligned, with a `bg-page` background pad so it doesn't collide with bars.
- X-axis day labels (Mon/Tue/…) for `7d`. For `30d`: every-3rd label. For `90d`: every-7th. Saturday's label dims to `text-text-disabled` when that day has no log (mockup convention).

### 6.3 · Empty state

When zero confirmed meals exist anywhere in the window: render the header (eyebrow + window toggle + title) followed by italic Fraunces caption *"Calories show up here once you log a meal."* — same register as today's empty caption.

### 6.4 · One-time migration banner

Above the diet chart, render a dismissible banner once for every existing user whose `activity_level` was set:

> **Your daily target moved.** We now calculate a leaner target based on your resting metabolism, and credit your workouts separately in the Deficit chart below. Old target was 2,400. New target is 1,800.

Implementation: persist `kcal_model_acknowledged: bool = false` on `users` (or use `user_preferences` if such a table exists; check at implementation). Set true on dismiss. Old/new target numbers come from a one-shot calculation: `(BMR × old_activity_multiplier)` vs `(BMR × 1.2)`.

## 7 · Deficit chart

### 7.1 · Composition

1. **Eyebrow** — `DEFICIT`.
2. **Window toggle** — `7d · 30d · 90d`. Independent of the diet-chart toggle (decision: independent windows let users zoom into one signal without affecting the other).
3. **Title** — `Deficit this week` (etc.).
4. **Hero number** — large Fraunces 28px/600, e.g. `1,210`, followed inline by italic Fraunces 14px `kcal saved · ≈ 0.16 kg of fat`. Sums `net_deficit(d)` across the window.
5. **Source breakdown** — Inter 12px row of two chips: `■ <N> from eating less` (dark swatch) and `■ <N> from workouts` (gold swatch). Numbers are window-totals: `sum(diet_savings − diet_surplus)` and `sum(workout_burn)`.
6. **Chart SVG** — stacked bars per day, zero baseline, surplus days below zero.

### 7.2 · Chart SVG specifics

- Y-axis: zero baseline in the middle of the plot. Ticks at `+ymax`, `+ymax/2`, `0`, `−ymax_below`. `ymax = max over window(diet_savings + workout_burn)`. `ymax_below = max over window(|net_deficit| when net < 0)`. Pick a reasonable lower minimum (e.g. clamp `ymax_below >= 200`) so very-small surplus days still show a visible red sliver.
- **Above-zero bars** are stacked, two segments:
  - Bottom segment (closer to baseline): `diet_savings` clamped to `max(0, target − eaten)`. Fill `text-secondary`.
  - Top segment: `workout_burn`, but only the part not already eaten away by surplus. Concretely: `effective_workout = max(0, workout_burn − diet_surplus)`. Fill `accent-gold`.
  - When `diet_surplus > 0` but `workout_burn > diet_surplus`: above-zero bar shows ONLY the gold segment (workout overcame the surplus). The diet_savings segment is 0.
- **Below-zero bars** appear when `diet_surplus > workout_burn`: single red bar, fill `accent-red @ 0.85`, height proportional to `diet_surplus − workout_burn`.
- **Missing-day bars** (no meal AND no workout): same dashed `bg-chip` chip as the diet chart, height ~16px, sitting on the zero baseline.
- Zero baseline: 1px solid `text-secondary`, full width.
- X-axis: same day labels as diet chart. The label of any below-zero day renders in `accent-red` to telegraph the surplus.

### 7.3 · NEAT bonus on workout segment

Per §4 question 2: each day's workout-burn includes a small NEAT bonus on top of logged workouts. Concretely:

```
workout_burn(d) = sum(calories_burned for confirmed workouts on d)
                + neat_bonus(d)
```

Where `neat_bonus(d)` is a fixed `100 kcal` for any day the user logged at least one input source (meal, workout, weight, anything). 0 if the day is entirely empty. Rationale: 100 kcal ≈ 30 minutes of incidental movement, which is conservative for someone alive and active enough to log into the app. We surface this in the source-breakdown caption as `<N> from workouts (incl. ~100/day movement)` rather than hiding it.

This is conservative on purpose — over-claiming NEAT was a known failure mode for fitness apps in the 2010s.

### 7.4 · Empty state

When the window has zero confirmed meals AND zero confirmed workouts: render only the header + title + italic caption *"Your deficit shows up here once you start logging meals or workouts."* Hero number and chart hidden.

## 8 · Backend changes

### 8.1 · `backend/app/ai/tdee.py`

```python
NEAT_MULTIPLIER = 1.2  # was: ACTIVITY_MULTIPLIERS[activity_level]

def daily_kcal_target(*, sex, height_cm, current_weight_kg, birth_year, today, goal_weight_kg, **_):
    if not (sex and height_cm and current_weight_kg and birth_year):
        return None
    age_years = today.year - birth_year
    base = bmr_mifflin_st_jeor(current_weight_kg, height_cm, age_years, sex) * NEAT_MULTIPLIER
    if goal_weight_kg is None or abs(goal_weight_kg - current_weight_kg) < 0.1:
        return base
    daily_delta = DEFAULT_PACE_KG_PER_WEEK * KCAL_PER_KG_FAT / 7
    return base - daily_delta if goal_weight_kg < current_weight_kg else base + daily_delta
```

`activity_level` parameter is removed from the call site. Callers need to drop the argument; this is a small grep-and-edit.

### 8.2 · `backend/app/domains/fitness/charts.py`

`kcal_chart` already returns `points[]` with `kcal`, `target`, `deficit_day`, `deficit_cum`. Add to each point: `workout_burn` (sum of `PhysicalFitnessLog.calories_burned` for that user/date with `status="confirmed"`).

Then add a sibling endpoint `deficit_chart(window)` that returns:

```python
{
  "window": "7d",
  "summary": {
    "total_kcal": int,                    # sum of net_deficit
    "fat_kg": float | None,               # ≈ total_kcal / 7700, None if abs<1000
    "from_diet": int,                     # sum(diet_savings - diet_surplus)
    "from_workouts": int,                 # sum(workout_burn)
  },
  "points": [
    {
      "date": "YYYY-MM-DD",
      "diet_savings": int,                # 0 if surplus
      "diet_surplus": int,                # 0 if savings
      "workout_burn": int,                # incl NEAT bonus
      "net_deficit": int,                 # signed
      "is_empty_day": bool,
    },
    …
  ]
}
```

### 8.3 · Banner state

Add column `kcal_model_acknowledged: bool = false` to `users` table via Alembic migration. Set true via new endpoint `POST /users/me/dismiss-kcal-banner`. Scope creep risk acknowledged — but this banner is a one-time event and dropping it would surprise users.

### 8.4 · `activity_level` removal

The column is no longer used in any calculation. Remove it everywhere in this task:

| File | Change |
|------|--------|
| `backend/app/domains/profiles/models.py:16` | Drop the `activity_level` column. |
| `backend/app/domains/profiles/schemas.py:9,22` | Remove from `ProfileResponse` and `ProfileUpdate`. |
| `backend/app/domains/profiles/service.py:11` | Drop from `REQUIRED_FOR_COMPLETE`. (One profile field fewer for "is_complete" gating — verify no UI depends on it.) |
| `backend/app/domains/profiles/router.py:19` | Drop from response builder. |
| `backend/app/domains/fitness/charts.py:86` | Stop passing it into `daily_kcal_target`. |
| `backend/app/domains/fitness/dashboard.py:74` | Same. |
| `backend/app/ai/tdee.py` | Drop `ACTIVITY_MULTIPLIERS` constant, `activity_level` parameter from `tdee()` and `daily_kcal_target()`, and the `tdee()` function itself if no remaining caller. |
| `backend/alembic/versions/<new>.py` | New migration that **drops** the column. SQLite doesn't support `ALTER TABLE DROP COLUMN` cleanly pre-3.35; use the `batch_alter_table` pattern alembic ships, which already exists in earlier Jarvis migrations. |
| `backend/tests/ai/test_tdee.py:42,56,70` | Drop `activity_level=...` kwargs. |
| `backend/tests/domains/test_user_profiles.py:28,55,78` | Drop the field from request/response fixtures. |
| `backend/tests/domains/test_fitness_dashboard.py:41` | Same. |
| `backend/tests/domains/test_models_smoke.py:29` | Drop kwarg from `Profile(...)` instantiation. |
| `frontend/src/types/api.ts:384` | Remove `activity_level: ActivityLevel \| null;` and the `ActivityLevel` type itself if no other reference. |
| `frontend/src/__tests__/pages/Fitness.test.tsx:24` | Drop from mock profile. |
| `frontend/src/__tests__/widgets/JarvisNotices.test.tsx:18` | Same. |
| `frontend/src/__tests__/lib/jarvisNotices.test.ts:35` | Same. |
| Profile UI / settings | Search the frontend for the activity-level form input (likely in a profile setup page) and remove the field. Verify with `grep -rn "activity_level" frontend/src/` after the type change — the type system will surface remaining usage. |

**Verification step**: after the change, `grep -rn "activity_level" backend/ frontend/src/` should return zero results except the now-historical alembic migration that originally added it.

The migration banner from §6.4 still needs to compute the **old** target for the user. Resolve this by computing the old number **inside the same migration** that drops the column, before the drop: read each user's current `activity_level`, compute `BMR × ACTIVITY_MULTIPLIERS[activity_level] − pace_delta`, store it in a new `users.kcal_target_legacy: int | null` column. The banner reads from that column. Once the user dismisses, the column is no longer read but stays as historical reference (it's a few bytes per user). Drop in a future cleanup.

## 9 · Frontend changes

### 9.1 · Component split

`frontend/src/components/KcalChart.tsx` becomes `DietChart.tsx` (renamed, behavior simplified per §6).

New: `frontend/src/components/DeficitChart.tsx` per §7.

New: `frontend/src/components/KcalModelMigrationBanner.tsx` per §6.4.

### 9.2 · API/types

`frontend/src/api/fitness.ts` adds `getDeficitSeries(window)`.
`frontend/src/types/api.ts` adds `DeficitWindow` type alias and `DeficitSeries`/`DeficitPoint` interfaces matching §8.2.
`frontend/src/hooks/` adds `useDeficitSeries.ts` mirroring `useKcalSeries.ts`.

### 9.3 · `Fitness.tsx`

Replace the single `<KcalChart />` line with `<DietChart />` and `<DeficitChart />` (banner above both, conditional on `!profile.kcal_model_acknowledged`).

## 10 · Tests

### 10.1 · Backend

`backend/tests/domains/test_fitness_charts.py` (new or extend):
- `test_daily_kcal_target_uses_neat_baseline` — for a fixture profile, target ≈ BMR × 1.2 ± pace_delta.
- `test_deficit_chart_savings_day` — point with eaten<target and a workout: above-zero stacked, `diet_savings + workout_burn ≈ net_deficit`.
- `test_deficit_chart_surplus_day_workout_partially_offsets` — eaten>target by 400, workout 200: above-zero gold-only segment of 0, below-zero red of 200.
- `test_deficit_chart_surplus_day_workout_fully_offsets` — eaten>target by 200, workout 400: above-zero gold-only of 200, no red.
- `test_deficit_chart_pure_surplus_day` — eaten>target, no workout: below-zero red equal to surplus.
- `test_deficit_chart_empty_day` — no meals, no workouts: `is_empty_day=true`.
- `test_deficit_chart_neat_bonus_only_on_active_days` — day with any input → NEAT bonus 100. Empty day → 0.
- `test_deficit_chart_summary_breakdown` — `summary.from_diet + summary.from_workouts == summary.total_kcal`.

### 10.2 · Frontend

Rewrite `frontend/src/__tests__/components/KcalChart.test.tsx` as `DietChart.test.tsx`:
- Drops the `kcal-deficit-cum` assertion (signal is gone from this chart).
- Keeps `kcal-bars`, `kcal-target-line`, `data-missing` assertions.
- Adds: title text changes by window.
- Adds: caption format for under/over/exact target cases.
- Adds: empty caption text when points are empty.

New `DeficitChart.test.tsx`:
- Renders zero baseline (testid `deficit-zero-line`).
- Renders stacked savings + workout segments above zero (testids).
- Renders surplus bar below zero with `accent-red` fill (testid + class assertion).
- Hero number matches `summary.total_kcal`.
- Source breakdown chips show `from_diet` and `from_workouts`.
- Empty state caption text when summary has no signal.

New `KcalModelMigrationBanner.test.tsx`:
- Renders when `profile.kcal_model_acknowledged === false`.
- Dismiss button calls the endpoint and hides on success.

## 11 · Acceptance criteria

A user opening `/fitness` for the first time after this ships sees:
- A migration banner explaining the new target (once, dismissible).
- A **Diet** chart that answers "did I eat under my target?" without referencing workouts at all.
- A **Deficit** chart whose hero number answers "how much fat-loss progress did I bank this week?" and whose source breakdown answers "how much came from food vs movement?"
- A surplus day shows clearly as a red bar below the zero baseline in the deficit chart.
- The diet chart is visually consistent with `WeightChart` and `WorkoutHeatmap`.

## 12 · Out of scope / deferred

- **Bar tooltips** — useful but the static charts now answer the main "what does this say?" question. Add later.
- **Steps domain** — `step_count` doesn't exist in the backend. Adding it is its own design (data model, capture pipeline, integration with deficit chart). When it lands, the gold workout-burn segment splits into `workouts` + `steps` cleanly without redesign.
- **HealthKit/Google Fit sync** — out of scope.
- **Per-day NEAT estimation** based on actual movement vs the flat 100-kcal bonus. Considered, deferred — the flat bonus is conservative and predictable; smarter estimation needs steps.

## 13 · Self-review

- **Placeholders:** none.
- **Internal consistency:** the per-day formula in §4.3 matches the segment definitions in §7.2 (above-zero gold = `max(0, workout_burn − diet_surplus)`; below-zero red = `max(0, diet_surplus − workout_burn)`). Verified by enumerating four cases — eaten under + workout, eaten under + no workout, eaten over + workout fully covers, eaten over + workout partially covers.
- **Scope:** larger than the original (added energy-model change + `activity_level` cleanup + new chart + migration banner). Single PR is feasible but big — implementation plan should sequence as: (1) energy-model switch + `activity_level` removal + tests + migration that snapshots the legacy target, (2) deficit endpoint + tests, (3) frontend components + frontend `activity_level` removal, (4) migration banner. Each is its own commit on the same branch.
- **Ambiguity:** NEAT bonus magnitude (100 kcal) and trigger ("any input source on the day") are explicit. Banner trigger (`kcal_model_acknowledged`) is explicit. Window-toggle independence between the two charts is explicit.
- **Risk:** the banner's old/new target line requires recomputing the user's old target — needs the historical `activity_level` value, which we still have in the column. If the user's `activity_level` is null, omit the comparison and just say "Your daily target now uses your resting metabolism plus everyday activity. Workouts are credited separately in the Deficit chart below."
