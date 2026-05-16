import { useState } from "react";
import type { NutritionLogWithIngredients } from "../types/api";

interface Props {
  meals: NutritionLogWithIngredients[];
}

export function DayMealsList({ meals }: Props) {
  const [openId, setOpenId] = useState<string | null>(null);
  if (meals.length === 0) {
    return <p className="italic text-sm text-text-dim py-6">Meals show up here.</p>;
  }
  return (
    <section>
      <h2 className="text-xs uppercase tracking-wide text-text-dim mb-2">Today's meals</h2>
      <ul className="space-y-1">
        {meals.map((m) => {
          const isOpen = openId === m.id;
          return (
            <li key={m.id} className="border border-border-subtle rounded-md">
              <button
                onClick={() => setOpenId(isOpen ? null : m.id)}
                className="w-full flex justify-between items-baseline px-3 py-2 text-sm hover:bg-bg-chip"
              >
                <span className="text-text-primary">
                  {m.meal_name ?? m.meal_type}
                  {m.consumed_at_time ? ` · ${m.consumed_at_time}` : ""}
                </span>
                <span className="text-text-muted">{m.total_kcal ?? "—"} kcal</span>
              </button>
              {isOpen && (
                <ul className="px-3 pb-2 text-xs text-text-secondary">
                  {m.ingredients.map((ing, i) => (
                    <li key={i} className="flex justify-between">
                      <span>
                        {ing.qty}
                        {ing.unit === "g" || ing.unit === "ml" ? ing.unit : ` ${ing.unit}`}{" "}
                        <span>{ing.name}</span>
                      </span>
                      <span className="text-text-muted">{ing.kcal} kcal</span>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
