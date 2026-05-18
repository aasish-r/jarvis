# Meals by Section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Group `DayMealsList` rows into Breakfast / Lunch / Dinner / Snack sections with kcal subtotals, while preserving the existing missing-slot, skip, undo, edit, and delete affordances.

**Architecture:** Pure-presentation refactor of `frontend/src/components/DayMealsList.tsx`. Add a tiny pure helper module for bucketing + subtotals (separately testable). Introduce a `MealSection` sub-component inside the same file for the per-section header + body. Reuse the existing `MissingMealSlot`, `UndoSkipButton`, `MealEditForm`, `DeleteMealButton` components untouched. No backend changes.

**Tech Stack:** React 19 + TypeScript (strict), Tailwind v4, Vitest + React Testing Library.

**Spec:** `docs/superpowers/specs/2026-05-18-meals-by-section-design.md`

---

## File Map

- **Create:** `frontend/src/lib/mealSections.ts` — pure helpers `bucketMealsBySection` and `sectionSubtotalKcal`. Exports the section order constant.
- **Create:** `frontend/src/__tests__/lib/mealSections.test.ts` — unit tests for the helpers.
- **Modify:** `frontend/src/components/DayMealsList.tsx` — replace flat-list rendering with four `<MealSection>`s; remove the per-day "empty caption" branch and `formatEmptyDate` helper.
- **Modify:** `frontend/src/__tests__/components/DayMealsList.test.tsx` — update the "shows empty caption" test (drop it; replace with section-presence assertion); add new tests for section ordering, snack empty caption, subtotals, and skipped/missing placement inside sections.

---

## Task 1: Bucketing & Subtotal Helpers (TDD)

**Files:**
- Create: `frontend/src/lib/mealSections.ts`
- Test: `frontend/src/__tests__/lib/mealSections.test.ts`

- [ ] **Step 1: Write the failing test**

Create `frontend/src/__tests__/lib/mealSections.test.ts`:

```ts
import { describe, expect, it } from "vitest";
import {
  bucketMealsBySection,
  sectionSubtotalKcal,
  SECTION_ORDER,
} from "../../lib/mealSections";
import type { NutritionLogWithIngredients } from "../../types/api";

function makeMeal(
  overrides: Partial<NutritionLogWithIngredients>,
): NutritionLogWithIngredients {
  return {
    id: "id-" + (overrides.meal_type ?? "x"),
    date: "2026-05-18",
    meal_type: overrides.meal_type ?? "lunch",
    meal_name: null,
    consumed_at_time: null,
    total_kcal: 100,
    total_protein_g: null,
    total_carbs_g: null,
    total_fat_g: null,
    total_fiber_g: null,
    is_cheat_meal: false,
    is_skipped: false,
    ingredients: [],
    ...overrides,
  };
}

describe("SECTION_ORDER", () => {
  it("is breakfast, lunch, dinner, snack", () => {
    expect(SECTION_ORDER).toEqual(["breakfast", "lunch", "dinner", "snack"]);
  });
});

describe("bucketMealsBySection", () => {
  it("routes mandatory meal_types to their own bucket", () => {
    const meals = [
      makeMeal({ id: "b", meal_type: "breakfast" }),
      makeMeal({ id: "l", meal_type: "lunch" }),
      makeMeal({ id: "d", meal_type: "dinner" }),
    ];
    const buckets = bucketMealsBySection(meals);
    expect(buckets.breakfast.map((m) => m.id)).toEqual(["b"]);
    expect(buckets.lunch.map((m) => m.id)).toEqual(["l"]);
    expect(buckets.dinner.map((m) => m.id)).toEqual(["d"]);
    expect(buckets.snack).toEqual([]);
  });

  it("routes 'snack' to the snack bucket", () => {
    const buckets = bucketMealsBySection([
      makeMeal({ id: "s", meal_type: "snack" }),
    ]);
    expect(buckets.snack.map((m) => m.id)).toEqual(["s"]);
  });

  it("routes the 'meal' AI fallback to the snack bucket", () => {
    const buckets = bucketMealsBySection([
      makeMeal({ id: "m", meal_type: "meal" }),
    ]);
    expect(buckets.snack.map((m) => m.id)).toEqual(["m"]);
  });

  it("routes any unknown meal_type to the snack bucket", () => {
    const buckets = bucketMealsBySection([
      makeMeal({ id: "p", meal_type: "pre-workout" }),
    ]);
    expect(buckets.snack.map((m) => m.id)).toEqual(["p"]);
  });

  it("preserves input order within a bucket", () => {
    const buckets = bucketMealsBySection([
      makeMeal({ id: "s1", meal_type: "snack" }),
      makeMeal({ id: "s2", meal_type: "meal" }),
      makeMeal({ id: "s3", meal_type: "snack" }),
    ]);
    expect(buckets.snack.map((m) => m.id)).toEqual(["s1", "s2", "s3"]);
  });
});

describe("sectionSubtotalKcal", () => {
  it("sums total_kcal across non-skipped items", () => {
    const items = [
      makeMeal({ total_kcal: 200 }),
      makeMeal({ total_kcal: 350 }),
    ];
    expect(sectionSubtotalKcal(items)).toBe(550);
  });

  it("ignores skipped items", () => {
    const items = [
      makeMeal({ total_kcal: 200 }),
      makeMeal({ total_kcal: 999, is_skipped: true }),
    ];
    expect(sectionSubtotalKcal(items)).toBe(200);
  });

  it("treats null total_kcal as 0", () => {
    const items = [
      makeMeal({ total_kcal: 200 }),
      makeMeal({ total_kcal: null }),
    ];
    expect(sectionSubtotalKcal(items)).toBe(200);
  });

  it("returns null when there are no items", () => {
    expect(sectionSubtotalKcal([])).toBeNull();
  });

  it("returns null when only skipped items are present", () => {
    expect(
      sectionSubtotalKcal([
        makeMeal({ is_skipped: true, total_kcal: 0 }),
      ]),
    ).toBeNull();
  });

  it("returns null when sum is 0", () => {
    expect(
      sectionSubtotalKcal([
        makeMeal({ total_kcal: null }),
        makeMeal({ total_kcal: null }),
      ]),
    ).toBeNull();
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npx vitest run src/__tests__/lib/mealSections.test.ts`
Expected: FAIL — `Failed to resolve import "../../lib/mealSections"`.

- [ ] **Step 3: Write minimal implementation**

Create `frontend/src/lib/mealSections.ts`:

```ts
import type { NutritionLogWithIngredients } from "../types/api";

export const SECTION_ORDER = ["breakfast", "lunch", "dinner", "snack"] as const;
export type SectionKey = (typeof SECTION_ORDER)[number];

export interface MealBuckets {
  breakfast: NutritionLogWithIngredients[];
  lunch: NutritionLogWithIngredients[];
  dinner: NutritionLogWithIngredients[];
  snack: NutritionLogWithIngredients[];
}

export function bucketMealsBySection(
  meals: NutritionLogWithIngredients[],
): MealBuckets {
  const buckets: MealBuckets = {
    breakfast: [],
    lunch: [],
    dinner: [],
    snack: [],
  };
  for (const m of meals) {
    if (m.meal_type === "breakfast") buckets.breakfast.push(m);
    else if (m.meal_type === "lunch") buckets.lunch.push(m);
    else if (m.meal_type === "dinner") buckets.dinner.push(m);
    else buckets.snack.push(m);
  }
  return buckets;
}

export function sectionSubtotalKcal(
  items: NutritionLogWithIngredients[],
): number | null {
  const nonSkipped = items.filter((i) => !i.is_skipped);
  if (nonSkipped.length === 0) return null;
  const sum = nonSkipped.reduce((acc, i) => acc + (i.total_kcal ?? 0), 0);
  return sum === 0 ? null : sum;
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npx vitest run src/__tests__/lib/mealSections.test.ts`
Expected: PASS — all 12 specs green.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/mealSections.ts frontend/src/__tests__/lib/mealSections.test.ts
git commit -m "feat(fitness): add mealSections helpers for bucketing and subtotals"
```

---

## Task 2: Refactor `DayMealsList` to render four sections

**Files:**
- Modify: `frontend/src/components/DayMealsList.tsx`
- Test: `frontend/src/__tests__/components/DayMealsList.test.tsx`

This is a single, larger refactor. Rather than splitting it across four micro-tasks (which would leave the component in a half-rendered state between commits), we update the test file and the component together so the working tree stays green at every commit boundary.

- [ ] **Step 1: Update the existing test file with new and revised tests**

Open `frontend/src/__tests__/components/DayMealsList.test.tsx` and:

(a) **Drop** the test currently titled `"shows empty caption only when no meals and no missing slots"` (lines 103–120 in current file). It asserts the `Meals · …` heading without `No meals logged on …` — this caption is removed by the refactor.

(b) **Replace** it with the following block of new tests inserted before the closing `}` of the existing top-level `describe("DayMealsList", …)` block. (Keep the existing skip-slot describe block as-is; we'll touch it in step 1c.)

```ts
  it("renders all four section headers in fixed order, even when buckets are empty", () => {
    render(withQueryClient(<DayMealsList meals={[]} />));
    const headers = screen
      .getAllByRole("heading", { level: 3 })
      .map((h) => h.textContent ?? "");
    expect(headers).toEqual(["Breakfast", "Lunch", "Dinner", "Snack"]);
  });

  it("places a logged breakfast inside the Breakfast section", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "breakfast",
              id: "b",
              meal_name: "oatmeal",
              total_kcal: 320,
            }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const breakfastSection = screen.getByRole("region", { name: /breakfast/i });
    expect(
      within(breakfastSection).getByRole("button", { name: /oatmeal/i }),
    ).toBeInTheDocument();
  });

  it("places snacks and unknown meal_types in the Snack section", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "snack",
              id: "s1",
              meal_name: "almonds",
              total_kcal: 150,
            }),
            makeMeal({
              meal_type: "meal",
              id: "s2",
              meal_name: "milk",
              total_kcal: 120,
            }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const snackSection = screen.getByRole("region", { name: /snack/i });
    expect(
      within(snackSection).getByRole("button", { name: /almonds/i }),
    ).toBeInTheDocument();
    expect(
      within(snackSection).getByRole("button", { name: /milk/i }),
    ).toBeInTheDocument();
  });

  it("shows 'No snacks logged' caption when the Snack bucket is empty", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({ meal_type: "breakfast", id: "b" }),
            makeMeal({ meal_type: "lunch", id: "l" }),
            makeMeal({ meal_type: "dinner", id: "d" }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const snackSection = screen.getByRole("region", { name: /snack/i });
    expect(within(snackSection).getByText(/No snacks logged/i)).toBeInTheDocument();
  });

  it("renders kcal subtotal in section header for non-skipped items", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({ meal_type: "breakfast", id: "b1", total_kcal: 200 }),
            makeMeal({ meal_type: "breakfast", id: "b2", total_kcal: 150 }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const breakfastSection = screen.getByRole("region", { name: /breakfast/i });
    expect(within(breakfastSection).getByText(/350 kcal/)).toBeInTheDocument();
  });

  it("does not render a subtotal when the only item in a section is skipped", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "breakfast",
              id: "b",
              is_skipped: true,
              total_kcal: 0,
              meal_name: null,
            }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const breakfastSection = screen.getByRole("region", { name: /breakfast/i });
    // Skipped row is present, but no "kcal" text in the header itself.
    expect(within(breakfastSection).getByText(/Breakfast — skipped/i)).toBeInTheDocument();
    const header = within(breakfastSection).getByRole("heading", { level: 3 });
    expect(header.textContent).toBe("Breakfast");
  });
```

(c) Add the missing imports at the top of the file (replace the existing line `import { render, screen, fireEvent, waitFor } from "@testing-library/react";`):

```ts
import { render, screen, within, fireEvent, waitFor } from "@testing-library/react";
```

(d) In the existing `"does not render missing slots if all three main meals are tracked"` test (currently asserting `screen.queryByText(/not tracked/i)` is null), keep the assertion — it still holds. Below it, **append** to that same `it` body, before its closing `});`, an extra assertion that the Snack section is still present and shows the empty caption (because the test data has no snack):

```ts
    expect(screen.getByRole("region", { name: /snack/i })).toBeInTheDocument();
    expect(screen.getByText(/No snacks logged/i)).toBeInTheDocument();
```

- [ ] **Step 2: Run test to verify the new ones fail**

Run: `cd frontend && npx vitest run src/__tests__/components/DayMealsList.test.tsx`
Expected: FAIL — the new tests fail because `DayMealsList` doesn't yet render `role="region"` sections, headers level 3, or the snack empty caption. Existing tests for ingredients-expand, yesterday heading, missing-slot rows, skip-click, and skipped row should still pass (the refactor preserves their behavior, but they pass *now* against the old layout — that's fine for this step).

- [ ] **Step 3: Rewrite `DayMealsList.tsx`**

Replace the entire contents of `frontend/src/components/DayMealsList.tsx` with:

```tsx
import { useState, type ReactNode } from "react";
import {
  useCreateNutritionSkip,
  useDeleteNutritionLog,
  usePatchNutritionLog,
} from "../hooks/useFitnessMutations";
import {
  SECTION_ORDER,
  bucketMealsBySection,
  sectionSubtotalKcal,
  type SectionKey,
} from "../lib/mealSections";
import type { NutritionLogWithIngredients } from "../types/api";

interface Props {
  meals: NutritionLogWithIngredients[];
  /** ISO date (YYYY-MM-DD) shown by this list. Defaults to today. */
  selectedDate?: string;
  /** ISO date for "today". Used to label the heading. Defaults to today. */
  today?: string;
  /** Optional control rendered next to the heading (e.g. a date picker). */
  headerControl?: ReactNode;
}

const MANDATORY_SECTIONS: ReadonlyArray<"breakfast" | "lunch" | "dinner"> = [
  "breakfast",
  "lunch",
  "dinner",
];

const SECTION_LABELS: Record<SectionKey, string> = {
  breakfast: "Breakfast",
  lunch: "Lunch",
  dinner: "Dinner",
  snack: "Snack",
};

function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function formatRelativeOrShort(selected: string, today: string): string {
  if (selected === today) return "Today's meals";
  const yesterday = new Date(today + "T12:00:00");
  yesterday.setDate(yesterday.getDate() - 1);
  const yesterdayIso = yesterday.toISOString().slice(0, 10);
  if (selected === yesterdayIso) return "Meals · Yesterday";
  const d = new Date(selected + "T12:00:00");
  const label = d.toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
  return `Meals · ${label}`;
}

export function DayMealsList({
  meals,
  selectedDate,
  today,
  headerControl,
}: Props) {
  const [openId, setOpenId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const todayResolved = today ?? todayIso();
  const selected = selectedDate ?? todayResolved;
  const heading = formatRelativeOrShort(selected, todayResolved);

  const buckets = bucketMealsBySection(meals);

  return (
    <section>
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          {heading}
        </h2>
        {headerControl}
      </div>
      <div className="space-y-4">
        {SECTION_ORDER.map((key) => {
          const items = buckets[key];
          const isMandatory = (MANDATORY_SECTIONS as ReadonlyArray<string>).includes(key);
          const hasSkipped = items.some((m) => m.is_skipped);
          const showMissingSlot = isMandatory && items.length === 0;
          const showSnackEmptyCaption = key === "snack" && items.length === 0;
          return (
            <MealSection
              key={key}
              sectionKey={key}
              label={SECTION_LABELS[key]}
              items={items}
              missingSlot={
                showMissingSlot
                  ? { mealType: key as "breakfast" | "lunch" | "dinner", date: selected }
                  : undefined
              }
              emptyCaption={showSnackEmptyCaption ? "No snacks logged" : undefined}
              hideSubtotal={hasSkipped && items.length === 1}
              openId={openId}
              setOpenId={setOpenId}
              editingId={editingId}
              setEditingId={setEditingId}
            />
          );
        })}
      </div>
    </section>
  );
}

interface MealSectionProps {
  sectionKey: SectionKey;
  label: string;
  items: NutritionLogWithIngredients[];
  missingSlot?: { mealType: "breakfast" | "lunch" | "dinner"; date: string };
  emptyCaption?: string;
  hideSubtotal: boolean;
  openId: string | null;
  setOpenId: (id: string | null) => void;
  editingId: string | null;
  setEditingId: (id: string | null) => void;
}

function MealSection({
  sectionKey,
  label,
  items,
  missingSlot,
  emptyCaption,
  hideSubtotal,
  openId,
  setOpenId,
  editingId,
  setEditingId,
}: MealSectionProps) {
  const subtotal = hideSubtotal ? null : sectionSubtotalKcal(items);
  return (
    <section
      role="region"
      aria-label={label}
      data-section={sectionKey}
    >
      <div className="flex items-baseline justify-between mb-1">
        <h3 className="text-xs uppercase tracking-wide text-text-dim">
          {label}
        </h3>
        {subtotal !== null && (
          <span className="text-xs text-text-muted">{subtotal} kcal</span>
        )}
      </div>
      <ul className="space-y-1">
        {items.map((m) =>
          m.is_skipped ? (
            <SkippedRow key={m.id} meal={m} />
          ) : (
            <MealRow
              key={m.id}
              meal={m}
              isOpen={openId === m.id}
              isEditing={editingId === m.id}
              onToggle={() => setOpenId(openId === m.id ? null : m.id)}
              onStartEdit={() => setEditingId(m.id)}
              onCloseEdit={() => setEditingId(null)}
            />
          ),
        )}
        {missingSlot && (
          <MissingMealSlot
            mealType={missingSlot.mealType}
            date={missingSlot.date}
          />
        )}
        {emptyCaption && items.length === 0 && (
          <li className="text-sm italic text-text-dim px-3 py-2">
            {emptyCaption}
          </li>
        )}
      </ul>
    </section>
  );
}

function SkippedRow({ meal }: { meal: NutritionLogWithIngredients }) {
  return (
    <li className="border border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm">
      <span className="text-text-dim italic">
        {capitalize(meal.meal_type)} — skipped
      </span>
      <UndoSkipButton mealId={meal.id} />
    </li>
  );
}

interface MealRowProps {
  meal: NutritionLogWithIngredients;
  isOpen: boolean;
  isEditing: boolean;
  onToggle: () => void;
  onStartEdit: () => void;
  onCloseEdit: () => void;
}

function MealRow({
  meal,
  isOpen,
  isEditing,
  onToggle,
  onStartEdit,
  onCloseEdit,
}: MealRowProps) {
  return (
    <li className="border border-border-subtle rounded-md">
      <button
        onClick={onToggle}
        className="w-full flex justify-between items-baseline px-3 py-2 text-sm hover:bg-bg-chip"
      >
        <span className="text-text-primary">
          {meal.meal_name ?? meal.meal_type}
          {meal.consumed_at_time ? ` · ${meal.consumed_at_time}` : ""}
        </span>
        <span className="text-text-muted">
          {meal.total_kcal ?? "—"} kcal
        </span>
      </button>
      {isOpen && (
        <div className="px-3 pb-2">
          <ul className="text-xs text-text-secondary">
            {meal.ingredients.map((ing, i) => (
              <li key={i} className="flex justify-between">
                <span>
                  {ing.qty}
                  {ing.unit === "g" || ing.unit === "ml"
                    ? ing.unit
                    : ` ${ing.unit}`}{" "}
                  <span>{ing.name}</span>
                </span>
                <span className="text-text-muted">{ing.kcal} kcal</span>
              </li>
            ))}
          </ul>
          {isEditing ? (
            <MealEditForm meal={meal} onClose={onCloseEdit} />
          ) : (
            <div className="flex gap-3 mt-2 pt-2 border-t border-border-subtle text-xs">
              <button
                type="button"
                onClick={onStartEdit}
                className="text-text-muted hover:text-text-primary"
              >
                Edit
              </button>
              <DeleteMealButton mealId={meal.id} />
            </div>
          )}
        </div>
      )}
    </li>
  );
}

function MissingMealSlot({
  mealType,
  date,
}: {
  mealType: "breakfast" | "lunch" | "dinner";
  date: string;
}) {
  const skip = useCreateNutritionSkip();
  return (
    <li className="border border-dashed border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm">
      <span className="text-text-dim italic">
        {capitalize(mealType)} — not tracked
      </span>
      <span className="flex gap-3 text-xs">
        <button
          type="button"
          onClick={() => skip.mutate({ date, meal_type: mealType })}
          disabled={skip.isPending}
          className="text-text-muted hover:text-text-primary disabled:opacity-50"
        >
          {skip.isPending ? "Skipping…" : "Skip"}
        </button>
      </span>
    </li>
  );
}

function UndoSkipButton({ mealId }: { mealId: string }) {
  const del = useDeleteNutritionLog();
  return (
    <button
      type="button"
      onClick={() => del.mutate(mealId)}
      disabled={del.isPending}
      className="text-text-muted hover:text-accent-red text-xs disabled:opacity-50"
      aria-label="Undo skip"
    >
      ×
    </button>
  );
}

function MealEditForm({
  meal,
  onClose,
}: {
  meal: NutritionLogWithIngredients;
  onClose: () => void;
}) {
  const patch = usePatchNutritionLog();
  const [name, setName] = useState(meal.meal_name ?? "");
  const [kcal, setKcal] = useState(
    meal.total_kcal === null ? "" : String(meal.total_kcal),
  );
  const [time, setTime] = useState(meal.consumed_at_time ?? "");
  const [cheat, setCheat] = useState(meal.is_cheat_meal);

  const submit = async () => {
    const trimmedKcal = kcal.trim();
    const parsedKcal =
      trimmedKcal === "" ? null : Number.parseFloat(trimmedKcal);
    if (parsedKcal !== null && Number.isNaN(parsedKcal)) return;
    await patch.mutateAsync({
      id: meal.id,
      body: {
        meal_name: name.trim() === "" ? null : name.trim(),
        total_kcal: parsedKcal,
        consumed_at_time: time.trim() === "" ? null : time,
        is_cheat_meal: cheat,
      },
    });
    onClose();
  };

  return (
    <div className="mt-2 pt-2 border-t border-border-subtle space-y-2 text-xs">
      <div className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Meal name"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Calories</span>
          <input
            value={kcal}
            onChange={(e) => setKcal(e.target.value)}
            inputMode="decimal"
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Calories"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Time</span>
          <input
            type="time"
            value={time}
            onChange={(e) => setTime(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Consumed at time"
          />
        </label>
        <label className="flex items-end gap-2">
          <input
            type="checkbox"
            checked={cheat}
            onChange={(e) => setCheat(e.target.checked)}
          />
          <span className="text-text-dim">Cheat meal</span>
        </label>
      </div>
      <div className="flex gap-2 justify-end">
        <button
          type="button"
          onClick={onClose}
          className="text-text-dim hover:text-text-primary"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={submit}
          disabled={patch.isPending}
          className="text-text-primary hover:text-accent-gold disabled:opacity-50"
        >
          {patch.isPending ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}

function DeleteMealButton({ mealId }: { mealId: string }) {
  const del = useDeleteNutritionLog();
  const [confirming, setConfirming] = useState(false);
  if (confirming) {
    return (
      <span className="flex gap-2 items-center">
        <span className="text-text-muted">Delete this meal?</span>
        <button
          type="button"
          onClick={() => del.mutate(mealId)}
          disabled={del.isPending}
          className="text-accent-red hover:underline disabled:opacity-50"
        >
          {del.isPending ? "Deleting…" : "Yes"}
        </button>
        <button
          type="button"
          onClick={() => setConfirming(false)}
          className="text-text-dim hover:text-text-primary"
        >
          Cancel
        </button>
      </span>
    );
  }
  return (
    <button
      type="button"
      onClick={() => setConfirming(true)}
      className="text-text-muted hover:text-accent-red ml-auto"
    >
      Delete
    </button>
  );
}
```

Notes on what changed vs. the original:
- `formatEmptyDate` and the `hasContent` / "Meals show up here." / "No meals logged on …" branch are removed.
- The flat `meals.map(...)` plus trailing `missingSlots.map(...)` is replaced by a single `SECTION_ORDER.map((key) => <MealSection …/>)`.
- The previous `MAIN_MEALS` constant in this file is replaced by `MANDATORY_SECTIONS` (same values, renamed for clarity since `bucketMealsBySection` already covers the four-section concept).
- The collapsible/skipped row JSX is extracted into `MealRow` and `SkippedRow` for readability — same behavior, identical class names.
- Each section gets `role="region"` and `aria-label={label}` so tests can scope queries to a single section.
- `hideSubtotal` is set when the section contains only one item and that item is skipped, so a skipped-only section never renders a subtotal label.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd frontend && npx vitest run src/__tests__/components/DayMealsList.test.tsx src/__tests__/lib/mealSections.test.ts`
Expected: PASS — both test files green.

- [ ] **Step 5: Run full frontend test suite to confirm no regressions**

Run: `cd frontend && npm test -- --run`
Expected: PASS — all suites green. (`Fitness.test.tsx`, `PendingMealCard.test.tsx`, etc. consume `DayMealsList` only at the page-integration level and don't assert on the empty-caption or flat-list shape.)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/DayMealsList.tsx frontend/src/__tests__/components/DayMealsList.test.tsx
git commit -m "feat(fitness): group DayMealsList by Breakfast/Lunch/Dinner/Snack sections"
```

---

## Task 3: Lint and visual smoke test

**Files:**
- None modified (verification only).

- [ ] **Step 1: Run lint**

Run: `make lint`
Expected: PASS — no eslint errors, ruff already clean (no Python touched), tsc clean.

If lint fails, run `make format` then re-run `make lint` and fix any remaining issues before continuing.

- [ ] **Step 2: Start the dev server**

Run: `make dev` in one terminal. Wait for `frontend` to print `Local: http://localhost:5173`.

- [ ] **Step 3: Visually verify the meals page**

Open `http://localhost:5173`, log in as the test user (`.env.test.local`), navigate to the Fitness page, and confirm:

1. Today shows four section headers in order: BREAKFAST, LUNCH, DINNER, SNACK.
2. Each populated section shows its kcal subtotal on the right of the header.
3. A mandatory section with no log shows the existing `Breakfast — not tracked` row with a Skip button.
4. Clicking Skip turns it into `Breakfast — skipped` with an `×` undo control, and the section header no longer shows a subtotal.
5. Clicking the `×` undo restores the missing/Skip row.
6. Snack section with no items shows the `No snacks logged` caption (no Skip button).
7. Expanding a logged meal still shows ingredients and Edit / Delete affordances.

If any of the above fails, treat it as a bug in Task 2 — fix in `DayMealsList.tsx`, re-run the test suite, and amend.

- [ ] **Step 4: Stop the dev server**

Ctrl-C in the terminal running `make dev`.

- [ ] **Step 5: No commit needed**

Lint and smoke testing produce no source changes. If you fixed a bug above, commit that fix as its own `fix(...)` commit.

---

## Self-review checklist

- **Spec coverage:**
  - "Group into four sections" → Task 2 step 3 (`SECTION_ORDER.map`).
  - "Always render all four sections in fixed order" → Task 2 (`SECTION_ORDER.map` over a constant array).
  - "Bucketing rule: B/L/D → own section, everything else → Snack" → Task 1 (`bucketMealsBySection`).
  - "Within section: API order" → Task 1 (push order; no resort).
  - "Section header subtotal (skipped don't contribute, suppress 0)" → Task 1 (`sectionSubtotalKcal`) + Task 2 (`hideSubtotal` for skipped-only sections).
  - "Empty Snack: header + 'No snacks logged' caption" → Task 2 (`emptyCaption` prop).
  - "Existing missing/skipped/edit/delete behavior preserved" → Task 2 reuses existing components and class names; full-suite run in step 5 is the gate.
  - "Remove `formatEmptyDate` and empty-caption branch" → Task 2 step 3 explicitly drops them.
  - "No backend changes" → No backend files in the file map.
- **Placeholder scan:** No "TBD"/"TODO"/handwave steps — every code-touching step shows the exact code to write.
- **Type consistency:** `bucketMealsBySection`, `sectionSubtotalKcal`, `SECTION_ORDER`, `SectionKey`, `MealBuckets` are all defined in Task 1 and consumed in Task 2 with the same names and signatures. `MealSection`, `MealRow`, `SkippedRow`, `MissingMealSlot` are all internal to `DayMealsList.tsx` and consistent across step 3.
