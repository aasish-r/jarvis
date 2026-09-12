import { useState } from "react";
import { IngredientEditor } from "./IngredientEditor";
import type { Suggestion } from "../types/api";
import type { MealIngredient } from "../types/fitness";

interface ParsedMeal {
  meal_name?: string | null;
  meal_type?: string;
  consumed_at_time?: string | null;
  ingredients: MealIngredient[];
  total_kcal?: number | null;
  resolution_issues?: string[];
}

interface Props {
  suggestion: Suggestion;
  onApprove: (id: string, totalKcal: number) => void;
  onDismiss: (id: string) => void;
  onEdit: (id: string, parsed_data: ParsedMeal) => void;
}

function recompute(ings: MealIngredient[]): number {
  return Math.round(ings.reduce((sum, ing) => sum + (ing.kcal ?? 0), 0));
}

export function PendingMealCard({
  suggestion,
  onApprove,
  onDismiss,
  onEdit,
}: Props) {
  const parsed = suggestion.parsed_data as unknown as ParsedMeal;
  const [editing, setEditing] = useState(false);
  const [ings, setIngs] = useState<MealIngredient[]>(parsed.ingredients ?? []);
  const total = parsed.total_kcal ?? recompute(ings);
  const unresolved = ings.filter((i) => i.source === "unresolved").length;

  return (
    <article className="border border-accent-gold rounded-md bg-accent-gold-pale/20 p-4 mb-4">
      <header className="flex justify-between items-baseline mb-2">
        <h3 className="font-serif text-base text-text-primary">
          {parsed.meal_name ?? "New meal"}
        </h3>
        <span className="text-xs text-text-muted">
          ~{total} kcal{unresolved > 0 ? ` (${unresolved} unresolved)` : ""}
          {parsed.consumed_at_time ? ` · ${parsed.consumed_at_time}` : ""}
        </span>
      </header>

      {!editing ? (
        <ul className="text-xs text-text-secondary space-y-0.5">
          {ings.map((i, idx) => (
            <li key={idx} className="flex justify-between">
              <span>
                {i.qty}
                {i.unit === "g" || i.unit === "ml" ? i.unit : ` ${i.unit}`}{" "}
                {i.name}
                {i.source === "unresolved" && (
                  <span className="ml-1 text-text-dim" title="Lookup failed">
                    ?
                  </span>
                )}
              </span>
              <span className="text-text-muted">{i.kcal} cal</span>
            </li>
          ))}
        </ul>
      ) : (
        <IngredientEditor
          ingredients={ings}
          onChange={(next) => {
            setIngs(next);
            onEdit(suggestion.id, {
              ...parsed,
              ingredients: next,
              total_kcal: recompute(next),
            });
          }}
        />
      )}

      <div className="flex gap-2 mt-3">
        <button
          onClick={() => onApprove(suggestion.id, total)}
          className="text-xs px-2 py-1 rounded bg-accent-gold text-white"
        >
          Approve
        </button>
        <button
          onClick={() => setEditing((e) => !e)}
          className="text-xs px-2 py-1 rounded border border-border-subtle text-text-secondary"
        >
          {editing ? "Done editing" : "Edit"}
        </button>
        <button
          onClick={() => onDismiss(suggestion.id)}
          className="text-xs px-2 py-1 rounded text-text-dim hover:text-accent-red"
        >
          Dismiss
        </button>
      </div>
    </article>
  );
}
