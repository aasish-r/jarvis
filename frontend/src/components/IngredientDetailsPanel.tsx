import { useState } from "react";
import type { MealIngredient } from "../types/api";

export interface DetailsPanelSaveArgs {
  rowPatch: {
    protein_g: number | null;
    carbs_g: number | null;
    fat_g: number | null;
    fiber_g: number | null;
    grams_equivalent: number | null;
  };
  saveAsMyFood: boolean;
}

interface Props {
  row: MealIngredient;
  onSave: (args: DetailsPanelSaveArgs) => void;
  onCancel: () => void;
}

function toNullableNumber(s: string): number | null {
  if (s.trim() === "") return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function fmt(n: number | null): string {
  return n == null ? "" : String(n);
}

export function IngredientDetailsPanel({ row, onSave, onCancel }: Props) {
  const [protein, setProtein] = useState(fmt(row.protein_g));
  const [carbs, setCarbs] = useState(fmt(row.carbs_g));
  const [fat, setFat] = useState(fmt(row.fat_g));
  const [fiber, setFiber] = useState(fmt(row.fiber_g));
  const [gramsEq, setGramsEq] = useState(fmt(row.grams_equivalent));
  const [saveAsMyFood, setSaveAsMyFood] = useState(false);

  const canSaveAsMyFood =
    (toNullableNumber(gramsEq) ?? row.grams_equivalent ?? 0) > 0;

  const handleSave = () => {
    onSave({
      rowPatch: {
        protein_g: toNullableNumber(protein),
        carbs_g: toNullableNumber(carbs),
        fat_g: toNullableNumber(fat),
        fiber_g: toNullableNumber(fiber),
        grams_equivalent: toNullableNumber(gramsEq),
      },
      saveAsMyFood: saveAsMyFood && canSaveAsMyFood,
    });
  };

  return (
    <div className="mt-2 mb-3 p-3 rounded border border-border-subtle bg-bg-card">
      <div className="grid grid-cols-4 gap-3 mb-3">
        <label className="flex flex-col text-xs text-text-muted">
          Protein g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={protein}
            onChange={(e) => setProtein(e.target.value)}
            aria-label="Protein g"
          />
        </label>
        <label className="flex flex-col text-xs text-text-muted">
          Carbs g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={carbs}
            onChange={(e) => setCarbs(e.target.value)}
            aria-label="Carbs g"
          />
        </label>
        <label className="flex flex-col text-xs text-text-muted">
          Fat g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={fat}
            onChange={(e) => setFat(e.target.value)}
            aria-label="Fat g"
          />
        </label>
        <label className="flex flex-col text-xs text-text-muted">
          Fiber g
          <input
            type="number"
            step="0.1"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={fiber}
            onChange={(e) => setFiber(e.target.value)}
            aria-label="Fiber g"
          />
        </label>
      </div>

      <div className="mb-3">
        <label className="flex flex-col text-xs text-text-muted w-32">
          Grams equivalent
          <input
            type="number"
            step="0.1"
            min="0"
            className="mt-1 px-2 py-1 text-sm border border-border-subtle rounded"
            value={gramsEq}
            onChange={(e) => setGramsEq(e.target.value)}
            aria-label="Grams equivalent"
          />
        </label>
      </div>

      <label
        className="flex items-center gap-2 text-xs text-text-muted mb-3"
        title={
          canSaveAsMyFood ? undefined : "Need a gram equivalent to save"
        }
      >
        <input
          type="checkbox"
          checked={saveAsMyFood}
          disabled={!canSaveAsMyFood}
          onChange={(e) => setSaveAsMyFood(e.target.checked)}
          aria-label={`Save these values as my "${row.name}"`}
        />
        <span>
          Save these values as my <strong>"{row.name}"</strong> — used for future logs
        </span>
      </label>

      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="px-3 py-1 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={handleSave}
          className="px-3 py-1 text-xs rounded bg-bg-chip hover:bg-bg-card border border-border-subtle"
        >
          Save
        </button>
      </div>
    </div>
  );
}
