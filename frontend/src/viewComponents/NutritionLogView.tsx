import { useState, type FormEvent } from "react";
import { Button, Field, InlineInput, Select } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface NutritionLogMeal {
  id: string;
  date?: string;
  meal_type: string;
  meal_name?: string | null;
  description: string;
  total_kcal?: number | null;
  is_skipped?: boolean;
}

export interface NutritionLogPayload extends Record<string, unknown> {
  date?: string;
  meals: NutritionLogMeal[];
}

const MEAL_TYPES = ["meal", "breakfast", "lunch", "dinner", "snack"] as const;

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

function mealsFromView(result: {
  views?: { component_id: string; params: Record<string, unknown> }[];
}): NutritionLogMeal[] | null {
  const view = result.views?.find(
    (candidate) => candidate.component_id === "nutrition.log",
  );
  const meals = view?.params?.meals;
  return Array.isArray(meals) ? (meals as NutritionLogMeal[]) : null;
}

export function NutritionLogView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<NutritionLogPayload>) {
  const viewActions = useViewActions();
  const [loggedMeals, setLoggedMeals] = useState<NutritionLogMeal[] | null>(null);
  const [description, setDescription] = useState("");
  const [mealType, setMealType] = useState<string>("meal");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logMeal = componentId && viewActions ? actions?.log_meal : undefined;
  // Prefer the list the logging Capability returned; fall back to the payload.
  const meals = loggedMeals ?? payload.meals ?? [];

  async function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = description.trim();
    if (!viewActions || !componentId || !trimmed) return;
    setBusy(true);
    setError(null);
    try {
      const result = await viewActions.invokeAction(componentId, "log_meal", {
        description: trimmed,
        meal_type: mealType,
      });
      if (result.status === "executed") {
        setLoggedMeals(mealsFromView(result));
        setDescription("");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not log meal.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section data-testid="nutrition-log-view" className="space-y-2">
      <h3 className="text-xs uppercase tracking-wide text-text-dim">
        Nutrition log
      </h3>
      {meals.length === 0 ? (
        <p className="text-sm italic text-text-dim">
          No meals logged for this day.
        </p>
      ) : (
        <ul className="space-y-2">
          {meals.map((meal) => (
            <li
              key={meal.id}
              className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
            >
              <div className="flex items-baseline justify-between gap-2">
                <p className="text-sm text-text-primary">
                  {meal.meal_name ?? humanize(meal.meal_type)}
                </p>
                <span className="text-label text-text-dim">
                  {meal.is_skipped
                    ? "skipped"
                    : meal.total_kcal != null
                      ? `${meal.total_kcal} kcal`
                      : "—"}
                </span>
              </div>
              <p className="mt-0.5 text-label text-text-secondary">
                {meal.description}
              </p>
            </li>
          ))}
        </ul>
      )}
      {logMeal && (
        <form
          className="space-y-2 pt-1"
          data-testid="nutrition-log-form"
          onSubmit={submit}
        >
          <Field label="Log a meal" htmlFor="nutrition-log-input">
            <InlineInput
              id="nutrition-log-input"
              placeholder="What did you eat?"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </Field>
          <div className="flex items-center gap-2">
            <div className="w-36">
              <Select
                aria-label="Meal type"
                value={mealType}
                onChange={(event) => setMealType(event.target.value)}
              >
                {MEAL_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {humanize(type)}
                  </option>
                ))}
              </Select>
            </div>
            <Button
              type="submit"
              size="sm"
              variant="ghost"
              loading={busy}
              disabled={!description.trim()}
              data-testid="nutrition-log-submit"
            >
              {logMeal.label}
            </Button>
          </div>
          {error && (
            <p role="alert" className="text-label text-accent-red">
              {error}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
