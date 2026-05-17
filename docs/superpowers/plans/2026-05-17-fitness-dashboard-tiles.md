# Fitness Dashboard Tile Row Redesign — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the underused Workout (`0 min · walking`) and single-macro Protein tiles with a calories-burned tile and a 2×2 macros grid, and switch the calories tile's `deficit_today` to a *net* deficit so logged workouts visibly increase the budget.

**Architecture:** Backend rolls up three more macros and the workout-burn sum in `dashboard.py`, then changes `deficit_today` to subtract from `(target + workout_burn)` instead of `target` alone. Frontend types pick up four new fields, and `FitnessStatRow.tsx` swaps the Protein tile for a 2×2 macros grid (full-name labels) and replaces the Workout tile's primary value with kcal-burned.

**Tech Stack:** Python 3 / FastAPI / SQLAlchemy / pytest on the backend; React 19 / TypeScript / Vite / Tailwind / Vitest on the frontend.

**Spec:** `docs/superpowers/specs/2026-05-17-fitness-dashboard-tiles-design.md`

---

## File Structure

**Backend** — modify only:
- `backend/app/domains/fitness/dashboard.py` — sum carbs/fat/fiber, sum workout burn, switch `deficit_today` to net.
- `backend/tests/domains/test_fitness_dashboard.py` — add coverage for the new fields and the net-deficit math.

**Frontend** — modify only:
- `frontend/src/types/api.ts` — extend `FitnessKcalStat` with `carbs_g`, `fat_g`, `fiber_g`; extend `FitnessWorkoutStat` with `calories_burned`.
- `frontend/src/components/FitnessStatRow.tsx` — Macros tile (2×2 full-name labels), Workout tile (kcal primary), Calories subline `(net)`.
- `frontend/src/__tests__/components/FitnessStatRow.test.tsx` — update fixtures + assertions.
- `frontend/src/__tests__/hooks/useFitnessDashboard.test.tsx` — add new fields to fixture.
- `frontend/src/__tests__/lib/jarvisNotices.test.ts` — add new fields to fixtures (no behavior change in notices, fixture only).

No new files. No migrations.

---

## Task 1: Backend — sum carbs/fat/fiber and expose in `kcal` block

**Files:**
- Modify: `backend/app/domains/fitness/dashboard.py:58` (sums) and `:130-139` (response block)
- Test: `backend/tests/domains/test_fitness_dashboard.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_fitness_dashboard.py`:

```python
async def test_dashboard_kcal_includes_all_macros(client, auth_headers):
    # Two confirmed meals with macros; one with a None fiber to confirm graceful sum
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-15",
            "meal_type": "lunch",
            "description": "chicken rice",
            "is_cheat_meal": False,
            "total_kcal": 600,
            "total_protein_g": 40,
            "total_carbs_g": 70,
            "total_fat_g": 15,
            "total_fiber_g": 5,
        },
    )
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-15",
            "meal_type": "dinner",
            "description": "salmon salad",
            "is_cheat_meal": False,
            "total_kcal": 500,
            "total_protein_g": 35,
            "total_carbs_g": 20,
            "total_fat_g": 25,
            # total_fiber_g intentionally omitted -> None in DB
        },
    )
    # Confirm both meals so they show up in dashboard sums
    meals = (
        await client.get("/api/fitness/meals?date=2026-05-15", headers=auth_headers)
    ).json()["meals"]
    for m in meals:
        await client.post(
            f"/api/nutrition/logs/{m['id']}/confirm", headers=auth_headers
        )

    body = (
        await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    ).json()
    kcal = body["kcal"]
    assert kcal["protein_g"] == 75.0
    assert kcal["carbs_g"] == 90.0
    assert kcal["fat_g"] == 40.0
    assert kcal["fiber_g"] == 5.0  # None coerced to 0 in sum
```

> **Note on confirm flow:** if `/api/nutrition/logs/<id>/confirm` is the wrong endpoint name, adjust to whatever the existing tests use to flip a meal's `status` to `"confirmed"`. Search `backend/tests/domains/test_nutrition*.py` for the pattern actually in use.

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend && source venv/bin/activate
pytest tests/domains/test_fitness_dashboard.py::test_dashboard_kcal_includes_all_macros -v
```

Expected: FAIL with `KeyError: 'carbs_g'` (or `assert ... == 90.0` failing because the field is missing).

- [ ] **Step 3: Implement — sum the three new macros in `dashboard.py`**

In `backend/app/domains/fitness/dashboard.py`, just below the existing `protein_today` line (`58`), add three sums:

```python
protein_today = sum((m.total_protein_g or 0) for m in today_meals)
carbs_today = sum((m.total_carbs_g or 0) for m in today_meals)
fat_today = sum((m.total_fat_g or 0) for m in today_meals)
fiber_today = sum((m.total_fiber_g or 0) for m in today_meals)
```

Then in the `kcal` block in the return (currently lines `130-139`), add three new keys after `protein_g`:

```python
"kcal": {
    "consumed": round(consumed, 1),
    "target": round(target, 1) if target is not None else None,
    "deficit_today": round(deficit_today, 1) if deficit_today is not None else None,
    "deficit_week_cum": round(deficit_week_cum, 1) if target is not None else 0,
    "deficit_week_needed": (
        round(deficit_week_needed, 1) if deficit_week_needed is not None else None
    ),
    "protein_g": round(protein_today, 1),
    "carbs_g": round(carbs_today, 1),
    "fat_g": round(fat_today, 1),
    "fiber_g": round(fiber_today, 1),
},
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/domains/test_fitness_dashboard.py::test_dashboard_kcal_includes_all_macros -v
```

Expected: PASS.

- [ ] **Step 5: Run the full fitness dashboard suite to confirm no regression**

```bash
pytest tests/domains/test_fitness_dashboard.py -v
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/fitness/dashboard.py backend/tests/domains/test_fitness_dashboard.py
git commit -m "feat(fitness): roll up carbs/fat/fiber into dashboard kcal block"
```

---

## Task 2: Backend — sum `calories_burned` into `workout` block

**Files:**
- Modify: `backend/app/domains/fitness/dashboard.py:116-121` (workout_block)
- Test: `backend/tests/domains/test_fitness_dashboard.py`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_fitness_dashboard.py`:

```python
async def test_dashboard_workout_block_includes_calories_burned(
    client, auth_headers, db
):
    from datetime import date

    from app.domains.fitness.models import PhysicalFitnessLog

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 15),
            log_type="cardio",
            exercise_name="run",
            duration_minutes=30,
            calories_burned=250.0,
            status="confirmed",
        )
    )
    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 15),
            log_type="strength",
            exercise_name="push-ups",
            duration_minutes=15,
            calories_burned=None,  # missing burn must not crash sum
            status="confirmed",
        )
    )
    await db.flush()

    body = (
        await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    ).json()
    w = body["workout"]
    assert w is not None
    assert w["minutes_today"] == 45
    assert w["calories_burned"] == 250.0  # None treated as 0
    assert "run" in w["exercise_names"]
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/domains/test_fitness_dashboard.py::test_dashboard_workout_block_includes_calories_burned -v
```

Expected: FAIL with `KeyError: 'calories_burned'`.

- [ ] **Step 3: Implement — sum workout burn in `dashboard.py`**

In `backend/app/domains/fitness/dashboard.py`, replace the existing `workout_block` construction (currently lines `116-121`) with:

```python
workout_block = None
workout_burn = sum((w.calories_burned or 0) for w in today_workouts)
if today_workouts:
    workout_block = {
        "minutes_today": sum((w.duration_minutes or 0) for w in today_workouts),
        "calories_burned": round(workout_burn, 1),
        "exercise_names": [w.exercise_name for w in today_workouts if w.exercise_name],
    }
```

`workout_burn` is computed unconditionally (defaulting to 0 if no workouts) because Task 3 needs it for the net-deficit calculation, which runs whether or not a workout was logged.

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/domains/test_fitness_dashboard.py::test_dashboard_workout_block_includes_calories_burned -v
```

Expected: PASS.

- [ ] **Step 5: Run the full fitness dashboard suite**

```bash
pytest tests/domains/test_fitness_dashboard.py -v
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/fitness/dashboard.py backend/tests/domains/test_fitness_dashboard.py
git commit -m "feat(fitness): expose calories_burned in dashboard workout block"
```

---

## Task 3: Backend — switch `deficit_today` to net (target + burn − consumed)

**Files:**
- Modify: `backend/app/domains/fitness/dashboard.py:76` (deficit_today calculation)
- Test: `backend/tests/domains/test_fitness_dashboard.py`

**Reorder note:** the `workout_block` construction must run *before* `deficit_today` is computed, because we now reference `workout_burn` in that calculation. Task 2 already moved `workout_burn` out into a standalone variable. In Task 3 we move the whole workout-block computation up, just above the `target = daily_kcal_target(...)` call. The block depends only on `today_workouts`, which is fetched at line `103`, so this is safe.

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_fitness_dashboard.py`:

```python
async def test_dashboard_deficit_today_is_net_of_workout_burn(
    client, auth_headers, db
):
    from datetime import date

    from app.domains.fitness.models import PhysicalFitnessLog

    # Profile + weight so target is non-None
    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={"sex_at_birth": "male", "birth_year": 1992, "height_cm": 178.0},
    )
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 80.0, "date": "2026-05-15"},
    )

    # Confirmed meal: 1500 kcal consumed
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    from app.domains.nutrition.models import NutritionLog

    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 15),
            meal_type="lunch",
            description="big lunch",
            total_kcal=1500.0,
            status="confirmed",
        )
    )
    # Confirmed workout: 300 kcal burned
    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 15),
            log_type="cardio",
            exercise_name="run",
            duration_minutes=30,
            calories_burned=300.0,
            status="confirmed",
        )
    )
    await db.flush()

    body = (
        await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    ).json()
    target = body["kcal"]["target"]
    deficit = body["kcal"]["deficit_today"]
    # deficit_today == (target + 300) - 1500
    assert deficit == round(target + 300 - 1500, 1)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/domains/test_fitness_dashboard.py::test_dashboard_deficit_today_is_net_of_workout_burn -v
```

Expected: FAIL — current code computes `target - consumed`, ignoring burn, so the assertion fails by 300 kcal.

- [ ] **Step 3: Implement — move workout block up and switch deficit to net**

In `backend/app/domains/fitness/dashboard.py`, restructure the order so `workout_burn` is known before `deficit_today` is computed.

Move the workout-block construction (the block updated in Task 2, now at lines `116-122` after Task 2) to **right after the `today_workouts` query** (line `103-115`), and **before** the `target = daily_kcal_target(...)` call (currently around line `68`).

Concretely, the new ordering in the function body should look like (showing only the relevant slice):

```python
# weight: latest <= day; ma7 from last 7 confirmed logs
# ... (unchanged) ...

# kcal — eager-load ingredients ...
# ... (today_meals fetched, macro sums computed) ...

# workout (moved up so workout_burn is available for deficit_today below)
today_workouts = (
    (
        await db.execute(
            select(PhysicalFitnessLog).where(
                PhysicalFitnessLog.user_id == user_id,
                PhysicalFitnessLog.date == day,
                PhysicalFitnessLog.status == "confirmed",
            )
        )
    )
    .scalars()
    .all()
)
workout_block = None
workout_burn = sum((w.calories_burned or 0) for w in today_workouts)
if today_workouts:
    workout_block = {
        "minutes_today": sum((w.duration_minutes or 0) for w in today_workouts),
        "calories_burned": round(workout_burn, 1),
        "exercise_names": [w.exercise_name for w in today_workouts if w.exercise_name],
    }

# kcal target + deficits
goal_weight: float | None = None
# ... (unchanged goal_weight lookup) ...

target = daily_kcal_target(...)  # unchanged args
deficit_today = (
    (target + workout_burn - consumed) if target is not None else None
)
```

Then **delete** the original workout block at lines `103-122` (the section that no longer needs to live there).

The `deficit_week_cum` calculation (currently `target - (m.total_kcal or 0)` summed over `week_meals`) **stays diet-only** — out of scope per the spec.

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/domains/test_fitness_dashboard.py::test_dashboard_deficit_today_is_net_of_workout_burn -v
```

Expected: PASS.

- [ ] **Step 5: Run the full fitness backend suite**

```bash
pytest tests/domains/test_fitness_dashboard.py tests/test_fitness_integration.py -v
```

Expected: all tests PASS. If `test_dashboard_with_complete_profile_and_goal` or any other pre-existing test asserted a specific `deficit_today` value, update it to use the net formula.

- [ ] **Step 6: Lint**

```bash
cd .. && make lint
```

Expected: clean.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/fitness/dashboard.py backend/tests/domains/test_fitness_dashboard.py
git commit -m "feat(fitness): make deficit_today net of workout burn"
```

---

## Task 4: Frontend — extend types

**Files:**
- Modify: `frontend/src/types/api.ts:232-244` (FitnessKcalStat, FitnessWorkoutStat)

- [ ] **Step 1: Update the two interfaces**

In `frontend/src/types/api.ts`, replace the existing `FitnessKcalStat` and `FitnessWorkoutStat` interfaces with:

```ts
export interface FitnessKcalStat {
  consumed: number;
  target: number | null;
  deficit_today: number | null;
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

- [ ] **Step 2: Type-check**

```bash
cd frontend && npx tsc --noEmit
```

Expected: type errors at every existing fixture missing the new fields. That's the next task.

- [ ] **Step 3: Commit (intermediate, before fixing fixtures — optional)**

Skip this step. Continue to Task 5 in the same commit since the types and fixture updates are coupled.

---

## Task 5: Frontend — update test fixtures and `FitnessStatRow.test.tsx` assertions

**Files:**
- Modify: `frontend/src/__tests__/components/FitnessStatRow.test.tsx`
- Modify: `frontend/src/__tests__/hooks/useFitnessDashboard.test.tsx`
- Modify: `frontend/src/__tests__/lib/jarvisNotices.test.ts`

- [ ] **Step 1: Update `FitnessStatRow.test.tsx` fixture and assertions**

Replace the contents of `frontend/src/__tests__/components/FitnessStatRow.test.tsx` with:

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FitnessStatRow } from "../../components/FitnessStatRow";
import type { FitnessDashboard } from "../../types/api";

const baseKcal: FitnessDashboard["kcal"] = {
  consumed: 1840,
  target: 2100,
  deficit_today: 260,
  deficit_week_cum: 1100,
  deficit_week_needed: 3500,
  protein_g: 90,
  carbs_g: 110,
  fat_g: 38,
  fiber_g: 12,
};
const baseBudget: FitnessDashboard["cheat_budget"] = {
  meals_used: 0,
  meals_limit: 2,
  workouts_skipped_used: 0,
  workouts_skipped_limit: 1,
  week_start: "2026-05-11",
};

describe("FitnessStatRow", () => {
  it("renders weight, calories (net), all macros, and workout kcal", () => {
    render(
      <FitnessStatRow
        dashboard={{
          date: "2026-05-11",
          weight: { weight_kg: 72.4, change_7d: -0.3, ma7_kg: 72.6 },
          kcal: baseKcal,
          workout: {
            minutes_today: 45,
            calories_burned: 312,
            exercise_names: ["row"],
          },
          cheat_budget: baseBudget,
          meals: [],
          workouts: [],
        }}
      />,
    );
    expect(screen.getByText("72.4 kg")).toBeInTheDocument();
    expect(screen.getByText(/1840/)).toBeInTheDocument();
    expect(screen.getByText(/2100/)).toBeInTheDocument();
    expect(screen.getByText(/260 under \(net\)/)).toBeInTheDocument();
    expect(screen.getByText("Protein 90g")).toBeInTheDocument();
    expect(screen.getByText("Carbs 110g")).toBeInTheDocument();
    expect(screen.getByText("Fat 38g")).toBeInTheDocument();
    expect(screen.getByText("Fiber 12g")).toBeInTheDocument();
    expect(screen.getByText("312 kcal")).toBeInTheDocument();
    expect(screen.getByText(/45 min · row/)).toBeInTheDocument();
  });

  it("renders em-dashes for null fields", () => {
    render(
      <FitnessStatRow
        dashboard={{
          date: "2026-05-11",
          weight: null,
          kcal: { ...baseKcal, target: null, deficit_today: null },
          workout: null,
          cheat_budget: baseBudget,
          meals: [],
          workouts: [],
        }}
      />,
    );
    // Weight, calories total (target part), workout primary
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(3);
  });
});
```

- [ ] **Step 2: Update `useFitnessDashboard.test.tsx` fixture**

Open `frontend/src/__tests__/hooks/useFitnessDashboard.test.tsx`. Locate the `kcal: { ... }` literal (around line 10). Add the three new macro fields after `protein_g`:

```ts
kcal: {
  // ... existing fields ...
  protein_g: 90,
  carbs_g: 0,
  fat_g: 0,
  fiber_g: 0,
},
```

And in the `workout: { minutes_today: 0, exercise_names: [] }` literal (around line 18), add `calories_burned: 0`:

```ts
workout: { minutes_today: 0, calories_burned: 0, exercise_names: [] },
```

- [ ] **Step 3: Update `jarvisNotices.test.ts` fixtures**

Open `frontend/src/__tests__/lib/jarvisNotices.test.ts`. There are several `kcal: { ... }` literals (lines ~9, 63, 78, 101, 118, 133, 151, 169 per grep output). For each one, add `carbs_g: 0, fat_g: 0, fiber_g: 0` after the `protein_g` line.

Quickest reliable way: use a single sed pass:

```bash
cd frontend
python3 - <<'PY'
import re, pathlib
p = pathlib.Path("src/__tests__/lib/jarvisNotices.test.ts")
s = p.read_text()
# After every "protein_g: <number>," line that doesn't already have carbs_g following,
# insert carbs_g/fat_g/fiber_g zeros at the same indent.
out_lines = []
for line in s.splitlines(keepends=True):
    out_lines.append(line)
    m = re.match(r"^(\s*)protein_g:\s*\d+(?:\.\d+)?,\s*$", line)
    if m:
        indent = m.group(1)
        out_lines.append(f"{indent}carbs_g: 0,\n")
        out_lines.append(f"{indent}fat_g: 0,\n")
        out_lines.append(f"{indent}fiber_g: 0,\n")
p.write_text("".join(out_lines))
print("done")
PY
```

Then verify by hand that each `kcal: { ... }` block now contains the four macro fields (`protein_g`, `carbs_g`, `fat_g`, `fiber_g`).

Also update any `workout: { ... }` literals in this file the same way (add `calories_burned: 0`). Per the grep result, only one such literal exists at line 17 — it's `workout: null`, which needs no change.

- [ ] **Step 4: Type-check (still expected to fail until Task 6 implements the component)**

```bash
npx tsc --noEmit
```

Expected: now type-clean for fixtures. Component-side errors are still possible until Task 6 — that's fine; we're committing in one go below.

> Don't commit yet — Task 6 finishes the round.

---

## Task 6: Frontend — rewrite `FitnessStatRow.tsx` (Macros 2×2, Workout kcal, Calories (net))

**Files:**
- Modify: `frontend/src/components/FitnessStatRow.tsx`

- [ ] **Step 1: Replace the component body**

Replace the entire contents of `frontend/src/components/FitnessStatRow.tsx` with:

```tsx
import type { FitnessDashboard } from "../types/api";

interface Props {
  dashboard: FitnessDashboard;
}

function dash<T>(v: T | null | undefined, render: (val: T) => string): string {
  return v === null || v === undefined ? "—" : render(v);
}

export function FitnessStatRow({ dashboard }: Props) {
  const { weight, kcal, workout } = dashboard;
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
      <Card label="Weight">
        <span className="text-lg text-text-primary">
          {dash(weight, (w) => `${w.weight_kg} kg`)}
        </span>
        {weight?.change_7d !== null && weight?.change_7d !== undefined && (
          <span className="text-xs text-text-muted">
            {weight.change_7d >= 0 ? "+" : ""}
            {weight.change_7d.toFixed(1)} kg / 7d
          </span>
        )}
      </Card>
      <Card label="Calories">
        <span className="text-lg text-text-primary">
          {kcal.consumed} / {dash(kcal.target, (t) => String(t))}
        </span>
        <span className="text-xs text-text-muted">
          {dash(kcal.deficit_today, (d) =>
            d >= 0 ? `${d} under (net)` : `${-d} over (net)`,
          )}
        </span>
      </Card>
      <Card label="Macros">
        <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm text-text-primary">
          <span>Protein {kcal.protein_g}g</span>
          <span>Carbs {kcal.carbs_g}g</span>
          <span>Fat {kcal.fat_g}g</span>
          <span>Fiber {kcal.fiber_g}g</span>
        </div>
      </Card>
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
    </div>
  );
}

function Card({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="border border-border-subtle rounded-md p-3 bg-bg-card flex flex-col gap-1">
      <span className="text-[10px] uppercase tracking-wide text-text-dim">
        {label}
      </span>
      {children}
    </div>
  );
}
```

- [ ] **Step 2: Run the focused test**

```bash
cd frontend
npm test -- --run src/__tests__/components/FitnessStatRow.test.tsx
```

Expected: PASS (both cases).

- [ ] **Step 3: Run the full frontend suite**

```bash
npm test -- --run
```

Expected: all tests PASS. If `useFitnessDashboard` or `jarvisNotices` tests fail, fixture additions from Task 5 are missing — finish those before continuing.

- [ ] **Step 4: Type-check + lint**

```bash
npx tsc --noEmit
cd .. && make lint
```

Expected: clean on both.

- [ ] **Step 5: Manual smoke (UI)**

```bash
cd /Users/arampalli/code/misc/jarvis && make dev
```

Open http://localhost:5173, log in with the test user (creds in `.env.test.local`), navigate to the Fitness page. Confirm:
- Macros tile shows four labelled values in a 2×2 grid (`Protein …g`, `Carbs …g`, `Fat …g`, `Fiber …g`).
- Workout tile shows `<n> kcal` as the primary value, with `<minutes> min · <names>` below when a workout is logged.
- Calories tile subline reads `… under (net)` or `… over (net)`.
- Logging a workout via the capture box visibly increases the Calories tile's "under" value (or decreases "over") by the workout's burn.

If any of those don't match, stop and fix before committing.

- [ ] **Step 6: Commit (frontend changes together)**

```bash
git add frontend/src/types/api.ts \
        frontend/src/components/FitnessStatRow.tsx \
        frontend/src/__tests__/components/FitnessStatRow.test.tsx \
        frontend/src/__tests__/hooks/useFitnessDashboard.test.tsx \
        frontend/src/__tests__/lib/jarvisNotices.test.ts
git commit -m "feat(fitness): macros 2x2, workout kcal, net deficit on tile row"
```

---

## Task 7: Final cross-stack verification

**Files:** none (verification only)

- [ ] **Step 1: Full backend suite**

```bash
cd /Users/arampalli/code/misc/jarvis/backend
source venv/bin/activate
pytest -q
```

Expected: all tests PASS.

- [ ] **Step 2: Full frontend suite**

```bash
cd /Users/arampalli/code/misc/jarvis/frontend
npm test -- --run
```

Expected: all tests PASS.

- [ ] **Step 3: Lint**

```bash
cd /Users/arampalli/code/misc/jarvis
make lint
```

Expected: clean.

- [ ] **Step 4: End-to-end manual check**

Make sure the dev server is still running. With a fresh test-user day:
1. Log a meal with all four macros → Macros tile shows non-zero values for all four cells.
2. Log a workout with a known burn (e.g., 30-min run) → Workout tile shows `<kcal> kcal` as primary; Calories subline `under (net)` increases by that burn.
3. Edit/delete the workout → Calories subline decreases accordingly. (Inline edit was added in commit `0024189` — works against `dashboard` refresh.)

If anything is off, file follow-up; otherwise, this plan is complete.

---

## Out of Scope (per spec)

- Macro targets (no profile fields).
- Cheat-budget tile.
- Net weekly cumulative deficit.
- Weekly deficit progress tile.

These are captured in the spec's "Out of Scope" section for future work.
