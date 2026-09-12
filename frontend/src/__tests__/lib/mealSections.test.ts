import { describe, expect, it } from "vitest";
import {
  bucketMealsBySection,
  sectionSubtotalKcal,
  SECTION_ORDER,
} from "../../lib/mealSections";
import type { NutritionLogWithIngredients } from "../../types/fitness";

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
    prepared_total_g: null,
    consumed_g: null,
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
      sectionSubtotalKcal([makeMeal({ is_skipped: true, total_kcal: 0 })]),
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
