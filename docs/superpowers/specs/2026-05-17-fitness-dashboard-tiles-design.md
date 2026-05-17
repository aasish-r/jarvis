# Fitness Dashboard Tile Row Redesign

**Date:** 2026-05-17
**Status:** Approved (pending implementation)

## Problem

The 4-tile fitness summary row at the top of the Fitness page has two weak tiles:

- **Workout** shows `0 min · walking` when nothing is logged today, which gives no signal about effort or output.
- **Protein** shows a single number with no other macros, even though every meal already tracks carbs, fat, and fiber.

Calories also reports a *gross* deficit (`target − consumed`) that ignores logged workout burn, which understates the user's real fat-loss budget.

## Goal

Make all four tiles carry useful information at a glance, and reconcile the calories tile with the workout tile so a logged workout visibly increases the calorie budget.

## New Tile Row

```
┌──────────────┐ ┌──────────────────┐ ┌──────────────────────────┐ ┌──────────────┐
│ WEIGHT       │ │ CALORIES         │ │ MACROS                   │ │ WORKOUT      │
│ 95.2 kg      │ │ 1231 / 2324      │ │ Protein 42g  Carbs 110g  │ │ 312 kcal     │
│ +0.3 kg / 7d │ │ 1404 under (net) │ │ Fat 38g      Fiber 12g   │ │ 45 min · run │
└──────────────┘ └──────────────────┘ └──────────────────────────┘ └──────────────┘
```

The grid stays at `md:grid-cols-4` (no layout reshuffle).

## Backend Changes

File: `backend/app/domains/fitness/dashboard.py`

### `FitnessKcalStat` — roll up all macros

Today only `protein_g` is summed (line 58). Extend the same pattern to `carbs_g`, `fat_g`, `fiber_g`:

```python
protein_today = sum((m.total_protein_g or 0) for m in today_meals)
carbs_today   = sum((m.total_carbs_g   or 0) for m in today_meals)
fat_today     = sum((m.total_fat_g     or 0) for m in today_meals)
fiber_today   = sum((m.total_fiber_g   or 0) for m in today_meals)
```

Add to the `kcal` block in the response:

```python
"protein_g": round(protein_today, 1),
"carbs_g":   round(carbs_today,   1),
"fat_g":     round(fat_today,     1),
"fiber_g":   round(fiber_today,   1),
```

### `FitnessWorkoutStat` — add calorie burn

Sum `calories_burned` across today's confirmed workouts (None treated as 0):

```python
workout_burn = sum((w.calories_burned or 0) for w in today_workouts)
```

Add to the `workout` block:

```python
"calories_burned": round(workout_burn, 1),
```

### `deficit_today` — switch to **net**

Current (line 76):

```python
deficit_today = (target - consumed) if target is not None else None
```

New:

```python
deficit_today = (
    (target + workout_burn - consumed) if target is not None else None
)
```

This is the same `net_deficit` formula already used in `charts.py:163-164`. The field name stays `deficit_today` — the frontend "under/over" label keeps working unchanged; the value just now factors in workout burn.

**Other consumers of `deficit_today`:** `frontend/src/lib/jarvisNotices.ts` uses it to compose notices ("Maintenance at 2324 kcal — 1092 under today"). With the switch to net, those notices will reflect workout burn too — which is the right behavior (a notice saying "under today" should include the kcal you just ran off). No code change needed in `jarvisNotices.ts`; the meaning shifts cleanly.

The weekly cumulative (`deficit_week_cum`) is **out of scope** for this change — it stays diet-only for now. (Future work: roll workout burn into the weekly cumulative too, but that needs a per-day burn lookup over the week, which we don't currently fetch.)

## Frontend Changes

### `frontend/src/types/api.ts`

Extend the two stat interfaces:

```ts
export interface FitnessKcalStat {
  consumed: number;
  target: number | null;
  deficit_today: number | null;       // now: net (factors in workout burn)
  deficit_week_cum: number;
  deficit_week_needed: number | null;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  fiber_g: number;
}

export interface FitnessWorkoutStat {
  minutes_today: number;
  calories_burned: number;
  exercise_names: string[];
}
```

### `frontend/src/components/FitnessStatRow.tsx`

Three tile changes:

**Calories tile** — append `(net)` to the under/over subline so the change is transparent:

```tsx
{dash(kcal.deficit_today, (d) =>
  d >= 0 ? `${d} under (net)` : `${-d} over (net)`,
)}
```

**Macros tile** — replace the existing Protein tile entirely. 2×2 mini-grid using full names:

```tsx
<Card label="Macros">
  <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm text-text-primary">
    <span>Protein {kcal.protein_g}g</span>
    <span>Carbs {kcal.carbs_g}g</span>
    <span>Fat {kcal.fat_g}g</span>
    <span>Fiber {kcal.fiber_g}g</span>
  </div>
</Card>
```

Notes:
- `text-sm` instead of `text-lg` because there are 4 cells.
- No subline; the grid fills the tile body.

**Workout tile** — primary value becomes calories burned, subline shows minutes + exercise names:

```tsx
<Card label="Workout">
  <span className="text-lg text-text-primary">
    {dash(workout, (w) => `${w.calories_burned} kcal`)}
  </span>
  {workout && workout.minutes_today > 0 && (
    <span className="text-xs text-text-muted">
      {workout.minutes_today} min
      {workout.exercise_names.length > 0 &&
        ` · ${workout.exercise_names.slice(0, 2).join(", ")}`}
    </span>
  )}
</Card>
```

When no workout is logged today (`workout === null`), the primary shows `—` and there's no subline — same dash-fallback pattern as the Weight tile.

## Tests

### Backend

Update `backend/tests/domains/test_fitness_dashboard.py` (or wherever `build_dashboard` is covered):

- Assert `kcal.carbs_g`, `kcal.fat_g`, `kcal.fiber_g` are present and summed correctly across multiple meals.
- Assert `workout.calories_burned` is the sum across today's workouts.
- Assert `kcal.deficit_today` includes workout burn: with `target=2000`, `consumed=1500`, `workout_burn=300` → `deficit_today=800` (not 500).
- Assert nulls handled: meal with `total_fiber_g=None` doesn't crash the sum.

### Frontend

- Update `FitnessDashboard` fixtures to include `carbs_g`, `fat_g`, `fiber_g`, `calories_burned`.
- If `FitnessStatRow.test.tsx` exists, add cases: macros render in 2×2, workout shows `kcal` not `min`, calories subline shows `(net)`.

## Out of Scope

The following ideas surfaced during brainstorming and are **not** part of this change. Capture for later:

- **Macro targets** — no profile fields exist for protein/carbs/fat/fiber targets, so we can't show progress like calories does. Adding targets is a larger profile + TDEE change.
- **Cheat budget chip** — the dashboard already returns `cheat_budget`, but it isn't surfaced on the tile row. Could replace one of the existing tiles in a future pass.
- **Weekly deficit progress tile** — `deficit_week_cum / deficit_week_needed` is already computed and would make a useful "on track for the week" indicator.
- **Net weekly deficit** — `deficit_week_cum` stays diet-only here; rolling workout burn into the weekly cumulative needs a per-day burn aggregate that this change doesn't introduce.

## Files Touched (summary)

- `backend/app/domains/fitness/dashboard.py` — sum 3 more macros, sum workout burn, switch `deficit_today` to net
- `frontend/src/types/api.ts` — extend `FitnessKcalStat`, `FitnessWorkoutStat`
- `frontend/src/components/FitnessStatRow.tsx` — Macros tile (replace Protein), Workout tile (kcal primary), Calories subline `(net)`
- Tests on both sides + fixtures
