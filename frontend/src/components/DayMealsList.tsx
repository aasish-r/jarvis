import { useState, type ReactNode } from "react";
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

function formatEmptyDate(selected: string, today: string): string {
  if (selected === today) return "today";
  const yesterday = new Date(today + "T12:00:00");
  yesterday.setDate(yesterday.getDate() - 1);
  const yesterdayIso = yesterday.toISOString().slice(0, 10);
  if (selected === yesterdayIso) return "yesterday";
  const d = new Date(selected + "T12:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function DayMealsList({
  meals,
  selectedDate,
  today,
  headerControl,
}: Props) {
  const [openId, setOpenId] = useState<string | null>(null);
  const todayResolved = today ?? todayIso();
  const selected = selectedDate ?? todayResolved;
  const heading = formatRelativeOrShort(selected, todayResolved);
  const emptyLabel = formatEmptyDate(selected, todayResolved);

  return (
    <section>
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          {heading}
        </h2>
        {headerControl}
      </div>
      {meals.length === 0 ? (
        <p className="italic text-sm text-text-dim py-4">
          {selected === todayResolved
            ? "Meals show up here."
            : `No meals logged on ${emptyLabel}.`}
        </p>
      ) : (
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
                  <span className="text-text-muted">
                    {m.total_kcal ?? "—"} kcal
                  </span>
                </button>
                {isOpen && (
                  <ul className="px-3 pb-2 text-xs text-text-secondary">
                    {m.ingredients.map((ing, i) => (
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
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
