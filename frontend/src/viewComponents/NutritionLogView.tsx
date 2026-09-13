import type { ViewComponentProps } from "./registry";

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

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

export function NutritionLogView({
  payload,
}: ViewComponentProps<NutritionLogPayload>) {
  const meals = payload.meals ?? [];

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
    </section>
  );
}
