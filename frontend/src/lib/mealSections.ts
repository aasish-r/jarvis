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
