import { useMemo, useState } from "react";
import { usePatchMeal } from "./useFitnessMutations";
import type {
  MealIngredient,
  NutritionLogWithIngredients,
  PatchMealRequest,
} from "../types/fitness";

/**
 * Owns the meal-edit form's behaviour. Server rows are stored SCALED; the
 * editor works in recipe view, so ingredients are un-scaled on load and the
 * recipe-view values are sent back (the server re-scales). Legacy meals with
 * no portion data default the split inputs to sum(grams_equivalent) but only
 * send portion fields once the meal already had them or the user touched them.
 */
export function useMealEditor(
  meal: NutritionLogWithIngredients,
  onClose: () => void,
) {
  const patch = usePatchMeal();

  // Step 1: Un-scale server-stored (scaled) ingredient kcal/macros to RECIPE-VIEW
  // values on mount. The server returns SCALED rows (per Plan 04-03's storage
  // contract); the editor + IngredientEditor work in recipe view (CONTEXT D-02 +
  // D-04). Round-trip: un-scale on load, save recipe-view, server re-scales.
  // Also computes legacyPreparedG once so consumed/prepared inputs default to
  // sum(grams_equivalent) when the meal has no portion data (legacy rows).
  const { recipeViewIngredients, legacyPreparedG } = useMemo(() => {
    const inverseRatio =
      meal.prepared_total_g != null &&
      meal.consumed_g != null &&
      meal.consumed_g > 0
        ? meal.prepared_total_g / meal.consumed_g
        : null;
    const scaleNullable = (v: number | null): number | null =>
      v == null || inverseRatio == null ? v : v * inverseRatio;
    const list: MealIngredient[] =
      inverseRatio == null
        ? meal.ingredients
        : meal.ingredients.map((ing) => ({
            ...ing,
            kcal: ing.kcal * inverseRatio,
            protein_g: scaleNullable(ing.protein_g),
            carbs_g: scaleNullable(ing.carbs_g),
            fat_g: scaleNullable(ing.fat_g),
            fiber_g: scaleNullable(ing.fiber_g),
          }));
    const legacy = list.reduce((s, ing) => s + (ing.grams_equivalent ?? 0), 0);
    return { recipeViewIngredients: list, legacyPreparedG: legacy };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [meal.id]);

  const [ingredients, setIngredients] = useState<MealIngredient[]>(
    recipeViewIngredients,
  );
  const [time, setTime] = useState(meal.consumed_at_time ?? "");
  const [cheat, setCheat] = useState(meal.is_cheat_meal);
  const [preparedG, setPreparedG] = useState<number>(
    meal.prepared_total_g ?? legacyPreparedG,
  );
  const [consumedG, setConsumedG] = useState<number>(
    meal.consumed_g ?? meal.prepared_total_g ?? legacyPreparedG,
  );
  const [splitOpen, setSplitOpen] = useState<boolean>(
    meal.consumed_g != null &&
      meal.prepared_total_g != null &&
      meal.consumed_g !== meal.prepared_total_g,
  );
  const [portionTouched, setPortionTouched] = useState<boolean>(false);

  const recipeKcal = ingredients.reduce((sum, ing) => sum + ing.kcal, 0);
  const ratio = preparedG > 0 ? consumedG / preparedG : 1;
  const scaledTotalKcal = recipeKcal * ratio;
  const portionActive = splitOpen && preparedG > 0 && consumedG !== preparedG;

  const submit = async () => {
    // Legacy no-backfill: only send portion fields when the meal already had
    // them on load OR the user touched the affordance during this session.
    // Per SPEC-1 + SPEC §boundaries, legacy NULL columns must NOT silently
    // be backfilled by an unrelated edit (time, cheat-meal toggle, ingredient).
    const portionFieldsLoaded = meal.prepared_total_g != null;
    const shouldSendPortion = portionFieldsLoaded || portionTouched;
    const body: PatchMealRequest = {
      ingredients,
      meal_name: meal.meal_name,
      is_cheat_meal: cheat,
      consumed_at_time: time.trim() === "" ? null : time,
    };
    if (shouldSendPortion) {
      body.prepared_total_g = preparedG;
      body.consumed_g = consumedG;
    }
    // NOTE: total_kcal intentionally omitted — server is authoritative
    // (per Plan 04-03 Note 3; MealPatchRequest schema does not declare it).
    await patch.mutateAsync({ id: meal.id, body });
    onClose();
  };

  return {
    ingredients,
    setIngredients,
    time,
    setTime,
    cheat,
    setCheat,
    preparedG,
    setPreparedG,
    consumedG,
    setConsumedG,
    splitOpen,
    setSplitOpen,
    portionTouched,
    setPortionTouched,
    recipeKcal,
    scaledTotalKcal,
    portionActive,
    submit,
    isSaving: patch.isPending,
  };
}
