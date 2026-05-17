import { useState } from "react";
import { useFoodsSearch } from "../hooks/useFoodsSearch";
import { formatAmount, parseAmount } from "../lib/amount";
import type { MealIngredient } from "../types/api";

interface Props {
  ingredients: MealIngredient[];
  onChange: (next: MealIngredient[]) => void;
}

export function IngredientEditor({ ingredients, onChange }: Props) {
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [activeNameRow, setActiveNameRow] = useState<number | null>(null);
  const [nameQuery, setNameQuery] = useState("");
  const { data: foodResults } = useFoodsSearch(nameQuery);
  const [override, setOverride] = useState<MealIngredient[] | null>(null);
  const current =
    override && override.length >= ingredients.length ? override : ingredients;

  const emit = (next: MealIngredient[]) => {
    setOverride(next);
    onChange(next);
  };

  const updateRow = (i: number, patch: Partial<MealIngredient>) => {
    const next = current.map((row, idx) =>
      idx === i ? { ...row, ...patch } : row,
    );
    emit(next);
  };

  const handleAmountBlur = (i: number, value: string) => {
    const parsed = parseAmount(value);
    if (!parsed) {
      setErrors((p) => ({ ...p, [i]: "Try '200g' or '1 tbsp'" }));
      return;
    }
    setErrors((p) => {
      const next = { ...p };
      delete next[i];
      return next;
    });
    updateRow(i, { qty: parsed.qty, unit: parsed.unit, user_edited: true });
  };

  const addRow = () => {
    emit([
      ...current,
      {
        food_item_id: null,
        raw_text: "",
        name: "",
        qty: 1,
        unit: "piece",
        grams_equivalent: null,
        kcal: 0,
        protein_g: null,
        carbs_g: null,
        fat_g: null,
        fiber_g: null,
        confidence: "low",
        source: "user",
        user_edited: true,
      },
    ]);
  };

  const removeRow = (i: number) => {
    emit(current.filter((_, idx) => idx !== i));
  };

  return (
    <div className="space-y-2 mt-3">
      {current.map((row, i) => (
        <div key={i} className="grid grid-cols-12 gap-2 items-center">
          <input
            className="col-span-4 text-sm px-2 py-1 border border-border-subtle rounded"
            defaultValue={row.name}
            onFocus={() => {
              setActiveNameRow(i);
              setNameQuery(row.name);
            }}
            onChange={(e) => setNameQuery(e.target.value)}
            onBlur={(e) =>
              updateRow(i, { name: e.target.value, user_edited: true })
            }
            aria-label="Food name"
          />
          {activeNameRow === i && nameQuery.length > 0 && (
            <ul className="col-span-12 -mt-1 border border-border-subtle bg-bg-card rounded shadow-floating text-xs">
              {(foodResults?.items ?? []).map((f) => (
                <li
                  key={f.id}
                  className="px-2 py-1 hover:bg-bg-chip cursor-pointer"
                  onMouseDown={() => {
                    updateRow(i, { name: f.name, food_item_id: f.id });
                    setActiveNameRow(null);
                  }}
                >
                  {f.name}
                </li>
              ))}
              {(foodResults?.items ?? []).length === 0 && (
                <li
                  className="px-2 py-1 italic text-text-muted cursor-pointer"
                  onMouseDown={() => {
                    updateRow(i, {
                      name: nameQuery,
                      source: "user",
                      food_item_id: null,
                    });
                    setActiveNameRow(null);
                  }}
                >
                  + Add as new food
                </li>
              )}
            </ul>
          )}
          <input
            className="col-span-3 text-sm px-2 py-1 border border-border-subtle rounded"
            defaultValue={formatAmount(row.qty, row.unit)}
            onBlur={(e) => handleAmountBlur(i, e.target.value)}
            aria-label="Amount"
          />
          <span className="col-span-3 text-xs text-text-muted">
            {row.kcal} kcal · {row.source}
          </span>
          <button
            type="button"
            onClick={() => removeRow(i)}
            className="col-span-2 text-xs text-text-dim hover:text-accent-red"
            aria-label="Remove"
          >
            Remove
          </button>
          {errors[i] && (
            <p className="col-span-12 text-xs italic text-text-muted">
              {errors[i]}
            </p>
          )}
        </div>
      ))}
      <button
        type="button"
        onClick={addRow}
        className="text-xs text-text-muted hover:text-text-primary"
      >
        + Add ingredient
      </button>
    </div>
  );
}
